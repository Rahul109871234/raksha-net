"""Hybrid-PQC SBI on an UNMODIFIED Open5GS 2.8.0 core: NRF + AUSF/UDM/NSSF/BSF registration.

Run inside an isolated network namespace (no real root needed):

    unshare -rn python3.15 scripts/open5gs_pqc_sbi.py --mode hybrid  --out results/open5gs_sbi
    unshare -rn python3.15 scripts/open5gs_pqc_sbi.py --mode classical --out results/open5gs_sbi

Environment: O5GS_ROOT (extracted Open5GS packages), OSSL_LIB (OpenSSL >= 3.5 shared libs),
SHIM (built open5gs/agility_shim/raksha_groups_shim.so), PKI (pki/out).

How each side gets PQC
  NRF  (SBI server, OpenSSL)    : OpenSSL 3.5 loaded via LD_LIBRARY_PATH (3.x ABI), plus the agility shim
                                  that overrides the hard-coded "P-256" group list; mTLS with ML-DSA certs.
  NFs  (SBI client, curl-GnuTLS): GnuTLS 3.7 has no ML-KEM/ML-DSA, so each NF talks h2c to a local RAKSHA
                                  sidecar that originates hybrid mTLS with the NF's own ML-DSA certificate.
Evidence: AF_PACKET pcap on lo (Wireshark-readable) parsed here (ClientHello / ServerHello), NF logs, sidecar event log.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import ssl
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from migration.sbi_sidecar import SbiSidecar  # noqa: E402
from migration.tls_link import parse_hello  # noqa: E402

NFS = {"ausf": "127.0.0.11", "udm": "127.0.0.12", "nssf": "127.0.0.14", "bsf": "127.0.0.15"}
NRF_IP, REVOKED_NRF_IP, PORT = "127.0.0.10", "127.0.0.20", 7777
GROUPS = {"hybrid": "X25519MLKEM768", "classical": "X25519"}


def nf_yaml(nf, ip, sidecar_port, out: Path, o5: Path) -> Path:
    extra = ""
    if nf == "udm":
        keys = o5 / "etc/open5gs/hnet"
        extra = "  hnet:\n" + "".join(
            f"    - id: {i}\n      scheme: {1 if 'curve' in k else 2}\n      key: {keys / k}\n"
            for i, k in enumerate(["curve25519-1.key", "secp256r1-2.key"], start=1))
    if nf == "nssf":
        nsi = f"      nsi:\n        - uri: http://127.0.0.1:{sidecar_port}\n          s_nssai:\n            sst: 1\n"
    else:
        nsi = ""
    p = out / f"{nf}.yaml"
    p.write_text(f"""logger:
  file:
    path: {out}/{nf}.log
global:
  max:
    ue: 64
{nf}:
{extra}  sbi:
    server:
      - address: {ip}
        port: {PORT}
    client:
      nrf:
        - uri: http://127.0.0.1:{sidecar_port}
{nsi}""")
    return p


def nrf_yaml(out: Path, pki: Path, ip: str, name: str, cert: str) -> Path:
    p = out / f"{name}.yaml"
    p.write_text(f"""logger:
  file:
    path: {out}/{name}.log
global:
  max:
    ue: 64
nrf:
  serving:
    - plmn_id:
        mcc: 001
        mnc: 01
  default:
    tls:
      server:
        scheme: https
        private_key: {pki}/{cert}.key
        cert: {pki}/{cert}.chain.pem
        verify_client: true
        verify_client_cacert: {pki}/ca-bundle.pem
  sbi:
    server:
      - address: {ip}
        port: {PORT}
""")
    return p


# ------------------------------------------------------------------ AF_PACKET capture (tcpdump can't drop privs in a userns)
class PcapCapture:
    """Raw AF_PACKET capture on `lo`, written as a standard pcap (DLT_EN10MB), filtered to TCP port PORT."""

    def __init__(self, path: Path, iface: str = "lo"):
        import threading
        self.f = open(path, "wb")
        self.f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        self.s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0003))
        self.s.bind((iface, 0)); self.s.settimeout(0.2)
        self.run, self.n = True, 0
        self.t = threading.Thread(target=self._loop, daemon=True); self.t.start()

    def _loop(self):
        while self.run:
            try:
                pkt, addr = self.s.recvfrom(65535)
            except (socket.timeout, OSError):
                continue
            if addr[2] == socket.PACKET_OUTGOING:  # loopback shows each packet twice; keep the inbound copy
                continue
            if len(pkt) > 37 and pkt[12:14] == b"\x08\x00" and pkt[23] == 6:
                ihl = (pkt[14] & 15) * 4
                sp, dp = struct.unpack(">HH", pkt[14 + ihl:18 + ihl])
                if PORT not in (sp, dp):
                    continue
                ts = time.time()
                self.f.write(struct.pack("<IIII", int(ts), int((ts % 1) * 1e6), len(pkt), len(pkt)) + pkt)
                self.n += 1

    def stop(self):
        self.run = False; self.t.join(1); self.f.close(); self.s.close()


# ------------------------------------------------------------------ minimal pcap -> TLS hello parser
def tls_flows(pcap: Path) -> list:
    data = pcap.read_bytes()
    if len(data) < 24:
        return []
    magic = struct.unpack("<I", data[:4])[0]
    endian = "<" if magic in (0xA1B2C3D4, 0xA1B23C4D) else ">"
    linktype = struct.unpack(endian + "I", data[20:24])[0]
    off, flows = 24, {}
    while off + 16 <= len(data):
        _, _, incl, _ = struct.unpack(endian + "IIII", data[off:off + 16])
        pkt = data[off + 16:off + 16 + incl]; off += 16 + incl
        if linktype == 1:
            if len(pkt) < 14 or pkt[12:14] != b"\x08\x00":
                continue
            ip = pkt[14:]
        elif linktype == 113:  # Linux cooked
            ip = pkt[16:]
        else:
            ip = pkt
        if len(ip) < 20 or ip[9] != 6:
            continue
        ihl = (ip[0] & 15) * 4
        src, dst = socket.inet_ntoa(ip[12:16]), socket.inet_ntoa(ip[16:20])
        tcp = ip[ihl:]
        sp, dp, seq = struct.unpack(">HHI", tcp[:8])
        doff = (tcp[12] >> 4) * 4
        payload = tcp[doff:struct.unpack(">H", ip[2:4])[0] - ihl]
        if not payload:
            continue
        cli = (src, sp) if dp == PORT else (dst, dp)
        key = (cli, dp == PORT)
        flows.setdefault(cli, {True: {}, False: {}})[dp == PORT].setdefault(seq, payload)
    out = []
    for cli, d in flows.items():
        c2s = b"".join(v for _, v in sorted(d[True].items()))
        s2c = b"".join(v for _, v in sorted(d[False].items()))
        h = parse_hello(c2s, s2c)
        if h["offered_groups"] or h["selected_group"]:
            out.append({"client": f"{cli[0]}:{cli[1]}", **h, "s2c_first_bytes": s2c[:7].hex()})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=list(GROUPS), default="hybrid")
    ap.add_argument("--out", default="results/open5gs_sbi")
    ap.add_argument("--settle", type=float, default=8.0)
    ap.add_argument("--bench", type=int, default=200, help="sequential mTLS handshakes against the live NRF")
    a = ap.parse_args()
    o5 = Path(os.environ.get("O5GS_ROOT", Path.home() / "o5gs"))
    ossl = os.environ.get("OSSL_LIB", str(Path.home() / "ossl35/lib"))
    shim = os.environ.get("SHIM", "/tmp/o5run/raksha_groups_shim.so")
    pki = Path(os.environ.get("PKI", ROOT / "pki/out")).resolve()
    out = Path(a.out).resolve() / a.mode
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.log"):
        f.write_text("")
    groups = GROUPS[a.mode]
    libs = f"{o5}/usr/lib/x86_64-linux-gnu:{o5}/usr/lib"
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    procs = []

    pcap = out / "sbi.pcap"
    cap = PcapCapture(pcap)
    time.sleep(0.3)

    nrf_env = dict(os.environ, LD_LIBRARY_PATH=f"{ossl}:{libs}", LD_PRELOAD=shim, RAKSHA_TLS_GROUPS=groups,
                   OPENSSL_CONF="/dev/null")
    for name, ip, cert in (("nrf", NRF_IP, "nrf"), ("nrf_revoked", REVOKED_NRF_IP, "nrf-revoked")):
        cfg = nrf_yaml(out, pki, ip, name, cert)
        procs.append(subprocess.Popen([f"{o5}/usr/bin/open5gs-nrfd", "-c", str(cfg)], env=nrf_env,
                                      stdout=open(out / f"{name}.stdout", "w"), stderr=subprocess.STDOUT))
    time.sleep(1.5)
    nrf_pid = procs[0].pid
    maps = Path(f"/proc/{nrf_pid}/maps").read_text()
    nrf_libssl = sorted({l.split()[-1] for l in maps.splitlines() if "libssl" in l or "raksha_groups_shim" in l})

    side_log = out / "sidecar_events.jsonl"; side_log.write_text("")
    sidecars = {}
    for i, (nf, ip) in enumerate(NFS.items()):
        sidecars[nf] = SbiSidecar(nf, ("127.0.0.1", 17700 + i), (NRF_IP, PORT), pki, groups=groups, log=side_log,
                                  require_profile="HYBRID_X25519_MLKEM768" if a.mode == "hybrid" else "CLASSICAL_X25519")
    nf_env = dict(os.environ, LD_LIBRARY_PATH=libs)  # NFs stay on the stock system crypto
    for i, (nf, ip) in enumerate(NFS.items()):
        cfg = nf_yaml(nf, ip, 17700 + i, out, o5)
        procs.append(subprocess.Popen([f"{o5}/usr/bin/open5gs-{nf}d", "-c", str(cfg)], env=nf_env,
                                      stdout=open(out / f"{nf}.stdout", "w"), stderr=subprocess.STDOUT))
    time.sleep(a.settle)

    # ---- negative tests against the live NRF ----------------------------------------------
    neg = {}
    other = "X25519" if a.mode == "hybrid" else "X25519MLKEM768"
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.set_groups(other); c.set_alpn_protocols(["h2"])
    c.load_verify_locations(cafile=str(pki / "root.crt")); c.load_cert_chain(str(pki / "ausf.chain.pem"), str(pki / "ausf.key"))
    try:
        c.wrap_socket(socket.create_connection((NRF_IP, PORT), timeout=3),
                      server_hostname="nrf.5gc.mnc001.mcc001.3gppnetwork.org").close()
        neg["off_policy_group_refused"] = False
    except ssl.SSLError as e:
        neg["off_policy_group_refused"] = True; neg["off_policy_detail"] = e.reason
    c2 = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c2.set_groups(groups); c2.set_alpn_protocols(["h2"])
    c2.load_verify_locations(cafile=str(pki / "root.crt"))
    try:
        c2.wrap_socket(socket.create_connection((NRF_IP, PORT), timeout=3),
                       server_hostname="nrf.5gc.mnc001.mcc001.3gppnetwork.org").recv(1)
        neg["client_without_cert_refused"] = False
    except (ssl.SSLError, OSError) as e:
        neg["client_without_cert_refused"] = True; neg["no_cert_detail"] = str(getattr(e, "reason", e))
    rv = SbiSidecar("ausf", ("127.0.0.1", 0), (REVOKED_NRF_IP, PORT), pki, groups=groups)
    probe = socket.create_connection(rv.addr); time.sleep(1.0); probe.close()
    rev = [e for e in rv.events if e["event"] == "tls_rejected"]
    neg["revoked_nrf_cert_refused"] = bool(rev) and rev[0]["code"] == "BAD_SERVER_CERT"
    neg["revoked_detail"] = rev[0]["detail"] if rev else None

    # ---- handshake benchmark against the live Open5GS NRF (same client, policy groups) -------
    b = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); b.set_groups(groups); b.set_alpn_protocols(["h2"])
    b.load_verify_locations(cafile=str(pki / "root.crt")); b.load_cert_chain(str(pki / "ausf.chain.pem"), str(pki / "ausf.key"))
    bench = []
    for _ in range(a.bench):
        raw = socket.create_connection((NRF_IP, PORT), timeout=3)
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        t0 = time.perf_counter()
        x = b.wrap_socket(raw, server_hostname="nrf.5gc.mnc001.mcc001.3gppnetwork.org")
        bench.append((time.perf_counter() - t0) * 1000)
        x.close()
    bench.sort()

    # ---- stop and collect --------------------------------------------------------------------
    for p in procs[::-1]:
        p.send_signal(signal.SIGTERM)
    for p in procs:
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
    time.sleep(0.5); cap.stop()

    registered = {}
    for nf in NFS:
        txt = (out / f"{nf}.log").read_text(errors="replace")
        registered[nf] = "NF registered" in txt
    ev = [json.loads(l) for l in side_log.read_text().splitlines() if l.strip()]
    est = [e for e in ev if e["event"] == "tls_established"]
    flows = tls_flows(pcap)
    nrf_flows = [f for f in flows if f["selected_group"]]
    hs = sorted(e["handshake_ms"] for e in est)
    fx = sorted(e["first_response_ms"] for e in ev if e["event"] == "first_exchange")
    R = {
        "mode": a.mode, "policy_groups": groups, "open5gs": subprocess.run([f"{o5}/usr/bin/open5gs-nrfd", "-v"],
            capture_output=True, text=True, env=dict(os.environ, LD_LIBRARY_PATH=libs)).stdout.strip(),
        "nrf_loaded_libraries": nrf_libssl,
        "shim_log": [l for l in (out / "nrf.stdout").read_text(errors="replace").splitlines() if "raksha-shim" in l][:2],
        "nf_registered_via_sidecar": registered,
        "sidecar_tls_sessions": len(est),
        "sidecar_groups_seen": sorted({e["group"] for e in est}), "sidecar_sigalgs_seen": sorted({e["sigalg"] for e in est}),
        "nf_startup_handshake_ms_median": hs[len(hs) // 2] if hs else None,
        "bench_handshakes": len(bench),
        "bench_handshake_ms": {"median": round(bench[len(bench) // 2], 3), "p95": round(bench[int(.95 * len(bench)) - 1], 3)} if bench else None,
        "first_response_ms_median": fx[len(fx) // 2] if fx else None,
        "pcap_packets": cap.n, "pcap_tls_flows": len(flows), "pcap_selected_groups": sorted({f["selected_group"] for f in nrf_flows}),
        "pcap_keyshare_bytes": sorted({(f["keyshares"].get(groups), f["server_keyshare_bytes"]) for f in nrf_flows if f["selected_group"]}),
        "negative_tests": neg,
    }
    R["pass"] = (all(registered.values()) and R["pcap_selected_groups"] == [groups] and
                 all(neg[k] for k in ("off_policy_group_refused", "client_without_cert_refused", "revoked_nrf_cert_refused")))
    (out / "summary.json").write_text(json.dumps(R, indent=2, default=str))
    (out / "pcap_flows.json").write_text(json.dumps(flows, indent=1))
    print(json.dumps(R, indent=2, default=str))


if __name__ == "__main__":
    main()

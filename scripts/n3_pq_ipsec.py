"""N3 user-plane protection: IKEv2 with hybrid ML-KEM-768 (RFC 9370) + ESP over GTP-U, strongSwan 6.

Real kernel XFRM IPsec between a gNB and a UPF namespace; no real root needed:

    unshare -rnm --propagation private python3 scripts/n3_pq_ipsec.py --out results/n3_ipsec

Environment: SS (strongSwan install prefix, default ~/ss), PKI (pki/out with gnb/upf ML-DSA certs).

For each link profile (terrestrial / LEO / GEO, emulated with tc netem) and each IKE proposal
(classical x25519 vs hybrid x25519 + ML-KEM-768), the script measures:
  * IKE + CHILD SA establishment time (hybrid adds one IKE_INTERMEDIATE round trip)
  * negotiated algorithms as reported by strongSwan (swanctl --list-sas)
  * GTP-U delivery through ESP: packets sent / received, XFRM byte counters
  * on-wire check: an AF_PACKET tap on the UPF side sees only ESP (IP proto 50), no cleartext UDP/2152
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

SS = Path(os.environ.get("SS", Path.home() / "ss"))
ROOT = Path(__file__).resolve().parents[1]
PKI = Path(os.environ.get("PKI", ROOT / "pki/out")).resolve()
W = Path("/tmp/raksha_n3")
DOM = "n3.5gc.mnc001.mcc001.3gppnetwork.org"
SIDES = {"gnb": ("10.100.0.1", "gnb0"), "upf": ("10.100.0.2", "upf0")}
PROFILES = {"terrestrial": 1, "leo": 25, "geo": 280}  # one-way delay ms per direction
PROPOSALS = {"classical": "aes256gcm16-prfsha384-x25519",
             "hybrid": "aes256gcm16-prfsha384-x25519-ke1_mlkem768"}
PLUGINS = ("random nonce openssl ml pem pkcs1 pkcs8 x509 revocation constraints pubkey kernel-netlink "
           "socket-default vici updown kdf drbg")


def sh(*cmd, check=True, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(cmd)}\n{r.stdout}\n{r.stderr}")
    return r


def ns(side, *cmd, **kw):
    return sh("ip", "netns", "exec", side, *cmd, **kw)


def setup_net():
    sh("mount", "-t", "tmpfs", "none", "/run"); os.makedirs("/run/netns", exist_ok=True)
    for s in SIDES:
        sh("ip", "netns", "add", s)
    sh("ip", "link", "add", "gnb0", "type", "veth", "peer", "name", "upf0")
    for s, (ip, dev) in SIDES.items():
        sh("ip", "link", "set", dev, "netns", s)
        sh("ip", "-n", s, "addr", "add", f"{ip}/24", "dev", dev)
        sh("ip", "-n", s, "link", "set", dev, "up"); sh("ip", "-n", s, "link", "set", "lo", "up")


def write_config(side, peer, proposal):
    d = W / side
    if d.exists():
        shutil.rmtree(d)
    for sub in ("run", "swanctl/x509", "swanctl/x509ca", "swanctl/x509crl", "swanctl/private", "swanctl/conf.d"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    shutil.copy(PKI / f"{side}.crt", d / "swanctl/x509")
    shutil.copy(PKI / "root.crt", d / "swanctl/x509ca/root.crt")
    shutil.copy(PKI / "issuing.crt", d / "swanctl/x509ca/issuing.crt")
    shutil.copy(PKI / "issuing.crl", d / "swanctl/x509crl/issuing.crl")
    shutil.copy(PKI / f"{side}.key", d / "swanctl/private")
    (d / "strongswan.conf").write_text(f"""charon {{
  load = {PLUGINS}
  install_routes = no
  retransmit_timeout = 4.0
  plugins {{ vici {{ socket = unix://{d}/run/charon.vici }} }}
  filelog {{ log {{ path = {d}/charon.log
                   default = 1
                   ike = 2
                   time_format = %H:%M:%S }} }}
}}
""")
    me, other = SIDES[side][0], SIDES[peer][0]
    ke = proposal.split("prfsha384-", 1)[1]
    (d / "swanctl/swanctl.conf").write_text(f"""connections {{
  n3 {{
    version = 2
    local_addrs = {me}
    remote_addrs = {other}
    proposals = {proposal}
    fragmentation = yes
    local {{ auth = pubkey
             certs = {side}.crt
             id = "{side}.{DOM}" }}
    remote {{ auth = pubkey
              id = "{peer}.{DOM}" }}
    children {{
      gtpu {{
        mode = transport
        local_ts = {me}/32[udp/2152]
        remote_ts = {other}/32[udp/2152]
        esp_proposals = aes256gcm16-{ke}
      }}
    }}
  }}
}}
""")
    return d


def start_charon(side):
    d = W / side
    env = dict(os.environ, STRONGSWAN_CONF=str(d / "strongswan.conf"))
    # piddir is compiled in; give each namespace its own private bind mount of it
    cmd = f"mkdir -p {SS}/run && mount --bind {d}/run {SS}/run && exec {SS}/libexec/ipsec/charon"
    p = subprocess.Popen(["ip", "netns", "exec", side, "sh", "-c", cmd], env=env,
                         stdout=open(d / "charon.stdout", "w"), stderr=subprocess.STDOUT)
    for _ in range(100):
        if (d / "run/charon.vici").exists():
            break
        time.sleep(0.05)
    return p


def swanctl(side, *args, check=True):
    d = W / side
    env = dict(os.environ, SWANCTL_DIR=str(d / "swanctl"))
    return ns(side, str(SS / "sbin/swanctl"), *args, "--uri", f"unix://{d}/run/charon.vici", env=env, check=check)


def netem(delay_ms):
    for s, (_, dev) in SIDES.items():
        sh("tc", "-n", s, "qdisc", "replace", "dev", dev, "root", "netem", "delay", f"{delay_ms}ms")


class EspTap:
    """AF_PACKET tap inside the UPF namespace: counts ESP vs cleartext GTP-U on the N3 wire."""

    def __init__(self):
        self.esp = self.clear_gtpu = 0
        self.run = True
        r, w = os.pipe()
        self.pid = os.fork()
        if self.pid == 0:  # child: enter UPF netns and count
            os.close(r)
            fd = os.open("/run/netns/upf", os.O_RDONLY); os.setns(fd, os.CLONE_NEWNET)
            s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0003)); s.bind(("upf0", 0))
            s.settimeout(0.2)
            esp = clear = 0; t_end = time.time() + 30
            stop = W / "tap.stop"
            while time.time() < t_end and not stop.exists():
                try:
                    pkt, addr = s.recvfrom(65535)
                except socket.timeout:
                    continue
                if addr[2] == socket.PACKET_OUTGOING or pkt[12:14] != b"\x08\x00":
                    continue
                proto = pkt[23]
                if proto == 50:
                    esp += 1
                elif proto == 17 and struct.unpack(">H", pkt[14 + (pkt[14] & 15) * 4 + 2:14 + (pkt[14] & 15) * 4 + 4])[0] == 2152:
                    clear += 1
            os.write(w, json.dumps({"esp": esp, "clear": clear}).encode()); os._exit(0)
        os.close(w); self.r = r

    def stop(self):
        (W / "tap.stop").write_text("1")
        os.waitpid(self.pid, 0)
        res = json.loads(os.read(self.r, 4096) or b"{}")
        (W / "tap.stop").unlink()
        return res


def gtpu_traffic(n=2000, size=1200):
    """gNB sends n GTP-U G-PDUs (TEID 0x1) carrying a dummy inner IPv4 packet; UPF counts them."""
    recv_code = (
        "import socket,time;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.bind(('10.100.0.2',2152));"
        "s.settimeout(3);n=0;b=0;t0=None\n"
        "while True:\n try:\n  d=s.recv(65535)\n except socket.timeout: break\n"
        " if d[:2]==b'\\x30\\xff' and d[4:8]==b'\\x00\\x00\\x00\\x01':\n  n+=1;b+=len(d);t0=t0 or time.time();t1=time.time()\n"
        "print(n,b,(t1-t0) if n>1 else 0)")
    rx = subprocess.Popen(["ip", "netns", "exec", "upf", "python3", "-c", recv_code], stdout=subprocess.PIPE, text=True)
    time.sleep(0.5)
    inner = bytes([0x45, 0, 0, 20]) + b"\x00" * 16
    payload = inner + os.urandom(max(0, size - len(inner) - 8))
    pkt = b"\x30\xff" + struct.pack(">H", len(payload)) + b"\x00\x00\x00\x01" + payload
    # GTP-U uses UDP 2152 as BOTH source and destination port (TS 29.281); the XFRM selector depends on it
    send_code = (f"import socket,time;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.bind(('10.100.0.1',2152));"
                 f"p=bytes.fromhex('{pkt.hex()}')\n"
                 f"t=time.time()\nfor i in range({n}):\n s.sendto(p,('10.100.0.2',2152))\n if i%50==0: time.sleep(0.001)\n"
                 "print(time.time()-t)")
    tx = ns("gnb", "python3", "-c", send_code)
    out = rx.communicate(timeout=30)[0].split()
    recvd, rbytes, dur = int(out[0]), int(out[1]), float(out[2])
    return {"sent": n, "received": recvd, "pdr": round(recvd / n, 4), "gtpu_bytes": rbytes,
            "rx_mbps": round(rbytes * 8 / dur / 1e6, 1) if dur else None, "send_s": float(tx.stdout.strip())}


def xfrm_bytes(side):
    out = sh("ip", "-n", side, "-s", "xfrm", "state").stdout
    return sum(int(m) for m in re.findall(r"(\d+)\(bytes\)", out))


def run_case(profile, delay, prop_name, keep_conf: Path = None):
    for side, peer in (("gnb", "upf"), ("upf", "gnb")):
        write_config(side, peer, PROPOSALS[prop_name])
        if keep_conf:
            shutil.copy(W / side / "swanctl/swanctl.conf", keep_conf / f"swanctl_{side}_{prop_name}.conf")
    procs = [start_charon("gnb"), start_charon("upf")]
    try:
        for s in ("gnb", "upf"):
            swanctl(s, "--load-all", "--noprompt")
        netem(delay)
        t0 = time.perf_counter()
        r = swanctl("gnb", "--initiate", "--child", "gtpu", "--timeout", "30", check=False)
        setup_ms = (time.perf_counter() - t0) * 1000
        ok = r.returncode == 0
        sas = swanctl("gnb", "--list-sas", check=False).stdout
        ike_line = next((l.strip() for l in sas.splitlines() if "AES_GCM_16" in l and "PRF" in l), "")
        child_line = next((l.strip() for l in sas.splitlines() if "ESP:" in l), "")
        res = {"profile": profile, "one_way_delay_ms": delay, "proposal": prop_name, "established": ok,
               "setup_ms": round(setup_ms, 1), "ike_algorithms": ike_line, "esp_algorithms": child_line,
               "ike_rounds_logged": len(re.findall(r"sending packet", (W / "gnb/charon.log").read_text())),
               "intermediate_exchange": "IKE_INTERMEDIATE" in (W / "gnb/charon.log").read_text()}
        if ok and profile == "terrestrial":
            netem(0.1)
            tap = EspTap(); time.sleep(0.3)
            res["traffic"] = gtpu_traffic()
            res["wire"] = tap.stop()
            res["xfrm_bytes_gnb"] = xfrm_bytes("gnb")
        if not ok:
            res["error"] = (r.stdout + r.stderr)[-600:]
        return res
    finally:
        for p in procs:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
        sh("ip", "-n", "gnb", "xfrm", "state", "flush", check=False); sh("ip", "-n", "upf", "xfrm", "state", "flush", check=False)
        sh("ip", "-n", "gnb", "xfrm", "policy", "flush", check=False); sh("ip", "-n", "upf", "xfrm", "policy", "flush", check=False)


def baseline_plain():
    netem(0.1)
    tap = EspTap(); time.sleep(0.3)
    t = gtpu_traffic()
    return {"traffic": t, "wire": tap.stop()}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="results/n3_ipsec")
    ap.add_argument("--repeats", type=int, default=3)
    a = ap.parse_args()
    out = Path(a.out).resolve(); out.mkdir(parents=True, exist_ok=True)
    W.mkdir(parents=True, exist_ok=True)
    setup_net()
    version = sh(str(SS / "sbin/swanctl"), "--version", check=False).stdout.strip()
    R = {"strongswan": version, "unprotected_baseline": baseline_plain(), "cases": []}
    for prof, d in PROFILES.items():
        for prop in PROPOSALS:
            for i in range(a.repeats if prof != "geo" else max(1, a.repeats - 1)):
                c = run_case(prof, d, prop, keep_conf=out if (prof, i) == ("terrestrial", 0) else None); c["repeat"] = i
                R["cases"].append(c)
                print(json.dumps({k: c.get(k) for k in ("profile", "proposal", "established", "setup_ms")}), flush=True)
    for side in ("gnb", "upf"):
        shutil.copy(W / side / "charon.log", out / f"charon_{side}_last.log")
    summ = {}
    for prof in PROFILES:
        for prop in PROPOSALS:
            xs = sorted(c["setup_ms"] for c in R["cases"] if c["profile"] == prof and c["proposal"] == prop and c["established"])
            summ[f"{prof}/{prop}"] = {"n": len(xs), "median_setup_ms": xs[len(xs) // 2] if xs else None}
    R["summary_setup_ms"] = summ
    hyb = [c for c in R["cases"] if c["proposal"] == "hybrid" and c.get("traffic")]
    R["pass"] = (all(c["established"] for c in R["cases"]) and bool(hyb) and "ML_KEM_768" in hyb[0]["ike_algorithms"]
                 and hyb[0]["wire"].get("clear", 1) == 0 and hyb[0]["wire"].get("esp", 0) > 0
                 and hyb[0]["traffic"]["pdr"] == 1.0 and hyb[0]["xfrm_bytes_gnb"] > 0
                 and R["unprotected_baseline"]["wire"].get("clear", 0) > 0)
    (out / "summary.json").write_text(json.dumps(R, indent=2))
    print(json.dumps({"pass": R["pass"], "summary": summ}, indent=2))


if __name__ == "__main__":
    main()

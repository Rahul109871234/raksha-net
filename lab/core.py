"""RAKSHA-NET 5G SA lab manager: one command brings up, verifies and tears down a full core.

    unshare -rnm --propagation private ~/py315/python/bin/python3 -m lab.core --profile pq        # or classical / plain
    unshare -rnm --propagation private ~/py315/python/bin/python3 -m lab.core --profile all       # standard profile suite, comparison table

What it runs (unmodified Open5GS 2.8.0 + UERANSIM 3.4 + strongSwan 6.2), from lab/topology.yaml:
  core ns : MongoDB, NRF, UDR, UDM, AUSF, PCF, NSSF, BSF, SMF, AMF     (SBI on loopback)
  upf ns  : UPF with ogstun                                            (N3, N4)
  ran ns  : UERANSIM gNB + UE                                          (N2, N3)

Security per profile (see topology.yaml):
  SBI     TLS 1.3 + mutual ML-DSA-65 certificates. Server side: OpenSSL 3.5 at runtime + agility shim
          (Open5GS pins P-256). Client side: drop-in libcurl-gnutls.so.4 built on OpenSSL 3.5
          (Open5GS links curl-GnuTLS, which has no ML-KEM). OPENSSL_CONF enforces the group policy.
  N2/N3/N4 IKEv2 (ML-DSA certs) + ESP transport mode, x25519 or x25519+ML-KEM-768.

Evidence (results/e2e/<profile>/): summary.json, pcaps per interface, NF/UE/charon logs, rendered configs.
Environment: O5GS_ROOT, OSSL_LIB, PQCURL_LIB, SHIM, SS, UERANSIM, MONGOD, PKI (defaults under $HOME).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lab import configs  # noqa: E402
from lab.capture import SCTP, UDP, NsCapture, link_summary, sbi_summary  # noqa: E402

H = Path.home()
ENV = {
    "O5GS_ROOT": H / "o5gs", "OSSL_LIB": H / "ossl35/lib", "PQCURL_LIB": H / "pqcurl",
    "SHIM": H / "raksha_groups_shim.so", "SS": H / "ss", "UERANSIM": H / "ueransim",
    "MONGOD": H / "mongo/usr/bin/mongod", "PKI": ROOT / "pki/out",  # default PKI; profiles may override
    "O5GS_PATCHED": H / "o5pq",  # Open5GS built from source with open5gs/patches/ (bin/, rpath to OpenSSL 3.5)
    "DEVROOT": H / "devroot",
    "UERANSIM_PQ": H / "ueransim-pq",  # UERANSIM with the RAKSHA-H1 SUCI patch (open5gs/patches/ueransim/)
    "CURL_BIN": H / "curl35/bin/curl",
}
P = {k: Path(os.environ.get(k, v)) for k, v in ENV.items()}
nf_ns = configs.nf_ns
PROTO = {"sctp": SCTP, "udp": UDP}


def sh(*cmd, check=True, **kw):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd))}\n{r.stdout}\n{r.stderr}")
    return r


def nsx(ns, *cmd, **kw):
    return sh("ip", "netns", "exec", ns, *cmd, **kw)


class CoreLab:
    def __init__(self, topology: Path, profile: str, out: Path, work: Path = Path("/tmp/raksha_lab")):
        self.t = configs.load_topology(topology)
        self.topology = Path(topology)
        self.name, self.prof = profile, self.t["profiles"][profile]
        self.pki = (ROOT / self.prof["pki"]) if self.prof.get("pki") else P["PKI"]   # e.g. pki/out-ecdsa baseline
        self.db_ns = self.t.get("db_ns", "core")
        self.wan_delay_ms = self.t.get("wan", {}).get("delay_ms", 0)
        # --core-only: no AMF and no RAN (e.g. host without kernel SCTP). Exercises SBI, CAF, tokens, Discover, N4.
        self.core_only = False
        self.only_ns: str | None = None
        self.render_only = False
        self.ran_backend = "ueransim"
        self.rf_driver = "zmq"
        self.keep_alive = 0
        self.token_ttl = 3600
        self.run_n32 = False
        self._token_stop = threading.Event()
        self._token_thread: threading.Thread | None = None
        self.out = out / profile
        self.run = work / profile
        if self.run.exists():
            shutil.rmtree(self.run)
        for d in ("logs", "cfg", "pcap", "mongo"):
            (self.run / d).mkdir(parents=True, exist_ok=True)
        self.out.mkdir(parents=True, exist_ok=True)
        self.procs: list = []
        self.caps: list = []
        self.R: dict = {"profile": profile, "security": self.prof, "timeline_ms": {}}
        self.t0 = time.perf_counter()

    def mark(self, k):
        self.R["timeline_ms"][k] = round((time.perf_counter() - self.t0) * 1000, 1)

    def _active_namespaces(self) -> list[str]:
        if self.only_ns:
            if self.only_ns not in self.t["namespaces"]:
                raise ValueError(f"Unknown --only-ns {self.only_ns!r}; available: {sorted(self.t['namespaces'])}")
            return [self.only_ns]
        return list(self.t["namespaces"])

    # ------------------------------------------------------------------ network
    def net_up(self):
        if not Path("/run/netns").exists() or not os.path.ismount("/run"):
            sh("mount", "-t", "tmpfs", "none", "/run"); os.makedirs("/run/netns", exist_ok=True)
        hosts = self.run / "cfg" / "hosts"
        hosts.write_text(configs.hosts_file(self.t))
        sh("umount", "-l", "/etc/hosts", check=False)  # stale bind from a previous run in this namespace
        sh("mount", "--bind", hosts, "/etc/hosts")  # private to this mount namespace
        active = set(self._active_namespaces())
        for ns in self._active_namespaces():
            sh("ip", "netns", "del", ns, check=False)
            sh("ip", "netns", "add", ns)
            sh("ip", "-n", ns, "link", "set", "lo", "up")
        if not self.only_ns:
            for link, (a, b, plen) in self.t["links"].items():
                da, db = f"{link}-{a}", f"{link}-{b}"
                sh("ip", "link", "add", da, "type", "veth", "peer", "name", db)
                for ns, dev in ((a, da), (b, db)):
                    sh("ip", "link", "set", dev, "netns", ns)
                    sh("ip", "-n", ns, "addr", "add", f"{self.t['namespaces'][ns]['links'][link]}/{plen}", "dev", dev)
                    sh("ip", "-n", ns, "link", "set", dev, "up")
        else:
            self.R["only_ns"] = self.only_ns
        if "upf" in active:
            u = self.t["upf"]["session"]
            plen = u["subnet"].split("/")[1]
            sh("ip", "-n", "upf", "tuntap", "add", "name", u["tun"], "mode", "tun")
            sh("ip", "-n", "upf", "addr", "add", f"{u['gateway']}/{plen}", "dev", u["tun"])
            sh("ip", "-n", "upf", "link", "set", u["tun"], "up")
        # SBI addresses on the loopback of each NF's namespace (127/8 for single-site; routable /32 when distributed)
        for name, nf in self.t["nfs"].items():
            ns_name = nf_ns(self.t, name)
            if ns_name not in active:
                continue
            plen = "8" if nf["sbi"].startswith("127.") else "32"
            sh("ip", "-n", ns_name, "addr", "add", f"{nf['sbi']}/{plen}", "dev", "lo", check=False)
        for r in self.t.get("routes", []):
            if r["ns"] in active:
                sh("ip", "-n", r["ns"], "route", "add", r["dst"], "via", r["via"], check=False)
        w = self.t.get("wan")
        if w and self.wan_delay_ms and not self.only_ns:
            a, b, _ = self.t["links"][w["link"]]
            for ns in (a, b):
                sh("tc", "-n", ns, "qdisc", "replace", "dev", f"{w['link']}-{ns}", "root", "netem",
                   "delay", f"{self.wan_delay_ms}ms")

    def capture_start(self):
        active = set(self._active_namespaces())
        for link, (a, b, _) in self.t["links"].items():
            if not self.only_ns:
                self.caps.append(NsCapture(b, f"{link}-{b}", self.run / "pcap" / f"{link}.pcap"))
        nrf_ns = nf_ns(self.t, "nrf")
        if nrf_ns in active:
            self.caps.append(NsCapture(nrf_ns, "lo", self.run / "pcap" / "sbi.pcap"))
        time.sleep(0.3)

    # ------------------------------------------------------------------ IPsec
    def fail_closed_policies(self):
        """Static kernel XFRM 'block' policies below strongSwan's priority (~366k): if an SA or its policies
        disappear (daemon stop, failed rekey, peer DELETE), N2/N3/N4 traffic is dropped, never sent in clear.

        The selector is deliberately broader than strongSwan's (host-to-host + protocol, no ports): the kernel keys
        policies on selector+direction, and strongSwan installs with XFRM_MSG_UPDPOLICY, so an identical selector
        would be silently *replaced* and then deleted on teardown. IKE itself is unaffected because strongSwan
        sets per-socket bypass policies on its IKE sockets."""
        ns = self.t["namespaces"]
        active = set(self._active_namespaces())
        for iface, spec in self.t["ipsec_interfaces"].items():
            for me, peer in ((spec["initiator"], spec["responder"]), (spec["responder"], spec["initiator"])):
                if me not in active:
                    continue
                a, b, pr = ns[me]["links"][iface], ns[peer]["links"][iface], spec["proto"]
                for d, src, dst in (("out", a, b), ("in", b, a)):
                    for proto in (pr, "icmp"):  # ICMP errors quote protected payload (seen: PFCP in port-unreachable)
                        sh("ip", "-n", me, "xfrm", "policy", "add", "src", f"{src}/32", "dst", f"{dst}/32",
                           "proto", proto, "dir", d, "action", "block", "priority", "500000", check=False)

    def ipsec_up(self):
        if not self.prof["ipsec"]:
            return
        self.fail_closed_policies()
        pki, ss = self.pki, P["SS"]
        active = self._active_namespaces()
        for ns in active:
            d = self.run / "ipsec" / ns
            for sub in ("run", "swanctl/x509", "swanctl/x509ca", "swanctl/x509crl", "swanctl/private"):
                (d / sub).mkdir(parents=True, exist_ok=True)
            cert = self.t["namespaces"][ns]["host_cert"]
            shutil.copy(pki / f"{cert}.crt", d / "swanctl/x509")
            shutil.copy(pki / f"{cert}.key", d / "swanctl/private")
            for c in ("root.crt", "issuing.crt"):
                shutil.copy(pki / c, d / "swanctl/x509ca")
            shutil.copy(pki / "issuing.crl", d / "swanctl/x509crl")
            (d / "strongswan.conf").write_text(configs.strongswan_conf(d))
            (d / "swanctl/swanctl.conf").write_text(configs.swanctl_conf(self.t, ns, self.prof["ike_proposal"]))
            shutil.copy(d / "swanctl/swanctl.conf", self.run / "cfg" / f"swanctl-{ns}.conf")
            env = dict(os.environ, STRONGSWAN_CONF=str(d / "strongswan.conf"))
            cmd = f"mkdir -p {ss}/run && mount --bind {d}/run {ss}/run && exec {ss}/libexec/ipsec/charon"
            with open(self.run / "logs" / f"charon-{ns}.stdout", "w") as log_f:
                self.procs.append(("charon-" + ns, subprocess.Popen(
                    ["ip", "netns", "exec", ns, "sh", "-c", cmd], env=env,
                    stdout=log_f, stderr=subprocess.STDOUT)))
        for ns in active:
            d = self.run / "ipsec" / ns
            for _ in range(100):
                if (d / "run/charon.vici").exists():
                    break
                time.sleep(0.05)
            self._swanctl(ns, "--load-all", "--noprompt")
        self.R["ipsec"] = {}
        active_set = set(active)
        for iface, spec in self.t["ipsec_interfaces"].items():
            if self.only_ns and spec["initiator"] not in active_set:
                continue
            t0 = time.perf_counter()
            r = self._swanctl(spec["initiator"], "--initiate", "--child", iface, "--timeout", "30", check=False)
            sas = self._swanctl(spec["initiator"], "--list-sas", "--ike", iface, check=False).stdout
            self.R["ipsec"][iface] = {
                "established": r.returncode == 0, "setup_ms": round((time.perf_counter() - t0) * 1000, 1),
                "ike": next((l.strip() for l in sas.splitlines() if "PRF_HMAC" in l), ""),
                "esp": next((l.strip().split("ESP:")[1] for l in sas.splitlines() if "ESP:" in l), "")}
        self.mark("ipsec_up")

    def _swanctl(self, ns, *args, check=True):
        d = self.run / "ipsec" / ns
        env = dict(os.environ, SWANCTL_DIR=str(d / "swanctl"))
        return nsx(ns, P["SS"] / "sbin/swanctl", *args, "--uri", f"unix://{d}/run/charon.vici", env=env, check=check)

    # ------------------------------------------------------------------ core
    def _nf_bin(self, nf):
        if self.prof.get("open5gs") == "patched":
            return P["O5GS_PATCHED"] / "bin" / f"open5gs-{nf}d"
        return P["O5GS_ROOT"] / "usr/bin" / f"open5gs-{nf}d"

    def _nf_env(self):
        o5 = P["O5GS_ROOT"]
        libs = f"{o5}/usr/lib/x86_64-linux-gnu:{o5}/usr/lib"
        env = dict(os.environ)
        if self.prof.get("open5gs") == "patched":
            env.pop("LD_PRELOAD", None); env.pop("OPENSSL_CONF", None)
            # Never put the packaged libogs*.so on the path: LD_LIBRARY_PATH beats RUNPATH, and mixing them with the
            # patched binaries crashed (the patch changes ogs_sbi_context_t). Patched libs first, then third-party deps
            # only (RUNPATH is not inherited by transitive deps such as libmongoc -> libmongocrypt).
            pq = P["O5GS_PATCHED"]
            env["LD_LIBRARY_PATH"] = f"{pq}/lib/x86_64-linux-gnu:{P['DEVROOT']}/usr/lib/x86_64-linux-gnu"
            return env
        if self.prof["sbi_tls"]:
            conf = self.run / "cfg" / "openssl-policy.cnf"
            conf.write_text("openssl_conf = o\n[o]\nssl_conf = s\n[s]\nsystem_default = d\n[d]\n"
                            f"Groups = {self.prof['tls_groups']}\nMinProtocol = TLSv1.3\n")
            env.update(LD_LIBRARY_PATH=f"{P['PQCURL_LIB']}:{P['OSSL_LIB']}:{libs}", LD_PRELOAD=str(P["SHIM"]),
                       RAKSHA_TLS_GROUPS=self.prof["tls_groups"], OPENSSL_CONF=str(conf))
        else:
            env.update(LD_LIBRARY_PATH=libs)
        return env

    def _etc_dir(self) -> Path:
        if self.prof.get("open5gs") == "patched":
            patched_etc = P["O5GS_PATCHED"] / "etc/open5gs"
            if patched_etc.exists():
                return patched_etc
        return P["O5GS_ROOT"] / "etc/open5gs"

    def _hnet_dir(self) -> Path:
        return configs.hnet_dir(self.t, self.pki, ROOT)

    def _curl_env(self) -> dict:
        return dict(os.environ, LD_LIBRARY_PATH=f"{P['OSSL_LIB']}:{P['CURL_BIN'].parent.parent}/lib")

    def _start(self, ns, name, argv, env=None):
        with open(self.run / "logs" / f"{name}.stdout", "w") as log_f:
            p = subprocess.Popen(["ip", "netns", "exec", ns, *map(str, argv)], env=env or dict(os.environ),
                                 stdout=log_f, stderr=subprocess.STDOUT)
        self.procs.append((name, p))
        return p

    def core_up(self):
        active = set(self._active_namespaces())
        env = self._nf_env()
        etc = self._etc_dir()
        hnet = self._hnet_dir()
        if self.db_ns in active:
            mongo_log = self.run / "logs/mongod.log"
            mongo_p = self._start(self.db_ns, "mongod", [P["MONGOD"], "--dbpath", self.run / "mongo", "--bind_ip", "127.0.0.1",
                                                         "--port", "27017", "--nounixsocket", "--quiet", "--wiredTigerCacheSizeGB", "0.25", "--logpath", mongo_log])
            mongo_ready = False
            for _ in range(100):
                if mongo_p.poll() is not None:
                    break
                if mongo_log.exists() and "Waiting for connections" in mongo_log.read_text(errors="replace"):
                    mongo_ready = True
                    break
                time.sleep(0.1)
            if not mongo_ready:
                self.R["subscriber_provisioned"] = False
                return False
            s = self.t["subscriber"]
            r = nsx(self.db_ns, sys.executable, ROOT / "lab/subscriber.py", s["imsi"], s["k"], s["opc"], s["amf"], s["dnn"], check=False)
            self.R["subscriber_provisioned"] = r.stdout.strip() == "1"
        if self.prof.get("open5gs") == "patched" and self.prof.get("token_gate"):
            need_tok = any(
                n in self.t["nfs"] and nf_ns(self.t, n) in active
                for n in ("udm", "ausf", "amf", "smf", "pcf")
            )
            if need_tok:
                nrf_local = "nrf" in self.t["nfs"] and nf_ns(self.t, "nrf") in active
                tok_ns = nf_ns(self.t, "nrf") if nrf_local else next(iter(active))
                tok_ip = self.t["nfs"]["nrf"]["sbi"] if nrf_local else "127.0.0.1"
                host_args = ["--nrf-host", f"nrf.{self.t['domain']}"] if nrf_local else []
                prov_cmd = [
                    sys.executable, "-W", "ignore", "-m", "migration.sbi_token_gate",
                    "provision", "--pki", self.pki, "--nrf-ip", tok_ip, *host_args,
                    "--ttl", str(self.token_ttl), "--out-dir", self.run / "cfg",
                ]
                prov = nsx(tok_ns, *prov_cmd, cwd=ROOT)
                self.R["oauth2_provisioned"] = json.loads(prov.stdout.strip().splitlines()[-1])
                self._start_token_refresher(tok_ns, prov_cmd)
        # UPF first: if the SMF's PFCP request arrives before the UPF listens, the UPF kernel answers with an ICMP
        # port-unreachable that quotes the PFCP message (observed on N4 in earlier runs).
        if "upf" in active:
            cfg = self.run / "cfg" / "upf.yaml"
            cfg.write_text(configs.dump(configs.open5gs_config(self.t, "upf", self.prof, self.pki, self.run, etc, hnet_dir_path=hnet)))
            self._start("upf", "upf", [self._nf_bin("upf"), "-c", cfg], env)
            time.sleep(0.5)
        started_nfs = []
        for nf in [n for n in self.t["start_order"] if nf_ns(self.t, n) in active and not (self.core_only and n == "amf")]:
            cfg = self.run / "cfg" / f"{nf}.yaml"
            cfg.write_text(configs.dump(configs.open5gs_config(self.t, nf, self.prof, self.pki, self.run, etc, hnet_dir_path=hnet)))
            self._start(nf_ns(self.t, nf), nf, [self._nf_bin(nf), "-c", cfg], env)
            started_nfs.append(nf)
            time.sleep(0.4 if nf != "nrf" else 1.0)
            if nf == "nrf" and self.prof["sbi_tls"] and "raksha_nf" in self.t and self.t["raksha_nf"].get("ns", "core") in active:
                self._start_caf()
        self.mark("core_started")
        ok = True
        if "smf" in started_nfs:
            ok = ok and self._wait_log("smf", "PFCP associated", 15)
        if "amf" in started_nfs:
            ok = ok and self._wait_log("amf", "NF registered", 15)
        self.mark("core_ready")
        regs = {nf: "NF registered" in self._log(nf) for nf in started_nfs if nf != "nrf"}
        self.R["nf_registered_with_nrf"] = regs
        if "smf" in started_nfs:
            self.R["pfcp_associated"] = "PFCP associated" in self._log("smf")
        try:
            nrf_pid = next(p.pid for n, p in self.procs if n == "nrf")
            kids = sh("pgrep", "-P", nrf_pid, check=False).stdout.split() or [str(nrf_pid)]
            maps = Path(f"/proc/{kids[0]}/maps").read_text()
            self.R["nrf_loaded"] = sorted({l.split()[-1].split("/")[-1] for l in maps.splitlines()
                                           if re.search(r"libssl|libcurl|raksha_groups_shim", l)})
        except (OSError, StopIteration):
            self.R["nrf_loaded"] = None
        return ok

    def _start_caf(self):
        """Native RAKSHA CAF: registers with the NRF and is notified of every NF that joins afterwards."""
        c, d = self.t["raksha_nf"], self.t["domain"]
        self._start(c.get("ns", "core"), "raksha-caf", [sys.executable, "-W", "ignore", "-m", "raksha_nf.caf",
                    "--pki", self.pki, "--nrf", f"https://nrf.{d}:7777", "--fqdn", f"raksha.{d}", "--ip", c["sbi"],
                    "--groups", self.prof["tls_groups"], "--log", self.run / "logs" / "raksha-caf-audit.jsonl",
                    "--nf-type", "NWDAF" if self.prof.get("open5gs") == "patched" else "AF"],
                    dict(os.environ, PYTHONPATH=str(ROOT)))
        time.sleep(1.5)

    def _expected_caf_nfs(self) -> int:
        if self.prof.get("open5gs") != "patched":
            return 2  # AF-role fallback only sees PCF and BSF
        return sum(1 for n in self.t["start_order"] if n != "nrf" and not (self.core_only and n == "amf"))

    @staticmethod
    def _merge_verdict(cur: str, new: str) -> str:
        def rank(v: str) -> int:
            if v.startswith("violation"):
                return 4
            return {"unreachable": 3, "indeterminate": 2, "deregistered": 1, "compliant": 0}.get(v, 2)
        return new if rank(new) >= rank(cur) else cur

    def caf_evidence(self):
        if not (self.prof["sbi_tls"] and "raksha_nf" in self.t):
            return
        d, env = self.t["domain"], self._curl_env()
        ns = self.t["raksha_nf"].get("ns", "core")
        curl = lambda path: nsx(ns, P["CURL_BIN"], "-s", "--http2",  # noqa: E731
                                "--cacert", self.pki / "ca-bundle.pem", "--cert", self.pki / "controller.chain.pem",
                                "--key", self.pki / "controller.key", f"https://raksha.{d}:7777{path}", check=False,
                                env=env)
        expected = self._expected_caf_nfs()
        caf_proc = next((p for n, p in self.procs if n == "raksha-caf"), None)
        st = None
        deadline = time.time() + 8.0
        while time.time() < deadline:
            if caf_proc is not None and caf_proc.poll() is not None:
                break
            time.sleep(0.5 if st is None else 0.25)
            try:
                cand = json.loads(curl("/nraksha-cas/v1/crypto-state").stdout)
            except (json.JSONDecodeError, ValueError):
                continue
            if isinstance(cand, dict) and isinstance(cand.get("nfs"), list):
                st = cand
                if len(st["nfs"]) >= expected and st.get("indeterminate", 0) == 0:
                    break
        try:
            if not (isinstance(st, dict) and isinstance(st.get("nfs"), list)):
                st = json.loads(curl("/nraksha-cas/v1/crypto-state").stdout)
            ev = json.loads(curl("/nraksha-cas/v1/events").stdout)
            if not (isinstance(st, dict) and isinstance(ev, dict)):
                raise ValueError("unexpected non-object CAF response")
            nfs = st["nfs"]
            events = ev["events"]
            verdicts: dict[str, str] = {}
            by_inst: dict[str, dict] = {}
            for idx, x in enumerate(nfs):
                nf_type = x["nfType"]
                v = x["verdict"]
                verdicts[nf_type] = self._merge_verdict(verdicts[nf_type], v) if nf_type in verdicts else v
                iid = x.get("nfInstanceId") or f"{nf_type}-{idx}"
                by_inst[iid] = {"nfType": nf_type, "verdict": v}
            kinds = [e["kind"] for e in events]
            reg = next((e for e in events if e["kind"] == "nrf_register"), {})
            self.R["caf"] = {"nrf_register_status": reg.get("status"),
                             "subscriptions_ok": sum(1 for e in events if e["kind"] == "nrf_subscribe" and e.get("status") in (200, 201)),
                             "nrf_notifications": kinds.count("nrf_notification"),
                             "nfs_assessed": len(nfs), "compliant": st["compliant"], "violations": st["violations"],
                             "verdicts": verdicts, "verdicts_by_instance": by_inst,
                             "assessed_via_notification": sum(1 for x in nfs if str(x.get("source", "")).startswith("notify")),
                             "indeterminate": st.get("indeterminate"),
                             "audit_chain_valid": ev["chain_valid"]}
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            err = {"error": str(e)}
            caf_out = self.run / "logs" / "raksha-caf.stdout"
            if caf_out.exists():
                tail = caf_out.read_text(errors="replace").strip()[-400:]
                if tail:
                    err["caf_stdout"] = tail
            self.R["caf"] = err

    def caf_authz_test(self):
        """Negative tests on the CAF's own API: a non-NRF NF certificate may not post notifications (SSRF / state
        forgery) and may not read the crypto state; the revoked NRF certificate is refused at TLS."""
        if not (self.prof["sbi_tls"] and "raksha_nf" in self.t):
            return
        d, ns = self.t["domain"], self.t["raksha_nf"].get("ns", "core")
        env = self._curl_env()
        url = f"https://raksha.{d}:7777/nraksha-cas/v1"
        evil = json.dumps({"event": "NF_REGISTERED", "nfInstanceUri": "https://x/nnrf-nfm/v1/nf-instances/"
                           "11111111-2222-3333-4444-555555555555",
                           "nfProfile": {"nfInstanceId": "11111111-2222-3333-4444-555555555555", "nfType": "AMF",
                                         "ipv4Addresses": ["10.100.0.1"]}})

        def call(cert, method, path, data=None):
            a = [P["CURL_BIN"], "-s", "--http2", "-o", "/dev/null", "-w", "%{http_code}", "--cacert",
                 self.pki / "ca-bundle.pem", "--cert", self.pki / f"{cert}.chain.pem", "--key", self.pki / f"{cert}.key",
                 "-X", method, f"{url}{path}"]
            if data:
                a += ["-H", "content-type: application/json", "-d", data]
            return nsx(ns, *a, check=False, env=env).stdout.strip()

        def read_events() -> list:
            raw = nsx(ns, P["CURL_BIN"], "-s", "--http2", "--cacert", self.pki / "ca-bundle.pem", "--cert",
                      self.pki / "controller.chain.pem", "--key", self.pki / "controller.key",
                      f"{url}/events", check=False, env=env).stdout.strip()
            if not raw:
                return []
            try:
                data = json.loads(raw)
                return data.get("events", []) if isinstance(data, dict) else []
            except json.JSONDecodeError:
                return []

        before = read_events()
        r = {"gnb_notify": call("gnb", "POST", "/nf-status-notify", evil),
             "amf_read_state": call("amf", "GET", "/crypto-state"),
             "revoked_nrf_notify": call("nrf-revoked", "POST", "/nf-status-notify", evil),
             "controller_read_state": call("controller", "GET", "/crypto-state")}
        time.sleep(1.0)
        after = read_events()
        seen_hashes = {e["hash"] for e in before if isinstance(e, dict) and e.get("hash")}
        if seen_hashes:
            new = [e for e in after if isinstance(e, dict) and e.get("hash") not in seen_hashes]
        else:
            new = after[len(before):] if len(after) >= len(before) else after
        r["probes_triggered_by_forged_notify"] = sum(1 for e in new if e.get("kind") in ("nf_crypto_assessed",
                                                                                         "nf_profile_unavailable")
                                                     and str(e.get("nfInstanceId", "")).startswith("11111111"))
        self.R["caf_authz"] = r

    def _log(self, name):
        f = self.run / "logs" / f"{name}.log"
        return f.read_text(errors="replace") if f.exists() else ""

    def _wait_log(self, name, needle, timeout):
        end = time.time() + timeout
        while time.time() < end:
            if needle in self._log(name):
                return True
            time.sleep(0.2)
        return False

    def _start_token_refresher(self, tok_ns: str, prov_cmd: list):
        if self.token_ttl <= 0:
            return
        interval = max(30, min(self.token_ttl // 2, 1800))

        def _loop():
            while not self._token_stop.wait(interval):
                try:
                    nsx(tok_ns, *prov_cmd, check=False, cwd=ROOT)
                except Exception:  # noqa: BLE001
                    pass

        self._token_thread = threading.Thread(target=_loop, daemon=True, name="oauth2-refresh")
        self._token_thread.start()

    # ------------------------------------------------------------------ RAN + user plane
    def ran_up(self):
        self.R["ran_backend"] = self.ran_backend
        self.R["rf_driver"] = self.rf_driver
        zmq_rf = self.rf_driver == "zmq"
        (self.run / "cfg/gnb.yaml").write_text(configs.dump(configs.gnb_config(self.t)))
        (self.run / "cfg/ue.yaml").write_text(configs.dump(configs.ue_config(
            self.t, self.prof, self._hnet_dir(), self._etc_dir() / "hnet/curve25519-1.key")))
        (self.run / "cfg/srsran_gnb.yml").write_text(configs.dump(
            configs.srsran_gnb_config(self.t, zmq_rf=zmq_rf, log_path=str(self.run / "logs/srsran_gnb.log"))))
        (self.run / "cfg/srsue.conf").write_text(configs.srsue_config(self.t, netns="", zmq_rf=zmq_rf))
        if "ran" not in self._active_namespaces():
            return True
        if self.ran_backend == "external":
            from emulator.ocudu_srsran_backend import get_ue_pdu_ip
            ext_ns = os.environ.get("EXT_UE_NS", "ue1")
            ext_dev = os.environ.get("EXT_UE_DEV", "tun_srsue")
            ue_ip = get_ue_pdu_ip(ext_ns, ext_dev) if os.environ.get("EXT_UE_WAIT") else None
            self.R["ue"] = {"external": True, "netns": ext_ns, "tun": ext_dev, "ue_ip": ue_ip,
                            "registered": ue_ip is not None, "pdu_session": ue_ip is not None}
            return True
        if self.ran_backend == "srsran":
            return self._ran_up_srsran()
        u = P["UERANSIM_PQ"] if self.prof.get("suci_scheme") in (1, 12) else P["UERANSIM"]
        # gNB: prefer the RAKSHA-patched build (survives EPERM from fail-closed policies; open5gs/patches/ueransim/0002)
        gnb_bin = P["UERANSIM_PQ"] / "nr-gnb" if (P["UERANSIM_PQ"] / "nr-gnb").exists() else P["UERANSIM"] / "nr-gnb"
        self.R["gnb_binary"] = str(gnb_bin)
        self._start("ran", "gnb", [gnb_bin, "-c", self.run / "cfg/gnb.yaml"])
        if not self._wait_file("gnb", "NG Setup procedure is successful", 15):
            return False
        self.mark("ng_setup")
        # nr-ue appends a routing table to /etc/iproute2/rt_tables; inside a user namespace that file is owned by an
        # unmapped uid, so give the UE process (its own mount namespace via `ip netns exec`) a writable copy.
        rt = self.run / "iproute2"
        if not rt.exists():
            shutil.copytree("/etc/iproute2", rt)
        self._start("ran", "ue", ["sh", "-c", f"mount --bind {rt} /etc/iproute2 && exec {u / 'nr-ue'} -c {self.run / 'cfg/ue.yaml'}"])
        reg = self._wait_file("ue", "Initial Registration is successful", 20)
        pdu = self._wait_file("ue", "PDU Session establishment is successful", 20)
        # UERANSIM logs the TUN line a few ms after the PDU-session line; reading too early raced (seen 1 in 9 runs)
        self._wait_file("ue", "TUN interface[", 10)
        txt = (self.run / "logs/ue.stdout").read_text(errors="replace")
        m = re.search(r"TUN interface\[(\S+), ([\d.]+)\] is up", txt)
        ts = self._ue_log_times(txt)
        self.R["ue"] = {"registered": reg, "pdu_session": pdu, "tun": m.group(1) if m else None,
                        "ue_ip": m.group(2) if m else None,
                        # from UERANSIM's own millisecond timestamps (first UE log line -> events)
                        "registration_ms": ts.get("registration_ms"), "pdu_session_ms": ts.get("pdu_session_ms")}
        self.mark("pdu_session")
        return reg and pdu and m is not None

    def _wait_any(self, paths: list[Path], needles: tuple[str, ...], timeout: float) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            for p in paths:
                if p.exists():
                    txt = p.read_text(errors="replace")
                    if any(n in txt for n in needles):
                        return True
            time.sleep(0.15)
        return False

    def _ran_up_srsran(self):
        if self.prof.get("suci_scheme") == 12:
            raise RuntimeError(
                "srsRAN/srsUE backend does not yet implement RAKSHA-H1 (suci_scheme=12); "
                "use --ran-backend ueransim for pq-suci, or --profile pq-native / pq-suci-a"
            )
        gnb_bin = os.environ.get("OCUDU_GNB") or os.environ.get("SRS_GNB") or shutil.which("gnb")
        ue_bin = os.environ.get("SRSUE") or shutil.which("srsue")
        if not gnb_bin or not ue_bin:
            raise RuntimeError("srsRAN backend requires `gnb` (OCUDU_GNB) and `srsue` (SRSUE) in PATH")
        self.R["gnb_binary"] = gnb_bin
        self._start("ran", "gnb", [gnb_bin, "-c", self.run / "cfg/srsran_gnb.yml"])
        if not self._wait_any([self.run / "logs/gnb.stdout", self.run / "logs/srsran_gnb.log"],
                              ("NG Setup", "Connected to AMF", "NGAP"), 20):
            return False
        self.mark("ng_setup")
        self._start("ran", "ue", [ue_bin, self.run / "cfg/srsue.conf"])
        ue_ip = None
        for _ in range(40):
            r = nsx("ran", "ip", "-4", "-br", "addr", "show", "dev", "tun_srsue", check=False)
            m = re.search(r"(\d+\.\d+\.\d+\.\d+)/", r.stdout)
            if m:
                ue_ip = m.group(1)
                break
            time.sleep(0.5)
        self.R["ue"] = {"registered": ue_ip is not None, "pdu_session": ue_ip is not None,
                        "tun": "tun_srsue", "ue_ip": ue_ip, "ue_ns": "ran"}
        self.mark("pdu_session")
        return ue_ip is not None

    @staticmethod
    def _ue_log_times(txt: str) -> dict:
        from datetime import datetime
        stamps = [(datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S.%f"), m.group(2))
                  for m in re.finditer(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3})\] (.*)$", txt, re.M)]
        if not stamps:
            return {}
        t0 = stamps[0][0]
        find = lambda needle: next((t for t, line in stamps if needle in line), None)  # noqa: E731
        reg, pdu = find("Initial Registration is successful"), find("PDU Session establishment is successful")
        out = {}
        if reg:
            out["registration_ms"] = round((reg - t0).total_seconds() * 1000, 1)
        if reg and pdu:
            out["pdu_session_ms"] = round((pdu - reg).total_seconds() * 1000, 1)
        return out

    def _wait_file(self, name, needle, timeout):
        f = self.run / "logs" / f"{name}.stdout"
        end = time.time() + timeout
        while time.time() < end:
            if f.exists() and needle in f.read_text(errors="replace"):
                return True
            time.sleep(0.1)
        return False

    def user_plane(self, count=20):
        ue = self.R.get("ue") or {}
        if not ue.get("tun") or not ue.get("pdu_session"):
            return
        gw = self.t["upf"]["session"]["gateway"]
        ue_ns = ue.get("ue_ns") or ue.get("netns") or "ran"
        r = nsx(ue_ns, "ping", "-I", ue["tun"], "-c", count, "-i", "0.2", "-W", "2", gw, check=False)
        m = re.search(r"(\d+) packets transmitted, (\d+) received.*?\n.*?= ([\d.]+)/([\d.]+)/([\d.]+)", r.stdout, re.S)
        self.R["user_plane_ping"] = {"target": gw, "sent": int(m.group(1)), "received": int(m.group(2)),
                                     "rtt_avg_ms": float(m.group(4))} if m else {"raw": r.stdout[-300:]}
        self.mark("ping_done")

    def suci_evidence(self):
        """What SUCI the UE actually sent (from the AMF log) and, for RAKSHA-H1, two interop checks:
        UE (C) -> Python reference de-conceal, and Python conceal -> live patched UDM over SBI mTLS."""
        log = self._log("amf")
        m = re.search(r"\[(suci-0-\d+-\d+-\d+-(\d+)-(\d+)-([0-9a-fA-F]+))\]", log)
        if not m:
            self.R["suci"] = {"seen_in_amf_log": False}
            return
        scheme, hex_out = int(m.group(2)), m.group(4)
        mnc_str = str(self.t["plmn"]["mnc"])
        msin = self.t["subscriber"]["imsi"][3 + len(mnc_str):]
        info = {"seen_in_amf_log": True, "scheme": scheme, "scheme_output_bytes": len(hex_out) // 2,
                "imsi_msin_visible_in_suci": msin in m.group(1)}
        if scheme == 12:
            hn = self._hnet_dir()
            r = sh(sys.executable, "-W", "ignore", "-m", "migration.pq_suci", "deconceal", "--dir", hn, "--hex", hex_out,
                   check=False, cwd=ROOT)
            info["python_deconceal_of_ue_suci"] = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
            info["ue_c_to_python_interop"] = info["python_deconceal_of_ue_suci"] == msin
            # Python-concealed SUCI sent to the live UDM over SBI mTLS (HTTP/2) with the AUSF's ML-DSA certificate
            r2 = sh(sys.executable, "-W", "ignore", "-m", "migration.pq_suci", "conceal", "--dir", hn,
                    "--msin", msin, check=False, cwd=ROOT)
            out_lines = r2.stdout.strip().splitlines()
            if r2.returncode != 0 or not out_lines:
                info["python_to_c_udm_interop"] = False
                info["python_conceal_error"] = (r2.stderr or r2.stdout)[-300:]
                self.R["suci"] = info
                return
            so_hex = out_lines[-1]
            suci = f"suci-0-{self.t['plmn']['mcc']}-{mnc_str}-0000-12-{self.t['suci']['hn_key_id']}-{so_hex}"
            body = json.dumps({"servingNetworkName": f"5G:mnc{mnc_str.zfill(3)}.mcc{self.t['plmn']['mcc']}.3gppnetwork.org",
                               "ausfInstanceId": "00000000-0000-4000-8000-000000000001"})
            curl = P["CURL_BIN"]
            tok_f = self.run / "cfg" / "oauth2-ausf.token"
            auth_args = ["-H", f"Authorization: Bearer {tok_f.read_text().strip()}"] if tok_f.exists() else []
            r3 = nsx(nf_ns(self.t, "udm"), curl, "-s", "--http2-prior-knowledge" if not self.prof["sbi_tls"] else "--http2",
                     "--cacert", self.pki / "ca-bundle.pem", "--cert", self.pki / "ausf.chain.pem", "--key", self.pki / "ausf.key",
                     "-H", "Content-Type: application/json", *auth_args, "-d", body, "-o", "/dev/null", "-w", "%{http_code}",
                     f"https://udm.{self.t['domain']}:7777/nudm-ueau/v1/{suci}/security-information/generate-auth-data",
                     check=False, env=self._curl_env())
            info["python_to_udm_http_status"] = r3.stdout.strip()
            info["python_to_c_udm_interop"] = r3.stdout.strip() == "200"
            info["python_suci_length_chars"] = len(suci)
        self.R["suci"] = info

    def token_gate_test(self):
        """PQ access tokens against the live (patched) UDM: issue via Nnrf_AccessToken, verify enforcement."""
        if not self.prof.get("token_gate"):
            return
        out = self.run / "cfg" / "token_gate.json"
        native_args = ["--native"] if self.prof.get("open5gs") == "patched" else []
        r = nsx(nf_ns(self.t, "udm"), sys.executable, "-W", "ignore", "-m", "migration.sbi_token_gate", "selftest",
                "--pki", self.pki, "--upstream", f"https://udm.{self.t['domain']}:7777", "--out", out, *native_args,
                check=False, cwd=ROOT)
        self.R["token_gate"] = json.loads(out.read_text()) if out.exists() else {"error": (r.stderr or r.stdout)[-600:]}

    def n32_test(self):
        """Inter-PLMN N32-c PQ capability/key exchange + N32-f PRINS (AES-256-GCM + ML-DSA-65) verification."""
        if not (self.prof.get("n32") or self.run_n32):
            return
        out = self.run / "cfg" / "n32_sepp.json"
        ns = nf_ns(self.t, "nrf") if nf_ns(self.t, "nrf") in self._active_namespaces() else self._active_namespaces()[0]
        r = nsx(ns, sys.executable, "-W", "ignore", "-m", "migration.n32_sepp", "selftest",
                "--pki", self.pki, "--out", out, check=False, cwd=ROOT)
        self.R["n32"] = json.loads(out.read_text()) if out.exists() else {"error": (r.stderr or r.stdout)[-600:]}

    def discover_scan(self):
        """Discover module on the live core: inventory -> signed CycloneDX CBOM + quantum-risk report."""
        for ns in self.t["namespaces"]:
            if self.prof["ipsec"]:
                (self.run / "cfg" / f"ike-{ns}.txt").write_text(self._swanctl(ns, "--list-sas", check=False).stdout)
        libs = {}
        for name, p in self.procs:
            if name in self.t["nfs"] or name == "upf":
                kids = sh("pgrep", "-P", p.pid, check=False).stdout.split() or [str(p.pid)]
                try:
                    maps = Path(f"/proc/{kids[0]}/maps").read_text()
                    libs[name] = sorted({l.split()[-1] for l in maps.splitlines()
                                         if re.search(r"lib(ssl|crypto|curl|gnutls|oqs|nettle|gcrypt)[^/]*\.so", l)})
                except OSError:
                    pass
        (self.run / "cfg" / "libs.json").write_text(json.dumps(libs, indent=1))
        out = self.out / "discover"
        args = ["--topology", self.topology, "--profile", self.name, "--run-dir", self.run,
                "--pki", self.pki, "--out", out]
        if self.R.get("suci", {}).get("scheme") is not None:
            args += ["--ue-suci-scheme", self.R["suci"]["scheme"]]
        r = nsx(nf_ns(self.t, "nrf"), sys.executable, "-W", "ignore", "-m", "discover.scan", *args, check=False, cwd=ROOT)
        try:
            self.R["discover"] = json.loads(r.stdout.strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError):
            self.R["discover"] = {"error": (r.stderr or r.stdout)[-800:]}

    def fail_closed_test(self):
        """Tear down the N3 SA from the gNB side (strongSwan removes the SA *and* its policies, as on a daemon stop,
        failed rekey or peer DELETE), then prove the drop is caused by the static block policy:

          1. UE ping              -> nothing delivered, no cleartext GTP-U on the wire (gNB liveness recorded:
                                     UERANSIM's gNB aborts on the EPERM that the block policy returns)
          2. GTP-U probe, SA down -> every sendto() refused (EPERM), XfrmOutPolBlock rises by the same count
          3. re-establish the SA  -> the same probe now leaves as ESP (positive control)
        Scope: N3, gNB -> UPF direction. N2/N4 use the same mechanism and are not exercised here."""
        if not self.prof["ipsec"]:
            return
        n3pcap = self.run / "pcap" / "n3.pcap"
        summ = lambda: link_summary(n3pcap, UDP, 2152)  # noqa: E731

        def blocks():
            m = re.search(r"XfrmOutPolBlock\s+(\d+)", nsx("ran", "cat", "/proc/net/xfrm_stat", check=False).stdout)
            return int(m.group(1)) if m else -1
        ran_n3, upf_n3 = self.t["namespaces"]["ran"]["links"]["n3"], self.t["namespaces"]["upf"]["links"]["n3"]
        probe = (f"import socket,errno;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.bind(('{ran_n3}',2152));"
                 f"p=b'\\x30\\xff\\x00\\x04\\x00\\x00\\x00\\x01ping';e=0\n"
                 f"for i in range(10):\n try: s.sendto(p,('{upf_n3}',2152))\n except OSError as x: e+=x.errno==errno.EPERM\n"
                 f"print(e)")
        gw, tun = self.t["upf"]["session"]["gateway"], self.R["ue"]["tun"]
        ue_ns = (self.R.get("ue") or {}).get("ue_ns") or (self.R.get("ue") or {}).get("netns") or "ran"
        self._swanctl("ran", "--terminate", "--ike", "n3", "--timeout", "10", check=False)
        time.sleep(0.5)
        sa_left = sh("ip", "-n", "ran", "xfrm", "state", check=False).stdout.count(f"dst {upf_n3}")
        c0 = summ()["cleartext_protocol_packets"]
        r = nsx(ue_ns, "ping", "-I", tun, "-c", 10, "-i", "0.2", "-W", "1", gw, check=False)
        m = re.search(r"(\d+) packets transmitted, (\d+) received", r.stdout)
        time.sleep(0.5)
        gnb = next((p for n, p in self.procs if n == "gnb"), None)
        gnb_alive = gnb is not None and gnb.poll() is None
        # end-to-end positive control with the real UE: SA back -> user plane must recover (needs a gNB that
        # survives EPERM; upstream UERANSIM aborted, the RAKSHA patch drops and counts instead)
        e2e_recovered = None
        if gnb_alive:
            self._swanctl("ran", "--initiate", "--child", "n3", "--timeout", "15", check=False)
            time.sleep(0.5)
            r3 = nsx(ue_ns, "ping", "-I", tun, "-c", 5, "-i", "0.3", "-W", "2", gw, check=False)
            m3 = re.search(r"(\d+) packets transmitted, (\d+) received", r3.stdout)
            e2e_recovered = int(m3.group(2)) if m3 else 0
            self._swanctl("ran", "--terminate", "--ike", "n3", "--timeout", "10", check=False)
            time.sleep(0.5)
            gnb.terminate(); gnb.wait(5)   # free UDP 2152 for the raw probe
        gnb_log = (self.run / "logs" / "gnb.stdout").read_text(errors="replace")
        srs_log = self.run / "logs" / "srsran_gnb.log"
        if srs_log.exists():
            gnb_log += "\n" + srs_log.read_text(errors="replace")
        b0 = blocks()
        eperm_down = nsx("ran", sys.executable, "-c", probe, check=False).stdout.strip()
        time.sleep(0.3)
        b1, e1 = blocks(), summ()["esp_packets"]
        ri = self._swanctl("ran", "--initiate", "--child", "n3", "--timeout", "15", check=False)
        time.sleep(0.5)
        eperm_up = nsx("ran", sys.executable, "-c", probe, check=False).stdout.strip()
        time.sleep(0.5)
        e2, c2 = summ()["esp_packets"], summ()["cleartext_protocol_packets"]
        self.R["fail_closed"] = {
            "trigger": "swanctl --terminate --ike n3 (gNB side)", "n3_sa_left": sa_left,
            "ping_sent": int(m.group(1)) if m else None, "ping_received": int(m.group(2)) if m else None,
            "gnb_alive_after_block": gnb_alive,
            "gnb_aborted_on_eperm": "sendto failed:  Operation not permitted" in gnb_log,
            "gnb_logged_drops": "datagram dropped by kernel" in gnb_log,
            "ue_ping_after_sa_restore": e2e_recovered,
            "probe_sa_down_eperm": int(eperm_down or -1), "xfrm_out_policy_blocks_delta": b1 - b0,
            "probe_sa_restored_eperm": int(eperm_up or -1), "probe_sa_restored_esp_on_wire": e2 - e1,
            "sa_reinitiated": ri.returncode == 0, "cleartext_gtpu_during_test": c2 - c0}

    # ------------------------------------------------------------------ evidence + teardown
    def down(self):
        self._token_stop.set()
        if self._token_thread is not None and self._token_thread.is_alive():
            self._token_thread.join(timeout=2)
        order = [x for x in reversed(self.procs) if not x[0].startswith("charon")] + \
                [x for x in self.procs if x[0].startswith("charon")]  # IPsec goes down last
        for name, p in order:
            if p.poll() is None:
                p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
        time.sleep(0.3)
        for c in self.caps:
            c.stop()
        sh("umount", "-l", "/etc/hosts", check=False)

    def _wait_keep_alive(self):
        if not self.keep_alive:
            return
        try:
            if self.keep_alive > 0:
                self._token_stop.wait(self.keep_alive)
            else:
                while not self._token_stop.wait(1):
                    pass
        except KeyboardInterrupt:
            pass

    def evidence(self):
        pc = self.run / "pcap"
        sbi_pcap = pc / "sbi.pcap"
        self.R["wire"] = {
            "sbi": sbi_summary(sbi_pcap) if sbi_pcap.exists()
            else {"tcp_flows": 0, "tls_flows": 0, "selected_groups": {}, "cleartext_http2_flows": None, "client_server_pairs": [], "missing_pcap": True}
        }
        if "wan" in self.t.get("links", {}):
            wan_pcap = pc / "wan.pcap"
            self.R["wire"]["sbi_wan"] = (
                sbi_summary(wan_pcap) if wan_pcap.exists()
                else {"tcp_flows": 0, "tls_flows": 0, "selected_groups": {}, "cleartext_http2_flows": None, "client_server_pairs": [], "missing_pcap": True}
            )  # SBI between sites
        for iface, spec in self.t["ipsec_interfaces"].items():
            ip_pcap = pc / f"{iface}.pcap"
            self.R["wire"][iface] = (
                link_summary(ip_pcap, PROTO[spec["proto"]], spec["port"]) if ip_pcap.exists()
                else {"esp_packets": 0, "cleartext_protocol_packets": None, "ike_packets": 0, "other_packets": 0, "missing_pcap": True}
            )
        w, ipsec = self.R["wire"], self.prof["ipsec"]
        checks = {
            "all_nfs_registered": bool(self.R.get("nf_registered_with_nrf")) and all(self.R["nf_registered_with_nrf"].values()),
            "pfcp_associated": self.R.get("pfcp_associated", False),
            "ue_registered": self.R.get("ue", {}).get("registered", False),
            "pdu_session": self.R.get("ue", {}).get("pdu_session", False),
            "user_plane_ping": self.R.get("user_plane_ping", {}).get("received", 0) > 0,
        }
        if self.prof["sbi_tls"]:
            checks["sbi_no_cleartext_http2"] = w["sbi"]["cleartext_http2_flows"] == 0
            if "sbi_wan" in w:
                checks["sbi_wan_no_cleartext_http2"] = w["sbi_wan"]["cleartext_http2_flows"] == 0
                checks["sbi_wan_only_policy_group"] = set(w["sbi_wan"]["selected_groups"]) == {self.prof["tls_groups"]}
            if not self.prof.get("expect_caf_violations"):
                checks["sbi_only_policy_group"] = set(w["sbi"]["selected_groups"]) == {self.prof["tls_groups"]}
            # (skipped in pq-misconfig: the CAF/Discover X25519 probes *succeed* against the misconfigured BSF and
            #  show up on the wire; NF-to-NF traffic still uses the hybrid group, which is exactly why acceptance must
            #  be probed actively rather than inferred from observed traffic)
        if ipsec:
            ipsec_state = self.R.get("ipsec", {})
            for iface in self.t["ipsec_interfaces"]:
                # strict: any IPv4 packet that is not ESP or IKE fails (ICMP errors quoting PFCP were seen before)
                checks[f"{iface}_esp_only"] = (w[iface]["esp_packets"] > 0 and w[iface]["cleartext_protocol_packets"] == 0
                                               and w[iface]["other_packets"] == 0)
                checks[f"{iface}_sa_established"] = bool(ipsec_state.get(iface, {}).get("established"))
            fc = self.R.get("fail_closed", {})
            checks["fail_closed_no_delivery_no_leak"] = (
                fc.get("ping_received") == 0 and fc.get("n3_sa_left") == 0 and fc.get("cleartext_gtpu_during_test") == 0
                and fc.get("probe_sa_down_eperm") == 10 and (fc.get("xfrm_out_policy_blocks_delta") or 0) >= 10
                and fc.get("sa_reinitiated") and fc.get("probe_sa_restored_eperm") == 0
                and (fc.get("probe_sa_restored_esp_on_wire") or 0) >= 10)
            checks["ran_survives_sa_loss_and_recovers"] = (fc.get("gnb_alive_after_block") is True
                                                          and (fc.get("ue_ping_after_sa_restore") or 0) > 0)
        if self.prof.get("suci_scheme") == 1:
            su = self.R.get("suci", {})
            checks["suci_profile_a_on_air"] = su.get("scheme") == 1 and not su.get("imsi_msin_visible_in_suci", True)
        if self.prof.get("suci_scheme") == 12:
            su = self.R.get("suci", {})
            checks["suci_scheme_12_on_air"] = su.get("scheme") == 12 and not su.get("imsi_msin_visible_in_suci", True)
            checks["suci_ue_c_to_python_interop"] = su.get("ue_c_to_python_interop", False)
            checks["suci_python_to_udm_interop"] = su.get("python_to_c_udm_interop", False)
        if self.prof.get("token_gate"):
            tg = self.R.get("token_gate", {})
            checks["pq_token_gate_all_cases"] = tg.get("all_passed", False)
            if self.prof.get("open5gs") == "patched":
                checks["native_oauth2_enforced_by_udm"] = (tg.get("native") is True and tg.get("direct_unauthenticated_status") == 401)
        if self.prof.get("n32") or self.run_n32:
            checks["n32_sepp_all_cases"] = self.R.get("n32", {}).get("all_passed", False)
        checks["discover_cbom_generated"] = "quantum_readiness_score" in self.R.get("discover", {})
        checks["no_step_errors"] = not self.R.get("step_errors")
        if "caf_authz" in self.R:
            a = self.R["caf_authz"]
            checks["caf_rejects_unauthorised_callers"] = (a["gnb_notify"] == "403" and a["amf_read_state"] == "403"
                                                          and a["revoked_nrf_notify"] == "000"
                                                          and a["controller_read_state"] == "200"
                                                          and a["probes_triggered_by_forged_notify"] == 0)
        if "caf" in self.R:
            c = self.R["caf"]
            expected_caf = self._expected_caf_nfs()
            checks["raksha_caf_registered_and_notified"] = (c.get("nrf_register_status") in (200, 201)
                                                            and (c.get("nrf_notifications") or 0) > 0)
            expect = set(self.prof.get("expect_caf_violations", []))
            if self.prof.get("open5gs") == "patched" and expect:   # negative control: exactly the injected NFs
                flagged = {k for k, v in c.get("verdicts", {}).items() if v.startswith("violation")}
                others_ok = all(v == "compliant" for k, v in c.get("verdicts", {}).items() if k not in expect)
                checks["raksha_caf_flags_exactly_injected_violations"] = (c.get("nfs_assessed", 0) >= expected_caf and flagged == expect
                                                                         and others_ok)
            elif self.prof.get("open5gs") == "patched":   # packaged Open5GS cannot allow-list the CAF (see raksha_nf/caf.py)
                checks["raksha_caf_all_nfs_compliant"] = (c.get("nfs_assessed", 0) >= expected_caf and c.get("violations") == 0
                                                          and c.get("compliant") == c.get("nfs_assessed"))
        if self.core_only or self.only_ns or self.ran_backend == "external":
            # In core-only / per-host / external-RAN mode, skip checks owned by remote namespaces or an unattached external UE
            skip_ran = self.core_only or self.only_ns or (
                self.ran_backend == "external" and not (self.R.get("ue") or {}).get("pdu_session")
            )
            if skip_ran:
                for k in [k for k in checks if k in ("ue_registered", "pdu_session", "user_plane_ping",
                          "n2_esp_only", "n3_esp_only", "n4_esp_only", "n2_sa_established", "n3_sa_established",
                          "n4_sa_established", "fail_closed_no_delivery_no_leak", "ran_survives_sa_loss_and_recovers")
                          or k.startswith("suci_")]:
                    checks.pop(k, None)
            if self.only_ns:
                active = set(self._active_namespaces())
                checks.pop("sbi_wan_no_cleartext_http2", None)
                checks.pop("sbi_wan_only_policy_group", None)
                if "nrf" in self.t["nfs"] and nf_ns(self.t, "nrf") not in active:
                    for k in ("all_nfs_registered", "pfcp_associated", "sbi_no_cleartext_http2",
                              "sbi_only_policy_group", "pq_token_gate_all_cases", "native_oauth2_enforced_by_udm",
                              "discover_cbom_generated"):
                        checks.pop(k, None)
                if "smf" in self.t["nfs"] and nf_ns(self.t, "smf") not in active:
                    checks.pop("pfcp_associated", None)
        self.R["checks"] = checks
        self.R["pass"] = all(checks.values())
        # copy artefacts
        for sub in ("cfg", "logs", "pcap"):
            dst = self.out / sub
            dst.mkdir(exist_ok=True)
            for f in (self.run / sub).iterdir():
                if f.is_file():
                    shutil.copy(f, dst / f.name)
        for ns in self.t["namespaces"]:
            f = self.run / "ipsec" / ns / "charon.log"
            if f.exists():
                shutil.copy(f, self.out / "logs" / f"charon-{ns}.log")
        (self.out / "summary.json").write_text(json.dumps(self.R, indent=2, default=str))
        shutil.rmtree(self.run / "mongo", ignore_errors=True)  # ~100+ MB per run; not evidence
        if not self.R["pass"]:  # keep every failed run for diagnosis
            keep = self.out.parent / "failed" / f"{self.name}-{time.strftime('%H%M%S')}"
            shutil.copytree(self.run, keep, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("*.vici", "mongo", "iproute2", "run"))
            (keep / "summary.json").write_text(json.dumps(self.R, indent=2, default=str))
        return self.R

    def render_bundle(self):
        """Render all configs, /etc/hosts, IPsec files and per-namespace manifests without touching kernel netns."""
        etc = self._etc_dir()
        hnet = self._hnet_dir() if (self.prof.get("suci_scheme") == 12 and self._hnet_dir().exists()) else None
        (self.run / "cfg" / "hosts").write_text(configs.hosts_file(self.t))
        manifests = {}
        for ns in self._active_namespaces():
            m = configs.namespace_manifest(self.t, ns, self.prof, self.pki, self.run, etc, hnet_dir_path=hnet)
            manifests[ns] = {k: v for k, v in m.items() if k != "configs"}
            for nf, cfg_dict in m["configs"].items():
                (self.run / "cfg" / f"{nf}.yaml").write_text(configs.dump(cfg_dict))
            if self.prof.get("ipsec"):
                (self.run / "cfg" / f"swanctl-{ns}.conf").write_text(
                    configs.swanctl_conf(self.t, ns, self.prof["ike_proposal"]))
                (self.run / "cfg" / f"strongswan-{ns}.conf").write_text(
                    configs.strongswan_conf(self.run / "ipsec" / ns))
            if ns == "ran":
                zmq_rf = self.rf_driver == "zmq"
                (self.run / "cfg" / "gnb.yaml").write_text(configs.dump(configs.gnb_config(self.t)))
                (self.run / "cfg" / "srsran_gnb.yml").write_text(configs.dump(
                    configs.srsran_gnb_config(self.t, zmq_rf=zmq_rf, log_path=str(self.run / "logs/srsran_gnb.log"))))
                (self.run / "cfg" / "srsue.conf").write_text(configs.srsue_config(self.t, netns="", zmq_rf=zmq_rf))
        (self.run / "cfg" / "manifests.json").write_text(json.dumps(manifests, indent=2))
        self.R["mode"] = "render-only"
        self.R["only_ns"] = self.only_ns
        self.R["ran_backend"] = self.ran_backend
        self.R["rf_driver"] = self.rf_driver
        self.R["manifests"] = manifests
        self.R["checks"] = {"bundle_rendered": True}
        self.R["pass"] = True
        dst = self.out / "cfg"
        dst.mkdir(parents=True, exist_ok=True)
        for f in (self.run / "cfg").iterdir():
            if f.is_file():
                shutil.copy(f, dst / f.name)
        (self.out / "summary.json").write_text(json.dumps(self.R, indent=2, default=str))
        return self.R

    def run_all(self):
        """Every step is isolated: an exception is recorded as a failed step (and fails the run), never skips the
        evidence of the steps that did run, and never aborts later profiles."""
        if self.render_only:
            return self.render_bundle()
        import traceback
        self.R["step_errors"] = {}

        def step(name, fn):
            try:
                return fn()
            except Exception:  # noqa: BLE001
                self.R["step_errors"][name] = traceback.format_exc()[-1500:]
                return False
        try:
            net_ok = step("net_up", self.net_up) is not False
            if net_ok:
                step("capture_start", self.capture_start)
                ipsec_ok = step("ipsec_up", self.ipsec_up) is not False
            else:
                ipsec_ok = False
            if net_ok and ipsec_ok and (self.core_only or self.only_ns or self.ran_backend == "external"):
                self.R["mode"] = (
                    f"only-ns ({self.only_ns})" if self.only_ns
                    else ("external-ran" if self.ran_backend == "external" else "core-only (no AMF, no RAN, no UE)")
                )
                if step("core_up", self.core_up):
                    if self.ran_backend == "external" and "ran" in self._active_namespaces():
                        step("ran_up", self.ran_up)
                        if (self.R.get("ue") or {}).get("pdu_session"):
                            step("user_plane", self.user_plane)
                    for name in ("token_gate_test", "n32_test", "caf_evidence", "caf_authz_test", "discover_scan"):
                        if name == "discover_scan" and nf_ns(self.t, "nrf") not in self._active_namespaces():
                            continue
                        if name in ("caf_evidence", "caf_authz_test") and self.t.get("raksha_nf", {}).get("ns", "core") not in self._active_namespaces():
                            continue
                        if name == "token_gate_test" and nf_ns(self.t, "udm") not in self._active_namespaces():
                            continue
                        step(name, getattr(self, name))
                    self._wait_keep_alive()
            elif net_ok and ipsec_ok and step("core_up", self.core_up) and step("ran_up", self.ran_up):
                for name in ("user_plane", "suci_evidence", "token_gate_test", "n32_test", "caf_evidence", "caf_authz_test",
                             "discover_scan", "fail_closed_test"):
                    step(name, getattr(self, name))
        finally:
            step("down", self.down)
        try:
            return self.evidence()
        except Exception:  # noqa: BLE001
            self.R.setdefault("step_errors", {})["evidence"] = traceback.format_exc()[-1500:]
            self.R["checks"] = {"evidence_collected": False}; self.R["pass"] = False
            (self.out / "summary.json").write_text(json.dumps(self.R, indent=2, default=str))
            return self.R


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    return xs[len(xs) // 2] if xs else None


def _ensure_lab_python():
    """Ensure lab runs under Python >=3.15/OpenSSL >=3.5 with h2, httpx, pymongo and liboqs in LD_LIBRARY_PATH."""
    import importlib.util
    import ssl

    env = dict(os.environ)
    oqs_lib = H / "_oqs/lib"
    need_reexec = False
    if oqs_lib.is_dir():
        cur_ld = env.get("LD_LIBRARY_PATH", "")
        if str(oqs_lib) not in cur_ld.split(":"):
            env["LD_LIBRARY_PATH"] = f"{oqs_lib}:{cur_ld}" if cur_ld else str(oqs_lib)
            os.environ["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH"]
            need_reexec = True

    missing = [m for m in ("h2", "httpx", "pymongo", "yaml") if importlib.util.find_spec(m) is None]
    has_ossl35 = hasattr(ssl.SSLContext, "set_groups")
    if not need_reexec and has_ossl35 and not missing:
        return

    py315 = Path(os.environ.get("PY315", str(H / "py315/python/bin/python3")))
    target = str(py315) if py315.is_file() else sys.executable
    if not env.get("_RAKSHA_REEXEC") and (
        Path(target).resolve() != Path(sys.executable).resolve() or need_reexec
    ):
        env["_RAKSHA_REEXEC"] = "1"
        if Path(target).resolve() != Path(sys.executable).resolve():
            print(f"lab.core: switching from {sys.executable} to {target}", file=sys.stderr, flush=True)
        os.execve(target, [target, "-m", "lab.core", *sys.argv[1:]], env)

    if not has_ossl35 or missing:
        raise SystemExit(
            f"lab.core requires OpenSSL >=3.5 (SSLContext.set_groups={has_ossl35}) and Python packages "
            f"(missing={missing}). Run with ~/py315/python/bin/python3 or run scripts/setup_lab_env.sh."
        )


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--profile", default=None, choices=["plain", "classical", "classical-ecdsa", "pq", "pq-native", "pq-suci", "pq-suci-a", "pq-misconfig", "all"])
    ap.add_argument("--repeats", type=int, default=1, help="runs per profile (medians in comparison.json)")
    ap.add_argument("--profiles", help="comma list; runs are INTERLEAVED (p1,p2,p3,p1,...) so load drift hits all equally")
    ap.add_argument("--topology", default=str(ROOT / "lab/topology.yaml"))
    ap.add_argument("--out", default=str(ROOT / "results/e2e"))
    ap.add_argument("--wan-delay-ms", type=float, help="override topology wan.delay_ms (one-way, each direction)")
    ap.add_argument("--core-only", action="store_true", help="no AMF / RAN / UE (host without kernel SCTP)")
    ap.add_argument("--only-ns", help="run or render only a single topology namespace (multi-host site deployment)")
    ap.add_argument("--render-only", action="store_true", help="write configs, IPsec files and manifests without root/netns")
    ap.add_argument("--ran-backend", default="ueransim", choices=["ueransim", "srsran", "external"],
                    help="RAN runtime: UERANSIM simulator (default), OCUDU/srsRAN gNB+srsUE, or external radio")
    ap.add_argument("--rf-driver", default="zmq", choices=["zmq", "uhd"],
                    help="srsRAN RF driver: virtual ZMQ (default) or USRP UHD hardware")
    ap.add_argument("--keep-alive", type=int, default=0,
                    help="seconds to keep --only-ns / --ran-backend external live after checks (-1 = until Ctrl+C)")
    ap.add_argument("--token-ttl", type=int, default=3600,
                    help="native ML-DSA OAuth2 token lifetime in seconds (refreshed automatically at TTL/2)")
    ap.add_argument("--n32", action="store_true", help="run N32-c/N32-f SEPP PQ PRINS roaming verification")
    a = ap.parse_args()
    if not a.render_only:
        _ensure_lab_python()
    topo = configs.load_topology(Path(a.topology))
    if a.only_ns and a.only_ns not in topo["namespaces"]:
        ap.error(f"unknown --only-ns {a.only_ns!r}; available: {sorted(topo['namespaces'])}")
    avail = topo["profiles"]
    if a.profiles:
        profiles = [p.strip() for p in a.profiles.split(",") if p.strip()]
    elif a.profile == "all":
        std = ["plain", "classical", "pq", "pq-native", "pq-suci"]
        profiles = [p for p in std if p in avail] or list(avail)
    elif a.profile is not None:
        profiles = [a.profile]
    else:
        profiles = ["pq" if "pq" in avail else next(iter(avail))]
    unknown = [p for p in profiles if p not in avail]
    if unknown or not profiles:
        ap.error(f"unknown or empty profile(s) {unknown} for {a.topology}; available: {sorted(avail)}")
    by = {p: [] for p in profiles}
    order = [(i, p) for i in range(a.repeats) for p in profiles] if a.profiles else \
            [(i, p) for p in profiles for i in range(a.repeats)]
    for i, p in order:
        lab = CoreLab(Path(a.topology), p, Path(a.out))
        if a.wan_delay_ms is not None:
            lab.wan_delay_ms = a.wan_delay_ms
        lab.core_only = a.core_only
        lab.only_ns = a.only_ns
        lab.render_only = a.render_only
        lab.ran_backend = a.ran_backend
        lab.rf_driver = a.rf_driver
        lab.keep_alive = a.keep_alive
        lab.token_ttl = a.token_ttl
        lab.run_n32 = a.n32
        R = lab.run_all()  # artefacts of the last run are kept
        R["wan_delay_ms"] = lab.wan_delay_ms
        by[p].append(R)
        print(json.dumps({"profile": p, "run": i, "pass": R["pass"],
                          "failed": [k for k, v in R["checks"].items() if not v]}), flush=True)
    cmp = []
    for p in profiles:
        runs = by[p]
        g = lambda f: _median([f(r) for r in runs])  # noqa: E731
        cmp.append({"profile": p, "runs": len(runs), "passed": sum(r.get("pass", False) for r in runs),
                    "registration_ms": g(lambda r: r.get("ue", {}).get("registration_ms")),
                    "pdu_session_ms": g(lambda r: r.get("ue", {}).get("pdu_session_ms")),
                    "ping_rtt_ms": g(lambda r: r.get("user_plane_ping", {}).get("rtt_avg_ms")),
                    "core_ready_ms": g(lambda r: r.get("timeline_ms", {}).get("core_ready")),
                    "sbi_tls_flows": g(lambda r: (r.get("wire") or {}).get("sbi", {}).get("tls_flows")),
                    "sbi_groups": sorted({k for r in runs for k in (r.get("wire") or {}).get("sbi", {}).get("selected_groups", {})}),
                    **{f"{i}_ike_setup_ms": g(lambda r, i=i: (r.get("ipsec") or {}).get(i, {}).get("setup_ms")) for i in ("n2", "n3", "n4")},
                    "ike_algorithms": (runs[-1].get("ipsec") or {}).get("n3", {}).get("ike"),
                    "fail_closed": runs[-1].get("fail_closed")})
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    name = f"comparison_interleaved_{'+'.join(profiles)}.json" if a.profiles else ("comparison.json" if len(profiles) > 1 else f"comparison_{profiles[0]}.json")
    for c, p in zip(cmp, profiles):
        c["registration_ms_all"] = [r.get("ue", {}).get("registration_ms") for r in by[p]]
    (out / name).write_text(json.dumps(cmp, indent=2))
    print(json.dumps(cmp, indent=1))


if __name__ == "__main__":
    main()

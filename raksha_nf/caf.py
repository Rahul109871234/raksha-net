"""RAKSHA Crypto-Assurance Function (CAF): a native 5GC network function, not a sidecar.

It joins the core like any NF and continuously verifies the cryptographic state of every other NF:

  1. NFRegister with the NRF (TS 29.510 Nnrf_NFManagement), then heartbeats (NFUpdate) at the heartBeatTimer the NRF
     returns; re-registers if the NRF has lost it (404). Transport is SBI over TLS 1.3 with the policy groups and a
     mutual ML-DSA certificate, with CRL checking. Open5GS only accepts 3GPP NF types and enum service names, so the
     CAF registers as an NWDAF (closest 3GPP role: consumes NF state, produces analytics) without advertising NWDAF
     services. Every NF must allow NWDAF in its allowedNfTypes (open5gs/patches/0003).
  2. NFStatusSubscribe for each watched NF type, renewed before validityTime expires.
  3. For every NF seen (discovery, then notifications) it re-fetches the profile *from the NRF* (a notification body
     is never trusted for what to probe), probes every SBI endpoint of the NF and gives a verdict against policy.
  4. Its own SBI service "nraksha-cas":
       GET  /nraksha-cas/v1/crypto-state     per-NF state and verdict          (OAM identities only)
       GET  /nraksha-cas/v1/events           hash-chained audit log             (OAM identities only)
       POST /nraksha-cas/v1/nf-status-notify NRF callback (NotificationData)    (NRF identity only)

Authorisation is by the peer's certificate subject CN (lab PKI: <nf>.<domain>); the server also enforces the CRL.

    python -m raksha_nf.caf --pki pki/out --nrf https://nrf.<domain>:7777 --fqdn raksha.<domain> --ip 127.0.0.30 \
        --groups X25519MLKEM768 --watch AMF,SMF,AUSF,UDM,UDR,PCF,NSSF,BSF

Needs Python >= 3.15 on OpenSSL >= 3.5 (SSLContext.set_groups), h2, httpx[http2].
"""
from __future__ import annotations

import argparse
import json
import re
import signal
import ssl
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from discover.scan import probe_sbi  # noqa: E402
from migration.audit import AuditLog  # noqa: E402
from migration.pq_oauth import cert_cn  # noqa: E402
from migration.sbi_token_gate import H2Server  # noqa: E402

SERVICE = "nraksha-cas"
UUID_RE = re.compile(r"^[0-9a-fA-F-]{36}$")


def tls_ctx(pki: Path, name: str, groups: str, server: bool) -> ssl.SSLContext:
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    c.minimum_version = ssl.TLSVersion.TLSv1_3
    c.set_groups(groups)
    c.set_alpn_protocols(["h2"])
    c.load_cert_chain(str(pki / f"{name}.chain.pem"), str(pki / f"{name}.key"))
    c.load_verify_locations(cafile=str(pki / ("root.crt" if server else "ca-bundle.pem")))
    if (pki / "issuing.crl").exists():
        c.load_verify_locations(cafile=str(pki / "issuing.crl"))
        c.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
    if server:
        c.verify_mode = ssl.CERT_REQUIRED
        c.num_tickets = 0
    return c


class CryptoAssuranceFunction:
    def __init__(self, pki: Path, nrf: str, fqdn: str, ip: str, port: int, groups: str, watch: list, log: Path,
                 nf_type: str = "NWDAF", domain: str = None, oam: tuple = ("controller", "raksha")):
        self.nf_type = nf_type
        self.pki, self.nrf, self.fqdn, self.ip, self.port = pki, nrf.rstrip("/"), fqdn, ip, port
        self.groups, self.watch = groups, watch
        self.policy = set(groups.split(":"))
        dom = domain or fqdn.split(".", 1)[1]
        self.nrf_cn = urlparse(self.nrf).hostname or f"nrf.{dom}"
        self.oam_cns = {f"{x}.{dom}" if x != "controller" else f"raksha-controller.{dom}" for x in oam}
        self.id = str(uuid.uuid4())
        self.audit = AuditLog(log)
        self.state: dict = {}
        self.pending: set = set()
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="caf-probe")
        self.cli = httpx.Client(http2=True, verify=tls_ctx(pki, "raksha", groups, server=False), timeout=5)
        self.hb_timer = 10
        self.subs: dict = {}            # nf_type -> (subscription_id, validity_epoch)
        self.running = True
        self.server = None

    # ---------------------------------------------------------------- NRF interactions (TS 29.510)
    def profile(self) -> dict:
        return {"nfInstanceId": self.id, "nfType": self.nf_type, "nfStatus": "REGISTERED", "heartBeatTimer": 10,
                "fqdn": self.fqdn, "ipv4Addresses": [self.ip]}

    def register(self) -> int:
        r = self.cli.put(f"{self.nrf}/nnrf-nfm/v1/nf-instances/{self.id}", json=self.profile())
        if r.status_code in (200, 201):
            try:
                self.hb_timer = int(r.json().get("heartBeatTimer", self.hb_timer)) or self.hb_timer
            except (ValueError, json.JSONDecodeError):
                pass
        self.audit.log("nrf_register", status=r.status_code, nf_instance_id=self.id, heartbeat_s=self.hb_timer)
        return r.status_code

    def heartbeat_loop(self):
        while self.running:
            time.sleep(max(1.0, self.hb_timer * 0.6))        # well inside the NRF's timer, not at its edge
            try:
                r = self.cli.patch(f"{self.nrf}/nnrf-nfm/v1/nf-instances/{self.id}",
                                   content=json.dumps([{"op": "replace", "path": "/nfStatus", "value": "REGISTERED"}]),
                                   headers={"content-type": "application/json-patch+json"})
                if r.status_code == 404:                     # NRF lost us (restart, expiry): register again
                    self.audit.log("nrf_heartbeat_404_reregister")
                    if self.register() in (200, 201):
                        self.subs.clear()
                elif r.status_code >= 300:
                    self.audit.log("nrf_heartbeat_failed", status=r.status_code)
                self.renew_subscriptions()
            except httpx.HTTPError as e:
                self.audit.log("nrf_heartbeat_error", error=str(e)[:200])

    def subscribe(self, nf_type: str) -> int:
        body = {"nfStatusNotificationUri": f"https://{self.fqdn}:{self.port}/{SERVICE}/v1/nf-status-notify",
                "reqNfType": self.nf_type, "reqNfInstanceId": self.id, "subscrCond": {"nfType": nf_type},
                "reqNotifEvents": ["NF_REGISTERED", "NF_DEREGISTERED", "NF_PROFILE_CHANGED"]}
        r = self.cli.post(f"{self.nrf}/nnrf-nfm/v1/subscriptions", json=body)
        sid, until = None, time.time() + 3600
        if r.status_code in (200, 201):
            try:
                j = r.json()
                sid = j.get("subscriptionId")
                if j.get("validityTime"):
                    until = datetime.fromisoformat(j["validityTime"].replace("Z", "+00:00")).timestamp()
            except (ValueError, json.JSONDecodeError):
                pass
            self.subs[nf_type] = (sid, until)
        self.audit.log("nrf_subscribe", nf_type=nf_type, status=r.status_code, subscription_id=sid,
                       valid_until=datetime.fromtimestamp(until, timezone.utc).isoformat())
        return r.status_code

    def renew_subscriptions(self):
        """Re-subscribe any subscription within 10 % (min 60 s) of its validityTime, or missing."""
        now = time.time()
        for t in self.watch:
            sid, until = self.subs.get(t, (None, 0))
            if until - now < max(60, 0.1 * (until - now if until > now else 0)):
                if sid:
                    try:
                        self.cli.delete(f"{self.nrf}/nnrf-nfm/v1/subscriptions/{sid}")
                    except httpx.HTTPError:
                        pass
                self.subscribe(t)

    def discover(self, nf_type: str) -> list:
        r = self.cli.get(f"{self.nrf}/nnrf-disc/v1/nf-instances",
                         params={"target-nf-type": nf_type, "requester-nf-type": self.nf_type})
        if r.status_code != 200:
            self.audit.log("nrf_discovery_failed", nf_type=nf_type, status=r.status_code)
            return []
        return r.json().get("nfInstances", [])

    def fetch_profile(self, nid: str):
        """Authoritative profile from the NRF (never from a notification body)."""
        r = self.cli.get(f"{self.nrf}/nnrf-nfm/v1/nf-instances/{nid}")
        return r.json() if r.status_code == 200 else None

    def deregister(self):
        try:
            r = self.cli.delete(f"{self.nrf}/nnrf-nfm/v1/nf-instances/{self.id}")
            self.audit.log("nrf_deregister", status=r.status_code)
        except httpx.HTTPError:
            pass

    # ---------------------------------------------------------------- verification
    @staticmethod
    def endpoints(prof: dict) -> list:
        """All (ip, port, host) SBI endpoints of the NF: every service x every ipEndPoint, else the NF address."""
        host = prof.get("fqdn") or ""
        eps = []
        for s in prof.get("nfServices", []) or []:
            for ep in (s.get("ipEndPoints") or []):
                ip = ep.get("ipv4Address") or (prof.get("ipv4Addresses") or [None])[0]
                if ip:
                    eps.append((ip, int(ep.get("port", 7777)), s.get("fqdn", host)))
        if not eps:
            for ip in prof.get("ipv4Addresses") or []:
                eps.append((ip, 7777, host))
        return sorted(set(eps))

    def verdict(self, p: dict) -> str:
        accepted = set(p.get("accepted_groups", []))
        if p.get("cleartext_http2"):
            return "violation:cleartext"
        if accepted - self.policy:
            return "violation:accepts-off-policy-groups"
        if p.get("tls12_accepted"):
            return "violation:tls1.2"
        if p.get("identity_verified") is False:
            return "violation:certificate"
        if not accepted:
            return "unreachable"
        if not p.get("complete", True):
            return "indeterminate"                   # never "compliant" when part of the probe failed
        return "compliant"

    def assess(self, nid: str, source: str):
        try:
            prof = self.fetch_profile(nid)
            if not prof:
                self.audit.log("nf_profile_unavailable", nfInstanceId=nid, source=source)
                return
            per_ep, worst = [], "compliant"
            order = ["compliant", "indeterminate", "unreachable", "violation:certificate", "violation:tls1.2",
                     "violation:accepts-off-policy-groups", "violation:cleartext"]
            for ip, port, host in self.endpoints(prof):
                p = probe_sbi(ip, host or ip, self.pki, port, client=("raksha.chain.pem", "raksha.key"))
                v = self.verdict(p)
                per_ep.append({"endpoint": f"{ip}:{port}", "fqdn": host, "accepted_groups": p.get("accepted_groups"),
                               "indeterminate_groups": p.get("indeterminate_groups"), "tls_version": p.get("tls_version"),
                               "tls12_accepted": p.get("tls12_accepted"), "verdict": v})
                worst = max(worst, v, key=order.index)
            if not per_ep:
                worst = "unreachable"
            rec = {"nfType": prof.get("nfType"), "nfInstanceId": nid, "source": source, "endpoints": per_ep,
                   "verdict": worst, "checked_at": time.time()}
            with self.lock:
                self.state[nid] = rec
            self.audit.log("nf_crypto_assessed", nfInstanceId=nid, nfType=rec["nfType"], source=source,
                           endpoints=len(per_ep), verdict=worst)
            if worst.startswith("violation"):
                self.audit.log("policy_violation", nfInstanceId=nid, nfType=rec["nfType"], verdict=worst)
        finally:
            with self.lock:
                self.pending.discard(nid)

    def schedule(self, nid: str, source: str):
        if not nid or not UUID_RE.match(nid):
            return
        with self.lock:
            if nid in self.pending:                  # coalesce bursts: one probe in flight per NF
                return
            self.pending.add(nid)
        self.pool.submit(self.assess, nid, source)

    # ---------------------------------------------------------------- own SBI service
    def handler(self, headers, body, peer):
        path, method = headers.get(":path", ""), headers.get(":method", "")
        try:
            who = cert_cn(peer) if peer else ""
        except Exception:  # noqa: BLE001
            who = ""
        if method == "POST" and path == f"/{SERVICE}/v1/nf-status-notify":
            if who != self.nrf_cn:                   # only the NRF may notify
                self.audit.log("notify_rejected", peer=who)
                return 403, [], b""
            try:
                n = json.loads(body or b"{}")
                ev = n.get("event") if isinstance(n, dict) else None
                nid = urlparse(str(n.get("nfInstanceUri", ""))).path.rsplit("/", 1)[-1]
            except (json.JSONDecodeError, AttributeError, ValueError):
                return 400, [], b""
            self.audit.log("nrf_notification", event=ev, nfInstanceId=nid)
            if ev in ("NF_REGISTERED", "NF_PROFILE_CHANGED"):
                self.schedule(nid, f"notify:{ev}")
            elif ev == "NF_DEREGISTERED":
                with self.lock:
                    if nid in self.state:
                        self.state[nid]["verdict"] = "deregistered"
            return 204, [], b""
        if method == "GET" and path in (f"/{SERVICE}/v1/crypto-state", f"/{SERVICE}/v1/events"):
            if who not in self.oam_cns:
                return 403, [], b""
            with self.lock:
                st = [dict(v) for v in self.state.values()]
            if path.endswith("crypto-state"):
                summary = {"policy_groups": sorted(self.policy), "nfs": st,
                           "compliant": sum(1 for x in st if x["verdict"] == "compliant"),
                           "violations": sum(1 for x in st if x["verdict"].startswith("violation")),
                           "indeterminate": sum(1 for x in st if x["verdict"] in ("indeterminate", "unreachable"))}
                return 200, [("content-type", "application/json")], json.dumps(summary).encode()
            return 200, [("content-type", "application/json")], json.dumps(
                {"chain_valid": AuditLog.verify_chain(self.audit.events), "events": self.audit.events[-200:]}).encode()
        return 404, [], b""

    def run(self):
        self.server = H2Server((self.ip, self.port), tls_ctx(self.pki, "raksha", self.groups, server=True), self.handler)
        self.audit.log("caf_start", fqdn=self.fqdn, policy=self.groups, watch=self.watch, nrf_cn=self.nrf_cn)
        st = self.register()
        if st not in (200, 201):
            self.audit.log("caf_abort", reason=f"NRF register returned {st}")
            return
        threading.Thread(target=self.heartbeat_loop, daemon=True).start()
        for t in self.watch:
            self.subscribe(t)
            for prof in self.discover(t):
                self.schedule(prof.get("nfInstanceId"), "discovery")
        while self.running:
            time.sleep(0.5)
        self.deregister()
        self.server.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pki", default="pki/out")
    ap.add_argument("--nrf", required=True)
    ap.add_argument("--fqdn", required=True)
    ap.add_argument("--ip", required=True)
    ap.add_argument("--port", type=int, default=7777)
    ap.add_argument("--groups", default="X25519MLKEM768")
    ap.add_argument("--watch", default="AMF,SMF,AUSF,UDM,UDR,PCF,NSSF,BSF")
    ap.add_argument("--log", default=None)
    ap.add_argument("--nf-type", default="NWDAF", help="NWDAF (needs patch 0003 allow-listing) or AF (sees PCF/BSF only)")
    a = ap.parse_args()
    caf = CryptoAssuranceFunction(Path(a.pki), a.nrf, a.fqdn, a.ip, a.port, a.groups, a.watch.split(","),
                                  Path(a.log) if a.log else None, a.nf_type)
    signal.signal(signal.SIGTERM, lambda *_: setattr(caf, "running", False))
    caf.run()


if __name__ == "__main__":
    main()

"""RAKSHA Crypto-Assurance Function (CAF): a native 5GC network function, not a sidecar.

It joins the core like any NF and continuously verifies the cryptographic state of every other NF:

  1. NFRegister with the NRF (TS 29.510 Nnrf_NFManagement), then heartbeats (NFUpdate). Transport is SBI over
     TLS 1.3 with the policy groups and a mutual ML-DSA certificate. Open5GS only accepts 3GPP NF types and enum
     service names. The CAF therefore registers as an NWDAF (the closest 3GPP role: consumes NF state, produces
     analytics) without advertising NWDAF services. Every NF must allow NWDAF in its allowedNfTypes
     (open5gs/patches/0003: default.allowed_nf_types). As a plain AF, the NRF correctly hides the AMF/SMF/UDM/UDR/
     AUSF/NSSF from it.
  2. NFStatusSubscribe for each watched NF type. The NRF then calls the CAF back whenever an AMF, SMF, UDM...
     registers, deregisters or changes profile.
  3. On every NF seen (initial discovery via Nnrf_NFDiscovery, then notifications), the CAF actively probes that NF's
     SBI endpoint. It records the key-exchange groups the NF accepts, its certificate algorithms and TLS 1.2
     acceptance, and gives a verdict against policy.
  4. It exposes its own SBI service "nraksha-cas" (same TLS policy):
       GET  /nraksha-cas/v1/crypto-state     per-NF state and verdict
       GET  /nraksha-cas/v1/events           hash-chained audit log (registrations, probes, violations)
       POST /nraksha-cas/v1/nf-status-notify NRF callback (NotificationData)

    python -m raksha_nf.caf --pki pki/out --nrf https://nrf.<domain>:7777 --fqdn raksha.<domain> --ip 127.0.0.30 \
        --groups X25519MLKEM768 --watch AMF,SMF,AUSF,UDM,UDR,PCF,NSSF,BSF

Needs Python >= 3.15 on OpenSSL >= 3.5 (SSLContext.set_groups), h2, httpx[http2].
"""
from __future__ import annotations

import argparse
import json
import signal
import ssl
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from discover.scan import probe_sbi  # noqa: E402
from migration.audit import AuditLog  # noqa: E402
from migration.sbi_token_gate import H2Server  # noqa: E402

SERVICE = "nraksha-cas"


def tls_ctx(pki: Path, name: str, groups: str, server: bool) -> ssl.SSLContext:
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    c.minimum_version = ssl.TLSVersion.TLSv1_3
    c.set_groups(groups)
    c.set_alpn_protocols(["h2"])
    c.load_cert_chain(str(pki / f"{name}.chain.pem"), str(pki / f"{name}.key"))
    c.load_verify_locations(cafile=str(pki / ("root.crt" if server else "ca-bundle.pem")))
    if server:
        c.verify_mode = ssl.CERT_REQUIRED
        c.num_tickets = 0
    return c


class CryptoAssuranceFunction:
    def __init__(self, pki: Path, nrf: str, fqdn: str, ip: str, port: int, groups: str, watch: list, log: Path,
                 nf_type: str = "NWDAF"):
        self.nf_type = nf_type
        self.pki, self.nrf, self.fqdn, self.ip, self.port = pki, nrf.rstrip("/"), fqdn, ip, port
        self.groups, self.watch = groups, watch
        self.policy = set(groups.split(":"))
        self.id = str(uuid.uuid4())
        self.audit = AuditLog(log)
        self.state: dict = {}
        self.lock = threading.Lock()
        self.cli = httpx.Client(http2=True, verify=tls_ctx(pki, "raksha", groups, server=False), timeout=5)
        self.running = True
        self.server = None

    # ---------------------------------------------------------------- NRF interactions (TS 29.510)
    def profile(self) -> dict:
        # no nfServices: "nraksha-cas" is not a 3GPP ServiceName (Open5GS rejects unknown names); clients reach the
        # CAF by its FQDN. A standardised service name would be needed for NRF-based discovery of the CAF itself.
        return {"nfInstanceId": self.id, "nfType": self.nf_type, "nfStatus": "REGISTERED", "heartBeatTimer": 10,
                "fqdn": self.fqdn, "ipv4Addresses": [self.ip]}

    def register(self) -> int:
        r = self.cli.put(f"{self.nrf}/nnrf-nfm/v1/nf-instances/{self.id}", json=self.profile())
        self.audit.log("nrf_register", status=r.status_code, nf_instance_id=self.id)
        return r.status_code

    def heartbeat_loop(self):
        while self.running:
            time.sleep(10)
            try:
                r = self.cli.patch(f"{self.nrf}/nnrf-nfm/v1/nf-instances/{self.id}",
                                   content=json.dumps([{"op": "replace", "path": "/nfStatus", "value": "REGISTERED"}]),
                                   headers={"content-type": "application/json-patch+json"})
                if r.status_code >= 300:
                    self.audit.log("nrf_heartbeat_failed", status=r.status_code)
            except httpx.HTTPError as e:
                self.audit.log("nrf_heartbeat_error", error=str(e)[:200])

    def subscribe(self, nf_type: str) -> int:
        body = {"nfStatusNotificationUri": f"https://{self.fqdn}:{self.port}/{SERVICE}/v1/nf-status-notify",
                "reqNfType": self.nf_type, "reqNfInstanceId": self.id, "subscrCond": {"nfType": nf_type},
                "reqNotifEvents": ["NF_REGISTERED", "NF_DEREGISTERED", "NF_PROFILE_CHANGED"]}
        r = self.cli.post(f"{self.nrf}/nnrf-nfm/v1/subscriptions", json=body)
        self.audit.log("nrf_subscribe", nf_type=nf_type, status=r.status_code)
        return r.status_code

    def discover(self, nf_type: str) -> list:
        r = self.cli.get(f"{self.nrf}/nnrf-disc/v1/nf-instances",
                         params={"target-nf-type": nf_type, "requester-nf-type": self.nf_type})
        if r.status_code != 200:
            self.audit.log("nrf_discovery_failed", nf_type=nf_type, status=r.status_code)
            return []
        return r.json().get("nfInstances", [])

    def deregister(self):
        try:
            r = self.cli.delete(f"{self.nrf}/nnrf-nfm/v1/nf-instances/{self.id}")
            self.audit.log("nrf_deregister", status=r.status_code)
        except httpx.HTTPError:
            pass

    # ---------------------------------------------------------------- verification
    def assess(self, prof: dict, source: str):
        nf_type, nid = prof.get("nfType"), prof.get("nfInstanceId")
        host = prof.get("fqdn") or ""
        ip = (prof.get("ipv4Addresses") or [None])[0]
        for s in prof.get("nfServices", []) or []:
            ep = (s.get("ipEndPoints") or [{}])[0]
            ip, port = ep.get("ipv4Address", ip), ep.get("port", 7777)
            host = s.get("fqdn", host)
            break
        else:
            port = 7777
        if not ip:
            return
        p = probe_sbi(ip, host or ip, self.pki, port, client=("raksha.chain.pem", "raksha.key"))
        accepted = set(p.get("accepted_groups", []))
        if p.get("cleartext_http2"):
            verdict = "violation:cleartext"
        elif not accepted:
            verdict = "unreachable"
        elif accepted - self.policy:
            verdict = "violation:accepts-off-policy-groups"
        elif p.get("tls12_accepted"):
            verdict = "violation:tls1.2"
        else:
            verdict = "compliant"
        rec = {"nfType": nf_type, "nfInstanceId": nid, "endpoint": f"{ip}:{port}", "fqdn": host, "source": source,
               "accepted_groups": sorted(accepted), "tls_version": p.get("tls_version"), "cipher": p.get("cipher"),
               "tls12_accepted": p.get("tls12_accepted"), "verdict": verdict, "checked_at": time.time()}
        with self.lock:
            self.state[nid] = rec
        self.audit.log("nf_crypto_assessed", **{k: v for k, v in rec.items() if k != "checked_at"})
        if verdict.startswith("violation"):
            self.audit.log("policy_violation", nfInstanceId=nid, nfType=nf_type, verdict=verdict)

    # ---------------------------------------------------------------- own SBI service
    def handler(self, headers, body, peer):
        path, method = headers.get(":path", ""), headers.get(":method", "")
        if method == "POST" and path == f"/{SERVICE}/v1/nf-status-notify":
            try:
                n = json.loads(body or b"{}")
            except json.JSONDecodeError:
                return 400, [], b""
            ev = n.get("event")
            self.audit.log("nrf_notification", event=ev, nf_instance_uri=n.get("nfInstanceUri"))
            prof = n.get("nfProfile")
            if ev in ("NF_REGISTERED", "NF_PROFILE_CHANGED") and prof:
                threading.Thread(target=self.assess, args=(prof, f"notify:{ev}"), daemon=True).start()
            elif ev == "NF_DEREGISTERED":
                nid = urlparse(n.get("nfInstanceUri", "")).path.rsplit("/", 1)[-1]
                with self.lock:
                    if nid in self.state:
                        self.state[nid]["verdict"] = "deregistered"
            return 204, [], b""
        if method == "GET" and path == f"/{SERVICE}/v1/crypto-state":
            with self.lock:
                st = list(self.state.values())
            summary = {"policy_groups": sorted(self.policy), "nfs": st,
                       "compliant": sum(1 for x in st if x["verdict"] == "compliant"),
                       "violations": sum(1 for x in st if x["verdict"].startswith("violation"))}
            return 200, [("content-type", "application/json")], json.dumps(summary).encode()
        if method == "GET" and path == f"/{SERVICE}/v1/events":
            return 200, [("content-type", "application/json")], json.dumps(
                {"chain_valid": AuditLog.verify_chain(self.audit.events), "events": self.audit.events[-200:]}).encode()
        return 404, [], b""

    def run(self):
        self.server = H2Server((self.ip, self.port), tls_ctx(self.pki, "raksha", self.groups, server=True), self.handler)
        self.audit.log("caf_start", fqdn=self.fqdn, policy=self.groups, watch=self.watch)
        st = self.register()
        if st not in (200, 201):
            self.audit.log("caf_abort", reason=f"NRF register returned {st}")
            return
        threading.Thread(target=self.heartbeat_loop, daemon=True).start()
        for t in self.watch:
            self.subscribe(t)
            for prof in self.discover(t):
                threading.Thread(target=self.assess, args=(prof, "discovery"), daemon=True).start()
        while self.running:
            time.sleep(0.5)
        self.deregister()
        self.server.stop()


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

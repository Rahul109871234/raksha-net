"""SBI token service + token gate over HTTP/2, TLS 1.3 X25519MLKEM768, mutual ML-DSA certificates.

Roles
  token   Nnrf_AccessToken (TS 29.510): POST /oauth2/token (form: grant_type=client_credentials, nfInstanceId,
          nfType, targetNfType, scope). The requested nfType must match the client certificate's NF identity.
  gate    Resource-side enforcement in front of an unmodified NF (here the Open5GS UDM): every request needs a
          Bearer token that verifies (ML-DSA-65 by the NRF key), has aud = target NF type, a scope covering the
          service in the path, has not expired, and is bound (RFC 8705) to the presented client certificate.
          Valid requests are forwarded to the NF over HTTP/2 + hybrid mTLS; invalid ones get RFC 6750 errors.

    python -m migration.sbi_token_gate selftest --pki pki/out --upstream https://udm.<domain>:7777

Needs Python >= 3.15 on OpenSSL >= 3.5, h2, httpx[http2].
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import ssl
import statistics
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import h2.config
import h2.connection
import h2.events
import httpx
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, mldsa

from .pq_oauth import TokenError, TokenIssuer, cert_cn, verify_token

GROUPS = "X25519MLKEM768"

# Which services each NF type may obtain tokens for (TS 23.501 service consumers; lab subset).
SCOPE_POLICY = {
    "AUSF": {"nudm-ueau"},
    "AMF": {"nausf-auth", "nudm-sdm", "nudm-uecm", "npcf-am-policy-control", "nsmf-pdusession", "nnssf-nsselection"},
    "SMF": {"nudm-sdm", "nudm-uecm", "npcf-smpolicycontrol", "namf-comm"},
    "PCF": {"nudr-dr", "nbsf-management", "nudm-sdm"},
    "UDM": {"nudr-dr"},
}


def _safe(v: str) -> str:
    """Strip characters that could break out of a quoted WWW-Authenticate parameter."""
    return "".join(ch for ch in str(v) if ch.isprintable() and ch not in '"\\\r\n')[:120]


def normalise_path(path: str):
    """Reject dot-segments, encoded dots/slashes and empty segments; the scope is taken from what is forwarded."""
    p = path.split("?", 1)[0]
    low = p.lower()
    if not p.startswith("/") or "//" in p or "%2e" in low or "%2f" in low or "%5c" in low or "\\" in p:
        return None
    if any(seg in (".", "..") for seg in p.split("/")):
        return None
    return path


def server_ctx(pki: Path, name: str) -> ssl.SSLContext:
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.minimum_version = ssl.TLSVersion.TLSv1_3
    c.set_groups(GROUPS)
    c.set_alpn_protocols(["h2"])
    c.load_cert_chain(str(pki / f"{name}.chain.pem"), str(pki / f"{name}.key"))
    c.verify_mode = ssl.CERT_REQUIRED
    c.load_verify_locations(cafile=str(pki / "root.crt"))
    c.load_verify_locations(cafile=str(pki / "issuing.crl"))
    c.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
    c.num_tickets = 0
    return c


def client_ctx(pki: Path, name: str) -> ssl.SSLContext:
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.minimum_version = ssl.TLSVersion.TLSv1_3
    c.set_groups(GROUPS)
    c.set_alpn_protocols(["h2"])
    c.load_verify_locations(cafile=str(pki / "ca-bundle.pem"))
    c.load_cert_chain(str(pki / f"{name}.chain.pem"), str(pki / f"{name}.key"))
    return c


class H2Server:
    """Small HTTP/2-over-mTLS server. Bounded: at most `max_conns` connections, a handshake timeout, an idle timeout,
    a per-request body cap; a handler exception returns 500 instead of killing the connection."""

    def __init__(self, addr, ctx, handler, max_conns=64, handshake_timeout=5.0, idle_timeout=30.0, max_body=1 << 20):
        self.ctx, self.handler = ctx, handler
        self.slots = threading.BoundedSemaphore(max_conns)
        self.hs_to, self.idle_to, self.max_body = handshake_timeout, idle_timeout, max_body
        self.ls = socket.socket(); self.ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ls.bind(addr); self.ls.listen(32)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                raw, _ = self.ls.accept()
            except OSError:
                return
            if not self.slots.acquire(blocking=False):   # full: refuse instead of queuing a thread
                raw.close(); continue
            threading.Thread(target=self._conn, args=(raw,), daemon=True).start()

    def _reply(self, conn, sid, status, hdrs, body):
        conn.send_headers(sid, [(":status", str(status)), *hdrs, ("content-length", str(len(body)))])
        conn.send_data(sid, body, end_stream=True)

    def _conn(self, raw):
        s = None
        try:
            raw.settimeout(self.hs_to)                    # slowloris / idle pre-auth sockets cannot pin a slot
            try:
                s = self.ctx.wrap_socket(raw, server_side=True)
            except (ssl.SSLError, OSError):
                raw.close(); return
            s.settimeout(self.idle_to)
            peer = s.getpeercert(binary_form=True) or b""
            conn = h2.connection.H2Connection(h2.config.H2Configuration(client_side=False, header_encoding="utf-8"))
            conn.initiate_connection(); s.sendall(conn.data_to_send())
            streams = {}
            while True:
                data = s.recv(65535)
                if not data:
                    break
                for ev in conn.receive_data(data):
                    if isinstance(ev, h2.events.RequestReceived):
                        streams[ev.stream_id] = {"h": dict(ev.headers), "b": b""}
                    elif isinstance(ev, h2.events.DataReceived):
                        st = streams.get(ev.stream_id)
                        conn.acknowledge_received_data(len(ev.data), ev.stream_id)
                        if st is not None:
                            st["b"] += ev.data
                            if len(st["b"]) > self.max_body:
                                streams.pop(ev.stream_id)
                                self._reply(conn, ev.stream_id, 413, [], b"")
                    elif isinstance(ev, h2.events.StreamEnded):
                        req = streams.pop(ev.stream_id, None)
                        if req is None:
                            continue
                        try:
                            status, hdrs, body = self.handler(req["h"], req["b"], peer)
                        except Exception:  # noqa: BLE001  a bad request must not kill the connection
                            status, hdrs, body = 500, [], b""
                        self._reply(conn, ev.stream_id, status, hdrs, body)
                s.sendall(conn.data_to_send())
        except (OSError, ssl.SSLError, h2.exceptions.ProtocolError):
            pass
        finally:
            try:
                (s or raw).close()
            except OSError:
                pass
            self.slots.release()

    def stop(self):
        self.ls.close()


def token_handler(issuer: TokenIssuer):
    def h(headers, body, peer):
        if headers.get(":path") != "/oauth2/token" or headers.get(":method") != "POST":
            return 404, [], b""
        f = {k: v[0] for k, v in urllib.parse.parse_qs(body.decode()).items()}
        if f.get("grant_type") != "client_credentials":
            return 400, [("content-type", "application/json")], b'{"error":"unsupported_grant_type"}'
        # the NF may only ask for tokens in its own name: nfType must match its certificate (e.g. ausf.5gc...)
        nf_type = f.get("nfType", "")
        if not peer or cert_cn(peer).split(".")[0] != nf_type.lower():
            return 400, [("content-type", "application/json")], b'{"error":"unauthorized_client"}'
        # and only for services its NF type is allowed to consume, on the NF type that offers them
        scopes = set(f.get("scope", "").split())
        target = f.get("targetNfType", "")
        if not scopes or not scopes <= SCOPE_POLICY.get(nf_type, set()) or \
                any(sc.split("-")[0][1:].upper() != target for sc in scopes):
            return 400, [("content-type", "application/json")], b'{"error":"invalid_scope"}'
        # sub is bound to the certificate identity; nfInstanceId is recorded but not trusted on its own
        tok = issuer.issue(f"{nf_type}:{f.get('nfInstanceId', '')}", target, " ".join(sorted(scopes)), peer)
        rsp = {"access_token": tok, "token_type": "Bearer", "expires_in": issuer.ttl_s, "scope": f.get("scope", "")}
        return 200, [("content-type", "application/json")], json.dumps(rsp).encode()
    return h


def gate_handler(nrf_pub, target_nf_type: str, upstream: str, up_client: httpx.Client, stats: dict):
    def h(headers, body, peer):
        auth = headers.get("authorization", "")
        path = normalise_path(headers.get(":path", "/"))
        if path is None:                                  # no '..' games: scope must be what we forward
            stats["rejected"] += 1
            return 400, [], b'{"cause":"INVALID_PATH"}'
        scope = path.lstrip("/").split("/")[0]          # e.g. nudm-ueau
        if not auth.startswith("Bearer "):
            stats["rejected"] += 1
            return 401, [("www-authenticate", 'Bearer error="invalid_request"')], b""
        t0 = time.perf_counter()
        try:
            verify_token(auth[7:], nrf_pub, target_nf_type, scope, peer)
        except TokenError as e:
            stats["rejected"] += 1
            status = 403 if e.code == "insufficient_scope" else 401
            return status, [("www-authenticate", f'Bearer error="{e.code}", error_description="{_safe(e.detail)}"')], b""
        stats["verify_ms"].append((time.perf_counter() - t0) * 1000)
        r = up_client.request(headers.get(":method", "GET"), upstream + path, content=body,
                              headers={k: v for k, v in headers.items() if not k.startswith(":") and k != "authorization"})
        stats["forwarded"] += 1
        return r.status_code, [("content-type", r.headers.get("content-type", "application/json"))], r.content
    return h


def issue_consumer_tokens(pki: Path, out_dir: Path, consumers: dict[str, str], nrf_ip: str = "127.0.0.10",
                          nrf_port: int = 7778, nrf_host: str | None = None, ttl_s: int = 300) -> dict[str, str]:
    """Mint sender-constrained ML-DSA-65 UDM access tokens via the live /oauth2/token service for Open5GS NFs."""
    out_dir.mkdir(parents=True, exist_ok=True)
    issuer = TokenIssuer.from_files(str(pki / "nrf.seed.key"), str(pki / "nrf.crt"), "nrf-instance-0001", ttl_s=ttl_s)
    tok_srv = H2Server((nrf_ip, nrf_port), server_ctx(pki, "nrf"), token_handler(issuer))
    written: dict[str, str] = {}
    connect_host = nrf_host or nrf_ip
    try:
        time.sleep(0.2)
        tok_url = f"https://{connect_host}:{nrf_port}/oauth2/token"
        for nf, scope in consumers.items():
            cli = httpx.Client(http2=True, verify=client_ctx(pki, nf), timeout=5)
            try:
                r = cli.post(tok_url, data={
                    "grant_type": "client_credentials",
                    "nfInstanceId": f"{nf}-instance-0001",
                    "nfType": nf.upper(),
                    "targetNfType": "UDM",
                    "scope": scope,
                })
                r.raise_for_status()
                tok = r.json()["access_token"]
            finally:
                cli.close()
            p = out_dir / f"oauth2-{nf}.token"
            tmp = out_dir / f".oauth2-{nf}.token.{os.getpid()}.tmp"
            tmp.write_text(tok + "\n")
            tmp.chmod(0o600)
            os.replace(tmp, p)
            written[nf] = tok
    finally:
        tok_srv.stop()
    return written


def selftest(pki: Path, upstream: str, n_latency: int = 30, native: bool = False) -> dict:
    nrf_cert = x509.load_pem_x509_certificate((pki / "nrf.crt").read_bytes())
    issuer = TokenIssuer.from_files(str(pki / "nrf.seed.key"), str(pki / "nrf.crt"), "nrf-instance-0001")
    stats = {"forwarded": 0, "rejected": 0, "verify_ms": []}
    up = httpx.Client(http2=True, verify=client_ctx(pki, "scp"), timeout=5) if not native else None
    tok_srv = H2Server(("127.0.0.10", 7778), server_ctx(pki, "nrf"), token_handler(issuer))
    gate = None if native else H2Server(
        ("127.0.0.200", 7779), server_ctx(pki, "scp"),
        gate_handler(nrf_cert.public_key(), "UDM", upstream, up, stats),
    )
    time.sleep(0.3)
    ausf = httpx.Client(http2=True, verify=client_ctx(pki, "ausf"), timeout=5)
    other = httpx.Client(http2=True, verify=client_ctx(pki, "udm"), timeout=5)   # a different NF (stolen-token case)
    tok_url = "https://127.0.0.10:7778/oauth2/token"
    target_url = upstream.rstrip("/") if native else "https://127.0.0.200:7779"
    form = {"grant_type": "client_credentials", "nfInstanceId": "ausf-instance-0001", "nfType": "AUSF",
            "targetNfType": "UDM", "scope": "nudm-ueau"}
    path = "/nudm-ueau/v1/suci-0-001-01-0000-0-0-0000000001/security-information/generate-auth-data"
    body = json.dumps({"servingNetworkName": "5G:mnc001.mcc001.3gppnetwork.org",
                       "ausfInstanceId": "00000000-0000-4000-8000-000000000001"})
    jh = {"content-type": "application/json"}
    R = {"cases": {}, "native": native, "enforcement": "open5gs-udmd-c" if native else "python-gate-proxy"}

    def case(name, client, token, expect, p=path):
        h = dict(jh)
        if token:
            h["authorization"] = f"Bearer {token}"
        # send the request target verbatim (httpx would otherwise normalise '..' before the server sees it)
        r = client.post(target_url + path, content=body, headers=h, extensions={"target": p.encode()})
        R["cases"][name] = {"status": r.status_code, "expected": expect, "pass": r.status_code == expect,
                            "www_authenticate": r.headers.get("www-authenticate")}

    r = ausf.post(tok_url, data=form)
    tok = r.json()["access_token"]
    R["token_endpoint_status"] = r.status_code
    R["token_bytes"] = len(tok)
    r_bad = ausf.post(tok_url, data=dict(form, nfType="AMF"))      # AUSF asking for an AMF token
    R["cases"]["token_for_foreign_nf_type_refused"] = {"status": r_bad.status_code, "expected": 400,
                                                       "pass": r_bad.status_code == 400}
    case("no_token", ausf, None, 401)
    case("valid_token_forwarded_to_udm", ausf, tok, 200)
    over = ausf.post(tok_url, data=dict(form, scope="nudm-sdm"))         # AUSF may not consume nudm-sdm
    R["cases"]["token_for_disallowed_scope_refused"] = {"status": over.status_code, "expected": 400,
                                                        "pass": over.status_code == 400}
    mism = ausf.post(tok_url, data=dict(form, targetNfType="AMF"))      # scope/target mismatch
    R["cases"]["token_scope_target_mismatch_refused"] = {"status": mism.status_code, "expected": 400,
                                                         "pass": mism.status_code == 400}
    case("wrong_scope_on_path", ausf, tok, 403, p=path.replace("nudm-ueau", "nudm-sdm", 1))
    case("path_traversal_to_other_service", ausf, tok, 400,
         p="/nudm-ueau/../nudm-sdm/v2/imsi-001010000000001/am-data")
    case("encoded_traversal", ausf, tok, 400, p="/nudm-ueau/%2e%2e/nudm-sdm/v2/imsi-001010000000001/am-data")
    amf_aud = issuer.issue("AUSF:x", "AMF", "nudm-ueau", x509.load_pem_x509_certificate(
        (pki / "ausf.crt").read_bytes()).public_bytes(serialization.Encoding.DER))
    case("wrong_audience", ausf, amf_aud, 401)
    peer_der = x509.load_pem_x509_certificate((pki / "ausf.crt").read_bytes()).public_bytes(serialization.Encoding.DER)
    case("expired", ausf, issuer.issue("ausf-instance-0001", "UDM", "nudm-ueau", peer_der, now=time.time() - 3600), 401)
    h64, p64, s64 = tok.split(".")
    import base64
    claims = json.loads(base64.urlsafe_b64decode(p64 + "=" * (-len(p64) % 4)))
    claims["scope"] = "nudm-ueau nudm-sdm nudm-uecm"
    forged_p = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    case("tampered_claims", ausf, f"{h64}.{forged_p}.{s64}", 401)
    rogue = TokenIssuer(mldsa.MLDSA65PrivateKey.generate(), "rogue-nrf")
    case("signed_by_rogue_mldsa_key", ausf, rogue.issue("ausf-instance-0001", "UDM", "nudm-ueau", peer_der), 401)
    es = TokenIssuer(ec.generate_private_key(ec.SECP256R1()), "nrf-es256")
    case("alg_confusion_es256", ausf, es.issue("ausf-instance-0001", "UDM", "nudm-ueau", peer_der), 401)
    case("stolen_token_other_client_cert", other, tok, 401)

    # sizes and timing
    es_tok = es.issue("ausf-instance-0001", "UDM", "nudm-ueau", peer_der)
    t_sign = []
    for _ in range(50):
        t0 = time.perf_counter(); issuer.issue("ausf-instance-0001", "UDM", "nudm-ueau", peer_der)
        t_sign.append((time.perf_counter() - t0) * 1000)
    direct = httpx.Client(http2=True, verify=client_ctx(pki, "ausf"), timeout=5)
    lat_direct, lat_gate = [], []
    if native:
        R["direct_unauthenticated_status"] = direct.post(upstream + path, content=body, headers=jh).status_code
        for _ in range(n_latency):
            t0 = time.perf_counter()
            r_nat = ausf.post(target_url + path, content=body, headers=dict(jh, authorization=f"Bearer {tok}"))
            if r_nat.status_code != 200:
                raise RuntimeError(f"native C UDM latency probe failed: {r_nat.status_code}")
            lat_gate.append((time.perf_counter() - t0) * 1000)
    else:
        for _ in range(n_latency):
            t0 = time.perf_counter(); direct.post(upstream + path, content=body, headers=jh); lat_direct.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter(); ausf.post(target_url + path, content=body, headers=dict(jh, authorization=f"Bearer {tok}"))
            lat_gate.append((time.perf_counter() - t0) * 1000)
    med = lambda xs: round(statistics.median(xs), 3) if xs else None  # noqa: E731
    R["sizes_bytes"] = {"ML-DSA-65_token": len(tok), "ES256_token": len(es_tok)}
    R["timing_ms"] = {"mldsa_issue_median": med(t_sign), "mldsa_verify_median": med(stats["verify_ms"]),
                      "udm_request_direct_median": med(lat_direct),
                      "udm_request_via_gate_median": med(lat_gate) if not native else None,
                      "udm_request_native_oauth2_median": med(lat_gate) if native else None}
    R["gate_stats"] = {"forwarded": stats["forwarded"], "rejected": stats["rejected"]} if not native else None
    R["all_passed"] = all(c["pass"] for c in R["cases"].values()) and R["token_endpoint_status"] == 200 and (
        (not native) or R.get("direct_unauthenticated_status") == 401
    )
    for c in (ausf, other, direct, up):
        if c is not None:
            c.close()
    tok_srv.stop()
    if gate is not None:
        gate.stop()
    return R


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["selftest", "provision"])
    ap.add_argument("--pki", default="pki/out")
    ap.add_argument("--upstream")
    ap.add_argument("--out")
    ap.add_argument("--native", action="store_true")
    ap.add_argument("--nrf-ip", default="127.0.0.10")
    ap.add_argument("--nrf-host")
    ap.add_argument("--ttl", type=int, default=300)
    ap.add_argument("--out-dir")
    a = ap.parse_args()
    if a.cmd == "provision":
        if not a.out_dir:
            ap.error("provision requires --out-dir")
        tokens = issue_consumer_tokens(
            Path(a.pki),
            Path(a.out_dir),
            {
                "ausf": "nudm-ueau",
                "amf": "nudm-sdm nudm-uecm",
                "smf": "nudm-sdm nudm-uecm",
                "pcf": "nudm-sdm",
            },
            nrf_ip=a.nrf_ip,
            nrf_host=a.nrf_host,
            ttl_s=a.ttl,
        )
        print(json.dumps({"issued_for": sorted(tokens), "ttl_s": a.ttl}))
        sys.exit(0)
    if not a.upstream:
        ap.error("selftest requires --upstream")
    R = selftest(Path(a.pki), a.upstream, native=a.native)
    if a.out:
        Path(a.out).write_text(json.dumps(R, indent=2))
    print(json.dumps(R))

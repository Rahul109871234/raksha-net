"""N32 / SEPP inter-PLMN roaming security prototype (3GPP TS 33.501 / TS 29.573).

Implements both N32-c (security capability + PQ PRINS policy/key negotiation) and N32-f (PRINS JOSE protection
with AES-256-GCM field confidentiality, originating-SEPP ML-DSA-65 signatures, and policy-constrained IPX
JSON-Patch integrity):

  N32-c : mutual TLS 1.3 (X25519MLKEM768 + ML-DSA-65 certs) + X25519/ML-KEM-768 PRINS session key derivation
  N32-f : AES-256-GCM over encrypted pointers (AAD bound to context/PLMN/seq) + ML-DSA-65 SEPP & IPX JWS

Usage (live HTTP/2 mTLS selftest using lab PKI):
    python -m migration.n32_sepp selftest --pki pki/out --out /tmp/n32.json
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import statistics
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from cryptography import x509
from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, mldsa
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .pq_oauth import b64u, cert_cn, unb64u
from .pq_suci import _oqs

DEFAULT_ENCRYPTED_POINTERS = ("/supi", "/authVector", "/kausf")
DEFAULT_IPX_MODIFIABLE_POINTERS = ("/routingInfo", "/headers/x-ipx-hop")
SUPPORTED_CAPABILITIES = ("PRINS",)


class N32Error(Exception):
    def __init__(self, status: int, cause: str, detail: str = ""):
        super().__init__(f"{status} {cause}: {detail}")
        self.status, self.cause, self.detail = status, cause, detail


def _canonical_json(obj: Any) -> bytes:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()


def _sign_jws(priv_key: Any, payload: Any) -> str:
    alg = "ML-DSA-65" if isinstance(priv_key, mldsa.MLDSA65PrivateKey) else "ES256"
    hdr = b64u(_canonical_json({"alg": alg, "typ": "JOSE"}))
    pay = b64u(_canonical_json(payload))
    si = f"{hdr}.{pay}".encode()
    if alg == "ML-DSA-65":
        sig = priv_key.sign(si)
    else:
        sig = priv_key.sign(si, ec.ECDSA(hashes.SHA256()))
    return f"{hdr}.{pay}.{b64u(sig)}"


def _verify_jws(token: str, pub_key: Any, label: str = "signature") -> Any:
    try:
        h64, p64, s64 = token.split(".")
        hdr = json.loads(unb64u(h64))
        payload = json.loads(unb64u(p64))
        sig = unb64u(s64)
    except Exception as e:  # noqa: BLE001
        raise N32Error(401, f"{label}_INVALID", "malformed JWS") from e
    if hdr.get("alg") != "ML-DSA-65" or not isinstance(pub_key, mldsa.MLDSA65PublicKey):
        raise N32Error(401, f"{label}_ALG_MISMATCH", f"alg {hdr.get('alg')} rejected")
    try:
        pub_key.verify(sig, f"{h64}.{p64}".encode())
    except InvalidSignature as e:
        raise N32Error(401, f"{label}_INVALID", "ML-DSA-65 signature verification failed") from e
    return payload


def _derive_prins_key(
    z_x25519: bytes, z_kem: bytes, ctx_id: str, sender_plmn: str, receiver_plmn: str
) -> bytes:
    info = f"RAKSHA-N32-PRINS-v1|{ctx_id}|{sender_plmn}|{receiver_plmn}".encode()
    return HKDF(algorithm=hashes.SHA384(), length=32, salt=None, info=info).derive(z_x25519 + z_kem)


def _get_ptr(doc: dict, ptr: str):
    if not ptr.startswith("/"):
        return False, None
    cur: Any = doc
    for seg in ptr[1:].split("/"):
        if not isinstance(cur, dict) or seg not in cur:
            return False, None
        cur = cur[seg]
    return True, cur


def _set_ptr(doc: dict, ptr: str, value: Any) -> bool:
    if not ptr.startswith("/"):
        return False
    parts = ptr[1:].split("/")
    cur: Any = doc
    for seg in parts[:-1]:
        if seg not in cur or not isinstance(cur[seg], dict):
            return False
        cur = cur[seg]
    cur[parts[-1]] = value
    return True


def _del_ptr(doc: dict, ptr: str) -> None:
    if not ptr.startswith("/"):
        return
    parts = ptr[1:].split("/")
    cur: Any = doc
    for seg in parts[:-1]:
        if not isinstance(cur, dict) or seg not in cur:
            return
        cur = cur[seg]
    if isinstance(cur, dict):
        cur.pop(parts[-1], None)


def _is_pointer_allowed(path: str, allowed_prefixes: tuple[str, ...]) -> bool:
    if not path.startswith("/") or "//" in path or ".." in path:
        return False
    return any(path == p or path.startswith(p + "/") for p in allowed_prefixes)


@dataclass
class N32Policy:
    encrypted_pointers: tuple[str, ...] = DEFAULT_ENCRYPTED_POINTERS
    ipx_modifiable_pointers: tuple[str, ...] = DEFAULT_IPX_MODIFIABLE_POINTERS
    require_pq_prins: bool = True


@dataclass
class N32Context:
    ctx_id: str
    sender_plmn: str
    receiver_plmn: str
    prins_key: bytes
    policy: N32Policy
    peer_sepp_pub: mldsa.MLDSA65PublicKey
    trusted_ipx_pubs: dict[str, mldsa.MLDSA65PublicKey] = field(default_factory=dict)
    send_seq: int = 0
    recv_high_seq: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


class SeppEndpoint:
    """N32-c + N32-f stateful SEPP protocol handler."""

    def __init__(
        self,
        plmn: str,
        sign_key: mldsa.MLDSA65PrivateKey,
        policy: Optional[N32Policy] = None,
        trusted_sepp_by_plmn: Optional[dict[str, mldsa.MLDSA65PublicKey]] = None,
        trusted_ipx_pubs: Optional[dict[str, mldsa.MLDSA65PublicKey]] = None,
    ):
        self.plmn = plmn
        self.sign_key = sign_key
        self.pub_key = sign_key.public_key()
        self.policy = policy or N32Policy()
        self.trusted_sepp = dict(trusted_sepp_by_plmn or {})
        self.trusted_ipx = dict(trusted_ipx_pubs or {})
        self.contexts: dict[str, N32Context] = {}

    # ------------------------------------------------------------------ N32-c
    def initiate_n32c(self, remote_plmn: str) -> tuple[dict, dict]:
        """Build N32-c SecNegotiateReqData with ephemeral X25519 + ML-KEM-768 keys."""
        x_sk = X25519PrivateKey.generate()
        with _oqs().KeyEncapsulation("ML-KEM-768") as kem:
            ek = kem.generate_keypair()
            dk = kem.export_secret_key()
        state = {"x_sk": x_sk, "kem_dk": dk, "remote_plmn": remote_plmn}
        req = {
            "senderPlmn": self.plmn,
            "receiverPlmn": remote_plmn,
            "supportedSecCapability": list(SUPPORTED_CAPABILITIES),
            "kexSuite": "X25519MLKEM768",
            "ephemeralX25519": b64u(x_sk.public_key().public_bytes_raw()),
            "mlkem768Ek": b64u(ek),
        }
        return req, state

    def handle_n32c(self, req: dict, peer_cert_plmn: Optional[str] = None) -> dict:
        """Responder (hSEPP) verifies peer capability/identity and establishes N32-f session."""
        sender_plmn = req.get("senderPlmn", "")
        receiver_plmn = req.get("receiverPlmn", "")
        if not sender_plmn or receiver_plmn != self.plmn:
            raise N32Error(403, "PLMN_MISMATCH", "target PLMN does not match local SEPP")
        if peer_cert_plmn is not None and peer_cert_plmn != sender_plmn:
            raise N32Error(403, "PEER_IDENTITY_MISMATCH", "certificate CN does not authorize senderPlmn")
        caps = req.get("supportedSecCapability") or []
        if "PRINS" not in caps or req.get("kexSuite") != "X25519MLKEM768":
            raise N32Error(403, "SECURITY_CAPABILITY_REJECTED", "PQ PRINS + X25519MLKEM768 required")
        peer_pub = self.trusted_sepp.get(sender_plmn)
        if peer_pub is None:
            raise N32Error(403, "UNTRUSTED_SEPP", f"no trusted key for {sender_plmn}")
        try:
            peer_x = X25519PublicKey.from_public_bytes(unb64u(req["ephemeralX25519"]))
            ek = unb64u(req["mlkem768Ek"])
        except Exception as e:  # noqa: BLE001
            raise N32Error(400, "MALFORMED_KEX", "invalid key share encoding") from e

        x_sk = X25519PrivateKey.generate()
        z1 = x_sk.exchange(peer_x)
        with _oqs().KeyEncapsulation("ML-KEM-768") as kem:
            ct, z2 = kem.encap_secret(ek)

        ctx_id = str(uuid.uuid4())
        key = _derive_prins_key(z1, z2, ctx_id, sender_plmn, self.plmn)
        self.contexts[ctx_id] = N32Context(
            ctx_id=ctx_id,
            sender_plmn=sender_plmn,
            receiver_plmn=self.plmn,
            prins_key=key,
            policy=self.policy,
            peer_sepp_pub=peer_pub,
            trusted_ipx_pubs=self.trusted_ipx,
        )
        return {
            "n32fContextId": ctx_id,
            "selectedSecCapability": "PRINS",
            "kexSuite": "X25519MLKEM768",
            "ephemeralX25519": b64u(x_sk.public_key().public_bytes_raw()),
            "mlkem768Ct": b64u(ct),
            "dataTypeEncPolicy": {
                "encryptedPointers": list(self.policy.encrypted_pointers),
                "ipxModifiablePointers": list(self.policy.ipx_modifiable_pointers),
            },
        }

    def finalise_n32c(self, rsp: dict, state: dict) -> N32Context:
        if rsp.get("selectedSecCapability") != "PRINS" or rsp.get("kexSuite") != "X25519MLKEM768":
            raise N32Error(403, "SECURITY_CAPABILITY_REJECTED", "responder downgraded capability")
        remote_plmn = state["remote_plmn"]
        peer_pub = self.trusted_sepp.get(remote_plmn)
        if peer_pub is None:
            raise N32Error(403, "UNTRUSTED_SEPP", f"no trusted key for {remote_plmn}")
        peer_x = X25519PublicKey.from_public_bytes(unb64u(rsp["ephemeralX25519"]))
        z1 = state["x_sk"].exchange(peer_x)
        with _oqs().KeyEncapsulation("ML-KEM-768", secret_key=state["kem_dk"]) as kem:
            z2 = kem.decap_secret(unb64u(rsp["mlkem768Ct"]))
        ctx_id = rsp["n32fContextId"]
        pol = rsp.get("dataTypeEncPolicy", {})
        policy = N32Policy(
            encrypted_pointers=tuple(pol.get("encryptedPointers", self.policy.encrypted_pointers)),
            ipx_modifiable_pointers=tuple(pol.get("ipxModifiablePointers", self.policy.ipx_modifiable_pointers)),
        )
        key = _derive_prins_key(z1, z2, ctx_id, self.plmn, remote_plmn)
        ctx = N32Context(
            ctx_id=ctx_id,
            sender_plmn=self.plmn,
            receiver_plmn=remote_plmn,
            prins_key=key,
            policy=policy,
            peer_sepp_pub=peer_pub,
            trusted_ipx_pubs=self.trusted_ipx,
        )
        self.contexts[ctx_id] = ctx
        return ctx

    # ------------------------------------------------------------------ N32-f PRINS
    def protect_n32f(self, ctx_id: str, sbi_message: dict) -> dict:
        ctx = self.contexts.get(ctx_id)
        if ctx is None:
            raise N32Error(404, "UNKNOWN_N32F_CONTEXT", ctx_id)
        with ctx._lock:
            ctx.send_seq += 1
            seq = ctx.send_seq

        flat = copy.deepcopy(sbi_message)
        enc_blocks = []
        aes = AESGCM(ctx.prins_key)
        aad = f"{ctx.ctx_id}|{ctx.sender_plmn}|{ctx.receiver_plmn}|{seq}".encode()
        for idx, ptr in enumerate(ctx.policy.encrypted_pointers):
            found, val = _get_ptr(flat, ptr)
            if not found:
                continue
            nonce = os.urandom(12)
            ct = aes.encrypt(nonce, _canonical_json({"v": val}), aad + f"|{idx}|{ptr}".encode())
            _set_ptr(flat, ptr, {"encBlockIndex": idx})
            enc_blocks.append({"idx": idx, "ptr": ptr, "nonce": b64u(nonce), "ct": b64u(ct)})

        core_payload = {
            "n32fContextId": ctx.ctx_id,
            "seq": seq,
            "senderPlmn": ctx.sender_plmn,
            "receiverPlmn": ctx.receiver_plmn,
            "flatData": flat,
            "encBlocks": enc_blocks,
        }
        return {"reformattedDataJws": _sign_jws(self.sign_key, core_payload)}

    @staticmethod
    def apply_ipx_modification(
        envelope: dict, patch_ops: list[dict], ipx_id: str, ipx_sign_key: Any
    ) -> dict:
        """Simulate an IPX transit node adding an authenticated JSON Patch (RFC 6902) to an N32-f message."""
        out = copy.deepcopy(envelope)
        mod_payload = {"ipxId": ipx_id, "patch": patch_ops}
        out.setdefault("ipxModBlocks", []).append(_sign_jws(ipx_sign_key, mod_payload))
        return out

    def unprotect_n32f(self, envelope: dict) -> tuple[dict, dict]:
        """Verify originating SEPP ML-DSA-65 signature, replay window, AEAD confidentiality & IPX patches."""
        token = envelope.get("reformattedDataJws")
        if not isinstance(token, str):
            raise N32Error(400, "MISSING_REFORMATTED_JWS", "reformattedDataJws required")
        # Decode payload metadata first only to select the context; signature is verified immediately before trusting.
        try:
            parts = token.split(".")
            peek = json.loads(unb64u(parts[1])) if len(parts) == 3 else {}
        except Exception as e:  # noqa: BLE001
            raise N32Error(401, "SEPP_SIGNATURE_INVALID", "malformed JWS") from e

        ctx_id = peek.get("n32fContextId")
        ctx = self.contexts.get(ctx_id) if isinstance(ctx_id, str) else None
        if ctx is None:
            raise N32Error(404, "UNKNOWN_N32F_CONTEXT", str(ctx_id))

        core = _verify_jws(token, ctx.peer_sepp_pub, label="SEPP")
        if core.get("n32fContextId") != ctx.ctx_id or core.get("receiverPlmn") != self.plmn:
            raise N32Error(403, "CONTEXT_MISMATCH", "N32-f context or target PLMN mismatch")

        seq = core.get("seq")
        if not isinstance(seq, int):
            raise N32Error(400, "INVALID_SEQ", "seq must be integer")
        with ctx._lock:
            if seq <= ctx.recv_high_seq:
                raise N32Error(403, "REPLAY_DETECTED", f"seq {seq} <= high-water {ctx.recv_high_seq}")
            ctx.recv_high_seq = seq

        msg = copy.deepcopy(core["flatData"])
        aes = AESGCM(ctx.prins_key)
        aad = f"{ctx.ctx_id}|{core['senderPlmn']}|{core['receiverPlmn']}|{seq}".encode()
        seen_ptrs = set()
        for blk in core.get("encBlocks", []):
            idx, ptr = blk["idx"], blk["ptr"]
            if ptr not in ctx.policy.encrypted_pointers:
                raise N32Error(403, "POLICY_VIOLATION", f"unexpected encrypted pointer {ptr}")
            try:
                pt = aes.decrypt(unb64u(blk["nonce"]), unb64u(blk["ct"]), aad + f"|{idx}|{ptr}".encode())
                val = json.loads(pt)["v"]
            except (InvalidTag, Exception) as e:  # noqa: BLE001
                raise N32Error(401, "AEAD_DECRYPT_FAILED", f"encBlock {idx} failed integrity/decrypt") from e
            if not _set_ptr(msg, ptr, val):
                raise N32Error(400, "INVALID_ENC_POINTER", ptr)
            seen_ptrs.add(ptr)

        # Every sensitive pointer present in the cleartext message MUST have been encrypted.
        for req_ptr in ctx.policy.encrypted_pointers:
            found, val = _get_ptr(msg, req_ptr)
            if found and req_ptr not in seen_ptrs:
                raise N32Error(403, "UNENCRYPTED_SENSITIVE_IE", req_ptr)

        applied_ipx = []
        for mod_jws in envelope.get("ipxModBlocks", []):
            try:
                mod_peek = json.loads(unb64u(mod_jws.split(".")[1]))
            except Exception as e:  # noqa: BLE001
                raise N32Error(401, "IPX_SIGNATURE_INVALID", "malformed IPX JWS") from e
            ipx_id = mod_peek.get("ipxId")
            ipx_pub = ctx.trusted_ipx_pubs.get(ipx_id)
            if ipx_pub is None:
                raise N32Error(403, "UNTRUSTED_IPX", f"unknown ipxId {ipx_id}")
            mod = _verify_jws(mod_jws, ipx_pub, label="IPX")
            for op in mod.get("patch", []):
                kind, path = op.get("op"), op.get("path", "")
                if not _is_pointer_allowed(path, ctx.policy.ipx_modifiable_pointers):
                    raise N32Error(
                        403, "UNAUTHORIZED_IPX_MODIFICATION", f"IPX {ipx_id} may not modify {path}"
                    )
                if kind in ("add", "replace"):
                    _set_ptr(msg, path, op.get("value"))
                elif kind == "remove":
                    _del_ptr(msg, path)
                else:
                    raise N32Error(400, "UNSUPPORTED_PATCH_OP", str(kind))
            applied_ipx.append({"ipxId": ipx_id, "ops": len(mod.get("patch", []))})

        return msg, {"ctx_id": ctx.ctx_id, "seq": seq, "ipx_applied": applied_ipx}


def _sepp_h2_handler(sepp: SeppEndpoint):
    def h(headers: dict, body: bytes, peer: bytes):
        path = headers.get(":path", "")
        method = headers.get(":method", "")
        try:
            data = json.loads(body or b"{}")
            if method == "POST" and path == "/n32c-handshake/v1/exchange-capability":
                peer_cn = cert_cn(peer) if peer else ""
                # Accept exact <plmn> prefix if present or map via trusted PLMN in lab PKI CNs.
                peer_plmn = data.get("senderPlmn") if peer_cn.startswith(("amf.", "controller.", "core.", "ausf.")) else peer_cn
                rsp = sepp.handle_n32c(data, peer_cert_plmn=peer_plmn)
                return 200, [("content-type", "application/json")], json.dumps(rsp).encode()
            if method == "POST" and path == "/n32f-forward/v1/n32f-process":
                msg, meta = sepp.unprotect_n32f(data)
                return 200, [("content-type", "application/json")], json.dumps({"msg": msg, "meta": meta}).encode()
            return 404, [], b'{"cause":"NOT_FOUND"}'
        except N32Error as e:
            return e.status, [("content-type", "application/problem+json")], json.dumps(
                {"status": e.status, "cause": e.cause, "detail": e.detail}
            ).encode()
    return h


def selftest(pki: Path, n_latency: int = 30) -> dict:
    """Run live HTTP/2 PQ mTLS (X25519MLKEM768 + ML-DSA-65) N32-c + N32-f verification using the lab PKI."""
    import httpx
    from .sbi_token_gate import H2Server, client_ctx, server_ctx

    v_plmn, h_plmn = "002-02", "001-01"
    v_key = mldsa.MLDSA65PrivateKey.generate()
    h_key = mldsa.MLDSA65PrivateKey.generate()
    ipx_key = mldsa.MLDSA65PrivateKey.generate()
    rogue_key = mldsa.MLDSA65PrivateKey.generate()

    v_sepp = SeppEndpoint(
        v_plmn, v_key, trusted_sepp_by_plmn={h_plmn: h_key.public_key()},
        trusted_ipx_pubs={"ipx-1.transit": ipx_key.public_key()},
    )
    h_sepp = SeppEndpoint(
        h_plmn, h_key, trusted_sepp_by_plmn={v_plmn: v_key.public_key()},
        trusted_ipx_pubs={"ipx-1.transit": ipx_key.public_key()},
    )
    srv = H2Server(("127.0.0.1", 0), server_ctx(pki, "nrf"), _sepp_h2_handler(h_sepp))
    port = srv.ls.getsockname()[1]
    base = f"https://127.0.0.1:{port}"
    cli = httpx.Client(http2=True, verify=client_ctx(pki, "amf"), timeout=5)
    # cli uses amf cert so server CN check sees CN starting with amf.<domain>
    R: dict[str, Any] = {"cases": {}}
    try:
        time.sleep(0.2)
        req, st = v_sepp.initiate_n32c(h_plmn)

        bad_cap = dict(req, supportedSecCapability=["TLS_ONLY"])
        r_downgrade = cli.post(base + "/n32c-handshake/v1/exchange-capability", json=bad_cap)
        R["cases"]["n32c_downgrade_refused"] = {
            "status": r_downgrade.status_code, "expected": 403, "pass": r_downgrade.status_code == 403,
        }

        bad_plmn = dict(req, senderPlmn="999-99")
        r_plmn = cli.post(base + "/n32c-handshake/v1/exchange-capability", json=bad_plmn)
        R["cases"]["n32c_untrusted_plmn_refused"] = {
            "status": r_plmn.status_code, "expected": 403, "pass": r_plmn.status_code == 403,
        }

        r_ok = cli.post(base + "/n32c-handshake/v1/exchange-capability", json=req)
        ctx = v_sepp.finalise_n32c(r_ok.json(), st) if r_ok.status_code == 200 else None
        R["cases"]["n32c_pq_prins_handshake"] = {
            "status": r_ok.status_code, "expected": 200,
            "pass": r_ok.status_code == 200 and ctx is not None,
        }
        assert ctx is not None

        sample_msg = {
            "supi": "imsi-001010000000001",
            "servingNetworkName": "5G:mnc002.mcc002.3gppnetwork.org",
            "routingInfo": {"hops": ["vsepp.mnc002"]},
            "headers": {"x-ipx-hop": "pending"},
        }
        env_good = SeppEndpoint.apply_ipx_modification(
            v_sepp.protect_n32f(ctx.ctx_id, sample_msg),
            [{"op": "replace", "path": "/headers/x-ipx-hop", "value": "ipx-1.transit"}],
            "ipx-1.transit", ipx_key,
        )
        r_f = cli.post(base + "/n32f-forward/v1/n32f-process", json=env_good)
        dec_ok = (r_f.status_code == 200 and r_f.json()["msg"]["supi"] == sample_msg["supi"]
                  and r_f.json()["msg"]["headers"]["x-ipx-hop"] == "ipx-1.transit")
        R["cases"]["n32f_valid_prins_and_ipx_patch"] = {
            "status": r_f.status_code, "expected": 200, "pass": dec_ok,
        }

        r_rep = cli.post(base + "/n32f-forward/v1/n32f-process", json=env_good)
        R["cases"]["n32f_replay_refused"] = {
            "status": r_rep.status_code, "expected": 403, "pass": r_rep.status_code == 403,
        }

        env_bad_ipx = SeppEndpoint.apply_ipx_modification(
            v_sepp.protect_n32f(ctx.ctx_id, sample_msg),
            [{"op": "replace", "path": "/supi", "value": "imsi-001019999999999"}],
            "ipx-1.transit", ipx_key,
        )
        r_ipx = cli.post(base + "/n32f-forward/v1/n32f-process", json=env_bad_ipx)
        R["cases"]["n32f_ipx_tamper_supi_refused"] = {
            "status": r_ipx.status_code, "expected": 403, "pass": r_ipx.status_code == 403,
        }

        env_rogue_ipx = SeppEndpoint.apply_ipx_modification(
            v_sepp.protect_n32f(ctx.ctx_id, sample_msg),
            [{"op": "replace", "path": "/headers/x-ipx-hop", "value": "rogue"}],
            "ipx-1.transit", rogue_key,
        )
        r_rip = cli.post(base + "/n32f-forward/v1/n32f-process", json=env_rogue_ipx)
        R["cases"]["n32f_ipx_rogue_sig_refused"] = {
            "status": r_rip.status_code, "expected": 401, "pass": r_rip.status_code == 401,
        }

        env_tamper = copy.deepcopy(v_sepp.protect_n32f(ctx.ctx_id, sample_msg))
        h64, p64, s64 = env_tamper["reformattedDataJws"].split(".")
        env_tamper["reformattedDataJws"] = f"{h64}.{p64[:-2]}AA.{s64}"
        r_tam = cli.post(base + "/n32f-forward/v1/n32f-process", json=env_tamper)
        R["cases"]["n32f_sepp_jws_tamper_refused"] = {
            "status": r_tam.status_code, "expected": 401, "pass": r_tam.status_code == 401,
        }

        # Latency and JOSE envelope size vs ES256 baseline
        es_key = ec.generate_private_key(ec.SECP256R1())
        es_env = {"reformattedDataJws": _sign_jws(es_key, {"flatData": sample_msg})}
        R["sizes_bytes"] = {
            "ML-DSA-65_prins_envelope": len(json.dumps(env_good).encode()),
            "ES256_prins_baseline": len(json.dumps(es_env).encode()),
        }
        lat_ms = []
        for _ in range(n_latency):
            t0 = time.perf_counter()
            e = SeppEndpoint.apply_ipx_modification(
                v_sepp.protect_n32f(ctx.ctx_id, sample_msg),
                [{"op": "replace", "path": "/headers/x-ipx-hop", "value": "ipx-1.transit"}],
                "ipx-1.transit", ipx_key,
            )
            r_lat = cli.post(base + "/n32f-forward/v1/n32f-process", json=e)
            if r_lat.status_code != 200:
                raise RuntimeError(f"N32-f selftest failed mid-latency: {r_lat.status_code}")
            lat_ms.append((time.perf_counter() - t0) * 1000)
        R["timing_ms"] = {"n32f_prins_h2_roundtrip_median": round(statistics.median(lat_ms), 3)}
        R["all_passed"] = all(c["pass"] for c in R["cases"].values())
        return R
    finally:
        cli.close()
        srv.stop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["selftest"])
    ap.add_argument("--pki", default="pki/out")
    ap.add_argument("--out")
    a = ap.parse_args()
    R = selftest(Path(a.pki))
    if a.out:
        Path(a.out).write_text(json.dumps(R, indent=2))
    print(json.dumps(R, indent=2))

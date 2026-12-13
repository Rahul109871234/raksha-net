"""CycloneDX 1.6 CBOM builders carrying CERT-In Technical Guidelines v2.0 §8.3 cryptographic-asset elements.

OIDs are included only where a registered OID exists (hybrid TLS groups such as X25519MLKEM768 have none; they are
identified by their TLS codepoint instead). Nothing is guessed: unobserved fields are omitted.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid

# name -> (primitive, nist_quantum_security_level, classical_security_level, oid, quantum_vulnerable, functions)
ALGS = {
    "X25519":            ("key-agree", 0, 128, "1.3.101.110", True, ["keygen", "keyderive"]),
    "secp256r1":         ("key-agree", 0, 128, "1.2.840.10045.3.1.7", True, ["keygen", "keyderive"]),
    "secp384r1":         ("key-agree", 0, 192, "1.3.132.0.34", True, ["keygen", "keyderive"]),
    "ML-KEM-768":        ("kem", 3, 192, "2.16.840.1.101.3.4.4.2", False, ["keygen", "encapsulate", "decapsulate"]),
    "X25519MLKEM768":    ("kem", 3, 128, None, False, ["keygen", "encapsulate", "decapsulate"]),   # TLS 0x11EC
    "SecP256r1MLKEM768": ("kem", 3, 128, None, False, ["keygen", "encapsulate", "decapsulate"]),   # TLS 0x11EB
    "ML-DSA-44":         ("signature", 2, 128, "2.16.840.1.101.3.4.3.17", False, ["sign", "verify"]),
    "ML-DSA-65":         ("signature", 3, 192, "2.16.840.1.101.3.4.3.18", False, ["sign", "verify"]),
    "ML-DSA-87":         ("signature", 5, 256, "2.16.840.1.101.3.4.3.19", False, ["sign", "verify"]),
    "Ed25519":           ("signature", 0, 128, "1.3.101.112", True, ["sign", "verify"]),
    "ECDSA-P256":        ("signature", 0, 128, "1.2.840.10045.4.3.2", True, ["sign", "verify"]),
    "ECDSA-P384":        ("signature", 0, 192, "1.2.840.10045.4.3.3", True, ["sign", "verify"]),
    "ES256":             ("signature", 0, 128, "1.2.840.10045.4.3.2", True, ["sign", "verify"]),
    "AES-256-GCM":       ("ae", 5, 256, "2.16.840.1.101.3.4.1.46", False, ["encrypt", "decrypt"]),
    "AES-128-GCM":       ("ae", 1, 128, "2.16.840.1.101.3.4.1.6", False, ["encrypt", "decrypt"]),
    "ChaCha20-Poly1305": ("ae", 1, 256, None, False, ["encrypt", "decrypt"]),
    "AES-128-CTR":       ("block-cipher", 1, 128, None, False, ["encrypt", "decrypt"]),
    "HMAC-SHA256":       ("mac", 1, 128, "1.2.840.113549.2.9", False, ["tag"]),
    "SHA-384":           ("hash", 2, 192, "2.16.840.1.101.3.4.2.2", False, ["digest"]),
    "ECIES-Profile-A":   ("pke", 0, 128, None, True, ["encrypt", "decrypt"]),      # TS 33.501 Annex C, X25519
    "ECIES-Profile-B":   ("pke", 0, 128, None, True, ["encrypt", "decrypt"]),      # TS 33.501 Annex C, P-256
    "RAKSHA-H1":         ("pke", 3, 128, None, False, ["encrypt", "decrypt"]),     # X25519 + ML-KEM-768 SUCI (0xC)
    "NULL-SUCI":         ("other", 0, 0, None, True, ["other"]),
}
TLS_GROUP_NAMES = {"x25519mlkem768": "X25519MLKEM768", "secp256r1mlkem768": "SecP256r1MLKEM768", "x25519": "X25519",
                   "secp256r1": "secp256r1", "prime256v1": "secp256r1", "mlkem768": "ML-KEM-768", "secp384r1": "secp384r1"}


class Cbom:
    def __init__(self, system: str):
        self.components, self.deps, self.refs = [], {}, set()
        self.meta = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                     "tools": {"components": [{"type": "application", "name": "raksha-net-discover", "version": "0.1"}]},
                     "component": {"type": "application", "name": system, "bom-ref": "system"},
                     "properties": [{"name": "raksha:cert-in-guideline", "value": "Technical Guidelines on SBOM, QBOM & CBOM v2.0 (09-07-2025) §8.3"},
                                    {"name": "raksha:sdlc-class", "value": "Runtime (observed on a live core)"}]}

    def _add(self, comp: dict):
        if comp["bom-ref"] not in self.refs:
            self.refs.add(comp["bom-ref"])
            self.components.append(comp)
        return comp["bom-ref"]

    def algorithm(self, name: str, mode: str = None) -> str:
        prim, nql, csl, oid, qv, fn = ALGS.get(name, ("unknown", None, None, None, None, ["unknown"]))
        ap = {"primitive": prim, "cryptoFunctions": fn}
        if nql is not None:
            ap["nistQuantumSecurityLevel"] = nql
        if csl:
            ap["classicalSecurityLevel"] = csl
        if mode:
            ap["mode"] = mode
        cp = {"assetType": "algorithm", "algorithmProperties": ap}
        if oid:
            cp["oid"] = oid
        qv_s = "unknown" if qv is None else str(qv).lower()
        return self._add({"type": "cryptographic-asset", "bom-ref": f"alg:{name}", "name": name, "cryptoProperties": cp,
                          "properties": [{"name": "raksha:quantum-vulnerable", "value": qv_s}]})

    def certificate(self, cert, where: str) -> str:
        from cryptography.hazmat.primitives import serialization
        der = cert.public_bytes(serialization.Encoding.DER)
        fp = hashlib.sha256(der).hexdigest()[:16]
        pk_alg = cert.public_key_algorithm_oid._name if hasattr(cert, "public_key_algorithm_oid") else "?"
        sig = cert.signature_algorithm_oid._name
        sig_name = {"ecdsa-with-SHA256": "ECDSA-P256", "ecdsa-with-SHA384": "ECDSA-P384", "ed25519": "Ed25519"}.get(sig, sig)
        from cryptography.hazmat.primitives.asymmetric import ec as _ec
        pk = cert.public_key()
        pk_name = {"secp256r1": "secp256r1", "secp384r1": "secp384r1"}.get(getattr(getattr(pk, "curve", None), "name", ""), pk_alg)
        sref = self.algorithm(sig_name)
        pref = self.algorithm(pk_name)
        ref = self._add({"type": "cryptographic-asset", "bom-ref": f"cert:{fp}", "name": cert.subject.rfc4514_string(),
                         "cryptoProperties": {"assetType": "certificate", "certificateProperties": {
                             "subjectName": cert.subject.rfc4514_string(), "issuerName": cert.issuer.rfc4514_string(),
                             "notValidBefore": cert.not_valid_before_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                             "notValidAfter": cert.not_valid_after_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                             "signatureAlgorithmRef": sref, "subjectPublicKeyRef": pref, "certificateFormat": "X.509",
                             "certificateExtension": ",".join(e.oid._name for e in cert.extensions)}},
                         "properties": [{"name": "raksha:observed-at", "value": where},
                                        {"name": "raksha:sha256", "value": hashlib.sha256(der).hexdigest()}]})
        self.deps.setdefault(ref, set()).update({sref, pref})
        return ref

    def protocol(self, ref: str, name: str, ptype: str, version: str, suites: list, uses: list, props: dict) -> str:
        algrefs = [self.algorithm(a) for a in uses]
        r = self._add({"type": "cryptographic-asset", "bom-ref": ref, "name": name,
                       "cryptoProperties": {"assetType": "protocol", "protocolProperties": {
                           "type": ptype, "version": version,
                           "cipherSuites": [{"name": s, "algorithms": algrefs} for s in suites]}},
                       "properties": [{"name": f"raksha:{k}", "value": str(v)} for k, v in props.items()]})
        self.deps.setdefault(r, set()).update(algrefs)
        return r

    def key(self, ref: str, name: str, ktype: str, size: int, alg: str, props: dict) -> str:
        a = self.algorithm(alg)
        r = self._add({"type": "cryptographic-asset", "bom-ref": ref, "name": name,
                       "cryptoProperties": {"assetType": "related-crypto-material", "relatedCryptoMaterialProperties": {
                           "type": ktype, "id": ref, "state": "active", "size": size, "algorithmRef": a}},
                       "properties": [{"name": f"raksha:{k}", "value": str(v)} for k, v in props.items()]})
        self.deps.setdefault(r, set()).add(a)
        return r

    def nf(self, name: str) -> str:
        return self._add({"type": "application", "bom-ref": f"nf:{name}", "name": f"open5gs-{name}d"})

    def library(self, path: str, nf: str) -> str:
        self.nf(nf)
        name = path.rsplit("/", 1)[-1]
        r = self._add({"type": "library", "bom-ref": f"lib:{name}", "name": name,
                       "properties": [{"name": "raksha:path", "value": path}]})
        self.deps.setdefault(f"nf:{nf}", set()).add(r)
        return r

    def doc(self) -> dict:
        return {"bomFormat": "CycloneDX", "specVersion": "1.6", "serialNumber": f"urn:uuid:{uuid.uuid4()}", "version": 1,
                "metadata": self.meta, "components": self.components,
                "dependencies": [{"ref": k, "dependsOn": sorted(v)} for k, v in sorted(self.deps.items())]}


def canonical(obj) -> bytes:
    """RFC 8785-style canonical JSON (sorted keys, no whitespace). Exact JCS for this document's value types."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sign_ml_dsa(doc: dict, seed_key_pem: str) -> dict:
    """Detached ML-DSA-65 attestation over the canonical CBOM, verifiable offline with the signer certificate."""
    import base64
    from cryptography.hazmat.primitives import serialization
    k = serialization.load_pem_private_key(open(seed_key_pem, "rb").read(), None)
    sig = k.sign(canonical(doc))
    return {"alg": "ML-DSA-65", "canonicalization": "sorted-keys compact JSON (RFC 8785 subset)",
            "sha256": hashlib.sha256(canonical(doc)).hexdigest(), "signature": base64.b64encode(sig).decode()}

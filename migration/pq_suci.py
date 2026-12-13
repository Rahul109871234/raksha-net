"""RAKSHA-H1: hybrid post-quantum SUCI protection scheme (reference implementation).

Scheme ID 12 (0xC). TS 33.501 Annex C.1 reserves 0xC-0xF for HPLMN-proprietary schemes, so a home network can deploy
this today without a standards change. Profile A is the template: the ECIES KEM is replaced by a hybrid
X25519 + ML-KEM-768 KEM. This follows the KEM-based SUCI direction studied in 3GPP TR 33.703 and listed by TEC 910028.
It is NOT a standardized 3GPP profile.

Home network keys:  X25519 (sk_x, pk_x)   and   ML-KEM-768 (dk, ek)          [ek = 1184 B, dk = 2400 B]
UE conceal (per registration):
    E   = X25519(e, G)              ephemeral key, e from the CSPRNG
    Z1  = X25519(e, pk_x)           32 B
    C,Z2= ML-KEM-768.Encaps(ek)     C = 1088 B, Z2 = 32 B
    Z   = Z1 || Z2                  hybrid secret: safe if either X25519 or ML-KEM holds
    K   = ANSI-X9.63-KDF-SHA256(Z, SharedInfo = "RAKSHA-H1" || E || C || pk_x, 64 B)
                                    (domain label; binds both ciphertexts and the HN X25519 key)
    EK, ICB, MK = K[0:16], K[16:32], K[32:64]
    CT  = AES-128-CTR(EK, ICB, MSIN as BCD)
    MAC = HMAC-SHA256(MK, CT)[0:8]
    scheme output = E || C || CT || MAC        (32 + 1088 + |MSIN| + 8 bytes; 1133 B for a 10-digit MSIN)
HN deconceal: reverse; reject on MAC mismatch (constant-time compare).
"""
from __future__ import annotations

import hashlib
import hmac
import os
import struct

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

SCHEME_ID = 12
X_LEN, CT_LEN, PK_LEN, SK_LEN, MAC_LEN = 32, 1088, 1184, 2400, 8
LABEL = b"RAKSHA-H1"
MSIN_DIGITS = (9, 10)       # 15-digit IMSI minus 3-digit MCC and 2/3-digit MNC


def _oqs():
    import oqs  # liboqs-python
    return oqs


def x963kdf(z: bytes, shared_info: bytes, length: int = 64) -> bytes:
    out, counter = b"", 1
    while len(out) < length:
        out += hashlib.sha256(z + struct.pack(">I", counter) + shared_info).digest()
        counter += 1
    return out[:length]


def bcd(msin: str) -> bytes:
    """TS 24.501 BCD (as UERANSIM EncodeBcdString / Open5GS): low nibble first, odd length padded with 0xF."""
    d = [int(c) for c in msin] + ([0xF] if len(msin) % 2 else [])
    return bytes(d[i] | (d[i + 1] << 4) for i in range(0, len(d), 2))


def unbcd(b: bytes) -> str:
    """Strict: digits 0-9 only; 0xF allowed only as the final high-nibble filler; MSIN must be 9 or 10 digits."""
    s = ""
    for i, x in enumerate(b):
        lo, hi = x & 0xF, x >> 4
        if lo > 9 or (hi > 9 and not (hi == 0xF and i == len(b) - 1)):
            raise ValueError("MSIN is not BCD digits")
        s += str(lo) + ("" if hi == 0xF else str(hi))
    if len(s) not in MSIN_DIGITS:
        raise ValueError("MSIN length out of range")
    return s


def _aes_ctr(key, icb, data):
    c = Cipher(algorithms.AES(key), modes.CTR(icb)).encryptor()
    return c.update(data) + c.finalize()


def hn_keygen():
    oqs = _oqs()
    x = X25519PrivateKey.generate()
    kem = oqs.KeyEncapsulation("ML-KEM-768")
    ek = kem.generate_keypair()
    dk = kem.export_secret_key()
    return {"x_sk": x.private_bytes_raw(), "x_pk": x.public_key().public_bytes_raw(), "kem_ek": ek, "kem_dk": dk}


def conceal(msin: str, x_pk: bytes, kem_ek: bytes, eph: bytes = None) -> bytes:
    if not (isinstance(msin, str) and msin.isascii() and msin.isdigit() and len(msin) in MSIN_DIGITS):
        raise ValueError("MSIN must be 9 or 10 ASCII digits")       # bug-hunt #21 (Unicode digits were accepted)
    if len(x_pk) != X_LEN or len(kem_ek) != PK_LEN:
        raise ValueError("home-network public keys have the wrong length")
    oqs = _oqs()
    e = X25519PrivateKey.from_private_bytes(eph) if eph else X25519PrivateKey.generate()
    E = e.public_key().public_bytes_raw()
    z1 = e.exchange(X25519PublicKey.from_public_bytes(x_pk))   # pyca rejects an all-zero result
    with oqs.KeyEncapsulation("ML-KEM-768") as k:
        C, z2 = k.encap_secret(kem_ek)
    K = x963kdf(z1 + z2, LABEL + E + C + x_pk)
    ct = _aes_ctr(K[:16], K[16:32], bcd(msin))
    mac = hmac.new(K[32:], ct, hashlib.sha256).digest()[:MAC_LEN]
    return E + C + ct + mac


def deconceal(out: bytes, x_sk: bytes, kem_dk: bytes) -> str:
    oqs = _oqs()
    if len(out) <= X_LEN + CT_LEN + MAC_LEN:
        raise ValueError("scheme output too short")
    E, C = out[:X_LEN], out[X_LEN:X_LEN + CT_LEN]
    ct, mac = out[X_LEN + CT_LEN:-MAC_LEN], out[-MAC_LEN:]
    if len(ct) != 5:              # 9 or 10 MSIN digits -> 5 BCD bytes
        raise ValueError("ciphertext length out of range")
    sk = X25519PrivateKey.from_private_bytes(x_sk)
    z1 = sk.exchange(X25519PublicKey.from_public_bytes(E))
    with oqs.KeyEncapsulation("ML-KEM-768", kem_dk) as k:
        z2 = k.decap_secret(C)
    K = x963kdf(z1 + z2, LABEL + E + C + sk.public_key().public_bytes_raw())
    if not hmac.compare_digest(hmac.new(K[32:], ct, hashlib.sha256).digest()[:MAC_LEN], mac):
        raise ValueError("MAC-tag not matched")
    return unbcd(_aes_ctr(K[:16], K[16:32], ct))


def suci_string(mcc: str, mnc: str, routing: str, hn_key_id: int, scheme_output: bytes) -> str:
    return f"suci-0-{mcc}-{mnc}-{routing}-{SCHEME_ID}-{hn_key_id}-{scheme_output.hex()}"


def write_hn_keys(d, keys: dict):
    """X25519 private key as PKCS#8 PEM (what Open5GS ogs_pem_decode_curve25519_key reads), ML-KEM keys raw."""
    from cryptography.hazmat.primitives import serialization
    os.makedirs(d, exist_ok=True)
    x = X25519PrivateKey.from_private_bytes(keys["x_sk"])
    open(f"{d}/raksha-h1-x25519.key", "wb").write(x.private_bytes(serialization.Encoding.PEM,
                                                serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    fd = os.open(f"{d}/raksha-h1-mlkem768.dk", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # private: 0600
    with os.fdopen(fd, "wb") as f:
        f.write(keys["kem_dk"])
    os.chmod(f"{d}/raksha-h1-x25519.key", 0o600)
    open(f"{d}/raksha-h1-mlkem768.ek", "wb").write(keys["kem_ek"])
    open(f"{d}/raksha-h1-x25519.pub.hex", "w").write(keys["x_pk"].hex())


if __name__ == "__main__":
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["keygen", "conceal", "deconceal"])
    ap.add_argument("--dir", default="pki/out/hnet")
    ap.add_argument("--msin", default="0000000001")
    ap.add_argument("--hex")
    a = ap.parse_args()
    if a.cmd == "keygen":
        k = hn_keygen(); write_hn_keys(a.dir, k); print(json.dumps({"x_pk": k["x_pk"].hex(), "dir": a.dir}))
    elif a.cmd == "conceal":
        o = conceal(a.msin, bytes.fromhex(open(f"{a.dir}/raksha-h1-x25519.pub.hex").read()),
                    open(f"{a.dir}/raksha-h1-mlkem768.ek", "rb").read())
        print(o.hex())
    else:
        from cryptography.hazmat.primitives import serialization
        x = serialization.load_pem_private_key(open(f"{a.dir}/raksha-h1-x25519.key", "rb").read(), None)
        print(deconceal(bytes.fromhex(a.hex), x.private_bytes_raw(), open(f"{a.dir}/raksha-h1-mlkem768.dk", "rb").read()))

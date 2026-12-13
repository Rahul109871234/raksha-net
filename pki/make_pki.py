"""RAKSHA-NET lab PKI: post-quantum (ML-DSA) certificate chain for 5G core NFs, N3 peers and the controller.

    OPENSSL=/path/to/openssl-3.5 python pki/make_pki.py --out pki/out

Hierarchy
  RAKSHA Lab Root CA          ML-DSA-87   CA:TRUE, pathlen:1     (offline in a real deployment)
  RAKSHA 5GC Issuing CA       ML-DSA-65   CA:TRUE, pathlen:0
    nrf ausf udm pcf nssf bsf udr amf smf scp  ML-DSA-65  serverAuth+clientAuth (SBI mTLS)
    gnb, upf, core                         ML-DSA-65  IKEv2 host identities for N2 / N3 / N4 IPsec
    controller                             ML-DSA-65  clientAuth
    nrf-revoked                            ML-DSA-65  revoked, listed in the CRL

FQDNs follow the 3GPP TS 23.003 home-network domain style: <nf>.5gc.mnc001.mcc001.3gppnetwork.org.
LAB ONLY: private keys are written unencrypted.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

DOMAIN = "5gc.mnc001.mcc001.3gppnetwork.org"
# SBI addresses follow the Open5GS sample layout (lab/topology.yaml is the source of truth)
NFS = {"nrf": "127.0.0.10", "ausf": "127.0.0.11", "udm": "127.0.0.12", "pcf": "127.0.0.13", "nssf": "127.0.0.14",
       "bsf": "127.0.0.15", "udr": "127.0.0.20", "amf": "127.0.0.5", "smf": "127.0.0.4", "scp": "127.0.0.200",
       "raksha": "127.0.0.30"}  # RAKSHA Crypto-Assurance Function (native SBI NF, raksha_nf/)
# Host identities for IKEv2 on N2 / N3 / N4 (all transport addresses of that host)
N3 = {"gnb": ["10.100.0.1", "10.10.1.1"], "upf": ["10.100.0.2", "10.10.4.2"], "core": ["10.10.1.5", "10.10.4.4"]}
TMP = Path(tempfile.mkdtemp(prefix="raksha-pki-"))
# --sig mldsa (default, post-quantum) or ecdsa (classical baseline for measurements, e.g. WAN handshake cost)
KEYALG = {"mldsa": {"root": ["-algorithm", "ML-DSA-87"], "ca": ["-algorithm", "ML-DSA-65"], "leaf": ["-algorithm", "ML-DSA-65"]},
          "ecdsa": {"root": ["-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-384"],
                    "ca": ["-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"],
                    "leaf": ["-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"]}}
SIG = "mldsa"  # CSRs / extension files never land in the output dir


def sh(O, *args, cwd=None):
    env = dict(os.environ, OPENSSL_CONF="/dev/null")
    r = subprocess.run([O, *args], capture_output=True, text=True, cwd=cwd, env=env)
    if r.returncode:
        raise RuntimeError(f"openssl {' '.join(args)}\n{r.stderr}")
    return r.stdout


def ext_file(path: Path, body: str) -> str:
    path.write_text(body)
    return str(path)


def leaf(O, d: Path, name: str, cn: str, sans: list[str], eku: str, serial: int):
    key, csr, crt = d / f"{name}.key", TMP / f"{name}.csr", d / f"{name}.crt"
    sh(O, "genpkey", *KEYALG[SIG]["leaf"], "-out", str(key))
    sh(O, "req", "-new", "-key", str(key), "-subj", f"/O=RAKSHA-NET Lab/CN={cn}", "-out", str(csr))
    ext = ext_file(TMP / f"{name}.ext", "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                   f"extendedKeyUsage={eku}\nsubjectAltName={','.join(sans)}\n"
                   "authorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n"
                   f"crlDistributionPoints=URI:http://pki.{DOMAIN}/issuing.crl\n")
    sh(O, "x509", "-req", "-in", str(csr), "-CA", str(d / "issuing.crt"), "-CAkey", str(d / "issuing.key"),
       "-set_serial", str(serial), "-days", "365", "-extfile", ext, "-out", str(crt))
    # Same key, seed-only PKCS#8 (RFC 9881 option) for libraries that do not read OpenSSL's default seed+expanded
    # encoding (e.g. pyca/cryptography). Used for ML-DSA-signed SBI access tokens.
    if SIG == "mldsa":
        sh(O, "pkey", "-in", str(key), "-provparam", "ml-dsa.output_formats=seed-only", "-out", str(d / f"{name}.seed.key"))
    # full chain for servers that want leaf+intermediate in one file
    (d / f"{name}.chain.pem").write_text(crt.read_text() + (d / "issuing.crt").read_text())
    return crt


def main():
    global SIG
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="pki/out")
    ap.add_argument("--sig", choices=list(KEYALG), default="mldsa"); a = ap.parse_args()
    SIG = a.sig
    O = os.environ.get("OPENSSL", "openssl")
    d = Path(a.out); d.mkdir(parents=True, exist_ok=True)
    ver = sh(O, "version").strip()

    # Root
    sh(O, "genpkey", *KEYALG[SIG]["root"], "-out", str(d / "root.key"))
    sh(O, "req", "-x509", "-new", "-key", str(d / "root.key"), "-subj", "/O=RAKSHA-NET Lab/CN=RAKSHA Lab Root CA",
       "-days", "3650", "-addext", "basicConstraints=critical,CA:TRUE,pathlen:1",
       "-addext", "keyUsage=critical,keyCertSign,cRLSign", "-out", str(d / "root.crt"))

    # Issuing CA
    sh(O, "genpkey", *KEYALG[SIG]["ca"], "-out", str(d / "issuing.key"))
    sh(O, "req", "-new", "-key", str(d / "issuing.key"), "-subj", "/O=RAKSHA-NET Lab/CN=RAKSHA 5GC Issuing CA",
       "-out", str(TMP / "issuing.csr"))
    iext = ext_file(TMP / "issuing.ext", "basicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\n"
                    "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n")
    sh(O, "x509", "-req", "-in", str(TMP / "issuing.csr"), "-CA", str(d / "root.crt"), "-CAkey", str(d / "root.key"),
       "-set_serial", "4096", "-days", "1825", "-extfile", iext, "-out", str(d / "issuing.crt"))
    (d / "ca-bundle.pem").write_text((d / "issuing.crt").read_text() + (d / "root.crt").read_text())

    serial = 8192
    made = {}
    for nf, ip in NFS.items():
        serial += 1
        made[nf] = leaf(O, d, nf, f"{nf}.{DOMAIN}", [f"DNS:{nf}.{DOMAIN}", f"DNS:{nf}", f"IP:{ip}", "IP:127.0.0.1"],
                        "serverAuth,clientAuth", serial)
    for peer, ips in N3.items():
        serial += 1
        made[peer] = leaf(O, d, peer, f"{peer}.n3.{DOMAIN}", [f"DNS:{peer}.n3.{DOMAIN}"] + [f"IP:{i}" for i in ips],
                          "serverAuth,clientAuth", serial)
    serial += 1
    made["controller"] = leaf(O, d, "controller", f"raksha-controller.{DOMAIN}", [f"DNS:raksha-controller.{DOMAIN}"],
                              "clientAuth", serial)
    serial += 1
    made["nrf-revoked"] = leaf(O, d, "nrf-revoked", f"nrf.{DOMAIN}", [f"DNS:nrf.{DOMAIN}", "IP:127.0.0.1"],
                               "serverAuth,clientAuth", serial)

    # CRL via a minimal `openssl ca` database
    db = d / "ca-db"; db.mkdir(exist_ok=True)
    (db / "index.txt").write_text(""); (db / "crlnumber").write_text("1000\n")
    cnf = ext_file(d / "ca.cnf", f"""[ca]
default_ca = issuing
[issuing]
database = {db}/index.txt
unique_subject = no
crlnumber = {db}/crlnumber
certificate = {d}/issuing.crt
private_key = {d}/issuing.key
default_md = default
default_crl_days = 30
crl_extensions = crl_ext
[crl_ext]
authorityKeyIdentifier = keyid
""")
    env_ca = ["-config", cnf]
    for nf in made:  # register every issued cert as valid, then revoke one
        sh(O, "ca", *env_ca, "-valid", str(made[nf]))
    sh(O, "ca", *env_ca, "-revoke", str(made["nrf-revoked"]), "-crl_reason", "keyCompromise")
    sh(O, "ca", *env_ca, "-gencrl", "-out", str(d / "issuing.crl"))
    (d / "crl-bundle.pem").write_text((d / "issuing.crl").read_text())

    # Self-checks
    checks = {}
    for nf in made:
        r = subprocess.run([O, "verify", "-CAfile", str(d / "root.crt"), "-untrusted", str(d / "issuing.crt"),
                            "-crl_check", "-CRLfile", str(d / "issuing.crl"), str(made[nf])],
                           capture_output=True, text=True, env=dict(os.environ, OPENSSL_CONF="/dev/null"))
        lines = (r.stdout + r.stderr).strip().splitlines()
        checks[nf] = "OK" if r.returncode == 0 else next((l.split(":", 1)[-1].strip() for l in lines if "error" in l and "revoked" in l), lines[-1])
    algs = {}
    for f in ("root", "issuing", "nrf"):
        txt = sh(O, "x509", "-in", str(d / f"{f}.crt"), "-noout", "-text")
        algs[f] = next(l.split(":", 1)[1].strip() for l in txt.splitlines() if "Public Key Algorithm" in l)
    summary = {"openssl": ver, "domain": DOMAIN, "algorithms": algs, "verify_with_crl": checks,
               "expect": {"all valid except nrf-revoked": all(v == "OK" for k, v in checks.items() if k != "nrf-revoked")
                          and checks["nrf-revoked"] != "OK"}}
    (d / "pki_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

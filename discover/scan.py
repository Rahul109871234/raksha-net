"""RAKSHA-NET Discover: live cryptographic inventory of a 5G core -> signed CycloneDX CBOM + quantum-risk report.

Runs inside the core network namespace (lab/core.py calls it), or against any reachable Open5GS-style core:

    python -m discover.scan --topology lab/topology.yaml --profile pq-suci --run-dir /tmp/raksha_lab/pq-suci \
        --pki pki/out --out results/e2e/pq-suci/discover

Observed, not declared:
  SBI   active TLS probing of every NF: which key-exchange groups are accepted, TLS 1.2 acceptance,
        cipher suite, full certificate chain (algorithms, validity, extensions); cleartext HTTP/2 detection
  N2/N3/N4  IKEv2 SAs reported by strongSwan per namespace (proposal incl. additional KEs)
  SUCI  home-network schemes and keys configured in the UDM, and the scheme the UE actually used (AMF log)
  libs  crypto libraries mapped into each NF process
Unobservable items are listed as "known unknowns" (CERT-In §3 asks for this explicitly).
"""
from __future__ import annotations

import argparse
import json
import re
import socket
import ssl
from pathlib import Path

import yaml
from cryptography import x509

from discover.cbom import TLS_GROUP_NAMES, Cbom, sign_ml_dsa
from discover.risk import finding, summarize



PROBE_GROUPS = ["X25519MLKEM768", "SecP256r1MLKEM768", "SecP384r1MLKEM1024", "X25519", "secp256r1", "secp384r1",
                "X448", "ffdhe2048"]
NO_SHARE = ("NO_SUITABLE_KEY_SHARE", "HANDSHAKE_FAILURE", "NO_SHARED_GROUP", "NO_SUITABLE_GROUP")
# Other server TLS rejection alerts (e.g. wrong-curve / cipher mismatch on TLS 1.2) vs transport failures
REJECT_ALERTS = NO_SHARE + ("ILLEGAL_PARAMETER", "NO_SHARED_CIPHER", "INSUFFICIENT_SECURITY")


def _ctx(pki: Path, groups: str, max_v=ssl.TLSVersion.TLSv1_3, min_v=ssl.TLSVersion.TLSv1_2,
         client=("controller.chain.pem", "controller.key"), verify=True):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.minimum_version, c.maximum_version = min_v, max_v
    c.set_groups(groups)
    c.set_alpn_protocols(["h2"])
    if verify:
        c.load_verify_locations(cafile=str(pki / "ca-bundle.pem"))
        crl = pki / "issuing.crl"
        if crl.exists():                       # revocation is enforced like everywhere else in RAKSHA-NET
            c.load_verify_locations(cafile=str(crl))
            c.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
    else:                                       # group-acceptance probe: must not depend on the certificate
        c.check_hostname = False
        c.verify_mode = ssl.CERT_NONE
    c.load_cert_chain(str(pki / client[0]), str(pki / client[1]))
    return c


def _try(ip, port, ctx, sni, timeout=2.0, attempts=2):
    """Returns ("ok", sslsock-info) | ("rejected", reason) | ("indeterminate", reason). Never raises."""
    last = None
    for _ in range(attempts):
        try:
            with socket.create_connection((ip, port), timeout=timeout) as raw:
                with ctx.wrap_socket(raw, server_hostname=sni) as s:
                    return "ok", {"group": s.group(), "version": s.version(), "cipher": s.cipher()[0],
                                  "chain": [c if isinstance(c, bytes) else c.public_bytes(ssl._ssl.ENCODING_DER)
                                            for c in (s.get_verified_chain() or [])]}
        except ssl.SSLCertVerificationError as e:
            return "cert_error", e.verify_message
        except ssl.SSLError as e:
            reason = getattr(e, "reason", None) or str(e)
            r = reason.upper()
            if any(k in r for k in REJECT_ALERTS) or "VERSION" in r or "PROTOCOL" in r:
                return "rejected", reason
            last = reason
        except OSError as e:                    # timeout / reset: retry, then indeterminate (never "rejected")
            last = str(e)
    return "indeterminate", last


def probe_sbi(ip: str, sni: str, pki: Path, port: int = 7777, client=("controller.chain.pem", "controller.key")) -> dict:
    """Group acceptance is probed WITHOUT certificate verification (so a bad cert cannot hide an accepted classical
    group), then identity is checked once WITH verification + CRL. Timeouts are 'indeterminate', never 'rejected'."""
    out = {"endpoint": f"{ip}:{port}", "sni": sni, "accepted_groups": [], "rejected_groups": [],
           "indeterminate_groups": []}
    for g in PROBE_GROUPS:
        st, info = _try(ip, port, _ctx(pki, g, client=client, verify=False), sni)
        if st == "ok":
            out["accepted_groups"].append(TLS_GROUP_NAMES.get((info["group"] or g).lower(), info["group"] or g))
        elif st == "rejected":
            out["rejected_groups"].append(g)
            out.setdefault("errors", {})[g] = info
        else:
            out["indeterminate_groups"].append(g)
            out.setdefault("errors", {})[g] = info
    if out["accepted_groups"]:
        st, info = _try(ip, port, _ctx(pki, ":".join(PROBE_GROUPS[:3] + PROBE_GROUPS[3:5]), client=client), sni)
        if st == "ok":
            out["tls_version"], out["cipher"], out["chain_der"] = info["version"], info["cipher"], info["chain"]
            out["identity_verified"] = True
        else:
            out["identity_verified"] = False
            out["identity_error"] = info
    elif len(out["indeterminate_groups"]) == len(PROBE_GROUPS):
        out["unreachable"] = (out.get("errors") or {}).get(PROBE_GROUPS[0])
    if not out["accepted_groups"]:
        try:  # cleartext HTTP/2 prior knowledge?
            with socket.create_connection((ip, port), timeout=2) as s:
                s.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + b"\x00\x00\x00\x04\x00\x00\x00\x00\x00")
                if s.recv(9)[3:4] == b"\x04":
                    out["cleartext_http2"] = True
        except OSError:
            pass
    st, info = _try(ip, port, _ctx(pki, "X25519:secp256r1", max_v=ssl.TLSVersion.TLSv1_2, client=client, verify=False), sni)
    out["tls12_accepted"] = {"ok": True, "rejected": False}.get(st)      # None = could not determine
    if st not in ("ok", "rejected"):
        out["tls12_error"] = info
    out["complete"] = not out["indeterminate_groups"] and out["tls12_accepted"] is not None
    return out


def run(topology: Path, profile: str, run_dir: Path, pki: Path, out: Path, ue_suci_scheme=None) -> dict:
    t = yaml.safe_load(topology.read_text())
    prof = t["profiles"][profile]
    cb, F, raw = Cbom(f"RAKSHA-NET 5G SA lab ({profile})"), [], {"sbi": {}, "ike": {}}
    unknowns = ["Uu / RRC radio interface (UERANSIM simulation, no real air interface)",
                "USIM / SIM-card cryptography and SUCI computation location", "HSM / KMS custody of private keys",
                "N32 / SEPP (roaming) not deployed", "NF-internal key storage at rest (files on disk in this lab)"]

    # ---- SBI
    for nf, v in t["nfs"].items():
        p = probe_sbi(v["sbi"], f"{nf}.{t['domain']}", pki)
        raw["sbi"][nf] = {k: v2 for k, v2 in p.items() if k != "chain_der"}
        ref = f"proto:sbi:{nf}"
        if p.get("cleartext_http2"):
            cb.protocol(ref, f"SBI {nf} (HTTP/2 cleartext)", "other", "h2c", [], [], {"interface": "sbi"})
            F.append(finding("sbi", ref, "cleartext", f"{nf}: HTTP/2 without TLS"))
            continue
        if not p["accepted_groups"]:
            unknowns.append(f"SBI {nf}: not reachable or refused all probes ({p.get('unreachable') or p.get('errors')})")
            F.append(finding("sbi", ref, "unobservable", f"{nf}: no successful probe"))
            continue
        if not p.get("complete"):
            F.append(finding("sbi", ref, "unobservable", f"{nf}: indeterminate {p['indeterminate_groups']}"
                             f"{'' if p['tls12_accepted'] is not None else ' + TLS1.2'}"))
        if p.get("identity_verified") is False:
            F.append(finding("sbi", ref, "identity_failure", f"{nf}: {p.get('identity_error')}"))
        certs = [x509.load_der_x509_certificate(d) for d in p.get("chain_der", [])]
        sig = certs[0].signature_algorithm_oid._name if certs else "?"
        sig = {"ecdsa-with-SHA256": "ECDSA-P256", "ecdsa-with-SHA384": "ECDSA-P384"}.get(sig, sig)
        cb.protocol(ref, f"SBI {nf} TLS", "tls", p.get("tls_version", "?").replace("TLSv", ""), [p.get("cipher", "?")],
                    p["accepted_groups"] + [{"AES_256": "AES-256-GCM", "AES_128": "AES-128-GCM", "CHACHA20": "ChaCha20-Poly1305"}.get(
                        next((k for k in ("AES_256", "AES_128", "CHACHA20") if k in p.get("cipher", "")), ""), "unknown"), sig],
                    {"interface": "sbi", "nf": nf, "accepted-groups": " ".join(p["accepted_groups"]),
                     "tls12-accepted": p["tls12_accepted"]})
        for c in certs:
            cb.certificate(c, f"SBI {nf}")
        pq = [g for g in p["accepted_groups"] if "MLKEM" in g.upper()]
        classical = [g for g in p["accepted_groups"] if "MLKEM" not in g.upper()]
        if pq and classical:
            F.append(finding("sbi", ref, "classical_fallback", f"{nf}: accepts {classical} besides {pq}"))
        elif classical:
            F.append(finding("sbi", ref, "classical_kex", f"{nf}: only {classical}"))
        else:
            F.append(finding("sbi", ref, "pq_hybrid", f"{nf}: {pq} only"))
        if p["tls12_accepted"]:
            F.append(finding("sbi", ref, "tls12_allowed", f"{nf}: TLS 1.2 handshake accepted"))
        if certs and "ML-DSA" not in sig:
            F.append(finding("sbi", ref, "classical_signature", f"{nf}: certificate signed with {sig}"))

    # ---- IKE per interface
    for iface, spec in t["ipsec_interfaces"].items():
        txt_f = run_dir / "cfg" / f"ike-{spec['initiator']}.txt"
        txt = txt_f.read_text() if txt_f.exists() else ""
        m = re.search(rf"^{iface}: .*?\n(.*?)(?=^\S|\Z)", txt, re.S | re.M)
        block = m.group(1) if m else ""
        ike = re.search(r"(AES_\S+/PRF_\S+/\S+)", block)
        ref = f"proto:ikev2:{iface}"
        if not ike:
            F.append(finding(iface, ref, "cleartext", f"{iface}: no IKE/IPsec SA observed"))
            cb.protocol(ref, f"{iface.upper()} (no IPsec)", "other", "-", [], [], {"interface": iface})
            continue
        prop = ike.group(1)
        raw["ike"][iface] = prop
        tmap = {"AES_GCM_16-256": "AES-256-GCM", "AES_GCM_16-128": "AES-128-GCM", "CURVE_25519": "X25519",
                "ECP_256": "secp256r1", "KE1_ML_KEM_768": "ML-KEM-768", "ML_KEM_768": "ML-KEM-768", "PRF_HMAC_SHA2_384": "SHA-384"}
        uses = [tmap.get(x, x) for x in prop.split("/")]             # observed transforms, not assumed
        esp = re.search(r"ESP:(\S+)", block)
        mode = re.search(r"INSTALLED, (\w+)", block)
        cb.protocol(ref, f"{iface.upper()} IKEv2/ESP", "ike", "2", [prop], uses,
                    {"interface": iface, "esp": esp.group(1) if esp else "?", "mode": mode.group(1).lower() if mode else "?"})
        F.append(finding(iface, ref, "pq_hybrid" if "ML_KEM" in prop else "classical_kex", f"{iface}: {prop}"))

    # ---- SUCI (home network side from the rendered UDM config; UE side from what the AMF saw)
    udm = yaml.safe_load((run_dir / "cfg" / "udm.yaml").read_text())["udm"]
    names = {0: "NULL-SUCI", 1: "ECIES-Profile-A", 2: "ECIES-Profile-B", 12: "RAKSHA-H1"}
    for h in udm.get("hnet", []):
        alg = names.get(h["scheme"], f"scheme-{h['scheme']}")
        cb.algorithm(alg)
        kp = Path(h["key"])
        cb.key(f"key:hnet:{h['id']}", f"UDM home-network key {h['id']} ({alg})", "private-key", 32 * 8,
               "X25519" if h["scheme"] in (1, 12) else "secp256r1", {"file": kp.name})
        if h.get("kem_key"):
            cb.key(f"key:hnet:{h['id']}:kem", f"UDM home-network ML-KEM-768 key {h['id']}", "private-key", 2400 * 8,
                   "ML-KEM-768", {"file": Path(h["kem_key"]).name})
    schemes = {h["scheme"] for h in udm.get("hnet", [])}
    ue_scheme = ue_suci_scheme if ue_suci_scheme is not None else prof.get("suci_scheme", 0)
    ref = "proto:suci"
    cb.protocol(ref, "SUCI concealment (UE -> UDM)", "other", "TS 33.501 Annex C", [names.get(ue_scheme, "NULL-SUCI")],
                [names.get(ue_scheme, "NULL-SUCI")], {"interface": "suci", "ue-scheme": ue_scheme,
                                                      "hn-schemes": sorted(schemes)})
    if ue_scheme == 0:
        F.append(finding("suci", ref, "null_suci", "UE uses the null scheme"))
    elif ue_scheme in (1, 2):
        F.append(finding("suci", ref, "classical_suci", f"UE uses {names[ue_scheme]}"))
    elif ue_scheme != 12:
        unknowns.append(f"SUCI scheme {ue_scheme}: not recognised by this scanner")
    else:
        F.append(finding("suci", ref, "pq_hybrid", "UE uses RAKSHA-H1 (X25519 + ML-KEM-768)"))
        if schemes & {1, 2}:
            F.append(finding("suci", "proto:suci", "legacy_suci_keys",
                             "UDM still holds Profile A/B keys for legacy SIMs; retire when the SIM fleet has migrated"))

    # ---- access tokens
    if prof.get("token_gate"):
        cb.protocol("proto:nnrf-accesstoken", "SBI access tokens (JWS)", "other", "RFC 7515 / TS 29.510", ["ML-DSA-65"],
                    ["ML-DSA-65"], {"interface": "token", "binding": "RFC 8705 x5t#S256"})
        F.append(finding("token", "proto:nnrf-accesstoken", "pq_hybrid", "ML-DSA-65 JWS, certificate-bound"))
    else:
        unknowns.append("SBI OAuth 2.0 access tokens: not deployed (Open5GS has no Nnrf_AccessToken)")

    # ---- N32 / SEPP inter-PLMN roaming (optional when N32 verification ran)
    n32_f = run_dir / "cfg" / "n32_sepp.json"
    if n32_f.exists():
        n32 = json.loads(n32_f.read_text())
        if n32.get("all_passed"):
            unknowns = [u for u in unknowns if not u.startswith("N32 / SEPP")]
            cb.protocol("proto:n32-sepp", "N32-c/N32-f SEPP PRINS (inter-PLMN)", "other", "TS 29.573 / TS 33.501",
                        ["X25519MLKEM768", "ML-DSA-65", "AES-256-GCM"], ["X25519MLKEM768", "ML-DSA-65", "AES-256-GCM"],
                        {"interface": "n32"})
            F.append(finding("n32", "proto:n32-sepp", "pq_hybrid",
                             "N32-c X25519MLKEM768 mTLS + N32-f PRINS (AES-256-GCM + ML-DSA-65)"))

    # ---- libraries
    libs_f = run_dir / "cfg" / "libs.json"
    if libs_f.exists():
        for nf, paths in json.loads(libs_f.read_text()).items():
            for pth in paths:
                cb.library(pth, nf)

    doc = cb.doc()
    doc["metadata"]["properties"].append({"name": "raksha:known-unknowns", "value": " | ".join(unknowns)})
    out.mkdir(parents=True, exist_ok=True)
    (out / "cbom.cdx.json").write_text(json.dumps(doc, indent=1))
    seed = pki / "controller.seed.key"
    if seed.exists():
        (out / "cbom.sig.json").write_text(json.dumps(sign_ml_dsa(doc, str(seed)), indent=1))
    S = summarize(F)
    pq_cov = round(100 * sum(1 for f in F if f["kind"] == "pq_hybrid") / max(1, len({f["asset"] for f in F})), 1)
    report = {"profile": profile, "quantum_readiness_score": S["quantum_readiness_score"],
              "pq_coverage_pct": pq_cov, "counts": S["counts"],
              "assets": {k: sum(1 for c in doc["components"] if c.get("cryptoProperties", {}).get("assetType") == k)
                         for k in ("algorithm", "certificate", "protocol", "related-crypto-material")},
              "libraries": sum(1 for c in doc["components"] if c["type"] == "library"),
              "findings": S["findings"], "known_unknowns": unknowns, "observations": raw}
    (out / "discover_report.json").write_text(json.dumps(report, indent=1))
    md = [f"# Discover report: {profile}", "", f"Quantum-readiness score: **{report['quantum_readiness_score']} / 100** "
          f"(100 x (1 - highest finding priority): the worst open item sets the score). PQ coverage: "
          f"**{pq_cov}%** of inventoried protocol assets. Assets: {report['assets']}, libraries: {report['libraries']}.", "",
          "| Priority | Interface | Threat | Finding | Migration target | DST milestone |", "|---|---|---|---|---|---|"]
    for f in S["findings"]:
        md.append(f"| {f['priority']} | {f['interface']} | {f['threat']} | {f['detail']} | {f['migration_target']} | {f['dst_milestone']} |")
    md += ["", "Known unknowns: " + "; ".join(unknowns), ""]
    (out / "discover_report.md").write_text("\n".join(md))
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--topology", default="lab/topology.yaml")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--pki", default="pki/out")
    ap.add_argument("--out", required=True)
    ap.add_argument("--ue-suci-scheme", type=int)
    a = ap.parse_args()
    r = run(Path(a.topology), a.profile, Path(a.run_dir), Path(a.pki), Path(a.out), a.ue_suci_scheme)
    print(json.dumps({k: r[k] for k in ("profile", "quantum_readiness_score", "pq_coverage_pct", "counts", "assets", "libraries")}))

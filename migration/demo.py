"""RAKSHA-NET Migrate demonstrator:  migrate -> verify -> break -> roll back -> report.

    python -m migration.demo --transport tls --pki pki/out   # real TLS 1.3 + ML-DSA mTLS (Python>=3.15, OpenSSL>=3.5)
    python -m migration.demo --transport lab                 # lab protocol (liboqs)

Lab transport needs liboqs (scripts/install_liboqs.sh). Protocol-only dry runs without liboqs:
    RAKSHA_ALLOW_SIM_KEM=1 python -m migration.demo --transport lab   (report is stamped NOT PQC)
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .audit import AuditLog
from .controller import Controller
from .policy import CLASSICAL, HYBRID, Policy, RollbackToken
from .proxy import BLACKHOLE, CUT_MID_HANDSHAKE, DOWNGRADE, PASS  # noqa: F401


def _transport(name: str):
    if name == "tls":
        from .tls_link import TRANSPORT
        return TRANSPORT
    from .kem import get_kem
    from .link import _lab_transport
    t = _lab_transport()
    t.pqc_real = get_kem().is_real
    return t


def run(out_dir: Path, transport: str = "lab", pki: Path = Path("pki/out")) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    t = _transport(transport)
    pqc_real = getattr(t, "pqc_real", True)
    audit = AuditLog(out_dir / "audit.jsonl")
    op_key = Ed25519PrivateKey.generate()
    op_pub = op_key.public_key()

    srv_policy = Policy(min_profile=CLASSICAL, operator_pub=op_pub)
    cli_policy = Policy(min_profile=CLASSICAL, operator_pub=op_pub)
    server = t.Server(srv_policy, pki) if t.name == "tls" else t.Server(srv_policy)
    proxy = t.Proxy(server.addr)
    ctl = Controller(proxy, server, cli_policy, op_key, audit, transport=t)
    R: dict = {"transport": t.name, "kem_backend": t.kem_backend, "pqc_real": pqc_real,
               "auth": server.pub.scheme, "scenarios": {}}
    audit.log("demo_start", transport=t.name, kem_backend=t.kem_backend)
    client_detect = "TRANSCRIPT_MISMATCH" if t.name == "tls" else "DOWNGRADE_DETECTED"

    def scen(name, **kw):
        R["scenarios"][name] = kw
        audit.log("scenario_result", scenario=name, **{k: v for k, v in kw.items() if k != "verdict"})
        mark = "PASS" if kw.get("passed") else "FAIL"
        print(f"[{mark}] {name}: {kw.get('summary','')}")

    # ---- S0: legacy classical link ----------------------------------------------------------
    ok, v = ctl.bring_up([CLASSICAL], "baseline_classical")
    ctl.start_probe()
    time.sleep(0.3)
    scen("S0_baseline_classical", passed=ok and v["profile"] == CLASSICAL,
         summary=f"classical link up, handshake {v['handshake_ms']} ms / {v['handshake_bytes']} B", verdict=v)

    # ---- S1: make-before-break migration to hybrid ------------------------------------------
    t_a = time.perf_counter()
    ok, v = ctl.migrate(HYBRID)
    time.sleep(0.3)
    t_b = time.perf_counter()
    ctl.enforce_minimum(HYBRID)
    pdr, gap = ctl.pdr(t_a, t_b), ctl.outage_ms(t_a, t_b)
    scen("S1_migrate_to_hybrid", passed=ok and v["ok"] and pdr == 1.0,
         summary=f"hybrid verified (wire={v['checks'].get('wire_shows_mlkem768_shares')}), PDR during migration={pdr}, "
                 f"longest outage={gap} ms", pdr=pdr, outage_ms=gap, verdict=v,
         wire={k: v for k, v in t.wire(proxy.capture, proxy._conn_id).items()})

    # ---- S2a: downgrade attack, server enforces policy ---------------------------------------
    proxy.mode = DOWNGRADE
    t_a = time.perf_counter()
    sess, why = ctl._try_connect([HYBRID, CLASSICAL], "downgrade_attack_server_enforced")
    time.sleep(0.2)
    pdr = ctl.pdr(t_a, time.perf_counter())
    scen("S2a_downgrade_rejected_by_server", passed=sess is None and pdr == 1.0,
         summary=f"attacker stripped hybrid from offer -> rejected ({why}); live link PDR={pdr}", rejected_with=why, pdr=pdr)

    # ---- S2b: downgrade attack against a weak/legacy server: client must detect --------------
    server.policy.min_profile = CLASSICAL  # legacy server would accept classical
    sess, why = ctl._try_connect([HYBRID, CLASSICAL], "downgrade_attack_client_detected")
    server.policy.min_profile = HYBRID
    scen("S2b_downgrade_detected_by_client", passed=sess is None and why == client_detect,
         summary=f"server would have agreed to classical; client detected tampered offer via transcript integrity ({why})",
         rejected_with=why)
    proxy.mode = PASS

    # ---- S3: migration fails mid-handshake, then retry ---------------------------------------
    proxy.mode = CUT_MID_HANDSHAKE
    t_a = time.perf_counter()
    ok, why = ctl.migrate(HYBRID, "rekey_with_link_cut")
    proxy.mode = PASS
    time.sleep(0.15)
    pdr_fail = ctl.pdr(t_a, time.perf_counter())
    t_r0 = time.perf_counter()
    ok2, v2 = ctl.migrate(HYBRID, "rekey_retry")
    scen("S3_failed_migration_no_outage", passed=(not ok) and ok2 and pdr_fail == 1.0,
         summary=f"link cut mid-handshake -> migration aborted, old hybrid session kept (PDR={pdr_fail}); retry succeeded "
                 f"in {round((time.perf_counter()-t_r0)*1000,1)} ms", pdr_during_failure=pdr_fail)

    # ---- S4: hybrid peer outage -> fail closed -> authorised rollback -> re-migrate ----------
    server.supported = [CLASSICAL]  # NRF loses its PQ capability
    t_fault = time.perf_counter()
    server.drop_all()
    proxy.cut_all()
    while True:  # controller notices 3 consecutive probe failures
        tail = ctl.probes[-3:]
        if len(tail) == 3 and not any(ok for _, ok in tail):
            break
        time.sleep(0.005)
    t_detect = time.perf_counter()
    ok, v = ctl.bring_up([HYBRID, CLASSICAL], "heal_attempt")
    denied_policy = not ok
    ok_nt, why_nt = ctl.request_rollback(None, "peer lost PQ capability")
    forged = RollbackToken.issue(Ed25519PrivateKey.generate(), CLASSICAL, "nrf-1", "forged", 30, "n-forged")
    ok_f, why_f = ctl.request_rollback(forged, "forged token")
    tok = RollbackToken.issue(op_key, CLASSICAL, "nrf-1", "NRF PQ module outage INC-0001", 30, "n-001")
    ok_r, v_r = ctl.request_rollback(tok, "authorised")
    t_restore = time.perf_counter() if ok_r else None  # session verified and live at this instant
    time.sleep(0.15)
    replay_ok, replay_why = ctl.policy.apply_rollback(tok, "nrf-1")
    scen("S4a_unauthorised_rollback_denied", passed=denied_policy and not ok_nt and not ok_f and not replay_ok,
         summary=f"hybrid heal refused by policy; rollback without token denied ({why_nt}); forged token denied ({why_f}); "
                 f"replayed token denied ({replay_why})")
    rec_ms = round((t_restore - t_fault) * 1000, 1) if t_restore else None
    scen("S4b_authorised_rollback_restores_service",
         passed=ok_r and v_r["profile"] == CLASSICAL and ctl.degraded,
         summary=f"signed, time-limited token accepted; DEGRADED classical link up. detect={round((t_detect-t_fault)*1000,1)} ms, "
                 f"service restored={rec_ms} ms after fault",
         detect_ms=round((t_detect - t_fault) * 1000, 1), restore_ms=rec_ms)

    server.supported = [HYBRID, CLASSICAL]  # peer recovers
    ctl.policy.clear_rollback()
    server.policy.clear_rollback()
    t_m0 = time.perf_counter()
    ok, v = ctl.migrate(HYBRID, "remigrate_after_recovery")
    time.sleep(0.2)
    pdr = ctl.pdr(t_m0, time.perf_counter())
    scen("S4c_remigrate_to_hybrid", passed=ok and v["profile"] == HYBRID and not ctl.degraded and pdr == 1.0,
         summary=f"peer recovered -> back to verified hybrid, degraded flag cleared, PDR={pdr}", verdict=v)
    ctl.stop_probe()

    # ---- overhead: handshake cost classical vs hybrid (direct, 30 runs each) ------------------
    def bench(profile, n=30):
        ms, by = [], []
        for _ in range(n):
            s = t.connect(proxy.addr, Policy(min_profile=CLASSICAL), server.pub, offer=[profile])
            ms.append(s.state.handshake_ms)
            time.sleep(0.01)
            by.append(t.wire(proxy.capture, proxy._conn_id).get("handshake_bytes") or s.state.handshake_bytes)
            s.close()
        return {"median_ms": round(statistics.median(ms), 3), "p95_ms": round(sorted(ms)[int(.95 * n) - 1], 3),
                "bytes": by[0]}
    server.policy.min_profile = CLASSICAL
    R["overhead"] = {"classical": bench(CLASSICAL), "hybrid": bench(HYBRID)}
    c, h = R["overhead"]["classical"], R["overhead"]["hybrid"]
    print(f"[INFO] handshake overhead: classical {c['median_ms']} ms/{c['bytes']} B vs hybrid {h['median_ms']} ms/{h['bytes']} B")

    audit.log("demo_end")
    R["audit_chain_valid"] = AuditLog.verify_chain(audit.events)
    R["audit_events"] = len(audit.events)
    R["all_passed"] = all(s.get("passed") for s in R["scenarios"].values()) and R["audit_chain_valid"]
    (out_dir / "evidence.json").write_text(json.dumps(R, indent=2, default=str))
    cap = proxy.export_capture() if hasattr(proxy, "export_capture") else proxy.capture
    (out_dir / "wire_capture.json").write_text(json.dumps(cap, indent=1, default=str))
    (out_dir / "REPORT.md").write_text(render_report(R))
    ctl.teardown(); proxy.stop(); server.stop()
    print(f"\nALL PASSED: {R['all_passed']}   evidence -> {out_dir}")
    return R


def render_report(R: dict) -> str:
    L = ["# RAKSHA-NET Migrate: Quantum-Safe Migration Demonstrator Report", ""]
    if not R["pqc_real"]:
        L += ["> **WARNING: SIMULATED KEM. This run used a test-only stand-in with ML-KEM-768 message sizes. "
              "It provides NO post-quantum security and is not valid evidence.**", ""]
    L += [f"Transport: `{R['transport']}`  |  KEM backend: `{R['kem_backend']}`  |  Auth: `{R.get('auth','?')}`", "",
          f"Audit chain valid: **{R['audit_chain_valid']}**  |  Audit events: {R['audit_events']}  |  "
          f"Overall: **{'PASS' if R['all_passed'] else 'FAIL'}**", ""]
    if R["transport"] == "tls":
        L += ["Scope: one SBI-style link (AMF<->NRF stand-in) on real TLS 1.3. Key exchange X25519MLKEM768 "
              "(OpenSSL native), mutual authentication with an ML-DSA-65 X.509 chain under an ML-DSA-87 root, CRL "
              "checked. Group selection and verification read from the TLS stack and from raw ClientHello/ServerHello "
              "bytes. Loopback only; not a 3GPP/TEC conformance test.", ""]
    else:
        L += ["Scope: lab protocol (not TLS) with real X25519 + ML-KEM-768 and hybrid Ed25519 + ML-DSA-65 server "
              "authentication, pinned keys. Superseded for evidence purposes by `--transport tls`.", ""]
    L += [
          "| Scenario | Result | Evidence |", "|---|---|---|"]
    for n, s in R["scenarios"].items():
        L.append(f"| {n} | {'PASS' if s.get('passed') else 'FAIL'} | {s.get('summary','')} |")
    o = R["overhead"]
    L += ["", "## Handshake overhead (30 runs each, loopback)", "", "| Profile | median ms | p95 ms | handshake bytes |", "|---|---|---|---|"]
    for k in ("classical", "hybrid"):
        L.append(f"| {k} | {o[k]['median_ms']} | {o[k]['p95_ms']} | {o[k]['bytes']} |")
    L += ["", "Loopback timings exclude network RTT; NTN latency effects are Phase 5.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/migration_demo")
    ap.add_argument("--transport", choices=["lab", "tls"], default="lab")
    ap.add_argument("--pki", default="pki/out")
    a = ap.parse_args()
    run(Path(a.out), a.transport, Path(a.pki))

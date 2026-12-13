"""Repeat the migration demonstrator N times and summarise (median / p95 / pass rate).

    python scripts/run_migration_batch.py --n 20 --out results/migration_batch.csv
    python scripts/run_migration_batch.py --n 20 --transport tls --out results/migration_batch_tls.csv
"""
import argparse, csv, contextlib, io, statistics, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from migration.demo import run  # noqa: E402

ap = argparse.ArgumentParser(); ap.add_argument("--n", type=int, default=20)
ap.add_argument("--out", default="results/migration_batch.csv")
ap.add_argument("--transport", choices=["lab", "tls"], default="lab"); ap.add_argument("--pki", default="pki/out")
a = ap.parse_args()
rows = []
for i in range(a.n):
    with contextlib.redirect_stdout(io.StringIO()):
        R = run(Path(tempfile.mkdtemp()), a.transport, Path(a.pki))
    S = R["scenarios"]
    rows.append({"run": i, "transport": a.transport, "all_passed": R["all_passed"], "kem_backend": R["kem_backend"], "auth": R["auth"],
                 "migration_pdr": S["S1_migrate_to_hybrid"]["pdr"], "migration_outage_ms": S["S1_migrate_to_hybrid"]["outage_ms"],
                 "failed_migration_pdr": S["S3_failed_migration_no_outage"]["pdr_during_failure"],
                 "fault_detect_ms": S["S4b_authorised_rollback_restores_service"]["detect_ms"],
                 "restore_ms": S["S4b_authorised_rollback_restores_service"]["restore_ms"],
                 "hs_classical_ms": R["overhead"]["classical"]["median_ms"], "hs_hybrid_ms": R["overhead"]["hybrid"]["median_ms"],
                 "hs_classical_bytes": R["overhead"]["classical"]["bytes"], "hs_hybrid_bytes": R["overhead"]["hybrid"]["bytes"]})
    print(f"run {i}: passed={R['all_passed']}")
Path(a.out).parent.mkdir(parents=True, exist_ok=True)
with open(a.out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(rows)
def q(k):
    v = sorted(r[k] for r in rows); return f"median {statistics.median(v):.2f}, p95 {v[max(0,int(.95*len(v))-1)]:.2f}"
print(f"\nN={a.n}  pass rate {sum(r['all_passed'] for r in rows)}/{a.n}")
for k in ("migration_pdr", "migration_outage_ms", "fault_detect_ms", "restore_ms", "hs_classical_ms", "hs_hybrid_ms"):
    print(f"{k:22s} {q(k)}")
print(f"handshake bytes classical {rows[0]['hs_classical_bytes']} / hybrid {rows[0]['hs_hybrid_bytes']}")

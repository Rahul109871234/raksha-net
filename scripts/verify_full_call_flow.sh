#!/usr/bin/env bash
# Regenerate the full 5G SA call-flow evidence (UE + gNB + all NFs) after the 13 Dec 2026 bug-hunt fixes.
# Needs a Linux host with kernel SCTP (normal Ubuntu 22.04 / WSL2 / IIITDM lab server). No root needed.
#
#   bash scripts/verify_full_call_flow.sh          # ~25 min; prints PASS/FAIL per run and writes results/RESULTS.md
set -uo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-$HOME/py315/python/bin/python3}
export LD_LIBRARY_PATH=$HOME/_oqs/lib:${LD_LIBRARY_PATH:-}

if ! python3 -c "import socket; socket.socket(socket.AF_INET, socket.SOCK_STREAM, 132)" 2>/dev/null; then
  echo "kernel SCTP unavailable: try 'sudo modprobe sctp' (needed for N2 gNB<->AMF). Aborting."; exit 2
fi
[ -x "$HOME/o5pq/bin/open5gs-amfd" ] && [ -x "$HOME/ueransim-pq/nr-ue" ] || bash scripts/setup_lab_env.sh

L="unshare -rnm --propagation private $PY -W ignore -m lab.core"
FAIL=0
run() { $L "$@" 2>/dev/null | grep '"run"' | tee /dev/stderr | grep -q '"pass": false' && FAIL=1; }
run --profiles plain,classical-ecdsa,classical --repeats 2
run --profiles pq,pq-native,pq-suci,pq-suci-a,pq-misconfig --repeats 2
for d in 0 10 25; do
  run --topology lab/topology_distributed.yaml --profiles classical-ecdsa,classical,pq-native --repeats 2 \
      --wan-delay-ms $d --out results/distributed/wan$d
done
python3 scripts/summarize_results.py > /dev/null
$PY -m pytest tests/test_migration.py tests/test_migration_tls.py tests/test_lab_configs.py tests/test_pq_suci.py \
    tests/test_pq_oauth.py tests/test_discover.py tests/test_raksha_nf.py -q -p no:cacheprovider -W ignore | tail -1
[ $FAIL = 0 ] && echo "ALL RUNS PASSED -> results/RESULTS.md" || echo "SOME RUNS FAILED: see results/e2e/*/summary.json (checks, step_errors)"
exit $FAIL

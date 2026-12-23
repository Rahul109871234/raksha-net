#!/usr/bin/env bash
# Regenerate the full 5G SA call-flow evidence (UE + gNB + all NFs) after the 13 Dec 2026 bug-hunt fixes.
# Needs a Linux host with kernel SCTP (Ubuntu 22.04/24.04, WSL2, IIITDM lab server). No root needed for the runs.
#
#   bash scripts/verify_full_call_flow.sh
#
# Fail-closed: it prints PASS only if every expected run produced a summary.json with "pass": true.
# A tool error, a missing binary, a setup failure or a missing result is a FAIL, never a pass.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=$PWD
PY=${PY:-$HOME/py315/python/bin/python3}
export LD_LIBRARY_PATH=$HOME/_oqs/lib:${LD_LIBRARY_PATH:-}
die() { echo "FAIL: $*" >&2; exit 1; }

# ---- preflight ---------------------------------------------------------------------------------------------------
case "$REPO" in
  /mnt/[a-z]/*) echo "WARNING: repo is on a Windows drive ($REPO). Builds and pcaps on /mnt/c are slow and fragile;"
                echo "         prefer: git clone <this repo> ~/raksha-net && cd ~/raksha-net" ;;
esac
avail_gb=$(df -Pk "$HOME" | awk 'NR==2{print int($4/1048576)}')
[ "$avail_gb" -ge "${MIN_FREE_GB:-8}" ] || die "only ${avail_gb} GB free in \$HOME; the toolchain build needs about 8 GB"
for t in grep tee awk python3 gcc g++ make git curl bzip2 pkg-config unshare ip; do command -v "$t" >/dev/null || die "missing tool: $t"; done
echo ok | grep -q ok || die "basic tools fail to execute (I/O error?): run 'wsl --shutdown' in Windows, then retry"
python3 -c "import socket; socket.socket(socket.AF_INET, socket.SOCK_STREAM, 132)" 2>/dev/null \
  || die "kernel SCTP unavailable (needed for N2 gNB<->AMF): run 'sudo modprobe sctp'"
unshare -rn true 2>/dev/null || die "unprivileged user namespaces are disabled (sysctl kernel.apparmor_restrict_unprivileged_userns=0 on Ubuntu 24.04)"

# ---- toolchain (fails the script if any step fails) ------------------------------------------------------------
if [ ! -x "$HOME/o5pq/bin/open5gs-amfd" ] || [ ! -x "$HOME/ueransim-pq/nr-ue" ] || [ ! -x "$PY" ] \
   || [ ! -e pki/out-ecdsa/raksha.chain.pem ] \
   || ! "$PY" -c "import cryptography, pytest, oqs, numpy, pymongo, yaml, h2, httpx" 2>/dev/null; then
  echo "== building toolchain (first run: 30-60 min)"
  bash scripts/setup_lab_env.sh || die "setup_lab_env.sh failed; see its output above"
fi
for f in "$PY" "$HOME/o5pq/bin/open5gs-amfd" "$HOME/ueransim-pq/nr-ue" "$HOME/ueransim-pq/nr-gnb" "$HOME/ss/libexec/ipsec/charon" \
         "$HOME/mongo/usr/bin/mongod" pki/out/nrf.chain.pem pki/out/raksha.chain.pem pki/out-ecdsa/raksha.chain.pem pki/out/hnet/raksha-h1-mlkem768.ek; do
  [ -e "$f" ] || die "missing after setup: $f"
done
"$PY" -c "import cryptography, pytest, oqs, numpy, pymongo, yaml, h2, httpx" || die "python environment missing required modules (h2, httpx, oqs, ...)"
bash scripts/build_open5gs_patched.sh || die "build_open5gs_patched.sh failed; see its output above"

# ---- runs ----------------------------------------------------------------------------------------------------------
L=(unshare -rnm --propagation private "$PY" -W ignore -m lab.core)
STAMP=$(date +%s)
EXPECTED=0
run() {   # args: <out dir> <profiles csv> <repeats> [extra args...]
  local out=$1 profiles=$2 reps=$3; shift 3
  EXPECTED=$((EXPECTED + $(echo "$profiles" | tr ',' '\n' | wc -l) * reps))
  "${L[@]}" --profiles "$profiles" --repeats "$reps" --out "$out" "$@" || echo "lab.core exited non-zero ($out $profiles)"
}
run results/e2e plain,classical-ecdsa,classical 2
run results/e2e pq,pq-native,pq-suci,pq-suci-a,pq-misconfig 2
for d in 0 10 25; do
  run results/distributed/wan$d classical-ecdsa,classical,pq-native 2 --topology lab/topology_distributed.yaml --wan-delay-ms $d
done

# ---- verdict: count only fresh summaries that say pass=true ----------------------------------------------------
read -r PASSED FRESH < <("$PY" - "$STAMP" <<'EOF'
import glob, json, os, sys
stamp = float(sys.argv[1]); fresh = passed = 0
for f in glob.glob("results/e2e/*/summary.json") + glob.glob("results/distributed/wan*/*/summary.json"):
    if os.path.getmtime(f) < stamp:
        continue
    fresh += 1
    try:
        passed += json.load(open(f)).get("pass") is True
    except Exception:
        pass
print(passed, fresh)
EOF
)
# summary.json holds the LAST run of each profile per out dir; expected distinct summaries:
EXPECTED_SUMMARIES=$((8 + 3 * 3))
python3 scripts/summarize_results.py > /dev/null || die "summarize_results.py failed"
"$PY" -m pytest tests/test_migration.py tests/test_migration_tls.py tests/test_lab_configs.py tests/test_pq_suci.py \
    tests/test_pq_oauth.py tests/test_n32_sepp.py tests/test_discover.py tests/test_raksha_nf.py -q -p no:cacheprovider -W ignore | tail -1
echo "fresh summaries: $FRESH / $EXPECTED_SUMMARIES expected, passing: $PASSED"
if [ "$FRESH" -eq "$EXPECTED_SUMMARIES" ] && [ "$PASSED" -eq "$EXPECTED_SUMMARIES" ]; then
  echo "ALL RUNS PASSED -> results/RESULTS.md"
else
  die "not all runs produced a passing summary: see results/e2e/*/summary.json (checks, step_errors)"
fi

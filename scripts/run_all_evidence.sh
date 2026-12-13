#!/usr/bin/env bash
# Regenerate every evidence artefact in results/ (after scripts/setup_lab_env.sh).
set -euo pipefail
cd "$(dirname "$0")/.."
export LD_LIBRARY_PATH=$HOME/_oqs/lib:${LD_LIBRARY_PATH:-}
PY=$HOME/py315/python/bin/python3
export PKI=$PWD/pki/out SHIM=$HOME/raksha_groups_shim.so SS=$HOME/ss O5GS_ROOT=$HOME/o5gs OSSL_LIB=$HOME/ossl35/lib

echo "== tests";               $PY -m pytest tests/test_migration.py tests/test_migration_tls.py tests/test_lab_configs.py \
                                   tests/test_pq_suci.py tests/test_pq_oauth.py tests/test_discover.py -q
echo "== legacy tests";        python3 run_all_tests.py | tail -2
echo "== TLS harness";         OPENSSL=/tmp/raksha_openssl python3 scripts/tls_hybrid_evidence.py
echo "== controller (lab)";    python3 -m migration.demo --transport lab --out results/migration_demo
echo "== controller (TLS)";    $PY -m migration.demo --transport tls --pki pki/out --out results/migration_demo_tls
echo "== batches";             python3 scripts/run_migration_batch.py --n 20
                               $PY scripts/run_migration_batch.py --n 20 --transport tls --out results/migration_batch_tls.csv
echo "== security routing";    python3 scripts/run_security_routing.py --seeds 10
echo "== Open5GS SBI";         for m in hybrid classical; do unshare -rn $PY scripts/open5gs_pqc_sbi.py --mode $m --out results/open5gs_sbi | tail -1; done
echo "== N3 IPsec";            unshare -rnm --propagation private $PY scripts/n3_pq_ipsec.py --out results/n3_ipsec | tail -3
echo "== full 5G SA lab";      L="unshare -rnm --propagation private $PY -m lab.core"
                               $L --profiles plain,classical-ecdsa,classical --repeats 2 | grep '"run"'
                               $L --profiles pq,pq-native,pq-suci --repeats 2 | grep '"run"'
echo "== distributed";         for d in 0 10 25; do $L --topology lab/topology_distributed.yaml \
                                 --profiles classical-ecdsa,classical,pq-native --repeats 2 --wan-delay-ms $d \
                                 --out results/distributed/wan$d | grep '"run"'; done
echo "== summary";             python3 scripts/summarize_results.py > /dev/null && echo "results/RESULTS.md"

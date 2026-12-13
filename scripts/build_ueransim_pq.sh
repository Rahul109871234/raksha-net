#!/usr/bin/env bash
# Build UERANSIM with the RAKSHA-H1 PQ SUCI patch. The patch is written against upstream commit e22e057
# (12 Dec 2026), which already provides SecureRandomBytes() and x963kdf_ex() (used by its Profile B code).
#
#   OUT=~/ueransim-pq SRC=~/src bash scripts/build_ueransim_pq.sh
set -euo pipefail
trap 'echo "build_ueransim_pq.sh: FAILED at line $LINENO: $BASH_COMMAND" >&2' ERR
HERE=$(cd "$(dirname "$0")/.." && pwd)
OUT=${OUT:-$HOME/ueransim-pq}; SRC=${SRC:-$HOME/src}; OQS=${OQS:-$HOME/_oqs}; SCTP=${SCTP:-$HOME/o5gs/usr}
BASE=${UERANSIM_BASE:-e22e057}
export PATH=$HOME/.local/bin:$PATH
U=$SRC/UERANSIM-raksha
[ -x "$OUT/nr-ue" ] || rm -rf "$U"
if [ ! -d "$U" ]; then
  git clone -q https://github.com/aligungr/UERANSIM.git "$U"
  (cd "$U" && git checkout -q "$BASE" && git -c user.email=lab@raksha -c user.name=raksha am -q "$HERE"/open5gs/patches/ueransim/0*.patch)
fi
I="-I$SCTP/include"; L="-L$SCTP/lib/x86_64-linux-gnu -Wl,-rpath,$SCTP/lib/x86_64-linux-gnu:$OQS/lib"
cmake -G Ninja -S "$U" -B "$U/build" -DCMAKE_BUILD_TYPE=Release -DOQS_ROOT="$OQS" -DCMAKE_C_FLAGS="$I" \
      -DCMAKE_CXX_FLAGS="$I" -DCMAKE_EXE_LINKER_FLAGS="$L" >/dev/null
ninja -C "$U/build" -j"$(nproc)" nr-ue nr-gnb >/dev/null
mkdir -p "$OUT" && cp "$U/build/nr-ue" "$U/build/nr-gnb" "$OUT/"
echo "UERANSIM (RAKSHA-H1) $(git -C "$U" log --oneline -1) -> $OUT  sha256(nr-ue)=$(sha256sum "$OUT/nr-ue" | cut -c1-16)"

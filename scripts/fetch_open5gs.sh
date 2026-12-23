#!/usr/bin/env bash
# Fetch Open5GS 2.8.0 (official PPA, Ubuntu 22.04 jammy) + runtime deps and extract WITHOUT root.
#   bash scripts/fetch_open5gs.sh ~/o5gs
# On a normal machine you can instead: sudo add-apt-repository ppa:open5gs/latest && sudo apt install open5gs
set -euo pipefail
trap 'echo "fetch_open5gs.sh: FAILED at line $LINENO: $BASH_COMMAND" >&2' ERR
DEST=${1:-$HOME/o5gs}
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
case "$DEST" in /*) ;; *) DEST=$PWD/$DEST ;; esac
W=$(mktemp -d); cd "$W"
python3 "$HERE/resolve_debs.py" --cache "$W" --ppa https://ppa.launchpadcontent.net/open5gs/latest/ubuntu/ \
    open5gs-nrf open5gs-ausf open5gs-udm open5gs-nssf open5gs-bsf open5gs-scp open5gs-amf open5gs-smf \
    open5gs-upf open5gs-udr open5gs-pcf libsctp-dev libnghttp2-dev > urls.txt
mkdir -p dl "$DEST"; (cd dl && xargs -r -n1 -P6 curl -fsSLO < ../urls.txt)
for d in dl/*.deb; do dpkg -x "$d" "$DEST"; done
echo "Open5GS extracted to $DEST: $(LD_LIBRARY_PATH=$DEST/usr/lib/x86_64-linux-gnu:$DEST/usr/lib $DEST/usr/bin/open5gs-nrfd -v)"

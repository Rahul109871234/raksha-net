#!/usr/bin/env bash
# Fetch Open5GS 2.8.0 (official PPA, Ubuntu 22.04 jammy) + runtime deps and extract WITHOUT root.
#   bash scripts/fetch_open5gs.sh ~/o5gs
# On a normal machine you can instead: sudo add-apt-repository ppa:open5gs/latest && sudo apt install open5gs
set -euo pipefail
trap 'echo "fetch_open5gs.sh: FAILED at line $LINENO: $BASH_COMMAND" >&2' ERR
DEST=${1:-$HOME/o5gs}
W=$(mktemp -d); cd "$W"
U=http://archive.ubuntu.com/ubuntu/dists
P=https://ppa.launchpadcontent.net/open5gs/latest/ubuntu/dists/jammy/main/binary-amd64/Packages.gz
for x in "ppa $P" "main $U/jammy/main/binary-amd64/Packages.gz" "univ $U/jammy/universe/binary-amd64/Packages.gz" \
         "upd $U/jammy-updates/main/binary-amd64/Packages.gz"; do
  set -- $x; curl -fsSL -o "$1.gz" "$2"; gunzip -f "$1.gz"; done
python3 - open5gs-nrf open5gs-ausf open5gs-udm open5gs-nssf open5gs-bsf open5gs-scp open5gs-amf open5gs-smf \
          open5gs-upf open5gs-udr open5gs-pcf libsctp-dev libnghttp2-dev > urls.txt <<'EOF'
import re, subprocess, sys
def parse(fn, base):
    d = {}
    for blk in open(fn, encoding="utf-8", errors="replace").read().split("\n\n"):
        f = {}
        for l in blk.splitlines():
            if ":" in l and not l.startswith(" "):
                k, v = l.split(":", 1); f[k] = v.strip()
        if "Package" in f:
            f["base"] = base; d[f["Package"]] = f
    return d
U = "http://archive.ubuntu.com/ubuntu/"
idx = {}
for fn, b in [("main", U), ("univ", U), ("upd", U), ("ppa", "https://ppa.launchpadcontent.net/open5gs/latest/ubuntu/")]:
    idx.update(parse(fn, b))
inst = set(subprocess.run("dpkg-query -W -f='${Package}\n'", shell=True, capture_output=True, text=True).stdout.split())
seen, urls = set(), []
skip = {"debconf", "adduser", "lsb-base", "init-system-helpers", "mongodb-org", "libc6"}
def dep(p):
    p = p.split(":")[0]
    if p in seen or p in inst or p in skip or p not in idx: return
    seen.add(p); f = idx[p]; urls.append(f["base"] + f["Filename"])
    for alt in (f.get("Depends", "") + "," + f.get("Pre-Depends", "")).split(","):
        alt = alt.strip()
        if not alt: continue
        opts = [re.split(r"[ (]", a.strip())[0] for a in alt.split("|")]
        if any(o.split(":")[0] in inst or o in seen for o in opts): continue
        dep(opts[0])
for w in sys.argv[1:]: dep(w)
print("\n".join(urls))
EOF
mkdir -p dl "$DEST"; (cd dl && xargs -n1 -P6 curl -fsSLO < ../urls.txt)
for d in dl/*.deb; do dpkg -x "$d" "$DEST"; done
echo "Open5GS extracted to $DEST: $(LD_LIBRARY_PATH=$DEST/usr/lib/x86_64-linux-gnu:$DEST/usr/lib $DEST/usr/bin/open5gs-nrfd -v)"

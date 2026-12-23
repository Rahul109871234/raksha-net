#!/usr/bin/env python3
"""Resolve Ubuntu .deb URLs (with dependencies) from apt Packages indexes, without root or apt.

    python3 scripts/resolve_debs.py --cache DIR [--ppa URL] PKG...  > urls.txt

Rules (shared by fetch_open5gs.sh and build_open5gs_patched.sh):
  * Requested packages are ALWAYS included, even if the host has them installed. The private root must be complete
    whatever the host state (an Ubuntu 24.04 host with -dev packages installed used to yield an empty list).
  * Dependencies are skipped if the host already has the package (by name or Provides). Ubuntu 24.04 renamed many
    libraries (t64 transition), so 'libfoo1t64' installed counts as 'libfoo1'.
  * Toolchain and glibc packages are never extracted: their headers would shadow the host compiler's.
Exits non-zero (with a message) if a requested package is unknown or the result is empty.
"""
import argparse
import gzip
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

UBU = "http://archive.ubuntu.com/ubuntu/"
NEVER = re.compile(r"^(libc6(-dev)?|libc-dev-bin|linux-libc-dev|libcrypt-dev|libcrypt1|gcc(-\d+)?(-base)?|g\+\+.*|cpp.*|"
                   r"libgcc.*|libstdc\+\+.*|binutils.*|libbinutils|dpkg|perl(-base)?|debconf|adduser|lsb-base|"
                   r"init-system-helpers|mongodb-org.*|libssl-dev|libssl3)$")


def parse(text):
    d = {}
    for blk in text.split("\n\n"):
        f = {}
        for line in blk.splitlines():
            if ":" in line and not line.startswith(" "):
                k, v = line.split(":", 1)
                f[k] = v.strip()
        if "Package" in f:
            d[f["Package"]] = f
    return d


def fetch(url, dest: Path) -> str:
    if not dest.exists():
        urllib.request.urlretrieve(url, dest)
    return gzip.decompress(dest.read_bytes()).decode("utf-8", "replace")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pkgs", nargs="+")
    ap.add_argument("--suite", default="jammy")
    ap.add_argument("--cache", required=True)
    ap.add_argument("--ppa", default=None, help="e.g. https://ppa.launchpadcontent.net/open5gs/latest/ubuntu/")
    a = ap.parse_args()
    cache = Path(a.cache); cache.mkdir(parents=True, exist_ok=True)
    idx = {}
    for comp in (f"dists/{a.suite}/main", f"dists/{a.suite}/universe", f"dists/{a.suite}-updates/main",
                 f"dists/{a.suite}-updates/universe"):
        for k, v in parse(fetch(f"{UBU}{comp}/binary-amd64/Packages.gz", cache / (comp.replace("/", "_") + ".gz"))).items():
            v["base"] = UBU
            idx[k] = v                                   # later (updates) wins
    if a.ppa:
        for k, v in parse(fetch(f"{a.ppa}dists/{a.suite}/main/binary-amd64/Packages.gz", cache / "ppa.gz")).items():
            v["base"] = a.ppa
            idx[k] = v
    q = subprocess.run(["dpkg-query", "-W", "-f=${Package}\t${Provides}\n"], capture_output=True, text=True).stdout
    host = set()
    for line in q.splitlines():
        name, _, prov = line.partition("\t")
        host.add(name)
        host.add(re.sub(r"t64$", "", name))              # libfoo1t64 satisfies libfoo1
        for p in prov.split(","):
            p = p.strip().split(" ")[0]
            if p:
                host.add(p); host.add(re.sub(r"t64$", "", p))
    missing = [p for p in a.pkgs if p not in idx]
    if missing:
        sys.exit(f"resolve_debs: not in {a.suite} indexes: {' '.join(missing)}")
    seen, out = set(), []

    def add(p, forced=False):
        p = p.split(":")[0]
        if p in seen or p not in idx or NEVER.match(p) or (not forced and p in host):
            return
        seen.add(p)
        out.append(idx[p]["base"] + idx[p]["Filename"])
        for alt in (idx[p].get("Depends", "") + "," + idx[p].get("Pre-Depends", "")).split(","):
            opts = [re.split(r"[ (]", x.strip())[0] for x in alt.split("|") if x.strip()]
            if opts and not any(o.split(":")[0] in host or o in seen or NEVER.match(o) for o in opts):
                add(opts[0])
    for p in a.pkgs:
        add(p, forced=True)
    if not out:
        sys.exit("resolve_debs: empty result")
    print("\n".join(out))


if __name__ == "__main__":
    main()

#!/usr/bin/env bash
# Build Open5GS v2.8.0 from source with the RAKSHA-NET patches, linked against OpenSSL >= 3.5, an OpenSSL-backed
# libcurl and liboqs. No root: build dependencies are extracted from Ubuntu 22.04 .debs into a private dev root.
#
#   PREFIX=~/o5pq SRC=~/src DEVROOT=~/devroot bash scripts/build_open5gs_patched.sh
# Needs (from scripts/setup_lab_env.sh): ~/ossl35, ~/_oqs, ~/curl35 (built below if missing), meson+ninja (pip).
set -euo pipefail
trap 'echo "build_open5gs_patched.sh: FAILED at line $LINENO: $BASH_COMMAND" >&2' ERR
HERE=$(cd "$(dirname "$0")/.." && pwd)
PREFIX=${PREFIX:-$HOME/o5pq}; SRC=${SRC:-$HOME/src}; DEVROOT=${DEVROOT:-$HOME/devroot}
OSSL=${OSSL:-$HOME/ossl35}; OQS=${OQS:-$HOME/_oqs}; CURL35=${CURL35:-$HOME/curl35}
mkdir -p "$SRC" "$DEVROOT"; export PATH=$HOME/.local/bin:$DEVROOT/usr/bin:$PATH
pip install --user --break-system-packages -q meson ninja

# 1. Build dependencies (-dev packages + flex/bison) extracted without root
if [ ! -e "$DEVROOT/usr/include/gnutls/gnutls.h" ]; then
  rm -rf "$DEVROOT"; mkdir -p "$DEVROOT"
  W=$(mktemp -d); U=http://archive.ubuntu.com/ubuntu/dists
  for x in "main $U/jammy/main/binary-amd64/Packages.gz" "univ $U/jammy/universe/binary-amd64/Packages.gz" \
           "upd $U/jammy-updates/main/binary-amd64/Packages.gz"; do set -- $x; curl -fsSL -o "$W/$1.gz" "$2"; gunzip -f "$W/$1.gz"; done
  (cd "$W" && python3 - libgnutls28-dev libmicrohttpd-dev libmongoc-dev libbson-dev libyaml-dev libtalloc-dev \
      libsctp-dev libnghttp2-dev libidn-dev libgcrypt20-dev flex bison libtins-dev libpcap-dev m4 > urls.txt <<'EOF'
import re, subprocess, sys
def parse(fn):
    d = {}
    for blk in open(fn, encoding="utf-8", errors="replace").read().split("\n\n"):
        f = {k: v.strip() for k, v in (l.split(":", 1) for l in blk.splitlines() if ":" in l and not l.startswith(" "))}
        if "Package" in f: d[f["Package"]] = f
    return d
idx = {}
for fn in ("main", "univ", "upd"): idx.update(parse(fn))
inst = set(subprocess.run("dpkg-query -W -f='${Package}\n'", shell=True, capture_output=True, text=True).stdout.split())
seen, out = set(), []
def dep(p):
    p = p.split(":")[0]
    if p in seen or p in inst or p not in idx: return
    seen.add(p); out.append("http://archive.ubuntu.com/ubuntu/" + idx[p]["Filename"])
    for alt in (idx[p].get("Depends", "") + "," + idx[p].get("Pre-Depends", "")).split(","):
        opts = [re.split(r"[ (]", a.strip())[0] for a in alt.split("|") if a.strip()]
        if opts and not any(o.split(":")[0] in inst or o in seen for o in opts): dep(opts[0])
for w in sys.argv[1:]: dep(w)
print("\n".join(out))
EOF
  ) ; (cd "$W" && mkdir -p dl && cd dl && xargs -n1 -P6 curl -fsSLO < ../urls.txt && for d in *.deb; do dpkg -x "$d" "$DEVROOT"; done)
  L=$DEVROOT/usr/lib/x86_64-linux-gnu
  # never build against the distro's OpenSSL 3.0 headers/pc files: OpenSSL >= 3.5 comes from $OSSL
  mkdir -p "$DEVROOT/disabled"; mv "$L"/pkgconfig/{libssl,libcrypto,openssl}.pc "$DEVROOT/usr/include/openssl" "$DEVROOT/disabled/" 2>/dev/null || true
  sed -i "s#^prefix=/usr\$#prefix=$DEVROOT/usr#; s#=/usr/include#=$DEVROOT/usr/include#g; s#=/usr/lib#=$DEVROOT/usr/lib#g; s#-I/usr/include#-I$DEVROOT/usr/include#g" "$L"/pkgconfig/*.pc
  for f in $(find "$L" -maxdepth 1 -type l); do [ -e "$f" ] || { b=$(basename "$(readlink "$f")"); for d in /usr/lib/x86_64-linux-gnu /lib/x86_64-linux-gnu; do [ -e "$d/$b" ] && ln -sf "$d/$b" "$f" && break; done; }; done
  rm -f "$L/libnghttp2.a"; ln -sf /usr/lib/x86_64-linux-gnu/libnghttp2.so.14 "$L/libnghttp2.so"
  # runtime-only deps of libmongoc that the distro does not ship by default
  for p in libmongocrypt0 libkms-message0 libmongoc-1.0-0 libbson-1.0-0; do :; done
fi

# 2. libcurl (OpenSSL 3.5 backend) as a normal shared library with pkg-config
if [ ! -e "$CURL35/lib/libcurl.so.4" ]; then
  rm -rf "$SRC/curl-8.11.1"
  [ -d "$SRC/curl-8.11.1" ] || { curl -fsSL https://github.com/curl/curl/releases/download/curl-8_11_1/curl-8.11.1.tar.gz | tar xz -C "$SRC"; }
  (cd "$SRC/curl-8.11.1" && CPPFLAGS="-I$DEVROOT/usr/include" LDFLAGS="-L$DEVROOT/usr/lib/x86_64-linux-gnu" ./configure \
     --prefix="$CURL35" --with-openssl="$OSSL" --with-nghttp2="$DEVROOT/usr" --without-libpsl --without-zlib --without-brotli \
     --without-zstd --without-libidn2 --disable-ldap --disable-manual --disable-docs --without-librtmp --without-libssh2 \
     >/dev/null && make -j"$(nproc)" LDFLAGS="-L$OSSL/lib -Wl,-rpath,$OSSL/lib:$CURL35/lib -L$DEVROOT/usr/lib/x86_64-linux-gnu" >/dev/null \
     && make install >/dev/null)
fi

# 3. Open5GS v2.8.0 + RAKSHA patches
O5=$SRC/open5gs-raksha
if [ ! -x "$PREFIX/bin/open5gs-amfd" ]; then rm -rf "$O5"; fi   # rebuild from scratch unless installed
if [ ! -d "$O5" ]; then
  git clone -q --depth 1 --branch v2.8.0 https://github.com/open5gs/open5gs.git "$O5"
  (cd "$O5" && git -c user.email=lab@raksha -c user.name=raksha am -q "$HERE"/open5gs/patches/000*.patch)
fi
PCP=$OQS/lib/pkgconfig:$OSSL/lib/pkgconfig:$CURL35/lib/pkgconfig:$DEVROOT/usr/lib/x86_64-linux-gnu/pkgconfig:$DEVROOT/usr/share/pkgconfig
RP="$PREFIX/lib/x86_64-linux-gnu:$OSSL/lib:$CURL35/lib:$OQS/lib:$DEVROOT/usr/lib/x86_64-linux-gnu"
export BISON_PKGDATADIR=$DEVROOT/usr/share/bison M4=$DEVROOT/usr/bin/m4 PKG_CONFIG_PATH=$PCP
cd "$O5"
[ -d build ] || meson setup build --prefix="$PREFIX" -Dpkg_config_path="$PCP" \
   -Dc_args="-I$DEVROOT/usr/include -I$DEVROOT/usr/include/x86_64-linux-gnu" \
   -Dc_link_args="-L$DEVROOT/usr/lib/x86_64-linux-gnu -Wl,-rpath,$RP" >/dev/null
ninja -C build -j"$(nproc)" >/dev/null
ninja -C build install >/dev/null
V=$(LD_LIBRARY_PATH= "$PREFIX/bin/open5gs-nrfd" -v | sed -n 1p)
echo "patched Open5GS: $V -> $PREFIX"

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
if python3 -m pip install --help 2>/dev/null | grep -q -- '--break-system-packages'; then
  python3 -m pip install --user --break-system-packages -q meson ninja
else
  python3 -m pip install --user -q meson ninja
fi

# 1. Build dependencies (-dev packages + flex/bison) extracted without root
if [ ! -e "$DEVROOT/.raksha-complete" ]; then      # marker written only after a fully successful extraction
  rm -rf "$DEVROOT"; mkdir -p "$DEVROOT"
  W=$(mktemp -d)
  python3 "$HERE/scripts/resolve_debs.py" --cache "$W" libgnutls28-dev libmicrohttpd-dev libmongoc-dev libbson-dev \
      libyaml-dev libtalloc-dev libsctp-dev libnghttp2-dev libidn-dev libgcrypt20-dev flex bison libtins-dev \
      libpcap-dev m4 > "$W/urls.txt"
  echo "devroot: $(wc -l < "$W/urls.txt") packages"
  (mkdir -p "$W/dl" && cd "$W/dl" && xargs -r -n1 -P6 curl -fsSLO < "$W/urls.txt")
  for d in "$W"/dl/*.deb; do dpkg -x "$d" "$DEVROOT"; done
  L=$DEVROOT/usr/lib/x86_64-linux-gnu
  # never build against the distro's OpenSSL 3.0 headers/pc files: OpenSSL >= 3.5 comes from $OSSL
  mkdir -p "$DEVROOT/disabled"; mv "$L"/pkgconfig/{libssl,libcrypto,openssl}.pc "$DEVROOT/usr/include/openssl" "$DEVROOT/disabled/" 2>/dev/null || true
  for pc in "$L"/pkgconfig/*.pc "$DEVROOT"/usr/share/pkgconfig/*.pc; do
    [ -e "$pc" ] && sed -i "s#^prefix=/usr\$#prefix=$DEVROOT/usr#; s#=/usr/include#=$DEVROOT/usr/include#g; s#=/usr/lib#=$DEVROOT/usr/lib#g; s#-I/usr/include#-I$DEVROOT/usr/include#g" "$pc"
  done
  for h in gnutls/gnutls.h mongoc/mongoc.h yaml.h talloc.h netinet/sctp.h nghttp2/nghttp2.h microhttpd.h; do
    [ -e "$DEVROOT/usr/include/$h" ] || [ -e "$DEVROOT/usr/include/libmongoc-1.0/$h" ] \
      || { echo "devroot incomplete: missing $h" >&2; exit 1; }
  done
  [ -x "$DEVROOT/usr/bin/bison" ] && [ -x "$DEVROOT/usr/bin/flex" ] || { echo "devroot: bison/flex missing" >&2; exit 1; }
  rm -rf "$W"; touch "$DEVROOT/.raksha-complete"
fi

# Repair broken jammy .so symlinks against host/devroot SONAMEs and drop shadowed static archives (.a)
_fix_devroot_links() {
  local dirs=("$DEVROOT/usr/lib/x86_64-linux-gnu" "$DEVROOT/lib/x86_64-linux-gnu" /usr/lib/x86_64-linux-gnu /lib/x86_64-linux-gnu)
  local L f b c d m target stem mode
  for L in "$DEVROOT/usr/lib/x86_64-linux-gnu" "$DEVROOT/lib/x86_64-linux-gnu"; do
    [ -d "$L" ] || continue
    for f in "$L"/*; do
      [ -L "$f" ] && [ ! -e "$f" ] || continue
      b=$(basename "$(readlink "$f")")
      case "$b" in libssl*|libcrypto*) continue ;; esac
      target=""
      for mode in exact glob; do
        c="$b"
        while [ -z "$target" ]; do
          for d in "${dirs[@]}"; do
            if [ "$mode" = exact ]; then
              if [ -e "$d/$c" ]; then target="$d/$c"; break; fi
            else
              for m in "$d/$c".*; do
                if [ -e "$m" ]; then target="$m"; break; fi
              done
              [ -n "$target" ] && break
            fi
          done
          [ -n "$target" ] && break
          case "$c" in *.so.*.*) c="${c%.*}" ;; *) break ;; esac
        done
        [ -n "$target" ] && break
      done
      if [ -z "$target" ]; then
        stem="${f##*/}"
        for d in "${dirs[@]}"; do
          for m in "$d/$stem".[0-9]*; do
            if [ -e "$m" ]; then target="$m"; break; fi
          done
          [ -n "$target" ] && break
        done
      fi
      if [ -n "$target" ]; then ln -sf "$target" "$f"; fi
    done
    for f in "$L"/*.a; do
      if [ -e "$f" ] && [ -e "${f%.a}.so" ]; then rm -f "$f"; fi
    done
  done
}
_fix_devroot_links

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
PATCH_STAMP=$(sha256sum "$HERE"/open5gs/patches/000*.patch | sha256sum | awk '{print $1}')
STAMP_FILE=$PREFIX/.raksha-patches.sha256
if [ -x "$PREFIX/bin/open5gs-amfd" ] && [ "$(cat "$STAMP_FILE" 2>/dev/null || true)" = "$PATCH_STAMP" ]; then
  V=$(LD_LIBRARY_PATH= "$PREFIX/bin/open5gs-nrfd" -v | sed -n 1p)
  echo "patched Open5GS (up to date): $V -> $PREFIX"
  exit 0
fi
rm -rf "$O5"
if [ ! -d "$O5" ]; then
  git clone -q --depth 1 --branch v2.8.0 https://github.com/open5gs/open5gs.git "$O5"
  (cd "$O5" && git -c user.email=lab@raksha -c user.name=raksha am -q "$HERE"/open5gs/patches/000*.patch)
fi
PCP=$OQS/lib/pkgconfig:$OSSL/lib/pkgconfig:$CURL35/lib/pkgconfig:$DEVROOT/usr/lib/x86_64-linux-gnu/pkgconfig:$DEVROOT/usr/share/pkgconfig
RP="$PREFIX/lib/x86_64-linux-gnu:$OSSL/lib:$CURL35/lib:$OQS/lib:$DEVROOT/usr/lib/x86_64-linux-gnu:$DEVROOT/lib/x86_64-linux-gnu"
export BISON_PKGDATADIR=$DEVROOT/usr/share/bison M4=$DEVROOT/usr/bin/m4 PKG_CONFIG_PATH=$PCP
LOG=$SRC/open5gs-build.log
: > "$LOG"
_run_log() {
  if ! "$@" >>"$LOG" 2>&1; then
    tail -n 60 "$LOG" >&2
    echo "full log: $LOG" >&2
    return 1
  fi
}
cd "$O5"
[ -d build ] || _run_log meson setup build --prefix="$PREFIX" -Dpkg_config_path="$PCP" \
   -Dc_args="-I$DEVROOT/usr/include -I$DEVROOT/usr/include/x86_64-linux-gnu" \
   -Dc_link_args="-L$DEVROOT/usr/lib/x86_64-linux-gnu -L$DEVROOT/lib/x86_64-linux-gnu -Wl,-rpath,$RP"
_run_log ninja -C build -j"$(nproc)"
_run_log ninja -C build install
mkdir -p "$PREFIX" && printf '%s\n' "$PATCH_STAMP" > "$STAMP_FILE"
V=$(LD_LIBRARY_PATH= "$PREFIX/bin/open5gs-nrfd" -v | sed -n 1p)
echo "patched Open5GS: $V -> $PREFIX"

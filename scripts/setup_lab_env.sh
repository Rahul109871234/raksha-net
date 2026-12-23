#!/usr/bin/env bash
# RAKSHA-NET lab environment, no root required (Ubuntu 22.04 / WSL2). Each step is the one that was
# actually used to produce the results in results/ on 12-13 Dec 2026.
#
#   bash scripts/setup_lab_env.sh            # installs into $HOME
#
# Produces:
#   ~/_oqs        liboqs 0.15.0 (ML-KEM-768, ML-DSA-65) for the lab transport / liboqs-python
#   ~/ossl35      OpenSSL 3.5.4 shared build (Open5GS NRF, strongSwan, pki/make_pki.py)
#   ~/py315       Python 3.15 (python-build-standalone, linked to OpenSSL 3.5.x: SSLContext.set_groups)
#   ~/ss          strongSwan 6.2.0 (ml + openssl plugins, kernel-netlink, vici)
#   ~/o5gs        Open5GS 2.8.0 packages extracted (all 5GC NFs + libsctp/nghttp2 headers)
#   ~/pqcurl      drop-in libcurl-gnutls.so.4 built on OpenSSL 3.5 (Open5GS SBI clients go post-quantum)
#   ~/mongo       MongoDB 7.0 server (UDR / PCF subscriber store)
#   ~/ueransim    UERANSIM gNB + UE simulator
set -euo pipefail
trap 'echo "setup_lab_env.sh: FAILED at line $LINENO: $BASH_COMMAND" >&2' ERR
J=$(nproc); SRC=${SRC:-$HOME/src}; mkdir -p "$SRC"
for tool in gcc g++ make cmake git curl bzip2 pkg-config unshare ip; do
  command -v "$tool" >/dev/null || { echo "setup_lab_env.sh: missing prerequisite '$tool' (install build-essential pkg-config bzip2 curl git iproute2)" >&2; exit 1; }
done
_pip_user() {
  if python3 -m pip install --help 2>/dev/null | grep -q -- '--break-system-packages'; then
    python3 -m pip install --user --break-system-packages "$@"
  else
    python3 -m pip install --user "$@"
  fi
}
_pip_user cmake ninja >/dev/null; export PATH=$HOME/.local/bin:$PATH

# 1. liboqs (no OpenSSL dependency, shared) + Python wrapper
if [ ! -e "$HOME/_oqs/lib/liboqs.so" ]; then
  rm -rf "$SRC/liboqs"   # never reuse a half-built tree (a crashed build leaves corrupt generated files)
  git clone --depth 1 --branch 0.15.0 https://github.com/open-quantum-safe/liboqs.git "$SRC/liboqs"
  cmake -GNinja -S "$SRC/liboqs" -B "$SRC/liboqs/build" -DBUILD_SHARED_LIBS=ON -DOQS_USE_OPENSSL=OFF \
        -DOQS_BUILD_ONLY_LIB=ON -DOQS_MINIMAL_BUILD="KEM_ml_kem_768;SIG_ml_dsa_65" -DCMAKE_INSTALL_PREFIX="$HOME/_oqs"
  cmake --build "$SRC/liboqs/build" -j"$J" && cmake --install "$SRC/liboqs/build"
fi
_pip_user liboqs-python cryptography pytest numpy pyyaml >/dev/null
echo "export LD_LIBRARY_PATH=\$HOME/_oqs/lib:\${LD_LIBRARY_PATH:-}   # liboqs"

# 2. OpenSSL 3.5 (shared)
if [ ! -x "$HOME/ossl35/bin/openssl" ]; then
  curl -fsSL -o "$SRC/openssl-3.5.4.tar.gz" https://github.com/openssl/openssl/releases/download/openssl-3.5.4/openssl-3.5.4.tar.gz
  rm -rf "$SRC/openssl-3.5.4" "$HOME/ossl35"; tar xzf "$SRC/openssl-3.5.4.tar.gz" -C "$SRC"
  (cd "$SRC/openssl-3.5.4" && ./Configure --prefix="$HOME/ossl35" --libdir=lib shared no-docs no-tests \
     && make -j"$J" && make install_sw) >/dev/null
fi

# 3. Python 3.15 on OpenSSL 3.5 (for migration/tls_link.py and the SBI sidecar)
if [ ! -x "$HOME/py315/python/bin/python3" ]; then
  T=20261211; V=3.15.3; ARCH=$(uname -m)
  case "$ARCH" in
    x86_64|aarch64) ;;
    *) echo "setup_lab_env.sh: unsupported architecture '$ARCH' for python-build-standalone" >&2; exit 1 ;;
  esac
  curl -fsSL -o "$SRC/py.tgz" "https://github.com/astral-sh/python-build-standalone/releases/download/$T/cpython-$V%2B$T-$ARCH-unknown-linux-gnu-install_only.tar.gz"
  rm -rf "$HOME/py315.tmp" "$HOME/py315"; mkdir -p "$HOME/py315.tmp" && tar xzf "$SRC/py.tgz" -C "$HOME/py315.tmp" \
    && mv "$HOME/py315.tmp" "$HOME/py315"   # atomic: a partial extract never looks installed
fi
LD_LIBRARY_PATH=$HOME/_oqs/lib:${LD_LIBRARY_PATH:-} "$HOME/py315/python/bin/python3" -c \
  "import cryptography, pytest, oqs, numpy, pymongo, yaml, h2, httpx" 2>/dev/null \
  || "$HOME/py315/python/bin/python3" -m pip install -q cryptography pytest liboqs-python numpy pymongo pyyaml h2 "httpx[http2]"
"$HOME/py315/python/bin/python3" -c "import ssl; assert hasattr(ssl.SSLContext,'set_groups'); print('python ssl:', ssl.OPENSSL_VERSION)"

# 4. strongSwan 6.2.0
if [ ! -x "$HOME/ss/libexec/ipsec/charon" ]; then
  curl -fsSL -o "$SRC/strongswan-6.2.0.tar.bz2" https://download.strongswan.org/strongswan-6.2.0.tar.bz2
  rm -rf "$SRC/strongswan-6.2.0"; tar xjf "$SRC/strongswan-6.2.0.tar.bz2" -C "$SRC"
  (cd "$SRC/strongswan-6.2.0" && CPPFLAGS=-I$HOME/ossl35/include LDFLAGS="-L$HOME/ossl35/lib -Wl,-rpath,$HOME/ossl35/lib" \
     ./configure --prefix="$HOME/ss" --sysconfdir="$HOME/ss/etc" --with-piddir="$HOME/ss/run" --disable-gmp \
       --enable-openssl --enable-ml --disable-stroke --enable-swanctl --enable-vici \
     && make -j"$J" && make install) >/dev/null
fi

# 5. Open5GS 2.8.0 (official PPA packages, extracted)
[ -x "$HOME/o5gs/usr/bin/open5gs-nrfd" ] || bash "$(dirname "$0")/fetch_open5gs.sh" "$HOME/o5gs"

# 6. Drop-in PQ libcurl: same soname + symbol version (CURL_GNUTLS_3) as Ubuntu's libcurl-gnutls, but OpenSSL 3.5
if [ ! -e "$HOME/pqcurl/libcurl-gnutls.so.4" ]; then
  D=$HOME/o5gs/usr
  NGH2_SO=$(ls "$D"/lib/x86_64-linux-gnu/libnghttp2.so.14* /usr/lib/x86_64-linux-gnu/libnghttp2.so.14* 2>/dev/null | head -n1)
  [ -n "$NGH2_SO" ] || { echo "setup_lab_env.sh: libnghttp2.so.14 not found in $D or /usr/lib" >&2; exit 1; }
  ln -sf "$NGH2_SO" "$D/lib/x86_64-linux-gnu/libnghttp2.so"
  rm -f "$D/lib/x86_64-linux-gnu/libnghttp2.a"
  curl -fsSL -o "$SRC/curl.tgz" https://github.com/curl/curl/releases/download/curl-8_11_1/curl-8.11.1.tar.gz
  rm -rf "$SRC/curl-8.11.1"; tar xzf "$SRC/curl.tgz" -C "$SRC"
  (cd "$SRC/curl-8.11.1" && CPPFLAGS="-I$D/include" LDFLAGS="-L$D/lib/x86_64-linux-gnu" ./configure --with-openssl="$HOME/ossl35" \
     --with-nghttp2="$D" --enable-shared --disable-static --without-libpsl --without-zlib --without-brotli --without-zstd \
     --without-libidn2 --disable-ldap --disable-manual --disable-docs --without-librtmp --without-libssh2 \
     && make -j"$J" -C lib) >/dev/null
  mkdir -p "$HOME/pqcurl"; printf 'CURL_GNUTLS_3 {\n  global: curl_*;\n  local: *;\n};\n' > "$HOME/pqcurl/curl.map"
  gcc -shared -o "$HOME/pqcurl/libcurl-gnutls.so.4" -Wl,-soname,libcurl-gnutls.so.4 -Wl,--version-script="$HOME/pqcurl/curl.map" \
      "$SRC"/curl-8.11.1/lib/.libs/*.o "$SRC"/curl-8.11.1/lib/*/.libs/*.o -L"$HOME/ossl35/lib" -lssl -lcrypto \
      "$NGH2_SO" -lpthread -Wl,-rpath,"$HOME/ossl35/lib:$D/lib/x86_64-linux-gnu"
fi

# 7. MongoDB 7.0 server (official apt repo package, extracted)
if [ ! -x "$HOME/mongo/usr/bin/mongod" ]; then
  M=https://repo.mongodb.org/apt/ubuntu/dists/jammy/mongodb-org/7.0/multiverse/binary-amd64
  # no early-exit in the pipeline: with pipefail, awk's 'exit' SIGPIPEs gunzip and aborts the script silently
  curl -fsSL -o "$SRC/mongo-Packages.gz" "$M/Packages.gz"
  F=$(gunzip -c "$SRC/mongo-Packages.gz" | awk '/^Package: mongodb-org-server$/{f=1} f&&/^Filename:/{print $2; f=0}' | sort -V | sed -n '$p')   # newest version
  [ -n "$F" ] || { echo "setup: mongodb-org-server not found in $M" >&2; exit 1; }
  curl -fsSL -o "$SRC/mongo.deb" "https://repo.mongodb.org/apt/ubuntu/$F"; mkdir -p "$HOME/mongo"; dpkg -x "$SRC/mongo.deb" "$HOME/mongo"
fi

# 8. UERANSIM (gNB + UE, pinned to verified base commit e22e057)
if [ ! -x "$HOME/ueransim/nr-ue" ]; then
  rm -rf "$SRC/UERANSIM"; git clone -q https://github.com/aligungr/UERANSIM.git "$SRC/UERANSIM"
  git -C "$SRC/UERANSIM" checkout -q "${UERANSIM_BASE:-e22e057}"
  I="-I$HOME/o5gs/usr/include"; L="-L$HOME/o5gs/usr/lib/x86_64-linux-gnu -Wl,-rpath,$HOME/o5gs/usr/lib/x86_64-linux-gnu"
  cmake -G Ninja -S "$SRC/UERANSIM" -B "$SRC/UERANSIM/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS="$I" \
        -DCMAKE_CXX_FLAGS="$I" -DCMAKE_EXE_LINKER_FLAGS="$L" >/dev/null
  ninja -C "$SRC/UERANSIM/build" -j"$J" >/dev/null
  mkdir -p "$HOME/ueransim"; cp "$SRC"/UERANSIM/build/nr-{gnb,ue,cli} "$HOME/ueransim/"
fi

# 9. Agility shim + PKI
cc -shared -fPIC -O2 -I"$HOME/ossl35/include" "$(dirname "$0")/../open5gs/agility_shim/raksha_groups_shim.c" \
   -o "$HOME/raksha_groups_shim.so" -ldl
cat > /tmp/raksha_openssl <<EOF
#!/bin/sh
LD_LIBRARY_PATH=$HOME/ossl35/lib exec $HOME/ossl35/bin/openssl "\$@"
EOF
chmod +x /tmp/raksha_openssl
OPENSSL=/tmp/raksha_openssl python3 "$(dirname "$0")/../pki/make_pki.py" --out "$(dirname "$0")/../pki/out" >/dev/null
# 10. Patched Open5GS (TLS groups + min_version + PQ SUCI + OAuth2) and UERANSIM (PQ SUCI)
bash "$(dirname "$0")/build_open5gs_patched.sh"
[ -x "$HOME/ueransim-pq/nr-ue" ] || bash "$(dirname "$0")/build_ueransim_pq.sh"
[ -e "$(dirname "$0")/../pki/out/hnet/raksha-h1-mlkem768.ek" ] || \
  (cd "$(dirname "$0")/.." && LD_LIBRARY_PATH=$HOME/_oqs/lib "$HOME/py315/python/bin/python3" -m migration.pq_suci keygen --dir pki/out/hnet)
[ -e "$(dirname "$0")/../pki/out-ecdsa/raksha.chain.pem" ] || OPENSSL=/tmp/raksha_openssl python3 "$(dirname "$0")/../pki/make_pki.py" --out "$(dirname "$0")/../pki/out-ecdsa" --sig ecdsa >/dev/null
echo "Lab environment ready. Run: bash scripts/run_all_evidence.sh"

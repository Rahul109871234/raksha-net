/*
 * RAKSHA-NET crypto-agility shim for unmodified Open5GS SBI servers.
 *
 * Open5GS v2.8.0 lib/sbi/nghttp2-server.c:265 calls
 *     SSL_CTX_set1_curves_list(ssl_ctx, "P-256");
 * which pins SBI key exchange to P-256 even when the process is linked to OpenSSL >= 3.5,
 * so hybrid post-quantum groups can never be negotiated.
 *
 * SSL_CTX_set1_curves_list() is a macro for SSL_CTX_ctrl(ctx, SSL_CTRL_SET_GROUPS_LIST, 0, list).
 * This shim intercepts that one control command and substitutes the group list from the
 * RAKSHA_TLS_GROUPS environment variable (default "X25519MLKEM768"), i.e. the operator's
 * crypto policy. Every other SSL_CTX_ctrl call is passed through untouched.
 *
 * Build:  cc -shared -fPIC -O2 -I$OSSL/include raksha_groups_shim.c -o raksha_groups_shim.so -ldl
 * Use:    LD_PRELOAD=./raksha_groups_shim.so RAKSHA_TLS_GROUPS=X25519MLKEM768 open5gs-nrfd ...
 *
 * LAB TECHNIQUE. The production fix is the upstream patch in ../patches/ (configurable groups).
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <openssl/ssl.h>

typedef long (*ctrl_fn)(SSL_CTX *, int, long, void *);

long SSL_CTX_ctrl(SSL_CTX *ctx, int cmd, long larg, void *parg)
{
    static ctrl_fn real = NULL;
    if (!real)
        real = (ctrl_fn)dlsym(RTLD_NEXT, "SSL_CTX_ctrl");

    if (cmd == SSL_CTRL_SET_GROUPS_LIST) {
        const char *policy = getenv("RAKSHA_TLS_GROUPS");
        if (!policy || !*policy)
            policy = "X25519MLKEM768";
        fprintf(stderr, "[raksha-shim] SBI groups requested by application: \"%s\" -> policy: \"%s\"\n",
                parg ? (const char *)parg : "(null)", policy);
        return real(ctx, cmd, larg, (void *)policy);
    }
    return real(ctx, cmd, larg, parg);
}

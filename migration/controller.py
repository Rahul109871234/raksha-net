"""Migration controller: make-before-break migration, verification, downgrade rejection,
authenticated rollback, and continuity measurement (probe PDR)."""
from __future__ import annotations

import struct
import threading
import time
from typing import Optional

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .audit import AuditLog
from .link import HandshakeError, Session
from .policy import CLASSICAL, HYBRID, Policy, RollbackToken
from .proxy import FaultProxy
from .verifier import verify_session


class Controller:
    def __init__(self, via: FaultProxy, server, policy: Policy, operator_key: Ed25519PrivateKey, audit: AuditLog,
                 transport=None):
        self.via, self.server, self.policy, self.op_key, self.audit = via, server, policy, operator_key, audit
        if transport is None:
            from .link import _lab_transport
            transport = _lab_transport()
        self.t = transport
        self.session: Optional[Session] = None
        self.degraded = False
        self._lock = threading.Lock()
        self.probes: list[tuple[float, bool]] = []
        self._probing = False
        self._seq = 0

    # ---------------------------------------------------------------- continuity probe
    def start_probe(self, interval=0.01):
        self._probing = True
        threading.Thread(target=self._probe_loop, args=(interval,), daemon=True).start()

    def stop_probe(self):
        self._probing = False

    def _probe_loop(self, interval):
        while self._probing:
            ok = False
            with self._lock:
                s = self.session
                if s is not None:
                    try:
                        s.sock.settimeout(0.3)
                        self._seq += 1
                        msg = struct.pack(">Q", self._seq)
                        s.send(msg)
                        ok = s.recv() == msg
                    except Exception:  # noqa: BLE001
                        ok = False
            self.probes.append((time.perf_counter(), ok))
            time.sleep(interval)

    def pdr(self, t_from: float, t_to: float) -> Optional[float]:
        w = [ok for t, ok in self.probes if t_from <= t <= t_to]
        return None if not w else round(sum(w) / len(w), 4)

    def outage_ms(self, t_from: float, t_to: float) -> float:
        """Longest run of consecutive failed probes inside the window, in ms."""
        best, start = 0.0, None
        for t, ok in self.probes:
            if not (t_from <= t <= t_to):
                continue
            if not ok and start is None:
                start = t
            if ok and start is not None:
                best, start = max(best, (t - start) * 1000), None
        return round(best, 1)

    # ---------------------------------------------------------------- connect / verify
    def _try_connect(self, offer, label):
        t0 = time.perf_counter()
        srv_states = []
        self.server.on_session = srv_states.append
        try:
            sess = self.t.connect(self.via.addr, self.policy, self.server.pub, offer=offer)
        except (HandshakeError, ConnectionError, OSError, TimeoutError) as exc:
            code = exc.code if isinstance(exc, HandshakeError) else type(exc).__name__
            self.audit.log("handshake_failed", label=label, code=code, offer=offer,
                           detail=getattr(exc, "detail", str(exc)))
            return None, code
        time.sleep(0.02)  # let server-side state land
        srv = srv_states[-1] if srv_states else None
        verdict = verify_session(sess.state, srv, self.policy, self.via.capture, self.via._conn_id, self.t.wire)
        verdict["connect_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        self.audit.log("session_established", label=label, verdict=verdict)
        if not verdict["ok"]:
            self.audit.log("verification_failed", label=label, checks=verdict["checks"])
            sess.close()
            return None, "VERIFICATION_FAILED"
        return sess, verdict

    def bring_up(self, offer, label="initial"):
        sess, v = self._try_connect(offer, label)
        if sess:
            with self._lock:
                self.session = sess
        return sess is not None, v

    def migrate(self, target=HYBRID, label="migrate"):
        """Make-before-break: old session stays live until the new one is verified."""
        self.audit.log("migration_start", target=target)
        sess, v = self._try_connect([target], label)
        if not sess:
            self.audit.log("migration_aborted", target=target, reason=v, kept="existing session (no service impact)")
            return False, v
        with self._lock:
            old, self.session = self.session, sess
        if old:
            old.close()
        self.degraded = sess.state.profile != HYBRID and target == HYBRID
        self.audit.log("migration_complete", profile=sess.state.profile)
        return True, v

    def enforce_minimum(self, new_min: str):
        self.policy.min_profile = new_min
        self.server.policy.min_profile = new_min
        self.audit.log("policy_min_set", min_profile=new_min)

    # ---------------------------------------------------------------- rollback
    def request_rollback(self, token: Optional[RollbackToken], reason: str):
        """Fail-closed unless an operator-signed token is presented and verifies on BOTH ends."""
        if token is None:
            self.audit.log("rollback_denied", reason="no authorization token", requested=reason)
            return False, "no authorization token"
        ok1, why1 = self.policy.apply_rollback(token, "nrf-1")
        ok2, why2 = self.server.policy.apply_rollback(token, "nrf-1")
        if not (ok1 and ok2):
            self.audit.log("rollback_denied", reason=why1 if not ok1 else why2, requested=reason)
            return False, why1 if not ok1 else why2
        self.audit.log("rollback_authorized", target=token.target, expires_at=token.expires_at,
                       reason=token.reason, nonce=token.nonce)
        ok, v = self.bring_up([CLASSICAL], label="rollback_classical")
        if ok:
            self.degraded = True
            self.audit.log("link_degraded", profile=CLASSICAL, note="classical-only, time-limited, must re-migrate")
        return ok, v

    def teardown(self):
        self.stop_probe()
        if self.session:
            self.session.close()

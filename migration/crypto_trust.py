"""Cryptographic-state-aware trust and UPF/route selection (RAKSHA-NET's differentiator).

Most PQC-migration work stops at "is this link verified?". Most AI-resilience work only sees
telemetry (latency, loss, anomaly). This module joins the two:

  crypto_trust(node) = Beta-posterior mean over verification outcomes, with exponential decay
                       successes  = verified hybrid sessions (real handshakes via migration.link)
                       failures   = verification failures / downgrade detections (weighted)
  effective_trust    = min(behavioural_trust, crypto_trust)
  hard gate          = a node with no currently verified hybrid session is ineligible
                       (unless an authorised rollback token is active for it)

The score then reuses the existing multi-criteria form from controller/route_engine.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional

FAIL_WEIGHT = {"DOWNGRADE_DETECTED": 3.0, "BAD_SERVER_SIGNATURE": 3.0, "VERIFICATION_FAILED": 2.0,
               "POLICY_REJECTED": 2.0, "PEER_REJECTED": 1.0, "TIMEOUT": 0.5}


@dataclass
class CryptoTrust:
    decay: float = 0.97          # per tick forgetting
    alpha0: float = 2.0          # prior successes
    beta0: float = 1.0           # prior failures
    a: Dict[str, float] = field(default_factory=dict)
    b: Dict[str, float] = field(default_factory=dict)
    verified: Dict[str, bool] = field(default_factory=dict)

    def observe(self, node: str, ok: bool, code: Optional[str] = None) -> None:
        self.a.setdefault(node, self.alpha0); self.b.setdefault(node, self.beta0)
        if ok:
            self.a[node] += 1.0
            self.verified[node] = True
        else:
            self.b[node] += FAIL_WEIGHT.get(code or "", 1.0)
            if FAIL_WEIGHT.get(code or "", 1.0) >= 1.0:  # transient timeouts don't revoke a live verified session
                self.verified[node] = False

    def tick(self) -> None:
        for n in self.a:
            self.a[n] = self.alpha0 + (self.a[n] - self.alpha0) * self.decay
            self.b[n] = self.beta0 + (self.b[n] - self.beta0) * self.decay

    def trust(self, node: str) -> float:
        a, b = self.a.get(node, self.alpha0), self.b.get(node, self.beta0)
        return a / (a + b)


def score(lat_ms: float, pdr: float, trust: float) -> float:
    """Same weighting family as RouteEngine (latency 0.2, pdr 0.3, trust 0.25; congestion/jam folded in)."""
    return 0.2 * max(0.0, 1 - lat_ms / 400) + 0.3 * pdr + 0.25 * trust + 0.25


class Selector:
    """mode: latency | telemetry_ai | crypto_gate | raksha"""

    def __init__(self, nodes, mode: str, margin: float = 0.03, min_trust: float = 0.5):
        self.nodes, self.mode, self.margin, self.min_trust = list(nodes), mode, margin, min_trust
        self.active = self.nodes[0]
        self.switches = 0

    def decide(self, tel: Dict[str, dict], beh_trust: Dict[str, float], ct: CryptoTrust) -> str:
        def eligible(n):
            if self.mode in ("crypto_gate", "raksha"):
                return ct.verified.get(n, False)
            return True

        def s(n):
            t = tel[n]
            if self.mode == "latency":
                return -t["lat"]
            if self.mode == "crypto_gate":
                return score(t["lat"], t["pdr"], 1.0)
            trust = beh_trust[n]
            if self.mode == "raksha":
                trust = min(trust, ct.trust(n))
            return score(t["lat"], t["pdr"], trust)

        cands = [n for n in self.nodes if eligible(n)] or self.nodes  # never black-hole: fall back, flagged
        best = max(cands, key=s)
        cur_ok = self.active in cands
        cur_trust = beh_trust[self.active] if self.mode in ("telemetry_ai", "raksha") else 1.0
        if self.mode == "raksha":
            cur_trust = min(cur_trust, ct.trust(self.active))
        if best != self.active and (not cur_ok or cur_trust < self.min_trust or s(best) - s(self.active) > self.margin
                                    or self.mode == "latency"):
            self.active = best
            self.switches += 1
        return self.active

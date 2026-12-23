from __future__ import annotations
from typing import Dict, List, Optional
from common.interfaces import Route, RouteDecision, LinkTelemetry, LinkState

# Standard weights (sum = 1.00)
RW = dict(latency=0.2, pdr=0.3, congestion=0.15, trust=0.25, jam=0.1)

# LEACH-inspired Energy-Aware weights (sum = 1.00)
# Energy gets 16% weight to balance satellite battery depletion
RW_ENERGY = dict(latency=0.15, pdr=0.25, congestion=0.12, trust=0.22, jam=0.10, energy=0.16)


class RouteEngine:
    """
    Route selection engine with multi-criteria AI scoring.
    Supports both baseline QoS scoring and LEACH-inspired Energy-Aware Routing.
    """

    def __init__(
        self,
        routes: List[Route],
        margin: float = 0.05,
        min_trust: float = 0.5,
        enable_energy: bool = False,
        initial_energy: Optional[Dict[str, float]] = None,
        drain_rate: float = 0.002,
        recharge_rate: float = 0.001,
    ):
        self.routes = {r.name: r for r in routes}
        self.active = routes[0].name
        self.margin = margin
        self.min_trust = min_trust
        self.enable_energy = enable_energy
        self.drain_rate = drain_rate
        self.recharge_rate = recharge_rate

        # Initialize residual energy per node/satellite (0.0 to 1.0)
        self.node_energy: Dict[str, float] = {}
        for r in routes:
            self.node_energy[r.via] = 1.0
        if initial_energy:
            self.node_energy.update(initial_energy)

    def set_node_energy(self, via: str, level: float) -> None:
        """Set residual energy for a specific satellite/node (clamped [0.0, 1.0])."""
        self.node_energy[via] = max(0.0, min(1.0, float(level)))

    def get_node_energy(self) -> Dict[str, float]:
        """Return a copy of the current residual energy for all nodes."""
        return dict(self.node_energy)

    def drain_energy(self, via: str, amount: Optional[float] = None) -> float:
        """Drain energy from a node due to transmission/processing."""
        rate = self.drain_rate if amount is None else amount
        current = self.node_energy.get(via, 1.0)
        updated = max(0.0, current - rate)
        self.node_energy[via] = updated
        return updated

    def recharge_energy(self, via: str, amount: Optional[float] = None) -> float:
        """Recharge energy from solar harvesting during sunlight orbit."""
        rate = self.recharge_rate if amount is None else amount
        current = self.node_energy.get(via, 1.0)
        updated = min(1.0, current + rate)
        self.node_energy[via] = updated
        return updated

    def step_energy(self, active_via: str) -> None:
        """
        LEACH-style energy cycle:
        The active satellite drains battery, while idle satellites recharge via solar panels.
        """
        for via in list(self.node_energy.keys()):
            if via == active_via:
                self.drain_energy(via)
            else:
                self.recharge_energy(via)

    def score(self, route: Route, tel: Dict[str, LinkTelemetry], st: Dict[str, LinkState]) -> float:
        hops = route.hops
        if any(st[h].isolated for h in hops):
            return 0.0

        lat = sum(tel[h].latency_ms for h in hops)
        pdr = 1.0
        for h in hops:
            pdr *= (1.0 - tel[h].loss)
        cong = max(tel[h].queue_depth for h in hops)
        trust = min(st[h].trust for h in hops)
        jam = max(st[h].anomaly for h in hops)

        if not self.enable_energy:
            # Baseline QoS formula
            return round(
                RW['latency'] * max(0.0, 1.0 - lat / 400.0)
                + RW['pdr'] * pdr
                + RW['congestion'] * (1.0 - cong)
                + RW['trust'] * trust
                + RW['jam'] * (1.0 - jam),
                3
            )

        # LEACH-inspired Energy-Aware formula
        energy = self.node_energy.get(route.via, 1.0)
        return round(
            RW_ENERGY['latency'] * max(0.0, 1.0 - lat / 400.0)
            + RW_ENERGY['pdr'] * pdr
            + RW_ENERGY['congestion'] * (1.0 - cong)
            + RW_ENERGY['trust'] * trust
            + RW_ENERGY['jam'] * (1.0 - jam)
            + RW_ENERGY['energy'] * energy,
            3
        )

    def decide(self, t_ms: int, tel: Dict[str, LinkTelemetry], st: Dict[str, LinkState]) -> RouteDecision:
        scores = {n: self.score(r, tel, st) for n, r in self.routes.items()}
        best = max(scores, key=scores.get)
        prev = self.active
        cur_trust = min(st[h].trust for h in self.routes[prev].hops)

        # Reroute condition: either score difference exceeds margin, or trust is degraded
        if best != prev and (scores[best] - scores[prev] > self.margin or cur_trust < self.min_trust):
            self.active = best
            reason = f'{prev} score {scores[prev]} (trust {cur_trust:.2f}) < {best} score {scores[best]}'
        else:
            reason = 'keep'

        # If energy tracking is enabled, update node battery levels
        if self.enable_energy:
            active_via = self.routes[self.active].via
            self.step_energy(active_via)

        return RouteDecision(t_ms, self.active, prev, scores, reason)


class ReactiveBFDRouteEngine:
    """
    Legacy loss-hold rule retained for backward compatibility with older scripts.
    Note: This is a coarse loss-counter baseline, NOT RFC 5880 BFD. Use
    `PacketBFDRouteEngine` for authentic RFC 5880 async BFD packet loss modeling.
    """
    def __init__(self, routes: List[Route], loss_threshold: float = 0.40, hold_ticks: int = 15):
        self.routes = {r.name: r for r in routes}
        self.route_list = list(routes)
        self.active = routes[0].name
        self.loss_threshold = loss_threshold
        self.hold_ticks = hold_ticks
        self._consecutive_loss_ticks = 0

    def decide(self, t_ms: int, tel: Dict[str, LinkTelemetry], st: Dict[str, LinkState]) -> RouteDecision:
        curr_route = self.routes[self.active]
        curr_loss = max((tel[h].loss for h in curr_route.hops), default=0.0)
        prev = self.active

        if curr_loss >= self.loss_threshold:
            self._consecutive_loss_ticks += 1
        else:
            self._consecutive_loss_ticks = max(0, self._consecutive_loss_ticks - 1)

        scores = {r.name: 1.0 if r.name == self.active else 0.5 for r in self.route_list}
        reason = 'keep (monitoring loss)'

        if self._consecutive_loss_ticks >= self.hold_ticks:
            alternatives = [r for r in self.route_list if r.name != self.active]
            if alternatives:
                best_alt = min(alternatives, key=lambda r: max((tel[h].loss for h in r.hops), default=0.0))
                self.active = best_alt.name
                reason = f'Loss-hold timeout expired ({self._consecutive_loss_ticks} ticks); failover to {self.active}'
                self._consecutive_loss_ticks = 0

        return RouteDecision(t_ms, self.active, prev, scores, reason)


class PacketBFDRouteEngine:
    """
    Authentic RFC 5880 Asynchronous BFD packet-level baseline.
    Every control cycle (`tick_ms`), `max(1, tick_ms // interval_ms)` BFD probes are
    transmitted across the active path. Each probe succeeds with path probability
    `prod(1 - hop_loss)`. A BFD session transitions DOWN only when `detect_mult`
    consecutive BFD control packets are lost (standard RFC 5880 §6.8.4 behavior).
    """

    def __init__(
        self,
        routes: List[Route],
        interval_ms: int = 50,
        detect_mult: int = 3,
        tick_ms: int = 100,
        seed: int = 0,
    ):
        import random

        self.routes = {r.name: r for r in routes}
        self.route_list = list(routes)
        self.active = routes[0].name
        self.interval_ms = max(1, int(interval_ms))
        self.detect_mult = max(1, int(detect_mult))
        self.tick_ms = max(1, int(tick_ms))
        self._rng = random.Random(seed + 777)
        self._missed_pkts = 0
        self._accum_ms = 0
        self.last_fail_offset_ms = 0

    def decide(self, t_ms: int, tel: Dict[str, LinkTelemetry], st: Dict[str, LinkState]) -> RouteDecision:
        curr_route = self.routes[self.active]
        path_pdr = 1.0
        for h in curr_route.hops:
            loss_h = min(1.0, max(0.0, tel[h].loss))
            path_pdr *= (1.0 - loss_h)

        prev = self.active
        self.last_fail_offset_ms = 0
        self._accum_ms += self.tick_ms
        n_probes = self._accum_ms // self.interval_ms
        self._accum_ms %= self.interval_ms

        triggered = False
        for idx in range(n_probes):
            if self._rng.random() >= path_pdr:
                self._missed_pkts += 1
                if self._missed_pkts >= self.detect_mult:
                    triggered = True
                    # Sub-tick detection offset within the current tick
                    self.last_fail_offset_ms = (idx + 1) * self.interval_ms
                    break
            else:
                self._missed_pkts = 0

        scores = {r.name: 1.0 if r.name == self.active else 0.5 for r in self.route_list}
        reason = f'keep (RFC5880 BFD {self.detect_mult}x{self.interval_ms}ms)'
        if triggered:
            alternatives = [r for r in self.route_list if r.name != self.active]
            if alternatives:
                best_alt = min(
                    alternatives,
                    key=lambda r: 1.0 - (
                        1.0 if not r.hops else
                        eval_path_pdr(r, tel)
                    ),
                )
                self.active = best_alt.name
                reason = (
                    f'RFC5880 BFD DOWN ({self._missed_pkts} consecutive losses at '
                    f'{self.interval_ms}ms); failover to {self.active}'
                )
                self._missed_pkts = 0

        return RouteDecision(t_ms, self.active, prev, scores, reason)


def eval_path_pdr(route: Route, tel: Dict[str, LinkTelemetry]) -> float:
    p = 1.0
    for h in route.hops:
        p *= max(0.0, 1.0 - tel[h].loss)
    return p


class TWAMPLossRouteEngine:
    """
    RFC 5357 TWAMP-style tuned loss-threshold baseline.
    Triggers failover when observed max-hop loss >= `loss_threshold` for `hold_ticks`.
    """

    def __init__(self, routes: List[Route], loss_threshold: float = 0.12, hold_ticks: int = 2):
        self.routes = {r.name: r for r in routes}
        self.route_list = list(routes)
        self.active = routes[0].name
        self.loss_threshold = loss_threshold
        self.hold_ticks = hold_ticks
        self._streak = 0

    def decide(self, t_ms: int, tel: Dict[str, LinkTelemetry], st: Dict[str, LinkState]) -> RouteDecision:
        curr_route = self.routes[self.active]
        curr_loss = max((tel[h].loss for h in curr_route.hops), default=0.0)
        prev = self.active

        if curr_loss >= self.loss_threshold:
            self._streak += 1
        else:
            self._streak = 0

        scores = {r.name: 1.0 if r.name == self.active else 0.5 for r in self.route_list}
        reason = 'keep (TWAMP loss OK)'
        if self._streak >= self.hold_ticks:
            alternatives = [r for r in self.route_list if r.name != self.active]
            if alternatives:
                best_alt = max(alternatives, key=lambda r: eval_path_pdr(r, tel))
                self.active = best_alt.name
                reason = f'TWAMP loss {curr_loss:.2f} >= {self.loss_threshold} ({self._streak} ticks); failover to {self.active}'
                self._streak = 0

        return RouteDecision(t_ms, self.active, prev, scores, reason)

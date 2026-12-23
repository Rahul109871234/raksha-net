"""
scripts/run_scenario.py
=======================
Post-Audit Multi-Baseline NTN Failover Scenario Runner.

Fixes Audit F4, F5, F17:
  - Aligns exact degradation onset (`t_onset_ms`) across ALL baseline arms (`AI`,
    `NullDetector`, `PacketBFD 3x50ms`, `PacketBFD 3x300ms`, `TWAMP Loss`, `Static`).
  - Replaces the strawman loss-hold BFD with `PacketBFDRouteEngine` (RFC 5880 async
    consecutive-packet loss detection) and adds `TWAMPLossRouteEngine` (RFC 5357).
  - Includes `--detector null` to isolate QoS-score routing from anomaly-detector delay.
  - Supports `--profile severe|medium` to evaluate both heavy jamming (42%/hop, ~66%
    two-hop loss) and soft degradation (22%/hop, ~39% two-hop loss).
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import pathlib
import random
import statistics as _st
import sys
from typing import Optional

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from controller.controller import Controller
from controller.route_engine import PacketBFDRouteEngine, TWAMPLossRouteEngine
from controller.security_engine import BACKEND

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("raksha.scenario")

DT_MS = 100
NORMAL_CYCLES = 20
ATTACK_CYCLES = 60
RECOVERY_CYCLES = 30
RAMP_STEPS = 15
PDR_AFTER_K = 20
ONSET_MIN = 5
ONSET_MAX = 20


def _pdr(c: Controller, k: int = PDR_AFTER_K) -> float:
    ok = n = 0
    for _ in range(k):
        _, o, m = c.step(DT_MS)
        ok += o
        n += m
    return ok / n if n else 0.0


def _window_pdr(pdr_log: list, start_t: int, end_t: int) -> float:
    window = [e[2] for e in pdr_log if start_t <= e[0] < end_t]
    return sum(window) / len(window) if window else 0.0


def _run_aligned_baseline(
    seed: int,
    t_onset_ms: int,
    attack_end_t: int,
    switch_t: Optional[int],
    engine_factory,
    profile: str = "severe",
    prefix: str = "base",
) -> dict:
    """Run an aligned baseline controller with exact onset timestamp `t_onset_ms`."""
    cb = Controller(
        seed=seed, detector_name="null", allow_recovery=False, ramp_steps=RAMP_STEPS
    )
    cb.router = engine_factory(cb)
    while cb.net.t_ms < t_onset_ms:
        cb.step(DT_MS)

    cb.net.set_profile("GW-LEO1", profile)
    cb.net.set_profile("LEO1-B", profile)

    log_rows = []
    b_switch_t: Optional[int] = None
    b_exact_ms: Optional[int] = None
    for _ in range(ATTACK_CYCLES):
        d, ok, n = cb.step(DT_MS)
        if b_switch_t is None and d.chosen == "R2":
            b_switch_t = cb.net.t_ms
            offset = getattr(cb.router, "last_fail_offset_ms", 0)
            if offset and 0 < offset < DT_MS:
                b_exact_ms = (cb.net.t_ms - DT_MS) + offset
            else:
                b_exact_ms = cb.net.t_ms
        log_rows.append((cb.net.t_ms, cb.router.active, ok / n if n else 0.0))

    pdr_deg = round(_window_pdr(log_rows, t_onset_ms, attack_end_t), 3)
    dip_pdr = round(_window_pdr(log_rows, t_onset_ms, b_switch_t), 3) if b_switch_t else pdr_deg

    cb.net.set_profile("GW-LEO1", "normal")
    cb.net.set_profile("LEO1-B", "normal")
    for _ in range(RECOVERY_CYCLES):
        cb.step(DT_MS)
    pdr_after = round(_pdr(cb, 50), 3)

    rec_ms = (b_exact_ms - t_onset_ms) if b_exact_ms is not None else None
    return {
        f"{prefix}_pdr_degraded_window": pdr_deg,
        f"{prefix}_pdr_after": pdr_after,
        f"{prefix}_dip_pdr": dip_pdr,
        f"{prefix}_recovery_ms": rec_ms,
    }


def _bfd_trial(
    seed: int,
    onset_extra: int,
    t_onset_ms: int,
    switch_t: Optional[int],
    attack_end_t: int,
    profile: str = "severe",
) -> dict:
    """RFC 5880 async packet BFD baselines (tight 3x50ms & NTN-conservative 3x300ms)."""
    fast = _run_aligned_baseline(
        seed=seed,
        t_onset_ms=t_onset_ms,
        attack_end_t=attack_end_t,
        switch_t=switch_t,
        engine_factory=lambda c: PacketBFDRouteEngine(
            list(c.router.routes.values()), interval_ms=50, detect_mult=3, tick_ms=DT_MS, seed=seed
        ),
        profile=profile,
        prefix="bfd50",
    )
    ntn = _run_aligned_baseline(
        seed=seed,
        t_onset_ms=t_onset_ms,
        attack_end_t=attack_end_t,
        switch_t=switch_t,
        engine_factory=lambda c: PacketBFDRouteEngine(
            list(c.router.routes.values()), interval_ms=300, detect_mult=3, tick_ms=DT_MS, seed=seed
        ),
        profile=profile,
        prefix="bfd",
    )
    twamp = _run_aligned_baseline(
        seed=seed,
        t_onset_ms=t_onset_ms,
        attack_end_t=attack_end_t,
        switch_t=switch_t,
        engine_factory=lambda c: TWAMPLossRouteEngine(
            list(c.router.routes.values()), loss_threshold=0.15, hold_ticks=2
        ),
        profile=profile,
        prefix="twamp",
    )
    # Keep `bfd_*` columns for conservative NTN BFD (3x300ms) plus explicit fast 3x50ms and TWAMP
    out = {}
    out.update(fast)
    out.update(ntn)
    out.update(twamp)
    return out


def _static_trial(
    seed: int,
    onset_extra: int,
    t_onset_ms: int,
    switch_t: Optional[int],
    attack_end_t: int,
    profile: str = "severe",
) -> dict:
    from common.interfaces import RouteDecision

    cs = Controller(
        seed=seed, detector_name="null", allow_recovery=False, ramp_steps=RAMP_STEPS
    )
    cs.router.active = "R1"
    cs.router.decide = lambda t_ms, tel, st: RouteDecision(t_ms, "R1", "R1", {}, "static")
    while cs.net.t_ms < t_onset_ms:
        cs.step(DT_MS)
    cs.net.set_profile("GW-LEO1", profile)
    cs.net.set_profile("LEO1-B", profile)
    static_log: list = []
    for _ in range(ATTACK_CYCLES):
        _, ok, n = cs.step(DT_MS)
        static_log.append((cs.net.t_ms, "R1", ok / n if n else 0.0))
    static_pdr_degraded = round(_window_pdr(static_log, t_onset_ms, attack_end_t), 3)
    static_dip_pdr = (
        round(_window_pdr(static_log, t_onset_ms, switch_t), 3)
        if switch_t
        else static_pdr_degraded
    )
    cs.net.set_profile("GW-LEO1", "normal")
    cs.net.set_profile("LEO1-B", "normal")
    for _ in range(RECOVERY_CYCLES):
        cs.step(DT_MS)
    static_pdr_after = round(_pdr(cs, 50), 3)
    return {
        "static_pdr_degraded_window": static_pdr_degraded,
        "static_pdr_after": static_pdr_after,
        "static_dip_pdr": static_dip_pdr,
        "static_pdr_during": static_pdr_degraded,
    }


def trial(
    seed: int,
    verbose: bool = False,
    detector_name: str = "heuristic",
    compare_static: bool = False,
    profile: str = "severe",
) -> dict:
    rng = random.Random(seed)
    onset_extra = rng.randint(ONSET_MIN, ONSET_MAX)
    c = Controller(
        seed=seed,
        detector_name=detector_name,
        verbose=verbose,
        ramp_steps=RAMP_STEPS,
    )
    for _ in range(NORMAL_CYCLES + onset_extra):
        c.step(DT_MS)
    pdr_before = _pdr(c, PDR_AFTER_K)
    t_onset_ms = c.net.t_ms
    if verbose:
        log.info(
            "[Scene 1] Normal warm-up done. t=%dms pdr_before=%.3f",
            t_onset_ms,
            pdr_before,
        )
    c.net.set_profile("GW-LEO1", profile)
    c.net.set_profile("LEO1-B", profile)
    switch_t: Optional[int] = None
    t_detect_ms: Optional[int] = None
    pdr_log: list = []
    for _ in range(ATTACK_CYCLES):
        d, ok, n = c.step(DT_MS)
        pdr = ok / n if n else 0.0
        pdr_log.append((c.net.t_ms, d.chosen, pdr))
        if t_detect_ms is None:
            if max(c.state[lk].anomaly for lk in c.state) > 0.6:
                t_detect_ms = c.net.t_ms
        if switch_t is None and d.chosen == "R2":
            switch_t = c.net.t_ms
            if verbose:
                log.info("[Scene 3] ROUTE SWITCH R1->R2 at t=%dms | %s", switch_t, d.reason)
    attack_end_t = t_onset_ms + ATTACK_CYCLES * DT_MS
    pdr_degraded_window = round(_window_pdr(pdr_log, t_onset_ms, attack_end_t), 3)
    dip_pdr = (
        round(_window_pdr(pdr_log, t_onset_ms, switch_t), 3)
        if switch_t
        else pdr_degraded_window
    )
    if verbose:
        for e in c.sec.events:
            log.info(
                "[SEC] t=%dms %s | %s | rekey_ms=%.2f",
                e.t_ms,
                e.state.value,
                e.detail,
                e.rekey_ms,
            )
    t_pdr_recovered: Optional[int] = None
    for i in range(2, len(pdr_log)):
        rolling = sum(e[2] for e in pdr_log[i - 2 : i + 1]) / 3
        if rolling >= 0.9 and pdr_log[i][1] == "R2":
            t_pdr_recovered = pdr_log[i][0]
            break
    c.net.set_profile("GW-LEO1", "normal")
    c.net.set_profile("LEO1-B", "normal")
    for _ in range(RECOVERY_CYCLES):
        c.step(DT_MS)
    if verbose:
        log.info(
            "[Scene 5] Recovery. Active route: %s | isolated: %s",
            c.router.active,
            c.sec.isolated,
        )
    pdr_after = round(_pdr(c, 50), 3)
    ev = [e for e in c.sec.events if e.rekey_ms > 0 and e.backend != "MOCK"]
    rekey_ms = ev[0].rekey_ms if ev else None
    result = {
        "seed": seed,
        "profile": profile,
        "t_onset_ms": t_onset_ms,
        "t_detect_ms": t_detect_ms,
        "t_decision_ms": switch_t,
        "t_new_route_ms": switch_t,
        "t_pdr_recovered_ms": t_pdr_recovered,
        "route_recovery_ms": switch_t - t_onset_ms if switch_t else None,
        "pdr_before": round(pdr_before, 3),
        "pdr_degraded_window": pdr_degraded_window,
        "pdr_after": round(pdr_after, 3),
        "dip_pdr": dip_pdr,
        "pdr_during": pdr_degraded_window,
        "rekey_ms": round(rekey_ms, 3) if rekey_ms else None,
        "backend": BACKEND,
        "detector": c.detector_name,
    }
    if compare_static:
        stat = _static_trial(
            seed=seed,
            onset_extra=onset_extra,
            t_onset_ms=t_onset_ms,
            switch_t=switch_t,
            attack_end_t=attack_end_t,
            profile=profile,
        )
        result.update(stat)
        bfd = _bfd_trial(
            seed=seed,
            onset_extra=onset_extra,
            t_onset_ms=t_onset_ms,
            switch_t=switch_t,
            attack_end_t=attack_end_t,
            profile=profile,
        )
        result.update(bfd)
    if verbose:
        log.info("RESULT: %s", result)
    return result


def _summarise(rows: list[dict]):
    switched = [r for r in rows if r.get("route_recovery_ms") is not None]
    rr = [r["route_recovery_ms"] for r in switched]
    pb = [r["pdr_before"] for r in rows]
    pdw = [r["pdr_degraded_window"] for r in rows]
    pa = [r["pdr_after"] for r in rows]
    print("\n" + "=" * 72)
    print(f"RAKSHA-NET — Aligned Multi-Baseline Experiment Summary ({rows[0].get('profile', 'severe')})")
    print("=" * 72)
    print(f"Trials: {len(rows)}  |  Switched: {len(switched)}/{len(rows)}")
    print(f"Backend: {rows[0]['backend']}  |  Detector: {rows[0]['detector']}")
    print("\nPDR windows (aligned onset -> +6s attack window):")
    print(f"  before (normal):          {_st.mean(pb):.3f}  SD={_st.pstdev(pb):.4f}")
    print(f"  degraded_window (QoS/AI): {_st.mean(pdw):.3f}  SD={_st.pstdev(pdw):.4f}")
    print(f"  after (restored):         {_st.mean(pa):.3f}  SD={_st.pstdev(pa):.4f}")
    if rr:
        print("\nQoS/Controller route-switch time (emulated-clock ms):")
        print(
            f"  mean={_st.mean(rr):.0f}  SD={_st.pstdev(rr):.0f}  "
            f"min={min(rr):.0f}  max={max(rr):.0f}"
        )
    if rows[0].get("static_pdr_degraded_window") is not None:
        spd = [r["static_pdr_degraded_window"] for r in rows]
        print("\nAligned Comparison (mean PDR / mean failover ms):")
        print(f"  {'QoS/AI Controller':<28} PDR={_st.mean(pdw):.3f}  RR={_st.mean(rr):.0f} ms")
        for key, label in (
            ("bfd50", "RFC5880 BFD (3x50ms)"),
            ("bfd", "RFC5880 BFD (3x300ms NTN)"),
            ("twamp", "TWAMP Loss (0.15x2)"),
        ):
            if rows[0].get(f"{key}_pdr_degraded_window") is not None:
                vals = [r[f"{key}_pdr_degraded_window"] for r in rows]
                recs = [r[f"{key}_recovery_ms"] for r in rows if r.get(f"{key}_recovery_ms") is not None]
                rm = f"{_st.mean(recs):.0f} ms" if recs else "N/A"
                print(f"  {label:<28} PDR={_st.mean(vals):.3f}  RR={rm}")
        print(f"  {'Static Routing':<28} PDR={_st.mean(spd):.3f}  RR=never")
    rk = [r["rekey_ms"] for r in rows if r.get("rekey_ms")]
    if rk:
        print("\nRekey time (wall-clock, liboqs only):")
        print(f"  mean={_st.mean(rk):.2f}ms  SD={_st.pstdev(rk):.2f}ms")
    print("=" * 72 + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="RAKSHA-NET scenario runner")
    ap.add_argument("--trials", type=int, default=1)
    ap.add_argument("--csv", type=str, default=None)
    ap.add_argument(
        "--detector",
        type=str,
        default="heuristic",
        choices=["null", "heuristic", "graphsage", "aicop", "cusum"],
    )
    ap.add_argument("--profile", type=str, default="severe", choices=["severe", "medium"])
    ap.add_argument("--compare-static", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    if a.trials == 1:
        rows = [
            trial(
                0,
                verbose=True,
                detector_name=a.detector,
                compare_static=a.compare_static,
                profile=a.profile,
            )
        ]
    else:
        rows = []
        for s in range(a.trials):
            r = trial(
                s,
                verbose=False,
                detector_name=a.detector,
                compare_static=a.compare_static,
                profile=a.profile,
            )
            rows.append(r)
            pdw = r["pdr_degraded_window"]
            spd = r.get("static_pdr_degraded_window", float("nan"))
            print(
                f"  seed={s:3d}  rr={r['route_recovery_ms']}ms  "
                f"pdr_before={r['pdr_before']:.2f}  pdr_dw={pdw:.2f}  "
                f"static={spd:.2f}  pdr_after={r['pdr_after']:.2f}"
            )
    _summarise(rows)
    if a.csv:
        p = pathlib.Path(a.csv)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=rows[0].keys())
            w.writeheader()
            w.writerows(rows)
        print(f"CSV written -> {p}")

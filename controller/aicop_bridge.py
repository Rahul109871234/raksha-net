"""
aicop_bridge.py
===============
AICOP-to-RAKSHA Cross-Layer Intelligence Bridge.
Integrates O-RAN Near-RT RIC telemetry trust scoring (8-dim 1-layer mean-aggregator
GNN with self-feature concatenation, sequential EWMA/CUSUM innovation filter, and
EARTH-modeled xApp conflict arbitration) into RAKSHA-NET's 5G NTN controller.

Notes on terminology (post-Dec 2026 audit):
  - GraphSAGETrustEngine uses 1-hop neighbor mean aggregation concatenated with self
    features [x_v || mean(x_u)] in R^8 followed by a 16-unit ReLU MLP readout (Eq. 1-2).
  - CausalBayesianTrustFilter implements a sequential EWMA + slow-anchor CUSUM drift
    innovation filter fused with GNN log-odds (a hand-weighted logistic fusion, not a
    learned causal DAG).
  - AICOPPolicyCoordinator uses explicit Macro/Micro EARTH power parameters (Auer et al.
    2011) and vetoes Energy Saving only when a cell is absorbing steered neighbor traffic.
"""

import math
import pathlib
from typing import Dict, List, Tuple, Optional

try:
    import numpy as np
    _HAS_NP = True
except ImportError:
    np = None
    _HAS_NP = False

_MODELS_DIR = pathlib.Path(__file__).resolve().parent.parent / "models"
_WEIGHTS_PATH = _MODELS_DIR / "aicop_trust_engine.npz"


def _generate_trust_training_data(n_samples: int = 3000, seed: int = 42):
    """
    Generate vectorized synthetic 8D [x_v || mean_nbr(x_u)] training data for GraphSAGE.
    Uses heterogeneous neighbor baselines so the network learns spatial-temporal contrast
    without assuming uniform load across cells. Label: 1.0 = trusted, 0.0 = gross FDI.
    """
    rng = np.random.default_rng(seed)
    half = n_samples // 2

    ref_l = rng.uniform(0.15, 0.85, n_samples).astype(np.float32)
    ref_s = rng.uniform(0.25, 0.95, n_samples).astype(np.float32)
    nbr_ref_l = rng.uniform(0.15, 0.85, n_samples).astype(np.float32)
    nbr_ref_s = rng.uniform(0.25, 0.95, n_samples).astype(np.float32)

    rep_l = np.empty(n_samples, dtype=np.float32)
    rep_s = np.empty(n_samples, dtype=np.float32)

    # Honest samples (y = 1.0)
    rep_l[:half] = np.clip(ref_l[:half] + rng.normal(0.0, 0.045, half), 0.0, 1.0)
    rep_s[:half] = np.clip(ref_s[:half] + rng.normal(0.0, 0.03, half), 0.0, 1.0)

    # Gross FDI samples (y = 0.0)
    n_atk = n_samples - half
    dev_l = rng.choice([-1.0, 1.0], n_atk) * rng.uniform(0.25, 0.65, n_atk)
    dev_s = rng.choice([-1.0, 1.0], n_atk) * rng.uniform(0.20, 0.55, n_atk)
    rep_l[half:] = np.clip(ref_l[half:] + dev_l, 0.0, 1.0)
    rep_s[half:] = np.clip(ref_s[half:] + dev_s, 0.0, 1.0)

    nbr_rep_l = np.clip(nbr_ref_l + rng.normal(0.0, 0.045, n_samples), 0.0, 1.0).astype(
        np.float32
    )
    nbr_rep_s = np.clip(nbr_ref_s + rng.normal(0.0, 0.03, n_samples), 0.0, 1.0).astype(
        np.float32
    )

    X = np.column_stack(
        [rep_l, rep_s, ref_l, ref_s, nbr_rep_l, nbr_rep_s, nbr_ref_l, nbr_ref_s]
    ).astype(np.float32)
    y = np.zeros(n_samples, dtype=np.float32)
    y[:half] = 1.0
    idx = rng.permutation(n_samples)
    return X[idx], y[idx]


def fit_binary_mlp_adam(
    X: "np.ndarray",
    y: "np.ndarray",
    hidden: int = 16,
    epochs: int = 200,
    lr: float = 0.05,
    seed: int = 42,
    weight_decay: float = 1e-4,
) -> dict:
    """
    Fast vectorized Adam optimizer for 2-layer ReLU-Sigmoid binary classifier.
    Shared by 8D GraphSAGE trust engine, link-MLP fallback trainer, and ablation harness.
    """
    rng = np.random.default_rng(seed)
    n_feat = X.shape[1]

    lim1 = math.sqrt(6.0 / (n_feat + hidden))
    w1 = rng.uniform(-lim1, lim1, (hidden, n_feat)).astype(np.float32)
    b1 = np.zeros(hidden, dtype=np.float32)
    lim2 = math.sqrt(6.0 / (hidden + 1))
    w2 = rng.uniform(-lim2, lim2, hidden).astype(np.float32)
    b2 = np.float32(0.0)

    n = len(X)
    Xt = X.T
    m_states = [0.0, 0.0, 0.0, 0.0]
    v_states = [0.0, 0.0, 0.0, 0.0]
    b1_a, b2_a, eps = 0.9, 0.999, 1e-8

    for t in range(1, epochs + 1):
        h1 = np.maximum(0.0, w1 @ Xt + b1[:, None])
        logits = np.clip(w2 @ h1 + b2, -30.0, 30.0)
        preds = 1.0 / (1.0 + np.exp(-logits))
        d_logits = (preds - y) / n
        d_w2 = h1 @ d_logits + weight_decay * w2
        d_b2 = float(np.sum(d_logits))
        d_h1 = np.outer(w2, d_logits) * (h1 > 0).astype(np.float32)
        d_w1 = d_h1 @ X + weight_decay * w1
        d_b1 = d_h1.sum(axis=1)

        b1_corr = 1.0 - b1_a**t
        b2_corr = 1.0 - b2_a**t
        for i, grad in enumerate((d_w1, d_b1, d_w2, d_b2)):
            m_states[i] = b1_a * m_states[i] + (1.0 - b1_a) * grad
            v_states[i] = b2_a * v_states[i] + (1.0 - b2_a) * (grad * grad)
            m_hat = m_states[i] / b1_corr
            v_hat = v_states[i] / b2_corr
            upd = lr * m_hat / (np.sqrt(v_hat) + eps)
            if i == 0:
                w1 -= upd
            elif i == 1:
                b1 -= upd
            elif i == 2:
                w2 -= upd
            else:
                b2 = np.float32(b2 - upd)

    return {"w1": w1, "w2": w2, "b1": b1, "b2": np.float32(b2)}


def _train_trust_engine(
    hidden: int = 16,
    epochs: int = 200,
    lr: float = 0.05,
    seed: int = 42,
    n_samples: int = 3000,
    weight_decay: float = 1e-4,
) -> dict:
    """Train the 8D GraphSAGE 2-layer aggregator weights W1 in R^(16x8), w2 in R^16 via vectorized Adam."""
    X, y = _generate_trust_training_data(n_samples=n_samples, seed=seed)
    return fit_binary_mlp_adam(
        X, y, hidden=hidden, epochs=epochs, lr=lr, seed=seed, weight_decay=weight_decay
    )


def _ensure_weights() -> bool:
    """Ensure 8D GraphSAGE weights (w1 shape (16, 8)) exist on disk."""
    if not _HAS_NP:
        return False
    retrain = not _WEIGHTS_PATH.exists()
    if not retrain:
        try:
            d = np.load(str(_WEIGHTS_PATH))
            if d["w1"].shape[1] != 8:
                retrain = True
        except Exception:
            retrain = True
    if retrain:
        print(f"[aicop_bridge] Training 8D GraphSAGE weights (16x8, Eq. 1-2) → {_WEIGHTS_PATH}")
        _MODELS_DIR.mkdir(parents=True, exist_ok=True)
        weights = _train_trust_engine()
        np.savez(str(_WEIGHTS_PATH), **weights)
    return True


class GraphSAGETrustEngine:
    """
    2-Layer Inductive GraphSAGE Trust Model for Radio Access Nodes (gNBs / Cells).
    Implements Eq. (1)-(3):
      combined = [x_v || mean_{u in N(v)}(x_u)] in R^8
      h_v^(1)  = ReLU(W1 * combined + b1), W1 in R^(16x8)
      z_v      = w2^T * h_v^(1) + b2
      T(v)     = clip(sigma(z_v) * exp(-2.5 * ||x_rep - x_ref||_1), 0.05, 1.00)
    """

    def __init__(self, in_features: int = 4, hidden_dim: int = 16):
        self.in_features = in_features
        self.concat_dim = in_features * 2
        self.hidden_dim = hidden_dim

        if not _ensure_weights():
            raise RuntimeError(f"NumPy and trained GraphSAGE weights are required at {_WEIGHTS_PATH}.")
        data = np.load(str(_WEIGHTS_PATH))
        self._W1_np = data["w1"]  # shape (hidden, 8)
        self._W2_np = data["w2"]  # shape (hidden,)
        self._b1_np = data["b1"]  # shape (hidden,)
        self._b2_np = float(data["b2"])
        self.hidden_dim = self._W1_np.shape[0]
        if self._W1_np.shape[1] != self.concat_dim:
            raise RuntimeError(
                f"Invalid GraphSAGE weight shape {self._W1_np.shape}; expected (*, {self.concat_dim})."
            )
        self._loaded = True

    def _sigmoid(self, x: float) -> float:
        return 1.0 / (1.0 + math.exp(-max(min(x, 15.0), -15.0)))

    def _infer_numpy(self, combined: "np.ndarray") -> float:
        h1 = np.maximum(0.0, self._W1_np @ combined + self._b1_np)
        logit = float(self._W2_np @ h1 + self._b2_np)
        return 1.0 / (1.0 + math.exp(-max(min(logit, 15.0), -15.0)))

    def _infer_python(self, combined: List[float]) -> float:
        z1 = [
            sum(combined[i] * self.W1[i][j] for i in range(self.concat_dim)) + self.b1[j]
            for j in range(self.hidden_dim)
        ]
        h1 = [max(0.0, v) for v in z1]
        z2 = sum(h1[k] * self.W2[k][0] for k in range(self.hidden_dim)) + self.b2
        return self._sigmoid(z2)

    def infer_raw_cell_trust(
        self,
        node_features: Dict[str, List[float]],
        adjacency: Dict[str, List[str]],
        suspected: Optional[set] = None,
    ) -> Dict[str, float]:
        """
        Compute raw learned 8D GNN trust s_v = sigma(z_v) without heuristic penalty.
        When `suspected` is supplied (v3 trust-weighted aggregation), flagged neighbors
        are imputed with healthy-tier means before neighbor aggregation while each cell's
        own self-feature x_v stays raw (anti-laundering).
        """
        healthy_nodes = [n for n in node_features if not suspected or n not in suspected]
        tier_means: Dict[str, List[float]] = {}
        for tier_name in ("MACRO", "MICRO"):
            t_nodes = [n for n in healthy_nodes if cell_tier(n) == tier_name]
            if not t_nodes:
                t_nodes = healthy_nodes
            if t_nodes:
                tier_means[tier_name] = [
                    sum(node_features[n][f] for n in t_nodes) / len(t_nodes)
                    for f in range(self.in_features)
                ]

        raw_scores: Dict[str, float] = {}
        for node, feats in node_features.items():
            neighbors = [n for n in adjacency.get(node, []) if n in node_features]
            if neighbors:
                agg = [0.0] * self.in_features
                for nbr in neighbors:
                    if suspected and nbr in suspected and cell_tier(nbr) in tier_means:
                        nbr_vec = tier_means[cell_tier(nbr)]
                    else:
                        nbr_vec = node_features[nbr]
                    for f in range(self.in_features):
                        agg[f] += nbr_vec[f]
                agg = [v / len(neighbors) for v in agg]
            else:
                agg = list(feats[: self.in_features])

            # 1-layer concatenation [x_v || mean(x_nbr)] in R^8 (Eq. 1)
            combined = list(feats[: self.in_features]) + agg

            if self._loaded and _HAS_NP:
                x_np = np.array(combined, dtype=np.float32)
                raw_scores[node] = self._infer_numpy(x_np)
            else:
                raw_scores[node] = self._infer_python(combined)
        return raw_scores

    def infer_cell_trust(
        self, node_features: Dict[str, List[float]], adjacency: Dict[str, List[str]]
    ) -> Dict[str, float]:
        """
        Runs inductive GraphSAGE concatenation + MLP projection + L1 deviation penalty.
        Features per node: [reported_load, reported_sinr, ref_load, ref_sinr]
        Returns: {cell_id: trust_score} in [0.05, 1.00].
        """
        raw_scores = self.infer_raw_cell_trust(node_features, adjacency)
        trust_scores = {}

        for node, feats in node_features.items():
            base_score = raw_scores[node]
            dev = abs(feats[0] - feats[2]) + abs(feats[1] - feats[3])
            trust_raw = base_score * math.exp(-2.5 * dev)
            trust_scores[node] = round(max(0.05, min(1.0, trust_raw)), 4)

        return trust_scores


_MAP_TRUST_SHIFT = math.log(0.60 / 0.40)


def _sigmoid_scalar(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(min(x, 20.0), -20.0)))


class CausalBayesianTrustFilter:
    """
    Sequential EWMA + Slow-Anchor CUSUM Drift Filter fused with GNN log-odds.
    Maintains an attack-frozen fast Gaussian expectation (mu_L, mu_S), innovation
    variance (sigma_L^2, sigma_S^2), and a fleet-trend-adjusted slow anchor with
    drift CUSUM accumulation so both abrupt FDI and slow-ramp ("boiling-frog")
    attacks are caught while honest diurnal shifts do not trigger false alarms:
      logit P(A_v=1 | x_t) = prior + w_chi2 * z_eff + w_cusum * max(0, c_t - 1.5)
                             + w_sage * log((1 - s_v) / s_v)
    """

    def __init__(
        self,
        prior_logit: float = -3.0,
        w_chi2: float = 0.45,
        w_sage: float = 0.35,
        w_cusum: float = 0.90,
        alpha_mu: float = 0.15,
        alpha_var: float = 0.02,
        alpha_anchor: float = 0.01,
        min_std_load: float = 0.040,
        min_std_sinr: float = 0.028,
        init_var_load: float = 0.0030,
        init_var_sinr: float = 0.0012,
    ):
        self.prior_logit = prior_logit
        self.w_chi2 = w_chi2
        self.w_sage = w_sage
        self.w_cusum = w_cusum
        self.alpha_mu = alpha_mu
        self.alpha_var = alpha_var
        self.alpha_anchor = alpha_anchor
        self.min_std_load = min_std_load
        self.min_std_sinr = min_std_sinr
        self.init_var_load = init_var_load
        self.init_var_sinr = init_var_sinr

        self._mu_l: Dict[str, float] = {}
        self._mu_s: Dict[str, float] = {}
        self._anchor_l: Dict[str, float] = {}
        self._anchor_s: Dict[str, float] = {}
        self._var_l: Dict[str, float] = {}
        self._var_s: Dict[str, float] = {}
        self._cusum_drift: Dict[str, float] = {}
        self._suspected: Dict[str, bool] = {}
        self.last_attack_probs: Dict[str, float] = {}

    def reset(self) -> None:
        """Reset all per-cell sequential filter beliefs."""
        self._mu_l.clear()
        self._mu_s.clear()
        self._anchor_l.clear()
        self._anchor_s.clear()
        self._var_l.clear()
        self._var_s.clear()
        self._cusum_drift.clear()
        self._suspected.clear()
        self.last_attack_probs.clear()

    def is_suspected(self, cell_id: str) -> bool:
        """Return True if the cell was flagged compromised on the latest step."""
        return bool(self._suspected.get(cell_id, False))

    def update_and_score(
        self,
        telemetry_batch: Dict[str, List[float]],
        sage_raw_trust: Dict[str, float],
        adjacency: Optional[Dict[str, List[str]]] = None,
    ) -> Dict[str, float]:
        """Compute posterior attack score and calibrated trust in [0.05, 1.00]."""
        trust_scores: Dict[str, float] = {}

        # Precompute each cell's deviation from its frozen slow anchor so peer median
        # removes shared fleet-wide diurnal variation without masking local/ramp FDI.
        anchor_diffs_l: Dict[str, float] = {}
        anchor_diffs_s: Dict[str, float] = {}
        for cid, feats in telemetry_batch.items():
            if cid in self._anchor_l:
                anchor_diffs_l[cid] = float(feats[0]) - self._anchor_l[cid]
                anchor_diffs_s[cid] = float(feats[1]) - self._anchor_s[cid]

        for cid, feats in telemetry_batch.items():
            rep_l = float(feats[0])
            rep_s = float(feats[1])
            if cid not in self._mu_l:
                init_l = float(feats[2]) if len(feats) > 2 else rep_l
                init_s = float(feats[3]) if len(feats) > 3 else rep_s
                self._mu_l[cid] = init_l
                self._mu_s[cid] = init_s
                self._anchor_l[cid] = init_l
                self._anchor_s[cid] = init_s
                self._var_l[cid] = self.init_var_load
                self._var_s[cid] = self.init_var_sinr
                self._cusum_drift[cid] = 0.0

            mu_l = self._mu_l[cid]
            mu_s = self._mu_s[cid]
            dl_fast = rep_l - mu_l
            ds_fast = rep_s - mu_s

            sig_l = max(math.sqrt(self._var_l[cid]), self.min_std_load)
            sig_s = max(math.sqrt(self._var_s[cid]), self.min_std_sinr)
            z_fast = 0.5 * ((dl_fast / sig_l) ** 2 + (ds_fast / sig_s) ** 2)

            # Tier-aware healthy-peer anchor innovation (cancels smooth diurnal trend per tier
            # without letting suspected cells poison the peer median).
            my_tier = cell_tier(cid)
            tier_peers = [
                u for u in anchor_diffs_l
                if u != cid and cell_tier(u) == my_tier and not self._suspected.get(u, False)
            ]
            if len(tier_peers) >= 2:
                peers = tier_peers
            else:
                peers = [
                    u for u in anchor_diffs_l
                    if u != cid and not self._suspected.get(u, False)
                ]
            if len(peers) >= 2:
                p_l = sorted(anchor_diffs_l[u] for u in peers)
                p_s = sorted(anchor_diffs_s[u] for u in peers)
                m = len(peers) // 2
                fleet_dl = p_l[m] if len(peers) % 2 == 1 else 0.5 * (p_l[m - 1] + p_l[m])
                fleet_ds = p_s[m] if len(peers) % 2 == 1 else 0.5 * (p_s[m - 1] + p_s[m])
            else:
                fleet_dl, fleet_ds = 0.0, 0.0

            dl_anchor = (rep_l - self._anchor_l[cid]) - fleet_dl
            ds_anchor = (rep_s - self._anchor_s[cid]) - fleet_ds
            z_anchor = 0.5 * ((dl_anchor / sig_l) ** 2 + (ds_anchor / sig_s) ** 2)
            r_anchor = math.sqrt((dl_anchor / sig_l) ** 2 + (ds_anchor / sig_s) ** 2)

            # Sequential drift CUSUM catches slow ramps; resets immediately once nominal returns
            if r_anchor < 1.25 and z_fast < 1.8:
                c_drift = 0.0
            else:
                c_drift = min(8.0, max(0.0, self._cusum_drift[cid] + (r_anchor - 1.45)))
            self._cusum_drift[cid] = c_drift

            z_eff = max(z_fast, z_anchor)
            st = max(1e-4, min(1.0 - 1e-4, float(sage_raw_trust.get(cid, 0.95))))
            llr_sage = math.log((1.0 - st) / st)

            post_logit = (
                self.prior_logit
                + self.w_chi2 * z_eff
                + self.w_cusum * max(0.0, c_drift - 1.5)
                + self.w_sage * llr_sage
            )
            p_atk = _sigmoid_scalar(post_logit)
            self.last_attack_probs[cid] = round(p_atk, 4)

            is_atk = p_atk >= 0.50
            self._suspected[cid] = is_atk
            if not is_atk:
                self._mu_l[cid] = (1.0 - self.alpha_mu) * mu_l + self.alpha_mu * rep_l
                self._mu_s[cid] = (1.0 - self.alpha_mu) * mu_s + self.alpha_mu * rep_s
                self._var_l[cid] = (1.0 - self.alpha_var) * self._var_l[cid] + self.alpha_var * (dl_fast * dl_fast)
                self._var_s[cid] = (1.0 - self.alpha_var) * self._var_s[cid] + self.alpha_var * (ds_fast * ds_fast)
                if z_anchor < 1.6 and c_drift < 0.5:
                    target_al = rep_l - fleet_dl
                    target_as = rep_s - fleet_ds
                    self._anchor_l[cid] = (1.0 - self.alpha_anchor) * self._anchor_l[cid] + self.alpha_anchor * target_al
                    self._anchor_s[cid] = (1.0 - self.alpha_anchor) * self._anchor_s[cid] + self.alpha_anchor * target_as

            # Map decision boundary (post_logit == 0 <-> p_atk == 0.50) to trust == 0.40
            trust_val = _sigmoid_scalar(-(post_logit + _MAP_TRUST_SHIFT))
            trust_scores[cid] = round(max(0.05, min(1.0, trust_val)), 4)

        return trust_scores


# EARTH power model parameters (Auer et al., IEEE Wireless Comm. 2011)
# Macro tier (gNB-01..06, 700 MHz umbrella): continuous coverage, never sleeps.
# Micro tier (gNB-07..12, 3.5 GHz capacity): eligible for off-peak sleep.
CELL_TIER_SPECS = {
    "MACRO": {"freq_mhz": 700, "p_max": 672.0, "p_0": 354.0, "p_sleep": 354.0, "can_sleep": False},
    "MICRO": {"freq_mhz": 3500, "p_max": 72.0, "p_0": 56.0, "p_sleep": 39.0, "can_sleep": True},
}
MACRO_CELLS = {f"gNB-{i:02d}" for i in range(1, 7)}


def cell_tier(cell_id: str) -> str:
    return "MACRO" if cell_id in MACRO_CELLS else "MICRO"


def earth_cell_power_w(cell_id: str, true_load: float, state: str) -> float:
    """Compute instantaneous EARTH power (Watts) for a Macro or Micro cell."""
    spec = CELL_TIER_SPECS[cell_tier(cell_id)]
    if state == "SLEEP" and spec["can_sleep"]:
        return spec["p_sleep"]
    load_c = max(0.0, min(1.0, float(true_load)))
    return spec["p_0"] + (spec["p_max"] - spec["p_0"]) * load_c


class AICOPPolicyCoordinator:
    """Coordinates xApp decisions (TS, ES, QoS) via Trust-Weighted Utility Arbitration & EARTH Power."""

    def __init__(self, sleep_load_thresh: float = 0.25, default_lambda: float = 0.5):
        self.sleep_load_thresh = sleep_load_thresh
        self.default_lambda = default_lambda
        self.gnb_states = {}
        self.flapping_history = {}

    def arbitrate_cell(
        self,
        cell_id: str,
        load: float,
        sinr: float,
        trust: float,
        true_load: Optional[float] = None,
        receiving_steered_traffic: bool = False,
        lam: Optional[float] = None,
    ) -> Dict[str, any]:
        if true_load is None:
            true_load = load
        lam_val = self.default_lambda if lam is None else max(0.0, min(1.0, float(lam)))
        tier = cell_tier(cell_id)
        can_sleep = CELL_TIER_SPECS[tier]["can_sleep"]

        # ts_delta > 0 represents offloading demand when overloaded, or incoming steered load
        # when `receiving_steered_traffic=True` (absorbing traffic from an overloaded neighbor).
        ts_delta = max(-0.3, min(0.3, (load - 0.50) * 0.6))
        steer_in = 0.25 if receiving_steered_traffic else 0.0
        es_delta = -0.5 if (can_sleep and load < self.sleep_load_thresh and trust >= 0.65) else 0.0
        pred_latency_risk = (1.0 - sinr) + load
        qos_delta = max(0.0, min(0.4, (pred_latency_risk - 0.9) * 0.7))

        # Eq. (4) Conflict Veto: only veto ES when this cell is designated to absorb steered traffic.
        conflict_veto = False
        if (steer_in > 0.05) and (es_delta < 0.0):
            es_delta = 0.0
            ts_delta *= 0.5
            conflict_veto = True

        # Eq. (5) Trust-Weighted Continuous Pareto Utility Scalarization
        effective_ts = ts_delta * trust
        effective_es = es_delta * (trust**2)
        u_joint = lam_val * effective_ts + (1.0 - lam_val) * effective_es + qos_delta

        # Sleep engages only for eligible Micro cells with trusted low load and non-vetoed ES
        if can_sleep and effective_es <= -0.20 and trust >= 0.65:
            new_state = "SLEEP"
        else:
            new_state = "ON"
        self.gnb_states[cell_id] = new_state

        power_w = earth_cell_power_w(cell_id, true_load, new_state)
        always_on_w = earth_cell_power_w(cell_id, true_load, "ON")

        managed_stress = true_load + (0.30 if new_state == "SLEEP" else 0.0)
        sla_violation_risk = max(0.0, (managed_stress - 0.85) / 0.85)

        unmanaged_state = "SLEEP" if (can_sleep and load < self.sleep_load_thresh) else "ON"
        unmanaged_stress = true_load + (0.30 if unmanaged_state == "SLEEP" else 0.0)
        unmanaged_sla_risk = max(0.0, (unmanaged_stress - 0.85) / 0.85)

        return {
            "cell_id": cell_id,
            "tier": tier,
            "state": new_state,
            "conflict_veto": conflict_veto,
            "effective_ts": round(effective_ts, 3),
            "effective_es": round(effective_es, 3),
            "qos_boost": round(qos_delta, 3),
            "u_joint": round(u_joint, 4),
            "trust": trust,
            "power_w": round(power_w, 2),
            "always_on_power_w": round(always_on_w, 2),
            "sla_risk": round(sla_violation_risk, 3),
            "unmanaged_sla_risk": round(unmanaged_sla_risk, 3),
            "is_corrupted": (trust < 0.40),
        }


class UnifiedAICOPBridge:
    """Connects AICOP O-RAN RAN telemetry (12-cell 3x4 grid) to RAKSHA-NET NTN Controller."""

    def __init__(self, num_cells: int = 12, use_bayesian: bool = True):
        self.num_cells = num_cells
        self.use_bayesian = use_bayesian
        self.trust_engine = GraphSAGETrustEngine()
        self.bayesian_filter = CausalBayesianTrustFilter()
        self.coordinator = AICOPPolicyCoordinator()
        self.last_fleet_stats: Dict[str, float] = {}

        rows, cols = 3, 4
        self.adjacency = {}
        for r in range(rows):
            for c in range(cols):
                idx = r * cols + c
                cid = f"gNB-{idx + 1:02d}"
                nbrs = []
                if r > 0:
                    nbrs.append(f"gNB-{(r - 1) * cols + c + 1:02d}")
                if r < rows - 1:
                    nbrs.append(f"gNB-{(r + 1) * cols + c + 1:02d}")
                if c > 0:
                    nbrs.append(f"gNB-{r * cols + (c - 1) + 1:02d}")
                if c < cols - 1:
                    nbrs.append(f"gNB-{r * cols + (c + 1) + 1:02d}")
                self.adjacency[cid] = nbrs

        # Online non-oracle temporal EWMA tracker per cell
        self._ewma_load: Dict[str, float] = {}
        self._ewma_sinr: Dict[str, float] = {}
        self._pending_ewma: Optional[Tuple[Dict[str, Tuple[float, float]], float]] = None

    def _commit_pending_ewma(self, skip_suspected: bool = True) -> None:
        """Flush buffered EWMA updates after trust scoring completes."""
        if self._pending_ewma is None:
            return
        batch, alpha = self._pending_ewma
        self._pending_ewma = None
        for cid, (rep_l, rep_s) in batch.items():
            if skip_suspected and self.use_bayesian and self.bayesian_filter.is_suspected(cid):
                continue
            prev_l = self._ewma_load.get(cid, rep_l)
            prev_s = self._ewma_sinr.get(cid, rep_s)
            self._ewma_load[cid] = (1.0 - alpha) * prev_l + alpha * rep_l
            self._ewma_sinr[cid] = (1.0 - alpha) * prev_s + alpha * rep_s

    def build_non_oracle_features(
        self, reported_batch: Dict[str, Tuple[float, float]], alpha: float = 0.20
    ) -> Dict[str, List[float]]:
        """
        Derives non-oracle reference x_ref = 0.6 * EWMA + 0.4 * SpatialMedian(neighbors)
        strictly from observable reported metrics, with zero oracle access to ground truth.
        """
        if not self._ewma_load:
            if self.bayesian_filter is not None:
                self.bayesian_filter.reset()
            self._pending_ewma = None
        else:
            # Flush any prior step that bypassed evaluate_ran_fleet (e.g., warmup loops)
            self._commit_pending_ewma(skip_suspected=True)

        feats: Dict[str, List[float]] = {}
        for cid, (rep_l, rep_s) in reported_batch.items():
            nbrs = [n for n in self.adjacency.get(cid, []) if n in reported_batch]
            # v3-style trust-weighted neighbor imputation: exclude suspected neighbors
            # from spatial reference computation so liars cannot poison honest neighbors.
            healthy_nbrs = (
                [n for n in nbrs if not self.bayesian_filter.is_suspected(n)]
                if (self.use_bayesian and self.bayesian_filter is not None)
                else nbrs
            )
            pool = healthy_nbrs if healthy_nbrs else nbrs
            if pool:
                nbr_l = sorted(reported_batch[n][0] for n in pool)
                nbr_s = sorted(reported_batch[n][1] for n in pool)
                mid = len(pool) // 2
                med_l = nbr_l[mid] if len(pool) % 2 == 1 else 0.5 * (nbr_l[mid - 1] + nbr_l[mid])
                med_s = nbr_s[mid] if len(pool) % 2 == 1 else 0.5 * (nbr_s[mid - 1] + nbr_s[mid])
            else:
                med_l, med_s = rep_l, rep_s

            if cid not in self._ewma_load:
                self._ewma_load[cid] = rep_l
                self._ewma_sinr[cid] = rep_s
            prev_l = self._ewma_load[cid]
            prev_s = self._ewma_sinr[cid]
            ref_l = 0.6 * prev_l + 0.4 * med_l
            ref_s = 0.6 * prev_s + 0.4 * med_s
            feats[cid] = [rep_l, rep_s, round(ref_l, 4), round(ref_s, 4)]

        # Defer EWMA commit until evaluate_ran_fleet scores this batch so attack tick-1 never leaks
        self._pending_ewma = (dict(reported_batch), alpha)
        return feats

    def evaluate_ran_fleet(
        self,
        telemetry_batch: Dict[str, List[float]],
        true_loads: Optional[Dict[str, float]] = None,
        steered_cells: Optional[set] = None,
        lam: Optional[float] = None,
    ) -> Tuple[Dict[str, any], float]:
        """
        Evaluates all terrestrial gNBs using 8D GNN + sequential innovation/CUSUM filter
        and EARTH-modeled conflict arbitration.
        """
        if self.use_bayesian:
            prev_suspected = {
                cid for cid in telemetry_batch if self.bayesian_filter.is_suspected(cid)
            }
            raw_sage = self.trust_engine.infer_raw_cell_trust(
                telemetry_batch, self.adjacency, suspected=prev_suspected
            )
            trust_scores = self.bayesian_filter.update_and_score(
                telemetry_batch, raw_sage, adjacency=self.adjacency
            )
        else:
            trust_scores = self.trust_engine.infer_cell_trust(telemetry_batch, self.adjacency)
        self._commit_pending_ewma(skip_suspected=True)

        decisions = {}
        corrupted_count = 0
        total_sla_risk = 0.0
        total_power_w = 0.0
        always_on_power_w = 0.0
        micro_power_w = 0.0
        micro_always_on_w = 0.0
        sleep_count = 0

        # If steered_cells is not explicitly passed, designate the first trusted
        # off-peak micro cell as anchor capacity cell when neighbors want to sleep,
        # preventing all capacity cells from sleeping simultaneously.
        anchor_micro = None
        if steered_cells is None:
            low_micros = [
                cid for cid, feats in telemetry_batch.items()
                if cell_tier(cid) == "MICRO"
                and feats[0] < self.coordinator.sleep_load_thresh
                and trust_scores.get(cid, 0.95) >= 0.65
            ]
            if len(low_micros) == 6:
                anchor_micro = low_micros[0]

        for cid, feats in telemetry_batch.items():
            t_score = trust_scores.get(cid, 0.95)
            eval_load = (
                true_loads[cid]
                if (true_loads and cid in true_loads)
                else (feats[2] if len(feats) > 2 else feats[0])
            )
            is_steered = (cid in steered_cells) if steered_cells is not None else (cid == anchor_micro)
            dec = self.coordinator.arbitrate_cell(
                cid,
                load=feats[0],
                sinr=feats[1],
                trust=t_score,
                true_load=eval_load,
                receiving_steered_traffic=is_steered,
                lam=lam,
            )
            decisions[cid] = dec
            if dec["is_corrupted"]:
                corrupted_count += 1
            if dec["state"] == "SLEEP":
                sleep_count += 1
            total_sla_risk += dec["sla_risk"]
            total_power_w += dec["power_w"]
            always_on_power_w += dec["always_on_power_w"]
            if dec["tier"] == "MICRO":
                micro_power_w += dec["power_w"]
                micro_always_on_w += dec["always_on_power_w"]

        self.last_fleet_stats = {
            "total_power_w": round(total_power_w, 2),
            "always_on_power_w": round(always_on_power_w, 2),
            "micro_power_w": round(micro_power_w, 2),
            "micro_always_on_w": round(micro_always_on_w, 2),
            "sleep_count": sleep_count,
            "power_saved_w": round(always_on_power_w - total_power_w, 2),
            "micro_saved_pct": round(
                100.0 * (micro_always_on_w - micro_power_w) / max(1e-6, micro_always_on_w), 2
            ),
            "total_saved_pct": round(
                100.0 * (always_on_power_w - total_power_w) / max(1e-6, always_on_power_w), 2
            ),
        }

        ran_degradation = min(
            1.0,
            (corrupted_count / max(1, self.num_cells)) * 1.5
            + (total_sla_risk / max(1, self.num_cells)),
        )
        return decisions, round(ran_degradation, 4)

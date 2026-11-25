"""
aicop_bridge.py
===============
AICOP-to-RAKSHA Cross-Layer Intelligence Bridge.
Integrates AICOP's O-RAN Near-RT RIC intelligence (8-dim Inductive GraphSAGE
trust scoring, Causal Bayesian Trust Network filtering, and Pareto xApp
conflict arbitration) into RAKSHA-NET's 5G NTN satellite resilience controller.

Matches Whitepaper Eq. (1)-(5):
  - Eq. (1): Concatenates self features x_v in R^4 with 1-hop neighbor mean
             into [x_v || mean(x_u)] in R^8, projected via W1 in R^(16x8).
  - Eq. (2): Scalar logit z_v = w2^T h_v^(1) + b2, raw GNN trust s_v = sigma(z_v).
  - Eq. (3): Deviation penalty baseline & Causal Bayesian posterior update combining
             attack-frozen online Gaussian chi-square innovation with GraphSAGE log-odds
             log((1 - s_v) / s_v) via Bayes' rule.
  - Non-Oracle Support: Includes observable spatial median + temporal EWMA reference estimator.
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

        self._loaded = False
        if _ensure_weights():
            try:
                data = np.load(str(_WEIGHTS_PATH))
                self._W1_np = data["w1"]  # shape (hidden, 8)
                self._W2_np = data["w2"]  # shape (hidden,)
                self._b1_np = data["b1"]  # shape (hidden,)
                self._b2_np = float(data["b2"])
                self.hidden_dim = self._W1_np.shape[0]
                if self._W1_np.shape[1] == self.concat_dim:
                    self._loaded = True
            except Exception as exc:
                print(f"[GraphSAGETrustEngine] Weight load failed ({exc}); using Xavier fallback")

        if not self._loaded:
            limit = math.sqrt(6.0 / (self.concat_dim + hidden_dim))
            self._W1_np = None
            self.W1 = [
                [((i * hidden_dim + j) % 17 - 8) * limit / 8 for j in range(hidden_dim)]
                for i in range(self.concat_dim)
            ]
            self.W2 = [[(j % 11 - 5) * limit / 5] for j in range(hidden_dim)]
            self.b1 = [0.0] * hidden_dim
            self.b2 = 0.0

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
        self, node_features: Dict[str, List[float]], adjacency: Dict[str, List[str]]
    ) -> Dict[str, float]:
        """
        Compute raw learned 8D GraphSAGE trust s_v = sigma(z_v) without heuristic penalty.
        """
        raw_scores: Dict[str, float] = {}
        for node, feats in node_features.items():
            neighbors = [n for n in adjacency.get(node, []) if n in node_features]
            if neighbors:
                agg = [
                    sum(node_features[nbr][f] for nbr in neighbors) / len(neighbors)
                    for f in range(self.in_features)
                ]
            else:
                agg = list(feats[: self.in_features])

            # True GraphSAGE concatenation [x_v || mean(x_nbr)] in R^8 (Eq. 1)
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
    Online Causal Bayesian Trust Network over O-RAN cell telemetry.
    Maintains an attack-frozen causal Gaussian expectation (mu_L, mu_S) and
    innovation variance (sigma_L^2, sigma_S^2) per cell, fusing precision-weighted
    chi-square telemetry surprise with GraphSAGE log-odds via Bayes' rule:
      logit P(A_v=1 | x_t) = prior + w_chi2 * z_chi2 + w_sage * log((1 - s_v) / s_v)
    """

    def __init__(
        self,
        prior_logit: float = -3.0,
        w_chi2: float = 0.45,
        w_sage: float = 0.35,
        alpha_mu: float = 0.15,
        alpha_var: float = 0.02,
        min_std_load: float = 0.040,
        min_std_sinr: float = 0.028,
        init_var_load: float = 0.0030,
        init_var_sinr: float = 0.0012,
    ):
        self.prior_logit = prior_logit
        self.w_chi2 = w_chi2
        self.w_sage = w_sage
        self.alpha_mu = alpha_mu
        self.alpha_var = alpha_var
        self.min_std_load = min_std_load
        self.min_std_sinr = min_std_sinr
        self.init_var_load = init_var_load
        self.init_var_sinr = init_var_sinr

        self._mu_l: Dict[str, float] = {}
        self._mu_s: Dict[str, float] = {}
        self._var_l: Dict[str, float] = {}
        self._var_s: Dict[str, float] = {}
        self._suspected: Dict[str, bool] = {}
        self.last_attack_probs: Dict[str, float] = {}

    def reset(self) -> None:
        """Reset all per-cell causal filter beliefs."""
        self._mu_l.clear()
        self._mu_s.clear()
        self._var_l.clear()
        self._var_s.clear()
        self._suspected.clear()
        self.last_attack_probs.clear()

    def is_suspected(self, cell_id: str) -> bool:
        """Return True if the cell was flagged compromised on the latest step."""
        return bool(self._suspected.get(cell_id, False))

    def update_and_score(
        self,
        telemetry_batch: Dict[str, List[float]],
        sage_raw_trust: Dict[str, float],
    ) -> Dict[str, float]:
        """Compute posterior attack probability and calibrated trust in [0.05, 1.00]."""
        trust_scores: Dict[str, float] = {}
        for cid, feats in telemetry_batch.items():
            rep_l = float(feats[0])
            rep_s = float(feats[1])
            if cid not in self._mu_l:
                self._mu_l[cid] = float(feats[2]) if len(feats) > 2 else rep_l
                self._mu_s[cid] = float(feats[3]) if len(feats) > 3 else rep_s
                self._var_l[cid] = self.init_var_load
                self._var_s[cid] = self.init_var_sinr

            mu_l = self._mu_l[cid]
            mu_s = self._mu_s[cid]
            dl = rep_l - mu_l
            ds = rep_s - mu_s

            sig_l = max(math.sqrt(self._var_l[cid]), self.min_std_load)
            sig_s = max(math.sqrt(self._var_s[cid]), self.min_std_sinr)
            z_chi2 = 0.5 * ((dl / sig_l) ** 2 + (ds / sig_s) ** 2)

            st = max(1e-4, min(1.0 - 1e-4, float(sage_raw_trust.get(cid, 0.95))))
            llr_sage = math.log((1.0 - st) / st)

            post_logit = self.prior_logit + self.w_chi2 * z_chi2 + self.w_sage * llr_sage
            p_atk = _sigmoid_scalar(post_logit)
            self.last_attack_probs[cid] = round(p_atk, 4)

            is_atk = p_atk >= 0.50
            self._suspected[cid] = is_atk
            if not is_atk:
                self._mu_l[cid] = (1.0 - self.alpha_mu) * mu_l + self.alpha_mu * rep_l
                self._mu_s[cid] = (1.0 - self.alpha_mu) * mu_s + self.alpha_mu * rep_s
                self._var_l[cid] = (1.0 - self.alpha_var) * self._var_l[cid] + self.alpha_var * (dl * dl)
                self._var_s[cid] = (1.0 - self.alpha_var) * self._var_s[cid] + self.alpha_var * (ds * ds)

            # Map MAP decision boundary (post_logit == 0 <-> p_atk == 0.50) to trust == 0.40
            trust_val = _sigmoid_scalar(-(post_logit + _MAP_TRUST_SHIFT))
            trust_scores[cid] = round(max(0.05, min(1.0, trust_val)), 4)

        return trust_scores


class AICOPPolicyCoordinator:
    """Coordinates xApp decisions (TS, ES, QoS) via Trust-Weighted Pareto Utility Arbitration."""

    def __init__(self, sleep_load_thresh: float = 0.20):
        self.sleep_load_thresh = sleep_load_thresh
        self.gnb_states = {}
        self.flapping_history = {}

    def arbitrate_cell(
        self,
        cell_id: str,
        load: float,
        sinr: float,
        trust: float,
        true_load: Optional[float] = None,
    ) -> Dict[str, any]:
        if true_load is None:
            true_load = load

        ts_delta = max(-0.3, min(0.3, (0.50 - load) * 0.6))
        es_delta = -0.5 if (load < self.sleep_load_thresh and trust > 0.60) else 0.0
        pred_latency_risk = (1.0 - sinr) + load
        qos_delta = max(0.0, min(0.4, (pred_latency_risk - 0.9) * 0.7))

        # Eq. (4): Conflict Veto
        if (ts_delta > 0.05) and (es_delta < 0.0):
            es_delta = 0.0
            ts_delta *= 0.5

        # Eq. (5): Trust-Weighted Scaling (quadratic penalty on ES shutdowns)
        effective_ts = ts_delta * trust
        effective_es = es_delta * (trust**2)

        if effective_es < -0.3 and trust >= 0.70:
            new_state = "SLEEP"
        else:
            new_state = "ON"
        self.gnb_states[cell_id] = new_state

        managed_stress = true_load + (0.30 if new_state == "SLEEP" else 0.0)
        sla_violation_risk = max(0.0, (managed_stress - 0.85) / 0.85)

        unmanaged_state = "SLEEP" if load < self.sleep_load_thresh else "ON"
        unmanaged_stress = true_load + (0.30 if unmanaged_state == "SLEEP" else 0.0)
        unmanaged_sla_risk = max(0.0, (unmanaged_stress - 0.85) / 0.85)

        return {
            "cell_id": cell_id,
            "state": new_state,
            "effective_ts": round(effective_ts, 3),
            "effective_es": round(effective_es, 3),
            "qos_boost": round(qos_delta, 3),
            "trust": trust,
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
        """Flush buffered EWMA updates after Bayesian trust scoring completes."""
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
            if nbrs:
                nbr_l = sorted(reported_batch[n][0] for n in nbrs)
                nbr_s = sorted(reported_batch[n][1] for n in nbrs)
                mid = len(nbrs) // 2
                med_l = nbr_l[mid] if len(nbrs) % 2 == 1 else 0.5 * (nbr_l[mid - 1] + nbr_l[mid])
                med_s = nbr_s[mid] if len(nbrs) % 2 == 1 else 0.5 * (nbr_s[mid - 1] + nbr_s[mid])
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
    ) -> Tuple[Dict[str, any], float]:
        """
        Evaluates all terrestrial gNBs using 8D GraphSAGE + Causal Bayesian Trust Network
        and Pareto conflict arbitration.
        `telemetry_batch`: {cell_id: [reported_load, reported_sinr, ref_load, ref_sinr]}
        `true_loads`: Optional evaluation-only map for computing true physical SLA overload risk
                      (NEVER passed to trust inference).
        """
        if self.use_bayesian:
            raw_sage = self.trust_engine.infer_raw_cell_trust(telemetry_batch, self.adjacency)
            trust_scores = self.bayesian_filter.update_and_score(telemetry_batch, raw_sage)
        else:
            trust_scores = self.trust_engine.infer_cell_trust(telemetry_batch, self.adjacency)
        self._commit_pending_ewma(skip_suspected=True)

        decisions = {}
        corrupted_count = 0
        total_sla_risk = 0.0

        for cid, feats in telemetry_batch.items():
            t_score = trust_scores.get(cid, 0.95)
            # Use evaluation true_load if supplied explicitly; otherwise fall back to ref/reported
            eval_load = (
                true_loads[cid]
                if (true_loads and cid in true_loads)
                else (feats[2] if len(feats) > 2 else feats[0])
            )
            dec = self.coordinator.arbitrate_cell(
                cid,
                load=feats[0],
                sinr=feats[1],
                trust=t_score,
                true_load=eval_load,
            )
            decisions[cid] = dec
            if dec["is_corrupted"]:
                corrupted_count += 1
            total_sla_risk += dec["sla_risk"]

        ran_degradation = min(
            1.0,
            (corrupted_count / max(1, self.num_cells)) * 1.5
            + (total_sla_risk / max(1, self.num_cells)),
        )
        return decisions, round(ran_degradation, 4)

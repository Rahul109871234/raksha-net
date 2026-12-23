"""
scripts/run_detection_ablation.py
==================================
Post-Audit Empirical Detection & Algorithmic Ablation Study.

Fixes all detection-evaluation issues identified in docs/AICOP_AUDIT.md (F6-F9, F13-F15):
  1. Non-stationary fleet traffic: correlated diurnal wave + tier offsets + local jitter.
  2. Attacks occur in BOTH the calibration/warmup window (ep 400..1200) and the held-out
     test window (ep 1400..2000), eliminating the privileged clean-warmup assumption.
  3. Realistic multi-epoch attack suite in test:
       - Gross FDI (5-10 epochs, delta in [0.25, 0.55])
       - Stealth FDI (5-10 epochs, delta in [0.09, 0.16])
       - Slow-ramp "boiling frog" FDI (20-30 epochs linear ramp up to 0.28-0.36)
       - Randomized multi-cell collusion (2-3 random adjacent cells, random sign, 0.14-0.28)
  4. Fair baselines calibrated on disjoint validation seeds (SEEDS_VAL) at a matched
     target False Alarm Rate (FAR = 0.5%), then evaluated on disjoint test seeds (SEEDS_TEST).
  5. Explicit ablation row comparing Temporal/Spatial Drift Filter WITHOUT GNN (`w_sage=0`)
     against Unified GNN + Drift Filter (`w_sage=0.35`) using the actual shipped
     `controller/aicop_bridge.py` (`CausalBayesianTrustFilter` & `GraphSAGETrustEngine`).

Saves results to results/detection_ablation_results.csv and results/detection_ablation_per_seed.csv.
"""

from __future__ import annotations

import math
import pathlib
import sys
import time
import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from controller.aicop_bridge import (
    CausalBayesianTrustFilter,
    GraphSAGETrustEngine,
    UnifiedAICOPBridge,
    fit_binary_mlp_adam,
)

RESULTS_DIR = pathlib.Path(__file__).resolve().parent.parent / "results"
RESULTS_DIR.mkdir(exist_ok=True)

BRIDGE_REF = UnifiedAICOPBridge(num_cells=12)
GRID_ADJACENCY = BRIDGE_REF.adjacency
NODE_LIST = sorted(GRID_ADJACENCY.keys())
N_NODES = len(NODE_LIST)
NODE_TO_IDX = {nid: i for i, nid in enumerate(NODE_LIST)}

SEEDS_VAL = [11, 23, 37, 53, 71]
SEEDS_TEST = [42, 107, 211, 389, 523, 647, 761, 883, 941, 1039]
TARGET_FAR = 0.005  # 0.5% operational false-alarm target for threshold calibration


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def relu(x):
    return np.maximum(0.0, x)


def generate_train_dataset(n_samples=3500, seed=42):
    """Balanced synthetic training data (gross FDI only; stealth, ramp, collusion held out)."""
    rng = np.random.default_rng(seed)
    half = n_samples // 2

    ref_l = rng.uniform(0.15, 0.85, n_samples).astype(np.float32)
    ref_s = rng.uniform(0.30, 0.90, n_samples).astype(np.float32)
    nbr_ref_l = rng.uniform(0.15, 0.85, n_samples).astype(np.float32)
    nbr_ref_s = rng.uniform(0.30, 0.90, n_samples).astype(np.float32)

    rep_l = np.empty(n_samples, dtype=np.float32)
    rep_s = np.empty(n_samples, dtype=np.float32)
    rep_l[:half] = np.clip(ref_l[:half] + rng.normal(0.0, 0.045, half), 0.0, 1.0)
    rep_s[:half] = np.clip(ref_s[:half] + rng.normal(0.0, 0.03, half), 0.0, 1.0)

    n_atk = n_samples - half
    d_l = rng.choice([-1.0, 1.0], n_atk) * rng.uniform(0.25, 0.60, n_atk)
    d_s = rng.choice([-1.0, 1.0], n_atk) * rng.uniform(0.20, 0.50, n_atk)
    rep_l[half:] = np.clip(ref_l[half:] + d_l, 0.0, 1.0)
    rep_s[half:] = np.clip(ref_s[half:] + d_s, 0.0, 1.0)

    nbr_rep_l = np.clip(nbr_ref_l + rng.normal(0.0, 0.045, n_samples), 0.0, 1.0).astype(np.float32)
    nbr_rep_s = np.clip(nbr_ref_s + rng.normal(0.0, 0.03, n_samples), 0.0, 1.0).astype(np.float32)

    X_self = np.column_stack([rep_l, rep_s, ref_l, ref_s]).astype(np.float32)
    X_sage = np.column_stack(
        [rep_l, rep_s, ref_l, ref_s, nbr_rep_l, nbr_rep_s, nbr_ref_l, nbr_ref_s]
    ).astype(np.float32)
    y = np.zeros(n_samples, dtype=np.float32)
    y[:half] = 1.0

    perm = rng.permutation(n_samples)
    return X_self[perm], X_sage[perm], y[perm]


class VectorizedNeuralNet:
    def __init__(self, in_features: int, hidden: int = 16, lr: float = 0.05, epochs: int = 200):
        self.in_features = in_features
        self.hidden = hidden
        self.lr = lr
        self.epochs = epochs
        self.w1 = None
        self.b1 = None
        self.w2 = None
        self.b2 = None

    def fit(self, X: np.ndarray, y: np.ndarray, seed: int = 42):
        weights = fit_binary_mlp_adam(
            X, y, hidden=self.hidden, epochs=self.epochs, lr=self.lr, seed=seed
        )
        self.w1, self.b1, self.w2, self.b2 = (
            weights["w1"], weights["b1"], weights["w2"], weights["b2"]
        )

    def predict_trust(self, X: np.ndarray) -> np.ndarray:
        h1 = relu(self.w1 @ X.T + self.b1[:, None])
        logits = self.w2 @ h1 + self.b2
        return sigmoid(logits)


def _sample_connected_subset(rng, size: int) -> list[int]:
    """Sample a random connected cluster of `size` cells in the 3x4 grid."""
    start = int(rng.integers(0, N_NODES))
    cluster = [start]
    while len(cluster) < size:
        frontier = []
        for u in cluster:
            for nbr in GRID_ADJACENCY[NODE_LIST[u]]:
                ni = NODE_TO_IDX[nbr]
                if ni not in cluster:
                    frontier.append(ni)
        if not frontier:
            break
        cluster.append(int(rng.choice(frontier)))
    return cluster


def generate_fleet_eval_trajectory(num_epochs: int = 2000, seed: int = 42):
    """
    Generates a non-stationary 12-cell O-RAN trajectory:
      - Correlated diurnal sinusoid (+/- 0.14) across the fleet + cell-specific offsets
      - Attacks present during BOTH warmup (ep 400..1200) and test (ep 1400..2000)
      - Persistent step, stealth, slow-ramp (20-30 ep), and randomized multi-cell collusion
    """
    rng = np.random.default_rng(seed)

    base_load = rng.uniform(0.38, 0.58, size=N_NODES)
    base_sinr = rng.uniform(0.68, 0.84, size=N_NODES)
    phase_offsets = rng.uniform(-0.25, 0.25, size=N_NODES)

    rep_loads = np.zeros((num_epochs, N_NODES), dtype=np.float32)
    rep_sinrs = np.zeros((num_epochs, N_NODES), dtype=np.float32)
    ref_loads = np.zeros((num_epochs, N_NODES), dtype=np.float32)
    ref_sinrs = np.zeros((num_epochs, N_NODES), dtype=np.float32)

    labels = np.zeros((num_epochs, N_NODES), dtype=np.float32)
    # 0=norm, 1=gross_persistent, 2=stealth_persistent, 3=collusion, 4=slow_ramp
    attack_types = np.zeros((num_epochs, N_NODES), dtype=np.int32)
    attack_episode_ids = np.full((num_epochs, N_NODES), -1, dtype=np.int32)

    # Pre-schedule persistent, slow-ramp, and collusion attack episodes (in warmup & test)
    # Schedule episodes cleanly without overlapping on the same cell
    def schedule_window(start_ep: int, end_ep: int, n_episodes: int, ep_id_start: int):
        ep_id = ep_id_start
        ep = start_ep
        modes = ["gross", "stealth", "collusion", "ramp"]
        probs = [0.25, 0.25, 0.25, 0.25]
        while ep < end_ep - 35 and ep_id < ep_id_start + n_episodes:
            mode = str(rng.choice(modes, p=probs))
            if mode == "ramp":
                dur = int(rng.integers(20, 31))
                cells = [int(rng.integers(0, N_NODES))]
                sign_l = float(rng.choice([-1.0, 1.0]))
                sign_s = -sign_l if sign_l > 0 else float(rng.choice([-1.0, 1.0]))
                max_dl = float(rng.uniform(0.26, 0.36))
                max_ds = float(rng.uniform(0.18, 0.28))
                for k in range(dur):
                    frac = (k + 1) / dur
                    for c in cells:
                        labels[ep + k, c] = 1.0
                        attack_types[ep + k, c] = 4
                        attack_episode_ids[ep + k, c] = ep_id
                        rep_loads[ep + k, c] += sign_l * max_dl * frac
                        rep_sinrs[ep + k, c] += sign_s * max_ds * frac
                ep += dur + int(rng.integers(12, 22))
            elif mode == "collusion":
                dur = int(rng.integers(6, 13))
                csize = int(rng.choice([2, 3]))
                cells = _sample_connected_subset(rng, csize)
                sign_l = float(rng.choice([-1.0, 1.0]))
                sign_s = float(rng.choice([-1.0, 1.0]))
                dl = float(rng.uniform(0.14, 0.26))
                ds = float(rng.uniform(0.11, 0.20))
                for k in range(dur):
                    for c in cells:
                        labels[ep + k, c] = 1.0
                        attack_types[ep + k, c] = 3
                        attack_episode_ids[ep + k, c] = ep_id
                        rep_loads[ep + k, c] += sign_l * (dl + float(rng.normal(0, 0.01)))
                        rep_sinrs[ep + k, c] += sign_s * (ds + float(rng.normal(0, 0.01)))
                ep += dur + int(rng.integers(10, 18))
            elif mode == "stealth":
                dur = int(rng.integers(5, 11))
                c = int(rng.integers(0, N_NODES))
                sign_l = float(rng.choice([-1.0, 1.0]))
                sign_s = float(rng.choice([-1.0, 1.0]))
                dl = float(rng.uniform(0.10, 0.16))
                ds = float(rng.uniform(0.08, 0.13))
                for k in range(dur):
                    labels[ep + k, c] = 1.0
                    attack_types[ep + k, c] = 2
                    attack_episode_ids[ep + k, c] = ep_id
                    rep_loads[ep + k, c] += sign_l * dl
                    rep_sinrs[ep + k, c] += sign_s * ds
                ep += dur + int(rng.integers(10, 18))
            else:
                dur = int(rng.integers(5, 11))
                c = int(rng.integers(0, N_NODES))
                sign_l = float(rng.choice([-1.0, 1.0]))
                sign_s = float(rng.choice([-1.0, 1.0]))
                dl = float(rng.uniform(0.25, 0.50))
                ds = float(rng.uniform(0.20, 0.42))
                for k in range(dur):
                    labels[ep + k, c] = 1.0
                    attack_types[ep + k, c] = 1
                    attack_episode_ids[ep + k, c] = ep_id
                    rep_loads[ep + k, c] += sign_l * dl
                    rep_sinrs[ep + k, c] += sign_s * ds
                ep += dur + int(rng.integers(10, 18))
            ep_id += 1
        return ep_id

    # Store FDI perturbations temporarily in rep_loads/rep_sinrs, then add physical state
    next_ep_id = schedule_window(350, 1250, 18, 0)
    schedule_window(1410, 1990, 16, next_ep_id)

    ewma_l = np.copy(base_load)
    ewma_s = np.copy(base_sinr)
    nbr_indices_by_node = [
        [NODE_TO_IDX[nbr] for nbr in GRID_ADJACENCY[nid]] for nid in NODE_LIST
    ]

    for ep in range(num_epochs):
        # Smooth diurnal variation shared across fleet (period 600 epochs)
        diurnal_l = 0.14 * np.sin(2.0 * np.pi * ep / 600.0 + phase_offsets)
        diurnal_s = -0.05 * np.sin(2.0 * np.pi * ep / 600.0 + phase_offsets)

        true_l = np.clip(base_load + diurnal_l + rng.normal(0, 0.035, size=N_NODES), 0.10, 0.90)
        true_s = np.clip(base_sinr + diurnal_s + rng.normal(0, 0.022, size=N_NODES), 0.20, 0.95)

        honest_l = true_l + rng.normal(0, 0.015, size=N_NODES)
        honest_s = true_s + rng.normal(0, 0.015, size=N_NODES)

        # Add any scheduled FDI perturbation
        r_l = np.clip(honest_l + rep_loads[ep], 0.03, 0.97)
        r_s = np.clip(honest_s + rep_sinrs[ep], 0.05, 0.97)

        for i in range(N_NODES):
            ni = nbr_indices_by_node[i]
            med_l = float(np.median(r_l[ni]))
            med_s = float(np.median(r_s[ni]))
            ref_loads[ep, i] = 0.6 * ewma_l[i] + 0.4 * med_l
            ref_sinrs[ep, i] = 0.6 * ewma_s[i] + 0.4 * med_s

        ewma_l = 0.80 * ewma_l + 0.20 * r_l
        ewma_s = 0.80 * ewma_s + 0.20 * r_s
        rep_loads[ep] = r_l
        rep_sinrs[ep] = r_s

    return rep_loads, rep_sinrs, ref_loads, ref_sinrs, labels, attack_types, attack_episode_ids


def compute_metrics(y_true: np.ndarray, y_pred: np.ndarray):
    y_t = y_true.astype(int)
    y_p = y_pred.astype(int)
    tp = int(np.sum((y_p == 1) & (y_t == 1)))
    fp = int(np.sum((y_p == 1) & (y_t == 0)))
    fn = int(np.sum((y_p == 0) & (y_t == 1)))
    tn = int(np.sum((y_p == 0) & (y_t == 0)))
    prec = tp / (tp + fp + 1e-9)
    rec = tp / (tp + fn + 1e-9)
    f1 = 2 * prec * rec / (prec + rec + 1e-9)
    far = fp / (fp + tn + 1e-9)
    return prec, rec, f1, far


def compute_auc(y_true: np.ndarray, scores: np.ndarray) -> float:
    pos = scores[y_true == 1]
    neg = scores[y_true == 0]
    if len(pos) == 0 or len(neg) == 0:
        return 0.5
    n_pos, n_neg = len(pos), len(neg)
    all_scores = np.concatenate([pos, neg])
    ranks = np.argsort(np.argsort(all_scores)) + 1
    u = float(np.sum(ranks[:n_pos]) - (n_pos * (n_pos + 1)) / 2.0)
    return u / (n_pos * n_neg)


def compute_mean_detection_delay(
    ep_ids: np.ndarray, preds: np.ndarray
) -> float:
    """Average epochs from episode start to first detection (missed episodes = duration)."""
    delays = []
    unique_eps = [eid for eid in np.unique(ep_ids) if eid >= 0]
    for eid in unique_eps:
        mask = ep_ids == eid
        ep_indices = np.where(np.any(mask, axis=1))[0]
        if len(ep_indices) == 0:
            continue
        start = ep_indices[0]
        det_epochs = np.where(np.any(mask & (preds == 1), axis=1))[0]
        if len(det_epochs) > 0:
            delays.append(float(det_epochs[0] - start))
        else:
            delays.append(float(len(ep_indices)))
    return float(np.mean(delays)) if delays else float("nan")


def run_trajectory_scores(
    seed: int,
    shipped_sage: GraphSAGETrustEngine,
    use_shipped_gnn: bool = True,
) -> dict:
    """Compute continuous anomaly scores in [0, 1] for every baseline on one trajectory."""
    X_self_train, X_sage_train, y_train = generate_train_dataset(n_samples=3500, seed=seed)

    mlp = VectorizedNeuralNet(in_features=4, hidden=16, lr=0.05, epochs=200)
    mlp.fit(X_self_train, y_train, seed=seed)

    if use_shipped_gnn:
        sage_engine = shipped_sage
    else:
        sage_fit = VectorizedNeuralNet(in_features=8, hidden=16, lr=0.05, epochs=200)
        sage_fit.fit(X_sage_train, y_train, seed=seed)
        sage_engine = None

    rep_l, rep_s, ref_l, ref_s, labels, attack_types, ep_ids = generate_fleet_eval_trajectory(
        num_epochs=2000, seed=seed
    )
    test_start = 1400
    n_test = len(rep_l) - test_start

    # Compute neighbor median load & SINR for Spatial Residual baseline
    nbr_indices_all = [[NODE_TO_IDX[nbr] for nbr in GRID_ADJACENCY[nid]] for nid in NODE_LIST]
    sm_scores = np.zeros((n_test, N_NODES), dtype=np.float32)
    for i, nis in enumerate(nbr_indices_all):
        med_l = np.median(rep_l[test_start:, nis], axis=1)
        med_s = np.median(rep_s[test_start:, nis], axis=1)
        sm_scores[:, i] = np.abs(rep_l[test_start:, i] - med_l) + np.abs(rep_s[test_start:, i] - med_s)

    # Per-cell temporal EWMA Z-score baseline (causal, attack-frozen at z > 3.0)
    z_scores = np.zeros((n_test, N_NODES), dtype=np.float32)
    ew_l = rep_l[0].copy()
    ew_s = rep_s[0].copy()
    var_l = np.full(N_NODES, 0.003, dtype=np.float32)
    var_s = np.full(N_NODES, 0.0012, dtype=np.float32)
    for t in range(len(rep_l)):
        dl = rep_l[t] - ew_l
        ds = rep_s[t] - ew_s
        sl = np.maximum(np.sqrt(var_l), 0.040)
        ss = np.maximum(np.sqrt(var_s), 0.028)
        z = np.sqrt((dl / sl) ** 2 + (ds / ss) ** 2)
        if t >= test_start:
            z_scores[t - test_start] = z
        upd = z < 3.0
        ew_l[upd] = 0.85 * ew_l[upd] + 0.15 * rep_l[t][upd]
        ew_s[upd] = 0.85 * ew_s[upd] + 0.15 * rep_s[t][upd]
        var_l[upd] = 0.98 * var_l[upd] + 0.02 * (dl[upd] ** 2)
        var_s[upd] = 0.98 * var_s[upd] + 0.02 * (ds[upd] ** 2)

    # Neural trust scores across full trajectory
    a_nbr = np.zeros((N_NODES, N_NODES), dtype=np.float32)
    for i, nis in enumerate(nbr_indices_all):
        for j in nis:
            a_nbr[i, j] = 1.0 / len(nis)

    full_self = np.stack([rep_l, rep_s, ref_l, ref_s], axis=-1).astype(np.float32)
    full_nbr = np.einsum("ij,ejk->eik", a_nbr, full_self)
    full_sage = np.concatenate([full_self, full_nbr], axis=-1)

    if sage_engine is not None:
        h1 = np.maximum(0.0, sage_engine._W1_np @ full_sage.reshape(-1, 8).T + sage_engine._b1_np[:, None])
        all_sage_trust = sigmoid(sage_engine._W2_np @ h1 + sage_engine._b2_np).reshape(len(rep_l), N_NODES)
    else:
        all_sage_trust = sage_fit.predict_trust(full_sage.reshape(-1, 8)).reshape(len(rep_l), N_NODES)

    mlp_trust = mlp.predict_trust(full_self[test_start:].reshape(-1, 4)).reshape(n_test, N_NODES)
    sage_trust = all_sage_trust[test_start:]

    dev_norm = np.abs(rep_l[test_start:] - ref_l[test_start:]) + np.abs(rep_s[test_start:] - ref_s[test_start:])
    l1_trust = np.clip(sage_trust * np.exp(-2.5 * dev_norm), 0.05, 1.00)

    # Actual controller/aicop_bridge.py CausalBayesianTrustFilter:
    # (a) Temporal/Peer Innovation + Drift Filter WITHOUT GNN (w_sage=0.0)
    # (b) Unified GNN + Drift Filter (w_sage=0.35)
    flt_nognn = CausalBayesianTrustFilter(w_sage=0.0)
    flt_unified = CausalBayesianTrustFilter(w_sage=0.35)
    scores_nognn = np.zeros((n_test, N_NODES), dtype=np.float32)
    scores_unified = np.zeros((n_test, N_NODES), dtype=np.float32)

    for t in range(len(rep_l)):
        batch = {
            NODE_LIST[i]: [float(rep_l[t, i]), float(rep_s[t, i]), float(ref_l[t, i]), float(ref_s[t, i])]
            for i in range(N_NODES)
        }
        raw_sage_map = {NODE_LIST[i]: float(all_sage_trust[t, i]) for i in range(N_NODES)}
        flt_nognn.update_and_score(batch, raw_sage_map, adjacency=GRID_ADJACENCY)
        flt_unified.update_and_score(batch, raw_sage_map, adjacency=GRID_ADJACENCY)
        if t >= test_start:
            scores_nognn[t - test_start] = [flt_nognn.last_attack_probs[cid] for cid in NODE_LIST]
            scores_unified[t - test_start] = [flt_unified.last_attack_probs[cid] for cid in NODE_LIST]

    return {
        "labels": labels[test_start:],
        "types": attack_types[test_start:],
        "ep_ids": ep_ids[test_start:],
        "scores": {
            "Spatial Neighbor Median Residual": sm_scores,
            "Per-Cell Temporal EWMA Z-Score": z_scores,
            "2-Layer MLP (No Graph)": 1.0 - mlp_trust,
            "1-Layer Mean-Agg GNN (GraphSAGE-style)": 1.0 - sage_trust,
            "GNN + L1 Penalty": 1.0 - l1_trust,
            "Temporal/Peer Drift Filter (No GNN)": scores_nognn,
            "Unified GNN + Drift Filter (AICOP)": scores_unified,
        },
    }


def main():
    print("=" * 108)
    print("  AICOP-RAKSHA: POST-AUDIT DETECTION & ABLATION STUDY (MATCHED FAR CALIBRATION)")
    print("  Non-Stationary Diurnal Load | Attacks in Warmup & Test | Persistent, Stealth, Ramp & Random Collusion")
    print("=" * 108)

    t0 = time.perf_counter()
    shipped_sage = GraphSAGETrustEngine()
    model_names = [
        "Spatial Neighbor Median Residual",
        "Per-Cell Temporal EWMA Z-Score",
        "2-Layer MLP (No Graph)",
        "1-Layer Mean-Agg GNN (GraphSAGE-style)",
        "GNN + L1 Penalty",
        "Temporal/Peer Drift Filter (No GNN)",
        "Unified GNN + Drift Filter (AICOP)",
    ]

    # 1. Calibrate thresholds on disjoint validation seeds at matched TARGET_FAR (0.5%)
    val_honest_scores = {m: [] for m in model_names}
    for s in SEEDS_VAL:
        out = run_trajectory_scores(s, shipped_sage, use_shipped_gnn=True)
        honest_mask = out["labels"] == 0
        for m in model_names:
            val_honest_scores[m].append(out["scores"][m][honest_mask])

    calibrated_thresh = {}
    for m in model_names:
        neg_all = np.concatenate(val_honest_scores[m])
        calibrated_thresh[m] = float(np.quantile(neg_all, 1.0 - TARGET_FAR))

    print(f"[Calibration on 5 Val Seeds @ Target FAR={TARGET_FAR*100:.2f}%]")
    for m in model_names:
        print(f"  {m:<40}: threshold = {calibrated_thresh[m]:.4f}")

    # 2. Evaluate on 10 disjoint test seeds
    results = {m: [] for m in model_names}
    per_seed_rows = []
    prevalences = []

    for idx, s in enumerate(SEEDS_TEST):
        out = run_trajectory_scores(s, shipped_sage, use_shipped_gnn=True)
        y_2d = out["labels"]
        t_2d = out["types"]
        e_2d = out["ep_ids"]
        flat_y = y_2d.reshape(-1)
        flat_t = t_2d.reshape(-1)
        prevalences.append(float(np.mean(flat_y)) * 100.0)

        for m in model_names:
            sc_2d = out["scores"][m]
            pred_2d = (sc_2d >= calibrated_thresh[m]).astype(int)
            flat_p = pred_2d.reshape(-1)
            flat_s = sc_2d.reshape(-1)

            p, r, f1, far = compute_metrics(flat_y, flat_p)
            auc = compute_auc(flat_y, flat_s)
            delay = compute_mean_detection_delay(e_2d, pred_2d)

            def sub_f1(att_code: int) -> float:
                mask = (flat_t == att_code) | (flat_y == 0)
                if not np.any(flat_t == att_code):
                    return float("nan")
                _, _, sf1, _ = compute_metrics(flat_y[mask], flat_p[mask])
                return sf1 * 100.0

            row = {
                "seed": s,
                "model": m,
                "precision": p * 100.0,
                "recall": r * 100.0,
                "f1": f1 * 100.0,
                "far": far * 100.0,
                "auc": auc,
                "stealth_f1": sub_f1(2),
                "collusion_f1": sub_f1(3),
                "ramp_f1": sub_f1(4),
                "mean_delay_ep": delay,
            }
            results[m].append(row)
            per_seed_rows.append(row)

    print(f"\n[Test Setup] 10 Disjoint Seeds | Mean Attack Prevalence = {np.mean(prevalences):.2f}%")
    print("\n" + "=" * 124)
    print(f"{'Model Architecture':<40} | {'Prec':<10} | {'Recall':<10} | {'F1':<11} | {'FAR':<9} | {'AUC':<6} | {'Stealth':<9} | {'Ramp':<9} | {'Collusion':<9} | {'Delay'}")
    print("-" * 124)

    summary_rows = []
    for m in model_names:
        df_m = pd.DataFrame(results[m])
        def ms(col):
            return float(df_m[col].mean()), float(df_m[col].std(ddof=1))

        pm, ps = ms("precision")
        rm, rs = ms("recall")
        fm, fs = ms("f1")
        farm, fars = ms("far")
        aucm, aucs = ms("auc")
        stm, sts = ms("stealth_f1")
        ram, ras = ms("ramp_f1")
        colm, cols = ms("collusion_f1")
        dm, ds = ms("mean_delay_ep")

        print(
            f"{m:<40} | {pm:4.1f}+/-{ps:3.1f} | {rm:4.1f}+/-{rs:3.1f} | "
            f"{fm:4.1f}+/-{fs:3.1f}% | {farm:3.2f}+/-{fars:3.2f} | {aucm:5.3f} | "
            f"{stm:4.1f}+/-{sts:3.1f} | {ram:4.1f}+/-{ras:3.1f} | {colm:4.1f}+/-{cols:3.1f} | {dm:4.1f} ep"
        )
        summary_rows.append({
            "model": m,
            "val_threshold": round(calibrated_thresh[m], 4),
            "precision_mean": pm, "precision_std": ps,
            "recall_mean": rm, "recall_std": rs,
            "f1_mean": fm, "f1_std": fs,
            "far_mean": farm, "far_std": fars,
            "auc_mean": aucm, "auc_std": aucs,
            "stealth_f1_mean": stm, "stealth_f1_std": sts,
            "ramp_f1_mean": ram, "ramp_f1_std": ras,
            "collusion_f1_mean": colm, "collusion_f1_std": cols,
            "mean_delay_epochs": dm, "std_delay_epochs": ds,
        })

    out_csv = RESULTS_DIR / "detection_ablation_results.csv"
    pd.DataFrame(summary_rows).to_csv(out_csv, index=False)
    pd.DataFrame(per_seed_rows).to_csv(RESULTS_DIR / "detection_ablation_per_seed.csv", index=False)
    print(f"\n[OK] Completed in {time.perf_counter() - t0:.2f}s -> {out_csv}")


if __name__ == "__main__":
    main()

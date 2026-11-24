"""
train_aicop_trust.py
====================
Trains the 8D Inductive GraphSAGE cell trust engine used in aicop_bridge.py (Eq. 1-2).
Features per sample: [rep_l, rep_s, ref_l, ref_s, nbr_rep_l, nbr_rep_s, nbr_ref_l, nbr_ref_s].
Saves W1 in R^(16x8), w2 in R^16, b1, b2 to models/aicop_trust_engine.npz.
"""
from __future__ import annotations

import argparse
import pathlib
import sys
import time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from controller.aicop_bridge import _generate_trust_training_data, _train_trust_engine

MODELS_DIR = pathlib.Path(__file__).resolve().parent.parent / "models"


def evaluate(weights: dict, X: np.ndarray, y: np.ndarray, threshold: float = 0.5) -> dict:
    h1 = np.maximum(0.0, weights["w1"] @ X.T + weights["b1"][:, None])
    logits = weights["w2"] @ h1 + weights["b2"]
    preds = (1.0 / (1.0 + np.exp(-np.clip(logits, -30, 30))) >= threshold).astype(int)
    tp = int(np.sum((preds == 1) & (y == 1)))
    fp = int(np.sum((preds == 1) & (y == 0)))
    fn = int(np.sum((preds == 0) & (y == 1)))
    tn = int(np.sum((preds == 0) & (y == 0)))
    p = tp / (tp + fp + 1e-9)
    r = tp / (tp + fn + 1e-9)
    f1 = 2 * p * r / (p + r + 1e-9)
    return {
        "precision": round(p, 4),
        "recall": round(r, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    }


def main():
    ap = argparse.ArgumentParser(description="Train 8D GraphSAGE cell trust engine")
    ap.add_argument("--samples", type=int, default=3000)
    ap.add_argument("--epochs", type=int, default=200)
    ap.add_argument("--hidden", type=int, default=16)
    ap.add_argument("--lr", type=float, default=0.05)
    a = ap.parse_args()

    MODELS_DIR.mkdir(exist_ok=True)

    print(f"Generating {a.samples} 8D GraphSAGE samples [x_v || x_nbr]...")
    t0 = time.perf_counter()
    X, y = _generate_trust_training_data(a.samples, seed=42)
    split = int(0.8 * len(X))
    X_tr, y_tr = X[:split], y[:split]
    X_te, y_te = X[split:], y[split:]

    weights = _train_trust_engine(
        hidden=a.hidden, epochs=a.epochs, lr=a.lr, seed=42, n_samples=a.samples
    )
    train_ms = (time.perf_counter() - t0) * 1000.0
    out = MODELS_DIR / "aicop_trust_engine.npz"
    np.savez(str(out), **weights)
    print(f"Trained in {train_ms:.2f} ms | Saved 8D GraphSAGE weights (w1 shape={weights['w1'].shape}) -> {out}")

    tr_m = evaluate(weights, X_tr, y_tr)
    te_m = evaluate(weights, X_te, y_te)
    print(f"Train | P={tr_m['precision']:.3f} R={tr_m['recall']:.3f} F1={tr_m['f1']:.3f}")
    print(f"Test  | P={te_m['precision']:.3f} R={te_m['recall']:.3f} F1={te_m['f1']:.3f}")

    from controller.aicop_bridge import GraphSAGETrustEngine

    eng = GraphSAGETrustEngine()
    adjacency = {"gNB-01": ["gNB-02"], "gNB-02": ["gNB-01"]}
    normal = {"gNB-01": [0.5, 0.7, 0.5, 0.7], "gNB-02": [0.4, 0.6, 0.4, 0.6]}
    fdi = {"gNB-01": [0.9, 0.1, 0.5, 0.7], "gNB-02": [0.4, 0.6, 0.4, 0.6]}
    print(f"Normal trust: {eng.infer_cell_trust(normal, adjacency)['gNB-01']:.4f} (> 0.60)")
    print(f"FDI trust   : {eng.infer_cell_trust(fdi, adjacency)['gNB-01']:.4f} (< 0.40)")


if __name__ == "__main__":
    main()

from __future__ import annotations

import argparse
import pathlib
import sys
import time
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from common.interfaces import LinkTelemetry
from controller.aicop_bridge import fit_binary_mlp_adam
from controller.anomaly_engine import GraphSAGEFallback
from emulator.network_emulator import NetworkEmulator

LINKS = ["A-GW", "GW-LEO1", "GW-LEO2", "LEO1-B", "LEO2-B"]
NORMAL_PROFILES = ["normal"]
ATTACK_PROFILES = ["medium", "severe", "failed"]
MODELS_DIR = pathlib.Path("models")
RESULTS_DIR = pathlib.Path("results")


def _window_features(emu: NetworkEmulator, link: str = "GW-LEO1") -> list[float]:
    hist = []
    for _ in range(5):
        emu.tick(100)
        hist.append(emu.sample(link))
    return GraphSAGEFallback._featurise(hist).tolist()


def generate_samples(
    n_samples: int, seed: int = 42, offset: int = 0
) -> tuple[np.ndarray, np.ndarray]:
    """Generate block-separated emulator trajectories (using observable IPDV jitter)."""
    X, y = [], []
    # Prime emulator warm-up ticks before recording windows so IPDV jitter stabilizes
    for i in range(n_samples // 2):
        emu = NetworkEmulator(LINKS, seed=seed + offset + i, ramp_steps=0)
        for _ in range(3):
            emu.tick(100)
            emu.sample("GW-LEO1")
        X.append(_window_features(emu))
        y.append(0)
    for i in range(n_samples // 2):
        emu = NetworkEmulator(LINKS, seed=seed + offset + 10000 + i, ramp_steps=0)
        prof = ATTACK_PROFILES[i % len(ATTACK_PROFILES)]
        emu.set_profile_instant("GW-LEO1", prof)
        for _ in range(3):
            emu.tick(100)
            emu.sample("GW-LEO1")
        X.append(_window_features(emu))
        y.append(1)
    idx = np.random.default_rng(seed + offset).permutation(len(X))
    return np.array(X, dtype=np.float32)[idx], np.array(y, dtype=np.float32)[idx]


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def relu(x):
    return np.maximum(0, x)


def train(
    X_train: np.ndarray,
    y_train: np.ndarray,
    hidden: int = 16,
    epochs: int = 200,
    lr: float = 0.05,
    seed: int = 42,
) -> dict:
    """Train 5-feature fallback link-anomaly MLP using vectorized Adam."""
    return fit_binary_mlp_adam(
        X_train, y_train, hidden=hidden, epochs=epochs, lr=lr, seed=seed
    )


def evaluate(
    weights: dict, X: np.ndarray, y: np.ndarray, threshold: float = 0.5
) -> dict:
    h1 = relu(weights["w1"] @ X.T + weights["b1"][:, None])
    logits = weights["w2"] @ h1 + weights["b2"]
    preds = (sigmoid(logits) >= threshold).astype(int)
    tp = int(np.sum((preds == 1) & (y == 1)))
    fp = int(np.sum((preds == 1) & (y == 0)))
    fn = int(np.sum((preds == 0) & (y == 1)))
    tn = int(np.sum((preds == 0) & (y == 0)))
    precision = tp / (tp + fp + 1e-9)
    recall = tp / (tp + fn + 1e-9)
    f1 = 2 * precision * recall / (precision + recall + 1e-9)
    fpr = fp / (fp + tn + 1e-9)
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "fpr": round(fpr, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    }


def main():
    ap = argparse.ArgumentParser(description="Train link-MLP fallback detector")
    ap.add_argument("--samples", type=int, default=2000)
    ap.add_argument("--epochs", type=int, default=200)
    ap.add_argument("--hidden", type=int, default=16)
    ap.add_argument("--lr", type=float, default=0.05)
    a = ap.parse_args()
    MODELS_DIR.mkdir(exist_ok=True)
    RESULTS_DIR.mkdir(exist_ok=True)

    print(f"Generating {a.samples} synthetic samples (disjoint train/test seeds)...")
    t0 = time.perf_counter()
    n_train = int(0.8 * a.samples)
    n_test = a.samples - n_train
    X_train, y_train = generate_samples(n_train, seed=42, offset=0)
    X_test, y_test = generate_samples(n_test, seed=42, offset=50000)
    weights = train(X_train, y_train, hidden=a.hidden, epochs=a.epochs, lr=a.lr)
    train_ms = (time.perf_counter() - t0) * 1000.0
    weights_path = MODELS_DIR / "graphsage_fallback.npz"
    np.savez(weights_path, **weights)
    print(f"Trained in {train_ms:.2f} ms | Weights saved -> {weights_path}")

    train_m = evaluate(weights, X_train, y_train)
    test_m = evaluate(weights, X_test, y_test)
    print(f"Train | P={train_m['precision']:.3f} R={train_m['recall']:.3f} F1={train_m['f1']:.3f}")
    print(f"Test  | P={test_m['precision']:.3f} R={test_m['recall']:.3f} F1={test_m['f1']:.3f}")

    det = GraphSAGEFallback(str(weights_path))
    dummy_norm = [LinkTelemetry("GW-LEO1", i * 100, 20, 2, 0.01, 50, 0.15) for i in range(5)]
    dummy_atk = [LinkTelemetry("GW-LEO1", i * 100, 170, 45, 0.42, 8, 0.9) for i in range(5)]
    print(f"Sanity normal: {det.score(dummy_norm):.3f} (< 0.3)")
    print(f"Sanity attack: {det.score(dummy_atk):.3f} (> 0.5)")


if __name__ == "__main__":
    main()

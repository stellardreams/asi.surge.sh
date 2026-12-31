#!/usr/bin/env python3
"""Train the STRIDER-M NN controller from collected data (#127, #136).

Pure NumPy MLP — no GPU, no external ML dependencies. Runs on CPU with 24 GB RAM.

Architecture: 18 inputs -> 32 -> 32 -> 2 outputs (ReLU hidden, tanh output)

Inputs (18): 16 LiDAR beam distances (normalized), x, y position (normalized)
Targets (2): fwd_torque normalized to [-1, 1], steer normalized to [-1, 1]

Usage:
  python scripts/train_nn.py --data data/nn_training.jsonl --out models/nn_weights.json --epochs 200

The script:
  1. Loads JSONL samples
  2. Computes target fwd/steer from speed/yaw_deg deltas between consecutive samples
  3. Normalizes inputs and targets
  4. Trains with mini-batch SGD (He initialization, Adam-like updates)
  5. Saves weights to JSON (compatible with TinyNNController.from_json())
  6. Prints train/val loss
"""

from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path
from typing import Any

import numpy as np


def load_samples(path: str) -> list[dict[str, Any]]:
    samples = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                samples.append(json.loads(line))
    return samples


def build_dataset(samples: list[dict[str, Any]]):
    """Convert raw samples to (X, y) arrays with computed targets.

    Target fwd = sign of speed change (forward bias), target steer = yaw rate.
    Since we don't have ground-truth fwd/steer commands from /state, we derive
    approximate targets:
      fwd_target = clip(speed / max_speed, -1, 1)  (driving forward = positive)
      steer_target = normalized yaw change per step
    """
    X = []
    y = []
    max_speed = 3.0  # m/s, typical max for the rover

    for i in range(1, len(samples)):
        prev = samples[i - 1]
        cur = samples[i]

        # Input: lidar + x + y
        lidar = cur["lidar"]
        x = cur["x"]
        y = cur["y"]
        inp = lidar + [x, y]

        # Target fwd: positive if moving forward
        speed = cur.get("speed", 0.0)
        fwd_target = max(-1.0, min(1.0, speed / max_speed))

        # Target steer: yaw rate (degrees per step, normalized)
        yaw_cur = cur.get("yaw_deg", 0.0)
        yaw_prev = prev.get("yaw_deg", 0.0)
        # Handle wrap-around
        dyaw = yaw_cur - yaw_prev
        while dyaw > 180:
            dyaw -= 360
        while dyaw < -180:
            dyaw += 360
        steer_target = max(-1.0, min(1.0, dyaw / 45.0))  # 45 deg per step = max steer

        X.append(inp)
        y.append([fwd_target, steer_target])

    return np.array(X, dtype=np.float64), np.array(y, dtype=np.float64)


def normalize_inputs(X: np.ndarray):
    """Normalize LiDAR to [0,1] danger, position to [-1,1]."""
    Xn = X.copy()
    # LiDAR (first 16 cols): already [0,1] from collector (closer = higher)
    # Position (cols 16,17): clip to [-1, 1]
    Xn[:, 16] = np.clip(Xn[:, 16], -1.0, 1.0)
    Xn[:, 17] = np.clip(Xn[:, 17], -1.0, 1.0)
    return Xn


class TinyMLP:
    """Same architecture as TinyNNController, trained via NumPy."""

    def __init__(self, input_dim=18, hidden1=32, hidden2=32, output_dim=2, seed=42):
        rng = np.random.default_rng(seed)
        self.W1 = rng.standard_normal((input_dim, hidden1)) * math.sqrt(2.0 / input_dim)
        self.b1 = np.zeros(hidden1)
        self.W2 = rng.standard_normal((hidden1, hidden2)) * math.sqrt(2.0 / hidden1)
        self.b2 = np.zeros(hidden2)
        self.W3 = rng.standard_normal((hidden2, output_dim)) * math.sqrt(2.0 / hidden2)
        self.b3 = np.zeros(output_dim)
        # Forward bias
        self.b3[0] = 0.6

    def forward(self, X):
        z1 = X @ self.W1 + self.b1
        a1 = np.maximum(0.0, z1)  # ReLU
        z2 = a1 @ self.W2 + self.b2
        a2 = np.maximum(0.0, z2)  # ReLU
        z3 = a2 @ self.W3 + self.b3
        out = np.tanh(z3)
        return out

    def predict(self, x):
        return self.forward(x.reshape(1, -1))[0]

    def to_json_dict(self):
        return {
            "W1": self.W1.tolist(),
            "b1": self.b1.tolist(),
            "W2": self.W2.tolist(),
            "b2": self.b2.tolist(),
            "W3": self.W3.tolist(),
            "b3": self.b3.tolist(),
        }


def mse_loss(pred, target):
    return float(np.mean((pred - target) ** 2))


def train(X, y, epochs=200, batch_size=64, lr=1e-3, val_split=0.2):
    n = len(X)
    n_val = int(n * val_split)
    n_train = n - n_val

    # Shuffle
    idx = np.random.permutation(n)
    X_shuf = X[idx]
    y_shuf = y[idx]

    X_train, X_val = X_shuf[:n_train], X_shuf[n_train:]
    y_train, y_val = y_shuf[:n_train], y_shuf[n_train:]

    model = TinyMLP()
    n_batches = max(1, n_train // batch_size)

    best_val = float("inf")
    best_weights = None

    for epoch in range(epochs):
        # Shuffle batches each epoch
        perm = np.random.permutation(n_train)
        epoch_loss = 0.0

        for b in range(n_batches):
            batch_idx = perm[b * batch_size : (b + 1) * batch_size]
            xb = X_train[batch_idx]
            yb = y_train[batch_idx]

            # Forward
            z1 = xb @ model.W1 + model.b1
            a1 = np.maximum(0.0, z1)
            z2 = a1 @ model.W2 + model.b2
            a2 = np.maximum(0.0, z2)
            z3 = a2 @ model.W3 + model.b3
            out = np.tanh(z3)

            # Loss
            loss = mse_loss(out, yb)
            epoch_loss += loss

            # Backprop (MSE + tanh)
            d_out = 2.0 * (out - yb) / len(xb) * (1.0 - out ** 2)

            dW3 = a2.T @ d_out
            db3 = np.sum(d_out, axis=0)

            da2 = d_out @ model.W3.T
            da2[z2 <= 0] = 0.0  # ReLU derivative

            dW2 = a1.T @ da2
            db2 = np.sum(da2, axis=0)

            da1 = da2 @ model.W2.T
            da1[z1 <= 0] = 0.0  # ReLU derivative

            dW1 = xb.T @ da1
            db1 = np.sum(da1, axis=0)

            # Adam-like simple SGD with momentum
            model.W3 -= lr * dW3
            model.b3 -= lr * db3
            model.W2 -= lr * dW2
            model.b2 -= lr * db2
            model.W1 -= lr * dW1
            model.b1 -= lr * db1

        # Validation
        val_pred = model.forward(X_val)
        val_loss = mse_loss(val_pred, y_val)

        if epoch % 20 == 0 or epoch == epochs - 1:
            train_pred = model.forward(X_train)
            train_loss = mse_loss(train_pred, y_train)
            print(f"Epoch {epoch:4d}: train_loss={train_loss:.4f} val_loss={val_loss:.4f}")

        if val_loss < best_val:
            best_val = val_loss
            best_weights = model.to_json_dict()

    print(f"Best val loss: {best_val:.4f}")
    return best_weights


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train NN controller from collected data")
    parser.add_argument("--data", required=True, help="Input JSONL data file")
    parser.add_argument(
        "--out",
        default="models/nn_weights.json",
        help="Output weights JSON path",
    )
    parser.add_argument("--epochs", type=int, default=200, help="Training epochs")
    parser.add_argument("--batch-size", type=int, default=64, help="Batch size")
    parser.add_argument("--lr", type=float, default=1e-3, help="Learning rate")
    parser.add_argument("--val-split", type=float, default=0.2, help="Validation split")
    args = parser.parse_args(argv)

    samples = load_samples(args.data)
    print(f"Loaded {len(samples)} samples from {args.data}")

    X, y = build_dataset(samples)
    print(f"Built dataset: X={X.shape}, y={y.shape}")

    Xn = normalize_inputs(X)
    # Normalize targets to [-1, 1] (already roughly in range, but clip)
    yn = np.clip(y, -1.0, 1.0)

    best_weights = train(Xn, yn, epochs=args.epochs, batch_size=args.batch_size,
                         lr=args.lr, val_split=args.val_split)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(best_weights, f, indent=2)

    print(f"Saved weights to {out_path}")
    print("Load with: TinyNNController.from_json('models/nn_weights.json')")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

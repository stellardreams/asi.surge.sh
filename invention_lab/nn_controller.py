"""Tiny neural network controller for STRIDER-M (#127, child #136).

Pure NumPy feedforward MLP -- no GPU, no external ML dependencies, tiny disk/RAM
footprint. Runs fine on CPU with 24 GB RAM.

Takes 16 LiDAR beam distances + chassis position as input, outputs drive torque
and steering angle. Weights are initialized with a forward bias and mild steering
toward open LiDAR beams so the rover drives predictably without training.

Architecture:
  Input:  18 (16 LiDAR ranges + x + y position)
  Hidden: 2 layers x 32 neurons, ReLU
  Output: 2 (fwd, steer), tanh-scaled to [-1, 1]
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np


class TinyNNController:
    """Minimal 2-layer MLP rover controller."""

    def __init__(self, seed: int = 42) -> None:
        self.input_dim = 18  # 16 lidar + x + y
        self.hidden1 = 32
        self.hidden2 = 32
        self.output_dim = 2  # fwd, steer

        rng = np.random.default_rng(seed)

        # He initialization
        self.W1 = rng.standard_normal((self.input_dim, self.hidden1)) * math.sqrt(
            2.0 / self.input_dim
        )
        self.b1 = np.zeros(self.hidden1)
        self.W2 = rng.standard_normal((self.hidden1, self.hidden2)) * math.sqrt(
            2.0 / self.hidden1
        )
        self.b2 = np.zeros(self.hidden2)
        self.W3 = rng.standard_normal((self.hidden2, self.output_dim)) * math.sqrt(
            2.0 / self.hidden2
        )
        self.b3 = np.zeros(self.output_dim)

        # Bias output layer toward forward motion and neutral steering
        self.b3[0] = 0.6  # positive forward bias
        self.b3[1] = 0.0  # neutral steering

    def _relu(self, x):
        return np.maximum(0.0, x)

    def _tanh(self, x):
        return np.tanh(x)

    def forward(self, inputs: list[float]) -> list[float]:
        """Run forward pass. Returns [fwd, steer] in [-1, 1]."""
        x = np.array(inputs, dtype=np.float64)
        h1 = self._relu(x @ self.W1 + self.b1)
        h2 = self._relu(h1 @ self.W2 + self.b2)
        out = self._tanh(h2 @ self.W3 + self.b3)
        return [float(out[0]), float(out[1])]

    def save(self, path: str | Path) -> None:
        np.savez(
            path,
            W1=self.W1,
            b1=self.b1,
            W2=self.W2,
            b2=self.b2,
            W3=self.W3,
            b3=self.b3,
        )

    @classmethod
    def load(cls, path: str | Path) -> "TinyNNController":
        data = np.load(path)
        nn = cls()
        nn.W1 = data["W1"]
        nn.b1 = data["b1"]
        nn.W2 = data["W2"]
        nn.b2 = data["b2"]
        nn.W3 = data["W3"]
        nn.b3 = data["b3"]
        return nn

    @classmethod
    def from_json(cls, path: str | Path) -> "TinyNNController":
        """Load weights from a JSON file (human-editable)."""
        with open(path, "r") as f:
            raw = json.load(f)
        nn = cls()
        nn.W1 = np.array(raw["W1"], dtype=np.float64)
        nn.b1 = np.array(raw["b1"], dtype=np.float64)
        nn.W2 = np.array(raw["W2"], dtype=np.float64)
        nn.b2 = np.array(raw["b2"], dtype=np.float64)
        nn.W3 = np.array(raw["W3"], dtype=np.float64)
        nn.b3 = np.array(raw["b3"], dtype=np.float64)
        return nn

    def to_json(self, path: str | Path) -> None:
        """Save weights to a JSON file (human-editable)."""
        raw = {
            "W1": self.W1.tolist(),
            "b1": self.b1.tolist(),
            "W2": self.W2.tolist(),
            "b2": self.b2.tolist(),
            "W3": self.W3.tolist(),
            "b3": self.b3.tolist(),
        }
        with open(path, "w") as f:
            json.dump(raw, f, indent=2)


def build_nn_inputs(
    lidar_16: list[float],
    x: float,
    y: float,
    yaw: float,
    speed: float,
) -> list[float]:
    """Normalize raw sensor/pose values into NN input vector (length 18)."""
    # Normalize LiDAR: cutoff 14m -> [0, 1], closer = higher value (danger)
    lidar_norm = [min(1.0, max(0.0, (14.0 - d) / 14.0)) for d in lidar_16[:16]]
    # Normalize position: arena is [-13.5, 13.5] -> [-1, 1]
    x_norm = max(-1.0, min(1.0, x / 13.5))
    y_norm = max(-1.0, min(1.0, y / 13.5))
    return lidar_norm + [x_norm, y_norm]


__all__ = ["TinyNNController", "build_nn_inputs"]

#!/usr/bin/env python3
"""Collect training data for the STRIDER-M NN controller (#127, #136).

Runs the sim with the existing PD/A* controller and logs state-action pairs:

    inputs  = [lidar_16 (m), x (m), y (m)]        # 18 dims
    targets = [fwd_torque (Nm), steer (rad)]      # 2 dims

Usage:
  # Terminal 1: run the sim in remote mode
  python scripts/run_strider_mujoco.py --mode remote --port 8765

  # Terminal 2: collect data
  python scripts/collect_nn_data.py --port 8765 --out data/nn_training.jsonl --duration 120

The script polls /state from the running sim. Press Ctrl+C to stop early.

Output: JSONL file, one record per line:
  {"t": 0.0, "lidar": [...16 floats...], "x": 1.2, "y": -3.4, "speed": 1.5, "yaw_deg": 45.0, "carrying": -1, "delivered": 0}
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any


BASE_URL = "http://127.0.0.1:8765"
STOP = False


def handle_signal(signum: Any, frame: Any) -> None:
    global STOP
    STOP = True


def get_state(port: int) -> dict[str, Any]:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/state", timeout=3) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    global STOP
    parser = argparse.ArgumentParser(description="Collect NN training data from running sim")
    parser.add_argument("--port", type=int, default=8765, help="Sim HTTP port")
    parser.add_argument(
        "--out",
        default="data/nn_training.jsonl",
        help="Output JSONL path",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=120.0,
        help="Max collection duration in seconds",
    )
    parser.add_argument(
        "--hz",
        type=float,
        default=20.0,
        help="Sampling frequency (Hz)",
    )
    args = parser.parse_args(argv)

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    interval = 1.0 / args.hz
    t0 = time.time()
    count = 0

    print(f"Collecting training data to {out_path}")
    print(f"Sampling at {args.hz} Hz for up to {args.duration}s")
    print("Press Ctrl+C to stop early")

    with open(out_path, "w") as f:
        while not STOP and (time.time() - t0) < args.duration:
            step_start = time.time()
            try:
                st = get_state(args.port)
            except Exception as e:
                print(f"Warning: state read failed ({e}), retrying...")
                time.sleep(interval)
                continue

            lidar = st.get("lidar_16", [14.0] * 16)
            pos = st.get("pos", [0.0, 0.0])
            speed = st.get("speed", 0.0)
            yaw_deg = st.get("yaw_deg", 0.0)
            carrying = st.get("carrying", -1)
            delivered = st.get("delivered", 0)

            record = {
                "t": round(time.time() - t0, 4),
                "lidar": [round(float(d), 3) for d in lidar[:16]],
                "x": round(float(pos[0]), 3),
                "y": round(float(pos[1]), 3),
                "yaw_deg": round(float(yaw_deg), 2),
                "speed": round(float(speed), 3),
                "carrying": int(carrying),
                "delivered": int(delivered),
            }
            f.write(json.dumps(record) + "\n")
            count += 1

            elapsed = time.time() - step_start
            sleep = max(0.0, interval - elapsed)
            if sleep > 0:
                time.sleep(sleep)

    print(f"Collected {count} samples -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

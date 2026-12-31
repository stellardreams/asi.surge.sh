#!/usr/bin/env python3
"""Manual keyboard controller for STRIDER-M data collection.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
import urllib.error

DEFAULT_PORT = 8765
BASE_URL = "http://127.0.0.1:{port}/cmd"

def send_cmd(port: int, payload: dict) -> bool:
    try:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            BASE_URL.format(port=port),
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.status == 200
    except Exception as e:
        print(f"Send failed: {e}")
        return False

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manual keyboard drive for data collection")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Sim HTTP port")
    args = parser.parse_args(argv)

    print("=== STRIDER-M Manual Drive Controller ===")
    print("W = forward | S = reverse | A = left | D = right")
    print("SPACE = stop | G = gripper toggle | Q = quit")
    print("Hold keys for continuous drive. Release = coast.")
    print()

    try:
        from pynput import keyboard
        HAS_PYNPUT = True
    except ImportError:
        HAS_PYNPUT = False
        print("pynput not installed; using line-based input (type commands and Enter)")
        print("Commands: w, s, a, d, space, g, q")

    fwd = 0.0
    steer = 0.0
    gripper_open = False
    running = True

    if HAS_PYNPUT:
        keys_pressed = set()

        def on_press(key):
            nonlocal fwd, steer, gripper_open
            try:
                k = key.char.lower()
            except AttributeError:
                k = str(key)
            keys_pressed.add(k)

            if k in ("w", "s", "a", "d"):
                recompute(keys_pressed)
            elif k == "space":
                fwd = 0.0
                steer = 0.0
                send_cmd(args.port, {"fwd": 0.0, "steer": 0.0})
                print("STOP")
            elif k == "g":
                gripper_open = not gripper_open
                action = "gripper_open" if gripper_open else "gripper_close"
                send_cmd(args.port, {"action": action})
                print(f"Gripper: {chr(39)}OPEN{chr(39)} if gripper_open else {chr(39)}CLOSED{chr(39)}")
            elif k == "q":
                running_flag[0] = False

        def on_release(key):
            nonlocal fwd, steer
            try:
                k = key.char.lower()
            except AttributeError:
                k = str(key)
            keys_pressed.discard(k)
            if k in ("w", "s", "a", "d"):
                recompute(keys_pressed)

        def recompute(keys):
            nonlocal fwd, steer
            fwd = 0.0
            steer = 0.0
            if "w" in keys:
                fwd = 120.0
            if "s" in keys:
                fwd = -100.0
            if "a" in keys:
                steer = -0.4
            if "d" in keys:
                steer = 0.4
            if fwd != 0.0 or steer != 0.0:
                send_cmd(args.port, {"fwd": fwd, "steer": steer})

        running_flag = [True]

        listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        listener.start()

        try:
            while running_flag[0]:
                time.sleep(0.05)
        except KeyboardInterrupt:
            pass
        finally:
            listener.stop()
            send_cmd(args.port, {"fwd": 0.0, "steer": 0.0})
            print("\\nDrive controller stopped.")
    else:
        while True:
            try:
                cmd = input("> ").strip().lower()
            except EOFError:
                break
            if cmd == "q":
                break
            elif cmd == "w":
                send_cmd(args.port, {"fwd": 120.0, "steer": 0.0})
                print("forward")
            elif cmd == "s":
                send_cmd(args.port, {"fwd": -100.0, "steer": 0.0})
                print("reverse")
            elif cmd == "a":
                send_cmd(args.port, {"fwd": 0.0, "steer": -0.4})
                print("left")
            elif cmd == "d":
                send_cmd(args.port, {"fwd": 0.0, "steer": 0.4})
                print("right")
            elif cmd == " " or cmd == "space":
                send_cmd(args.port, {"fwd": 0.0, "steer": 0.0})
                print("stop")
            elif cmd == "g":
                gripper_open = not gripper_open
                action = "gripper_open" if gripper_open else "gripper_close"
                send_cmd(args.port, {"action": action})
                print(f"gripper: {action}")
            else:
                print("unknown command: w/s/a/d/space/g/q")

        send_cmd(args.port, {"fwd": 0.0, "steer": 0.0})
        print("Drive controller stopped.")

    return 0

if __name__ == "__main__":
    raise SystemExit(main())

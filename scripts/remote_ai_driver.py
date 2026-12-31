#!/usr/bin/env python3
"""Autonomous A* Remote AI Driver for STRIDER-M + CORA-M (#127, #119, #100).

Connects to `scripts/run_strider_mujoco.py --mode remote` over local HTTP,
plans collision-free A* routes around all boulders/wedges/pitfalls, and
delivers all 3 green cargo cubes from the Blue Source Box to the Gold
Destination Box.
"""

from __future__ import annotations

import heapq
import json
import math
import time
import urllib.request

BASE_URL = "http://127.0.0.1:8765"

HAZARD_ZONES: tuple[tuple[float, float, float], ...] = (
    (5.5, 7.5, 2.8),
    (-5.5, -7.5, 2.8),
    (4.5, -7.0, 2.4),
    (-2.0, 8.5, 2.4),
    (0.0, 2.0, 2.5),
    (-2.5, -4.5, 2.5),
    (8.0, 8.0, 2.5),
    (10.0, -1.0, 4.0),   # Source Box (blue cargo tray) footprint + clearance
    (-10.0, 5.5, 4.0),   # Destination Box (gold cargo tray) footprint + clearance
)


def plan_astar_path(
    start_xy: tuple[float, float],
    goal_xy: tuple[float, float],
    stuck_zones: list[tuple[float, float]],
    avoid_hazards: bool = True,
) -> list[tuple[float, float]]:
    res, bound = 0.5, 13.5
    to_cell = lambda x, y: (int(round(max(-bound, min(bound, x)) / res)), int(round(max(-bound, min(bound, y)) / res)))
    to_xy = lambda cx, cy: (cx * res, cy * res)
    start, goal = to_cell(*start_xy), to_cell(*goal_xy)
    cmin, cmax = int(-bound / res), int(bound / res)

    def blocked(cx: int, cy: int) -> bool:
        if cx < cmin or cx > cmax or cy < cmin or cy > cmax:
            return True
        if (cx, cy) in (start, goal):
            return False
        wx, wy = to_xy(cx, cy)
        if avoid_hazards:
            if any(math.hypot(wx - hx, wy - hy) < hr for hx, hy, hr in HAZARD_ZONES):
                return True
            if any(math.hypot(wx - sx, wy - sy) < 2.4 for sx, sy in stuck_zones):
                return True
        return False

    open_h: list[tuple[float, tuple[int, int]]] = [(0.0, start)]
    came: dict[tuple[int, int], tuple[int, int]] = {}
    g: dict[tuple[int, int], float] = {start: 0.0}
    nbrs = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1))
    while open_h:
        _, cur = heapq.heappop(open_h)
        if cur == goal:
            raw = []
            n = cur
            while n in came:
                raw.append(to_xy(*n))
                n = came[n]
            raw.reverse()
            path = raw[::3]
            if not path or path[-1] != goal_xy:
                path.append(goal_xy)
            return path
        for dx, dy in nbrs:
            nxt = (cur[0] + dx, cur[1] + dy)
            if blocked(*nxt):
                continue
            cand = g[cur] + (1.4142 if (dx and dy) else 1.0)
            if cand < g.get(nxt, 1e9):
                came[nxt] = cur
                g[nxt] = cand
                heapq.heappush(open_h, (cand + math.hypot(goal[0] - nxt[0], goal[1] - nxt[1]), nxt))
    return [goal_xy]


def get_state() -> dict:
    with urllib.request.urlopen(f"{BASE_URL}/state", timeout=3) as resp:
        return json.loads(resp.read().decode("utf-8"))


def send_cmd(payload: dict) -> dict:
    req = urllib.request.Request(
        f"{BASE_URL}/cmd",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=3) as resp:
        return json.loads(resp.read().decode("utf-8"))


def drive_to(target_key: str, action: str, stuck_zones: list[tuple[float, float]]) -> bool:
    st = get_state()
    x, y = st["pos"]
    tx, ty = st["beacons"][target_key]
    ang = math.atan2(-ty, -tx)
    goal = (tx + 2.1 * math.cos(ang), ty + 2.1 * math.sin(ang))
    path = plan_astar_path((x, y), goal, stuck_zones, avoid_hazards=True)
    print(f"=== {action.upper()} -> {target_key} | A* {len(path)} breadcrumbs ===")

    stall = 0
    for step in range(110):
        st = get_state()
        x, y = st["pos"]
        yaw = math.radians(st["yaw_deg"])
        tx, ty = st["beacons"][target_key]
        dist_target = math.hypot(tx - x, ty - y)
        if step % 10 == 0:
            print(
                f"  t={st['sim_t']:5.1f}s pos=({x:5.1f},{y:5.1f}) dist={dist_target:4.1f}m "
                f"carrying={st['carrying']} deliv={st['delivered']}/3"
            )
        if dist_target < 3.0:
            send_cmd({"action": "stop"})
            time.sleep(0.25)
            send_cmd({"action": action})
            print(f"  >>> {action.upper()} COMPLETE at dist={dist_target:.2f}m!")
            time.sleep(0.35)
            send_cmd({"fwd": -105.0, "steer": -0.35, "duration": 1.1})
            time.sleep(0.9)
            return True

        while len(path) > 1 and math.hypot(path[0][0] - x, path[0][1] - y) < 1.8:
            path.pop(0)
        btx, bty = path[0] if path else goal

        if st["speed"] < 0.12 and step > 2:
            stall += 1
        else:
            stall = 0
        if stall >= 4:
            stuck_zones.append((x, y))
            print(f"  [STALL] Learned ({x:.1f},{y:.1f}), reversing & re-planning A*...")
            send_cmd({"fwd": -120.0, "steer": 0.5, "duration": 1.5})
            time.sleep(1.1)
            st2 = get_state()
            path = plan_astar_path(tuple(st2["pos"]), goal, stuck_zones, avoid_hazards=True)
            stall = 0
            continue

        desired = math.atan2(bty - y, btx - x)
        err = math.atan2(math.sin(desired - yaw), math.cos(desired - yaw))
        steer = max(-0.5, min(0.5, err * 0.85))
        fwd = 120.0 if abs(err) < 1.1 else 55.0
        if st["speed"] > 3.0:
            fwd = 0.0
        send_cmd({"fwd": fwd, "steer": steer, "duration": 0.45})
        time.sleep(0.25)
    return False


def main() -> int:
    t0 = time.time()
    stuck_zones: list[tuple[float, float]] = []
    st = get_state()
    start_deliv = int(st.get("delivered", 0))
    print(f"Connected to STRIDER-M at {st['pos']} (already delivered: {start_deliv}/3)")

    for ci in range(start_deliv, 3):
        if int(get_state().get("carrying", -1)) < 0:
            drive_to(f"beacon_cargo_{ci}", "pickup", stuck_zones)
        if int(get_state().get("carrying", -1)) >= 0:
            drive_to("beacon_dest", "drop", stuck_zones)

    send_cmd({"action": "stop"})
    final = get_state()
    summary = {
        "delivered": final["delivered"],
        "target": 3,
        "elapsed_wall_s": round(time.time() - t0, 1),
        "learned_stuck_spots": len(stuck_zones),
        "mission_score": round(float(final["delivered"]) / 3.0, 4),
    }
    print("MISSION SUMMARY:", json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

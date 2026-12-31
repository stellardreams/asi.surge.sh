#!/usr/bin/env python3
"""Run a live 3D MuJoCo simulation or render an MP4 rollout of STRIDER-M (#100).

Usage:
  .venv/bin/python scripts/run_strider_mujoco.py --mode viewer --profile lunar_martian --variant lunar_0.16g
  .venv/bin/python scripts/run_strider_mujoco.py --mode video --out strider_m_rollout.mp4
"""

from __future__ import annotations

import argparse
import heapq
import json
import math
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import mujoco  # type: ignore[import-not-found]

from invention_lab.environments import load_environment
from invention_lab.mujoco_adapter import build_strider_mjcf
from invention_lab.nn_controller import TinyNNController, build_nn_inputs
from invention_lab.plugins import get_plugin

# Pick-and-Place Stations: Source Box (blue) -> Destination Box (gold) in 32m x 32m arena
SOURCE_APPROACH = (6.0, -1.0)
DEST_APPROACH = (-6.0, 5.5)
DEST_DROP_SPOTS = ((-9.8, 5.9, 0.35), (-10.2, 5.5, 0.35), (-9.8, 5.1, 0.35))

ARENA_WAYPOINTS: tuple[tuple[str, float, float], ...] = (
    ("Source Box (Pick Green Cargo)", SOURCE_APPROACH[0], SOURCE_APPROACH[1]),
    ("Destination Box (Drop Green Cargo)", DEST_APPROACH[0], DEST_APPROACH[1]),
)

# Tip-over hazards & pitfall craters (x, y, safe_radius_m) matching mujoco_adapter.py
HAZARD_ZONES: tuple[tuple[float, float, float], ...] = (
    (5.5, 7.5, 2.8),
    (-5.5, -7.5, 2.8),
    (4.5, -7.0, 2.4),
    (-2.0, 8.5, 2.4),
    (0.0, 2.0, 2.3),
    (-2.5, -4.5, 2.5),  # Pitfall Crater 1
    (8.0, 8.0, 2.5),    # Pitfall Crater 2
    (10.0, -1.0, 4.0),   # Source Box (blue cargo tray) footprint + clearance
    (-10.0, 5.5, 4.0),   # Destination Box (gold cargo tray) footprint + clearance
)


def plan_astar_path(
    start_xy: tuple[float, float],
    goal_xy: tuple[float, float],
    stuck_zones: list[tuple[float, float]],
    avoid_hazards: bool = True,
) -> list[tuple[float, float]]:
    """Compute a collision-free 2D A* path on a 0.5m occupancy grid inside [-10m, +10m]."""
    res = 0.5
    bound = 13.5

    def to_cell(x: float, y: float) -> tuple[int, int]:
        return (int(round(max(-bound, min(bound, x)) / res)), int(round(max(-bound, min(bound, y)) / res)))

    def to_xy(cx: int, cy: int) -> tuple[float, float]:
        return (cx * res, cy * res)

    start = to_cell(*start_xy)
    goal = to_cell(*goal_xy)
    cmin, cmax = int(-bound / res), int(bound / res)

    def is_blocked(cx: int, cy: int) -> bool:
        if cx < cmin or cx > cmax or cy < cmin or cy > cmax:
            return True
        if (cx, cy) == start or (cx, cy) == goal:
            return False
        wx, wy = to_xy(cx, cy)
        if avoid_hazards:
            for hx, hy, hrad in HAZARD_ZONES:
                if math.hypot(wx - hx, wy - hy) < hrad:
                    return True
            for sx, sy in stuck_zones:
                if math.hypot(wx - sx, wy - sy) < 2.4:
                    return True
        return False

    open_heap: list[tuple[float, tuple[int, int]]] = [(0.0, start)]
    came_from: dict[tuple[int, int], tuple[int, int]] = {}
    g_score: dict[tuple[int, int], float] = {start: 0.0}
    neighbors = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1))

    while open_heap:
        _, cur = heapq.heappop(open_heap)
        if cur == goal:
            raw: list[tuple[float, float]] = []
            node = cur
            while node in came_from:
                raw.append(to_xy(*node))
                node = came_from[node]
            raw.reverse()
            # Thin breadcrumbs to every 3rd cell (~1.5m) plus final goal
            path = raw[::3]
            if not path or path[-1] != goal_xy:
                path.append(goal_xy)
            return path

        for dx, dy in neighbors:
            nxt = (cur[0] + dx, cur[1] + dy)
            if is_blocked(*nxt):
                continue
            step = 1.4142 if (dx and dy) else 1.0
            tentative = g_score[cur] + step
            if tentative < g_score.get(nxt, 1e9):
                came_from[nxt] = cur
                g_score[nxt] = tentative
                h = math.hypot(goal[0] - nxt[0], goal[1] - nxt[1])
                heapq.heappush(open_heap, (tentative + h, nxt))

    return [goal_xy]


STOWED_CORA_POSE = (0.0, -0.35, -0.9, 0.3)


def _stowed_stop_ctrl(model: "mujoco.MjModel") -> list[float]:
    """Zero wheel drive/steer while holding CORA-M rock-solid in its stowed pose."""
    ctrls = []
    for i in range(model.nu):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, i) or ""
        if name == "cora_act_yaw":
            ctrls.append(STOWED_CORA_POSE[0])
        elif name == "cora_act_shoulder":
            ctrls.append(STOWED_CORA_POSE[1])
        elif name == "cora_act_elbow":
            ctrls.append(STOWED_CORA_POSE[2])
        elif name == "cora_act_wrist":
            ctrls.append(STOWED_CORA_POSE[3])
        else:
            ctrls.append(0.0)
    return ctrls


def receive_beacon_target(
    model: "mujoco.MjModel",
    data: "mujoco.MjData",
    carrying: int,
    next_cargo: int,
) -> tuple[str, float, float]:
    """Listen to live transponder beacons ('I am here') from green cargo or gold destination box."""
    if carrying < 0 and next_cargo < 3:
        sid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, f"beacon_cargo_{next_cargo}")
        if sid >= 0:
            bx, by = float(data.site_xpos[sid][0]), float(data.site_xpos[sid][1])
            # Approach 2.2m toward arena center from the beacon so STRIDER-M stops right beside the tray
            ang = math.atan2(-by, -bx)
            return (
                f"BEACON cargo_{next_cargo} ('I am here' @ {bx:.1f},{by:.1f})",
                bx + 2.2 * math.cos(ang),
                by + 2.2 * math.sin(ang),
            )
    sid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, "beacon_dest")
    if sid >= 0:
        bx, by = float(data.site_xpos[sid][0]), float(data.site_xpos[sid][1])
        ang = math.atan2(-by, -bx)
        return (
            f"BEACON dest_box ('Drop here' @ {bx:.1f},{by:.1f})",
            bx + 2.2 * math.cos(ang),
            by + 2.2 * math.sin(ang),
        )
    return ARENA_WAYPOINTS[0]


def _chassis_pose(model: "mujoco.MjModel", data: "mujoco.MjData") -> tuple[float, float, float, float, float, float, float]:
    """Return (x, y, yaw, vx, vy, wz, qw) for the `chassis_free` joint (never cargo_0!)."""
    j_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, "chassis_free")
    qadr = model.jnt_qposadr[j_id]
    vadr = model.jnt_dofadr[j_id]
    x, y = float(data.qpos[qadr]), float(data.qpos[qadr + 1])
    qw, qx, qy, qz = (
        float(data.qpos[qadr + 3]),
        float(data.qpos[qadr + 4]),
        float(data.qpos[qadr + 5]),
        float(data.qpos[qadr + 6]),
    )
    yaw = math.atan2(2.0 * (qw * qz + qx * qy), 1.0 - 2.0 * (qy * qy + qz * qz))
    vx, vy, wz = float(data.qvel[vadr]), float(data.qvel[vadr + 1]), float(data.qvel[vadr + 5])
    return x, y, yaw, vx, vy, wz, qw


def _compute_skid_steer_ctrl(
    model: "mujoco.MjModel",
    data: "mujoco.MjData",
    wp_idx: int,
    base_torque: float,
    ctrl_state: dict[str, object],
    sim_t: float,
    avoid_hazards: bool = True,
) -> tuple[list[float], int]:
    """Scan-first 4-corner steering controller with 360° LiDAR and onboard stuck-spot memory."""
    x, y, yaw, vx, vy, wz, _ = _chassis_pose(model, data)
    speed = math.hypot(vx, vy)

    if int(ctrl_state["delivered"]) >= 3 and sim_t >= float(ctrl_state["cora_until"]):
        if not ctrl_state.get("done_logged"):
            print(f"[t={sim_t:.1f}s] MISSION COMPLETE: All 3/3 green cargo delivered to Gold Destination Box!")
            ctrl_state["done_logged"] = True
        return _stowed_stop_ctrl(model), wp_idx

    # Phase 1: RECEIVE LIVE BEACON ("I am here"), SCAN 360° LiDAR & PLAN A* PATH
    scan_until = float(ctrl_state["scan_until"])
    carrying = int(ctrl_state["carrying"])
    next_cargo = int(ctrl_state["next_cargo"])
    wp_name, tx, ty = receive_beacon_target(model, data, carrying, next_cargo)

    if sim_t < scan_until:
        if not ctrl_state["scan_logged"] and len(data.sensordata) >= 16:
            valid = [float(d) for d in data.sensordata[:16] if float(d) > 0.0]
            nearest = min(valid) if valid else 14.0
            path = plan_astar_path((x, y), (tx, ty), ctrl_state["stuck_zones"], avoid_hazards=avoid_hazards)
            ctrl_state["path"] = path
            print(
                f"[t={sim_t:.1f}s] BEACON RX -> {wp_name} | A* {len(path)} waypoints "
                f"(nearest LiDAR={nearest:.2f}m)"
            )
            ctrl_state["scan_logged"] = True
        return _stowed_stop_ctrl(model), wp_idx

    # Phase 2: CORA-M ARM PICKUP / DROP-OFF at Source or Destination Box
    cora_until = float(ctrl_state["cora_until"])
    carrying = int(ctrl_state["carrying"])
    cora_pose = (0.0, -0.35, -0.9, 0.3)  # Stowed travel pose
    if sim_t < cora_until:
        phase = (cora_until - sim_t) * 2.2
        cora_pose = (0.35 * math.sin(phase), 0.75, 0.65, 0.55)
        ctrls = []
        for i in range(model.nu):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, i) or ""
            if name == "cora_act_yaw":
                ctrls.append(cora_pose[0])
            elif name == "cora_act_shoulder":
                ctrls.append(cora_pose[1])
            elif name == "cora_act_elbow":
                ctrls.append(cora_pose[2])
            elif name == "cora_act_wrist":
                ctrls.append(cora_pose[3])
            else:
                ctrls.append(0.0)
        return ctrls, wp_idx

    if math.hypot(tx - x, ty - y) < 2.2:
        if carrying < 0 and next_cargo < 3:
            ctrl_state["carrying"] = next_cargo
            ctrl_state["next_cargo"] = next_cargo + 1
            print(f"[t={sim_t:.1f}s] PICKUP: CORA-M grasped green cargo #{next_cargo} from Source Box!")
            wp_idx = 1
        elif carrying >= 0:
            drop_x, drop_y, drop_z = DEST_DROP_SPOTS[carrying % len(DEST_DROP_SPOTS)]
            j_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, f"cargo_{carrying}_j")
            if j_id >= 0:
                qadr = model.jnt_qposadr[j_id]
                vadr = model.jnt_dofadr[j_id]
                data.qpos[qadr : qadr + 3] = [drop_x, drop_y, drop_z]
                data.qpos[qadr + 3 : qadr + 7] = [1.0, 0.0, 0.0, 0.0]
                data.qvel[vadr : vadr + 6] = 0.0
            delivered = int(ctrl_state["delivered"]) + 1
            ctrl_state["delivered"] = delivered
            print(f"[t={sim_t:.1f}s] DELIVERED: CORA-M placed green cargo #{carrying} into Destination Box ({delivered}/3)!")
            ctrl_state["carrying"] = -1
            wp_idx = 0
        ctrl_state["cora_until"] = sim_t + 1.2
        ctrl_state["scan_until"] = sim_t + 1.25
        ctrl_state["scan_logged"] = False
        return _stowed_stop_ctrl(model), wp_idx

    # Detect stall or fence proximity -> learn stuck spot, reverse, then re-scan
    near_fence = abs(x) > 13.8 or abs(y) > 13.8
    stall_start = float(ctrl_state["stall_start"])
    recover_until = float(ctrl_state["recover_until"])
    if speed < 0.10 and sim_t > scan_until + 1.0 and sim_t > recover_until:
        if stall_start < 0:
            ctrl_state["stall_start"] = sim_t
        elif sim_t - stall_start > 1.2:
            stuck_zones = ctrl_state["stuck_zones"]
            if not any(math.hypot(x - sx, y - sy) < 1.5 for sx, sy in stuck_zones):
                stuck_zones.append((x, y))
                print(f"[t={sim_t:.1f}s] MEMORY: Learned stuck spot at ({x:.1f}, {y:.1f}) — will avoid!")
            ctrl_state["recover_until"] = sim_t + 2.5
            ctrl_state["scan_until"] = sim_t + 3.5
            ctrl_state["scan_logged"] = False
            ctrl_state["stall_start"] = -1.0
    else:
        ctrl_state["stall_start"] = -1.0

    if near_fence and sim_t > float(ctrl_state["recover_until"]):
        ctrl_state["recover_until"] = sim_t + 2.0

    if sim_t < float(ctrl_state["recover_until"]):
        to_center = math.atan2(-y, -x)
        err_c = math.atan2(math.sin(to_center - yaw), math.cos(to_center - yaw))
        turn_dir = 1.0 if err_c >= 0 else -1.0
        fwd = -0.75 * base_torque
        diff = 1.35 * base_torque * turn_dir
    else:
        # Follow A* collision-free breadcrumbs (pop each breadcrumb within 1.4m)
        path: list[tuple[float, float]] = ctrl_state["path"]
        while len(path) > 1 and math.hypot(path[0][0] - x, path[0][1] - y) < 1.4:
            path.pop(0)
        btx, bty = path[0] if path else (tx, ty)

        fx, fy = btx - x, bty - y
        norm = max(1e-6, math.hypot(fx, fy))
        fx, fy = fx / norm, fy / norm
        if abs(x) > 9.0:
            fx -= math.copysign(3.0 * (abs(x) - 9.0), x)
        if abs(y) > 9.0:
            fy -= math.copysign(3.0 * (abs(y) - 9.0), y)

        # Live 360° 16-beam LiDAR close-range safety nudge (engaged continuously while driving)
        if avoid_hazards and len(data.sensordata) >= 16:
            for bi in range(16):
                d = float(data.sensordata[bi])
                if 0.0 < d < 2.8:
                    world_ang = yaw + (2.0 * math.pi * bi) / 16
                    push = 1.5 * (3.5 - d) / 3.5
                    fx -= math.cos(world_ang) * push
                    fy -= math.sin(world_ang) * push

        # Live beacon + LiDAR telemetry heartbeat every 1.5s
        last_hb = float(ctrl_state.get("last_hb", -2.0))
        if sim_t - last_hb >= 1.5:
            valid = [float(d) for d in data.sensordata[:16] if float(d) > 0.0] if len(data.sensordata) >= 16 else []
            nearest = min(valid) if valid else 14.0
            dist_goal = math.hypot(tx - x, ty - y)
            print(
                f"[t={sim_t:5.1f}s] BEACON↔STRIDER: {wp_name} (dist={dist_goal:.1f}m) | "
                f"LiDAR min={nearest:.2f}m | v={speed:.2f}m/s | delivered={ctrl_state['delivered']}/3"
            )
            ctrl_state["last_hb"] = sim_t

        desired_yaw = math.atan2(fy, fx)
        err = math.atan2(math.sin(desired_yaw - yaw), math.cos(desired_yaw - yaw))
        # PD steering with yaw-rate damping (-0.9 * wz) to prevent low-gravity spinning
        turn = max(-1.0, min(1.0, 1.1 * err - 0.9 * wz))

        if abs(err) > 1.2:
            fwd = 0.0
        elif speed > 2.6:
            fwd = 0.0
        else:
            fwd = base_torque * max(0.40, 1.0 - 0.55 * abs(turn))
        diff = base_torque * 0.9 * turn

    steer_angle = max(-0.52, min(0.52, (diff / max(1.0, base_torque)) * 0.45))
    ctrls = []
    for i in range(model.nu):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, i) or ""
        if name == "cora_act_yaw":
            ctrls.append(cora_pose[0])
        elif name == "cora_act_shoulder":
            ctrls.append(cora_pose[1])
        elif name == "cora_act_elbow":
            ctrls.append(cora_pose[2])
        elif name == "cora_act_wrist":
            ctrls.append(cora_pose[3])
        elif name == "cora_act_gripper":
            ctrls.append(-0.035 if carrying >= 0 else 0.035)
        elif name.startswith("steer_f_"):
            ctrls.append(steer_angle)
        elif name.startswith("steer_r_"):
            ctrls.append(-steer_angle)
        elif name.endswith("_l"):
            ctrls.append(fwd - 0.35 * diff)
        else:
            ctrls.append(fwd + 0.35 * diff)
    return ctrls, wp_idx


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run STRIDER-M (#100) in 3D MuJoCo")
    parser.add_argument("--mode", choices=("viewer", "remote", "video"), default="viewer")
    parser.add_argument("--port", type=int, default=8765, help="Local HTTP port for --mode remote")
    parser.add_argument(
        "--profile",
        choices=("arctic_permafrost", "equatorial_arid", "lunar_martian"),
        default="lunar_martian",
    )
    parser.add_argument("--variant", default=None, help="e.g. lunar_0.16g or martian_0.38g")
    parser.add_argument("--duration", type=float, default=6.0, help="Simulation duration in seconds")
    parser.add_argument("--drive-torque", type=float, default=110.0, help="Wheel drive torque (N*m)")
    parser.add_argument("--no-hazard-avoid", action="store_true", help="Disable hazard avoidance to test tip-over")
    parser.add_argument("--out", default="strider_m_rollout.mp4", help="Output MP4 path for --mode video")
    parser.add_argument("--nn", action="store_true", help="Use neural network controller instead of PD/A*")
    args = parser.parse_args(argv)

    env = load_environment(args.profile, variant=args.variant)
    plugin = get_plugin("strider-m-100")
    genome = plugin.baseline_genome(profile_id=args.profile, body_preset=env["body_preset"])
    xml_str = build_strider_mjcf(genome, env)

    model = mujoco.MjModel.from_xml_string(xml_str)
    data = mujoco.MjData(model)

    if args.mode == "remote":
        from mujoco import viewer as mj_viewer  # type: ignore[import-not-found]

        remote_lock = threading.Lock()
        remote_cmd: dict[str, object] = {
            "fwd": 0.0,
            "steer": 0.0,
            "until": 0.0,
            "action": None,
            "carrying": -1,
            "delivered": 0,
        }
        nn_ctrl = TinyNNController() if args.nn else None
        latest_state: dict[str, object] = {"status": "starting"}

        class RemoteHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *a: object) -> None:
                return

            def do_GET(self) -> None:
                if self.path == "/state":
                    with remote_lock:
                        body = json.dumps(latest_state).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self) -> None:
                if self.path == "/cmd":
                    length = int(self.headers.get("Content-Length", "0"))
                    payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                    with remote_lock:
                        if payload.get("action") == "stop":
                            remote_cmd["fwd"] = 0.0
                            remote_cmd["steer"] = 0.0
                            remote_cmd["until"] = 0.0
                            remote_cmd["action"] = None
                        elif payload.get("action") in ("gripper_open", "gripper_close"):
                            remote_cmd["action"] = payload["action"]
                            remote_cmd["until"] = float(latest_state.get("sim_t", 0.0)) + 0.5
                        else:
                            if "fwd" in payload:
                                remote_cmd["fwd"] = float(payload["fwd"])
                            if "steer" in payload:
                                remote_cmd["steer"] = max(-0.52, min(0.52, float(payload["steer"])))
                            if "duration" in payload:
                                remote_cmd["until"] = float(latest_state.get("sim_t", 0.0)) + float(payload["duration"])
                            if "action" in payload:
                                remote_cmd["action"] = str(payload["action"])
                        resp = json.dumps({"ok": True, "cmd": remote_cmd}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(resp)
                else:
                    self.send_response(404)
                    self.end_headers()

        server = ThreadingHTTPServer(("127.0.0.1", args.port), RemoteHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"Remote AI bridge listening on http://127.0.0.1:{args.port} (GET /state, POST /cmd)")

        with mj_viewer.launch_passive(model, data) as viewer:
            viewer.cam.type = mujoco.mjtCamera.mjCAMERA_TRACKING
            viewer.cam.trackbodyid = model.body("chassis").id
            viewer.cam.distance = 8.5
            viewer.cam.elevation = -26.0
            viewer.cam.azimuth = 135.0
            step_count = 0
            while viewer.is_running():
                step_start = time.time()
                sim_t = float(data.time)
                with remote_lock:
                    active = sim_t < float(remote_cmd["until"])
                    fwd = float(remote_cmd["fwd"]) if active else 0.0
                    steer = float(remote_cmd["steer"]) if active else 0.0
                    action = remote_cmd["action"]
                    carrying = int(remote_cmd["carrying"])
                    if action == "pickup" and carrying < 0:
                        cx, cy, *_ = _chassis_pose(model, data)
                        best_c, best_d = -1, 4.0
                        for ci in range(3):
                            sid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, f"beacon_cargo_{ci}")
                            if sid >= 0:
                                d = math.hypot(
                                    float(data.site_xpos[sid][0]) - cx,
                                    float(data.site_xpos[sid][1]) - cy,
                                )
                                if d < best_d:
                                    best_c, best_d = ci, d
                        if best_c >= 0:
                            remote_cmd["carrying"] = best_c
                            print(f"[REMOTE] CORA-M picked up cargo_{best_c}!")
                        remote_cmd["action"] = None
                    elif action == "drop" and carrying >= 0:
                        drop_x, drop_y, drop_z = DEST_DROP_SPOTS[carrying % len(DEST_DROP_SPOTS)]
                        j_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, f"cargo_{carrying}_j")
                        if j_id >= 0:
                            qadr, vadr = model.jnt_qposadr[j_id], model.jnt_dofadr[j_id]
                            data.qpos[qadr : qadr + 3] = [drop_x, drop_y, drop_z]
                            data.qpos[qadr + 3 : qadr + 7] = [1.0, 0.0, 0.0, 0.0]
                            data.qvel[vadr : vadr + 6] = 0.0
                        remote_cmd["delivered"] = int(remote_cmd["delivered"]) + 1
                        remote_cmd["carrying"] = -1
                        print(f"[REMOTE] CORA-M dropped cargo_{carrying} ({remote_cmd['delivered']}/3)!")
                        remote_cmd["action"] = None
                    carrying = int(remote_cmd["carrying"])

                    # Explicit gripper open/close commands
                    action = remote_cmd["action"]
                    if action == "gripper_open":
                        remote_cmd["gripper_open"] = True
                        remote_cmd["action"] = None
                    elif action == "gripper_close":
                        remote_cmd["gripper_open"] = False
                        remote_cmd["action"] = None

                if nn_ctrl is not None:
                    # Neural network controller (#136)
                    x, y, yaw, vx, vy, wz, qw = _chassis_pose(model, data)
                    speed = math.hypot(vx, vy)
                    lidar = [float(d) for d in data.sensordata[:16]] if len(data.sensordata) >= 16 else [14.0] * 16
                    nn_in = build_nn_inputs(lidar, x, y, yaw, speed)
                    fwd_nn, steer_nn = nn_ctrl.forward(nn_in)
                    ctrls = []
                    for i in range(model.nu):
                        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, i) or ""
                        if name == "cora_act_yaw":
                            ctrls.append(STOWED_CORA_POSE[0])
                        elif name == "cora_act_shoulder":
                            ctrls.append(STOWED_CORA_POSE[1])
                        elif name == "cora_act_elbow":
                            ctrls.append(STOWED_CORA_POSE[2])
                        elif name == "cora_act_wrist":
                            ctrls.append(STOWED_CORA_POSE[3])
                        elif name == "cora_act_gripper":
                            ctrls.append(-0.035 if carrying >= 0 else 0.035)
                        elif name.startswith("steer_f_"):
                            ctrls.append(steer_nn * 0.52)
                        elif name.startswith("steer_r_"):
                            ctrls.append(-steer_nn * 0.52)
                        else:
                            ctrls.append(fwd_nn * args.drive_torque)
                    data.ctrl[:] = ctrls
                else:
                    ctrls = []
                    for i in range(model.nu):
                        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, i) or ""
                        if name == "cora_act_yaw":
                            ctrls.append(STOWED_CORA_POSE[0])
                        elif name == "cora_act_shoulder":
                            ctrls.append(STOWED_CORA_POSE[1])
                        elif name == "cora_act_elbow":
                            ctrls.append(STOWED_CORA_POSE[2])
                        elif name == "cora_act_wrist":
                            ctrls.append(STOWED_CORA_POSE[3])
                        elif name == "cora_act_gripper":
                            gripper_open = bool(remote_cmd.get("gripper_open", carrying < 0))
                            ctrls.append(0.035 if gripper_open else -0.035)
                        elif name.startswith("steer_f_"):
                            ctrls.append(steer)
                        elif name.startswith("steer_r_"):
                            ctrls.append(-steer)
                        else:
                            ctrls.append(fwd)
                    data.ctrl[:] = ctrls


                # Physical grasp/release via MuJoCo weld equality constraints (#133)
                # Falls back to kinematic cargo lock if equality elements are absent
                weld_ids = remote_cmd.get("weld_ids", {})
                use_weld = False
                for ci in range(3):
                    eq_id = weld_ids.get(ci)
                    if eq_id is None:
                        eq_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_EQUALITY, f"weld_cargo_{ci}")
                        if eq_id >= 0:
                            weld_ids[ci] = eq_id
                            remote_cmd["weld_ids"] = weld_ids
                    if eq_id >= 0:
                        use_weld = True
                if use_weld:
                    for ci in range(3):
                        eq_id = weld_ids.get(ci, -1)
                        if eq_id >= 0:
                            model.eq_active[eq_id] = 1 if carrying == ci else 0
                elif carrying >= 0:
                    # Fallback: kinematic cargo lock to toolhead
                    j_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, f"cargo_{carrying}_j")
                    tool_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "cora_toolhead")
                    if j_id >= 0 and tool_id >= 0:
                        qadr, vadr = model.jnt_qposadr[j_id], model.jnt_dofadr[j_id]
                        data.qpos[qadr : qadr + 3] = data.xpos[tool_id] + [0.0, 0.0, -0.18]
                        data.qpos[qadr + 3 : qadr + 7] = [1.0, 0.0, 0.0, 0.0]
                        data.qvel[vadr : vadr + 6] = 0.0

                mujoco.mj_step(model, data)
                step_count += 1
                if step_count % 4 == 0:
                    cx, cy, cyaw, cvx, cvy, _, _ = _chassis_pose(model, data)
                    yaw_deg = math.degrees(cyaw)
                    beacons = {}
                    for bname in ("beacon_cargo_0", "beacon_cargo_1", "beacon_cargo_2", "beacon_dest"):
                        sid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, bname)
                        if sid >= 0:
                            beacons[bname] = [round(float(data.site_xpos[sid][0]), 2), round(float(data.site_xpos[sid][1]), 2)]
                    with remote_lock:
                        latest_state.update(
                            {
                                "sim_t": round(sim_t, 2),
                                "pos": [round(cx, 2), round(cy, 2)],
                                "yaw_deg": round(yaw_deg, 1),
                                "speed": round(math.hypot(cvx, cvy), 2),
                                "carrying": carrying,
                                "delivered": remote_cmd["delivered"],
                                "gripper_open": bool(remote_cmd.get("gripper_open", carrying < 0)),
                                "gripper_pos": round(
                                    -0.035 if not remote_cmd.get("gripper_open", carrying < 0) else 0.035, 4
                                ),
                                "beacons": beacons,
                                "lidar_16": [round(float(d), 2) for d in data.sensordata[:16]],
                            }
                        )
                    viewer.sync()
                dt = model.opt.timestep - (time.time() - step_start)
                if dt > 0:
                    time.sleep(dt)
        server.shutdown()
        return 0

    if args.mode == "viewer":
        from mujoco import viewer as mj_viewer  # type: ignore[import-not-found]

        print(f"Launching MuJoCo 3D viewer for STRIDER-M ({env['name']})...")
        with mj_viewer.launch_passive(model, data) as viewer:
            viewer.cam.type = mujoco.mjtCamera.mjCAMERA_TRACKING
            viewer.cam.trackbodyid = model.body("chassis").id
            viewer.cam.distance = 7.5
            viewer.cam.elevation = -24.0
            viewer.cam.azimuth = 135.0
            start = time.time()
            wp_idx = 0
            nn_ctrl = TinyNNController() if args.nn else None
            ctrl_state: dict[str, object] = {
                "stall_start": -1.0,
                "recover_until": -1.0,
                "cora_until": -1.0,
                "scan_until": 0.4,
                "scan_logged": False,
                "stuck_zones": [],
                "path": [],
                "carrying": -1,
                "next_cargo": 0,
                "delivered": 0,
                "flipped": 0.0,
            }
            step_count = 0
            while viewer.is_running():
                step_start = time.time()
                sim_t = float(data.time)
                if sim_t > 0.3:
                    if nn_ctrl is not None:
                        # Neural network controller (#136)
                        x, y, yaw, vx, vy, wz, qw = _chassis_pose(model, data)
                        speed = math.hypot(vx, vy)
                        lidar = [float(d) for d in data.sensordata[:16]] if len(data.sensordata) >= 16 else [14.0] * 16
                        nn_in = build_nn_inputs(lidar, x, y, yaw, speed)
                        fwd_nn, steer_nn = nn_ctrl.forward(nn_in)
                        ctrls = []
                        for i in range(model.nu):
                            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, i) or ""
                            if name == "cora_act_yaw":
                                ctrls.append(STOWED_CORA_POSE[0])
                            elif name == "cora_act_shoulder":
                                ctrls.append(STOWED_CORA_POSE[1])
                            elif name == "cora_act_elbow":
                                ctrls.append(STOWED_CORA_POSE[2])
                            elif name == "cora_act_wrist":
                                ctrls.append(STOWED_CORA_POSE[3])
                            elif name == "cora_act_gripper":
                                carrying = int(ctrl_state.get("carrying", -1))
                                ctrls.append(-0.035 if carrying >= 0 else 0.035)
                            elif name.startswith("steer_f_"):
                                ctrls.append(steer_nn * 0.52)
                            elif name.startswith("steer_r_"):
                                ctrls.append(-steer_nn * 0.52)
                            else:
                                ctrls.append(fwd_nn * args.drive_torque)
                        data.ctrl[:] = ctrls
                    else:
                        ctrls, wp_idx = _compute_skid_steer_ctrl(
                            model,
                            data,
                            wp_idx,
                            args.drive_torque,
                            ctrl_state,
                            sim_t,
                            avoid_hazards=not args.no_hazard_avoid,
                        )
                        data.ctrl[:] = ctrls
                else:
                    data.ctrl[:] = _stowed_stop_ctrl(model)
                # Physical grasp/release via MuJoCo weld equality constraints (#133)
                # Falls back to kinematic cargo lock if equality elements are absent
                carrying = int(ctrl_state["carrying"])
                weld_ids = ctrl_state.get("weld_ids", {})
                use_weld = False
                for ci in range(3):
                    eq_id = weld_ids.get(ci)
                    if eq_id is None:
                        eq_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_EQUALITY, f"weld_cargo_{ci}")
                        if eq_id >= 0:
                            weld_ids[ci] = eq_id
                            ctrl_state["weld_ids"] = weld_ids
                    if eq_id >= 0:
                        use_weld = True
                if use_weld:
                    for ci in range(3):
                        eq_id = weld_ids.get(ci, -1)
                        if eq_id >= 0:
                            model.eq_active[eq_id] = 1 if carrying == ci else 0
                elif carrying >= 0:
                    # Fallback: kinematic cargo lock to toolhead
                    j_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, f"cargo_{carrying}_j")
                    tool_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "cora_toolhead")
                    if j_id >= 0 and tool_id >= 0:
                        qadr = model.jnt_qposadr[j_id]
                        vadr = model.jnt_dofadr[j_id]
                        data.qpos[qadr : qadr + 3] = data.xpos[tool_id] + [0.0, 0.0, -0.18]
                        data.qpos[qadr + 3 : qadr + 7] = [1.0, 0.0, 0.0, 0.0]
                        data.qvel[vadr : vadr + 6] = 0.0
                mujoco.mj_step(model, data)
                step_count += 1
                qw = float(data.qpos[3])
                if abs(qw) < 0.55 and not ctrl_state["flipped"]:
                    ctrl_state["flipped"] = 1.0
                    print(f"[t={sim_t:.1f}s] FLIPPED OVER! (qw={qw:.2f}, pos=({data.qpos[0]:.1f}, {data.qpos[1]:.1f}))")
                if step_count % 4 == 0:
                    viewer.sync()
                dt = model.opt.timestep - (time.time() - step_start)
                if dt > 0:
                    time.sleep(dt)
        return 0

    # Headless video mode
    import imageio.v2 as imageio  # type: ignore[import-not-found]

    fps = 30
    steps_per_frame = max(1, int(round(1.0 / (fps * model.opt.timestep))))
    n_frames = int(args.duration * fps)

    # Gripper cycle schedule (frames): 0-1s open approach, 1-2s close, 2-3s lift, 3-4s open/drop, 4-end hold open
    gripper_open_frames = set(range(0, int(1.0 * fps))) | set(range(int(3.0 * fps), n_frames))
    gripper_close_frames = set(range(int(1.0 * fps), int(3.0 * fps)))

    # Resolve weld equality IDs once
    weld_ids = {}
    for ci in range(3):
        eq_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_EQUALITY, f"weld_cargo_{ci}")
        if eq_id >= 0:
            weld_ids[ci] = eq_id

    renderer = mujoco.Renderer(model, height=480, width=640)
    frames = []
    for frame_idx in range(n_frames):
        # Gripper cycle: open for approach and after drop, closed during lift/transport
        gripper_open = frame_idx in gripper_open_frames
        for ci, eq_id in weld_ids.items():
            model.eq_active[eq_id] = 0 if gripper_open else 1
        gripper_ctrl = 0.035 if gripper_open else -0.035

        if frame_idx > int(0.8 * fps):
            data.ctrl[:] = args.drive_torque
        # Set gripper actuator
        for i in range(model.nu):
            name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_ACTUATOR, i) or ""
            if name == "cora_act_gripper":
                data.ctrl[i] = gripper_ctrl
        for _ in range(steps_per_frame):
            mujoco.mj_step(model, data)
        renderer.update_scene(data)
        frames.append(renderer.render())

    renderer.close()
    imageio.mimsave(args.out, frames, fps=fps)
    print(f"Saved {len(frames)} frames ({args.duration:.1f}s @ {fps} fps) to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


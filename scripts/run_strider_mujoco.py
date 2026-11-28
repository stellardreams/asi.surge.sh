#!/usr/bin/env python3
"""Run a live 3D MuJoCo simulation or render an MP4 rollout of STRIDER-M (#100).

Usage:
  .venv/bin/python scripts/run_strider_mujoco.py --mode viewer --profile lunar_martian --variant lunar_0.16g
  .venv/bin/python scripts/run_strider_mujoco.py --mode video --out strider_m_rollout.mp4
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import mujoco  # type: ignore[import-not-found]

from invention_lab.environments import load_environment
from invention_lab.mujoco_adapter import build_strider_mjcf
from invention_lab.plugins import get_plugin

# Pick-and-Place Stations: Source Box (blue) -> Destination Box (gold)
SOURCE_APPROACH = (4.1, -1.0)
DEST_APPROACH = (-3.7, 5.0)
DEST_DROP_SPOTS = ((-5.6, 5.4, 0.35), (-6.0, 5.0, 0.35), (-5.6, 4.6, 0.35))

ARENA_WAYPOINTS: tuple[tuple[str, float, float], ...] = (
    ("Source Box (Pick Green Cargo)", SOURCE_APPROACH[0], SOURCE_APPROACH[1]),
    ("Destination Box (Drop Green Cargo)", DEST_APPROACH[0], DEST_APPROACH[1]),
)

# Tip-over hazards & pitfall craters (x, y, safe_radius_m) matching mujoco_adapter.py
HAZARD_ZONES: tuple[tuple[float, float, float], ...] = (
    (3.8, 3.8, 2.6),
    (-3.8, -4.5, 2.6),
    (3.2, -3.2, 2.2),
    (-2.8, 2.6, 2.2),
    (0.5, 1.8, 2.0),
    (-1.5, -3.5, 2.4),  # Pitfall Crater 1
    (5.2, 5.2, 2.4),    # Pitfall Crater 2
)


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
    x, y = float(data.qpos[0]), float(data.qpos[1])
    vx, vy = float(data.qvel[0]), float(data.qvel[1])
    speed = math.hypot(vx, vy)
    qw, qx, qy, qz = (float(data.qpos[3]), float(data.qpos[4]), float(data.qpos[5]), float(data.qpos[6]))
    yaw = math.atan2(2.0 * (qw * qz + qx * qy), 1.0 - 2.0 * (qy * qy + qz * qz))

    # Phase 1: SCAN FIRST (hold still, read 360° LiDAR, then plan before moving)
    scan_until = float(ctrl_state["scan_until"])
    if sim_t < scan_until:
        if not ctrl_state["scan_logged"] and len(data.sensordata) >= 16:
            valid = [float(d) for d in data.sensordata[:16] if float(d) > 0.0]
            nearest = min(valid) if valid else 14.0
            print(
                f"[t={sim_t:.1f}s] SCANNING 360° LiDAR... nearest obstacle={nearest:.2f}m, "
                f"learned_stuck_spots={len(ctrl_state['stuck_zones'])}"
            )
            ctrl_state["scan_logged"] = True
        return [0.0] * model.nu, wp_idx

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

    wp_name, tx, ty = ARENA_WAYPOINTS[wp_idx]
    if math.hypot(tx - x, ty - y) < 2.2:
        next_cargo = int(ctrl_state["next_cargo"])
        if wp_idx == 0 and carrying < 0 and next_cargo < 3:
            ctrl_state["carrying"] = next_cargo
            ctrl_state["next_cargo"] = next_cargo + 1
            print(f"[t={sim_t:.1f}s] PICKUP: CORA-M grasped green cargo #{next_cargo} from Source Box!")
            wp_idx = 1
        elif wp_idx == 1 and carrying >= 0:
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
        ctrl_state["cora_until"] = sim_t + 2.2
        ctrl_state["scan_until"] = sim_t + 2.8
        ctrl_state["scan_logged"] = False
        return [0.0] * model.nu, wp_idx

    # Detect stall or fence proximity -> learn stuck spot, reverse, then re-scan
    near_fence = abs(x) > 10.0 or abs(y) > 10.0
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
            ctrl_state["recover_until"] = sim_t + 1.6
            ctrl_state["scan_until"] = sim_t + 2.3
            ctrl_state["scan_logged"] = False
            ctrl_state["stall_start"] = -1.0
    else:
        ctrl_state["stall_start"] = -1.0

    if near_fence and sim_t > float(ctrl_state["recover_until"]):
        ctrl_state["recover_until"] = sim_t + 1.4

    if sim_t < float(ctrl_state["recover_until"]):
        to_center = math.atan2(-y, -x)
        err_c = math.atan2(math.sin(to_center - yaw), math.cos(to_center - yaw))
        turn_dir = 1.0 if err_c >= 0 else -1.0
        fwd = -0.75 * base_torque
        diff = 1.35 * base_torque * turn_dir
    else:
        fx, fy = tx - x, ty - y
        norm = max(1e-6, math.hypot(fx, fy))
        fx, fy = fx / norm, fy / norm
        if abs(x) > 8.0:
            fx -= math.copysign(3.0 * (abs(x) - 8.0), x)
        if abs(y) > 8.0:
            fy -= math.copysign(3.0 * (abs(y) - 8.0), y)
        if avoid_hazards:
            # Repel from learned stuck spots (onboard spatial memory)
            for sx, sy in ctrl_state["stuck_zones"]:
                dx, dy = x - sx, y - sy
                d = math.hypot(dx, dy)
                if 1e-4 < d < 3.0:
                    push = 4.0 * (3.0 - d) / 3.0
                    fx += (dx / d) * push
                    fy += (dy / d) * push
            # Repel from known tip-over hazards
            for hx, hy, hrad in HAZARD_ZONES:
                dx, dy = x - hx, y - hy
                d = math.hypot(dx, dy)
                if 1e-4 < d < hrad:
                    push = 3.2 * (hrad - d) / hrad
                    fx += (dx / d) * push
                    fy += (dy / d) * push

        # Live 360-degree 16-beam LiDAR potential-field avoidance (rf_00..rf_15)
        if avoid_hazards and len(data.sensordata) >= 16:
            n_beams = 16
            for bi in range(n_beams):
                d = float(data.sensordata[bi])
                if 0.0 < d < 4.5:
                    world_ang = yaw + (2.0 * math.pi * bi) / n_beams
                    push = 2.4 * (4.5 - d) / 4.5
                    fx -= math.cos(world_ang) * push
                    fy -= math.sin(world_ang) * push

        desired_yaw = math.atan2(fy, fx)
        err = math.atan2(math.sin(desired_yaw - yaw), math.cos(desired_yaw - yaw))
        turn = max(-1.0, min(1.0, err * 1.8))

        if abs(err) > 0.6:
            fwd = 0.0
        elif speed > 1.6:
            fwd = 0.0
        else:
            fwd = base_torque * max(0.25, 1.0 - 0.7 * abs(turn))
        diff = base_torque * 1.4 * turn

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
    parser.add_argument("--mode", choices=("viewer", "video"), default="viewer")
    parser.add_argument(
        "--profile",
        choices=("arctic_permafrost", "equatorial_arid", "lunar_martian"),
        default="lunar_martian",
    )
    parser.add_argument("--variant", default=None, help="e.g. lunar_0.16g or martian_0.38g")
    parser.add_argument("--duration", type=float, default=6.0, help="Simulation duration in seconds")
    parser.add_argument("--drive-torque", type=float, default=75.0, help="Wheel drive torque (N*m)")
    parser.add_argument("--no-hazard-avoid", action="store_true", help="Disable hazard avoidance to test tip-over")
    parser.add_argument("--out", default="strider_m_rollout.mp4", help="Output MP4 path for --mode video")
    args = parser.parse_args(argv)

    env = load_environment(args.profile, variant=args.variant)
    plugin = get_plugin("strider-m-100")
    genome = plugin.baseline_genome(profile_id=args.profile, body_preset=env["body_preset"])
    xml_str = build_strider_mjcf(genome, env)

    model = mujoco.MjModel.from_xml_string(xml_str)
    data = mujoco.MjData(model)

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
            ctrl_state: dict[str, object] = {
                "stall_start": -1.0,
                "recover_until": -1.0,
                "cora_until": -1.0,
                "scan_until": 1.8,
                "scan_logged": False,
                "stuck_zones": [],
                "carrying": -1,
                "next_cargo": 0,
                "delivered": 0,
                "flipped": 0.0,
            }
            step_count = 0
            while viewer.is_running():
                step_start = time.time()
                sim_t = float(data.time)
                if sim_t > 0.8:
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
                # Keep grasped green cargo locked to CORA-M toolhead while transporting
                carrying = int(ctrl_state["carrying"])
                if carrying >= 0:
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

    renderer = mujoco.Renderer(model, height=480, width=640)
    frames = []
    for frame_idx in range(n_frames):
        if frame_idx > int(0.8 * fps):
            data.ctrl[:] = args.drive_torque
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


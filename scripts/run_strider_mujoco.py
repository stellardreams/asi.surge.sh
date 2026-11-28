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

# Obstacle-zone waypoints inside the 24m x 24m fenced arena (stays well inside +-12m fences)
ARENA_WAYPOINTS: tuple[tuple[str, float, float], ...] = (
    ("East Ridge", 6.5, 0.0),
    ("North Ramp", 0.0, 6.8),
    ("NW Rock Field", -5.5, 5.2),
    ("West Washboard", -6.2, -2.0),
    ("South Bump", 0.0, -6.2),
    ("SE Turnaround", 5.8, -5.2),
)

# Tip-over hazard centers (x, y, safe_radius_m) matching mujoco_adapter.py
HAZARD_ZONES: tuple[tuple[float, float, float], ...] = (
    (3.8, 3.8, 2.6),
    (-3.8, -4.5, 2.6),
    (3.2, -3.2, 2.2),
    (-2.8, 2.6, 2.2),
    (0.5, 1.8, 2.0),
)


def _compute_skid_steer_ctrl(
    model: "mujoco.MjModel",
    data: "mujoco.MjData",
    wp_idx: int,
    base_torque: float,
    ctrl_state: dict[str, float],
    sim_t: float,
    avoid_hazards: bool = True,
) -> tuple[list[float], int]:
    """Autonomous skid-steer controller: speed-capped turning, fence avoidance, and reverse recovery."""
    x, y = float(data.qpos[0]), float(data.qpos[1])
    vx, vy = float(data.qvel[0]), float(data.qvel[1])
    speed = math.hypot(vx, vy)
    qw, qx, qy, qz = (float(data.qpos[3]), float(data.qpos[4]), float(data.qpos[5]), float(data.qpos[6]))
    yaw = math.atan2(2.0 * (qw * qz + qx * qy), 1.0 - 2.0 * (qy * qy + qz * qz))

    _, tx, ty = ARENA_WAYPOINTS[wp_idx]
    if math.hypot(tx - x, ty - y) < 2.0:
        wp_idx = (wp_idx + 1) % len(ARENA_WAYPOINTS)
        _, tx, ty = ARENA_WAYPOINTS[wp_idx]

    # Detect fence proximity or stall -> trigger 1.5s reverse-and-turn recovery
    near_fence = abs(x) > 10.0 or abs(y) > 10.0
    if speed < 0.10 and sim_t > 2.0:
        if ctrl_state["stall_start"] < 0:
            ctrl_state["stall_start"] = sim_t
        elif sim_t - ctrl_state["stall_start"] > 1.2:
            ctrl_state["recover_until"] = sim_t + 1.5
            ctrl_state["stall_start"] = -1.0
    else:
        ctrl_state["stall_start"] = -1.0

    if near_fence and sim_t > ctrl_state["recover_until"]:
        ctrl_state["recover_until"] = sim_t + 1.4

    if sim_t < ctrl_state["recover_until"]:
        # Back away while turning toward arena center (0, 0)
        to_center = math.atan2(-y, -x)
        err_c = math.atan2(math.sin(to_center - yaw), math.cos(to_center - yaw))
        turn_dir = 1.0 if err_c >= 0 else -1.0
        fwd = -0.65 * base_torque
        diff = 1.25 * base_torque * turn_dir
    else:
        fx, fy = tx - x, ty - y
        norm = max(1e-6, math.hypot(fx, fy))
        fx, fy = fx / norm, fy / norm
        # Soft repulsion starting at +-8.0m from +-12m fences
        if abs(x) > 8.0:
            fx -= math.copysign(3.0 * (abs(x) - 8.0), x)
        if abs(y) > 8.0:
            fy -= math.copysign(3.0 * (abs(y) - 8.0), y)
        # Optional hazard-avoidance repulsion around steep wedges & tall boulders
        if avoid_hazards:
            for hx, hy, hrad in HAZARD_ZONES:
                dx, dy = x - hx, y - hy
                d = math.hypot(dx, dy)
                if 1e-4 < d < hrad:
                    push = 3.2 * (hrad - d) / hrad
                    fx += (dx / d) * push
                    fy += (dy / d) * push

        desired_yaw = math.atan2(fy, fx)
        err = math.atan2(math.sin(desired_yaw - yaw), math.cos(desired_yaw - yaw))

        # Live onboard 5-beam LiDAR / rangefinder vision steering (rf_l2, rf_l1, rf_c, rf_r1, rf_r2)
        if avoid_hazards and len(data.sensordata) >= 5:
            beams = [float(d) if float(d) >= 0 else 12.0 for d in data.sensordata[:5]]
            left_clear = min(beams[0], beams[1])
            center_clear = beams[2]
            right_clear = min(beams[3], beams[4])
            if center_clear < 3.5 or left_clear < 2.2 or right_clear < 2.2:
                # Steer toward whichever side has more open space
                err += 0.9 if left_clear > right_clear else -0.9

        turn = max(-1.0, min(1.0, err * 1.8))

        # Turn in place if heading error > ~35 deg; cap forward speed at 1.6 m/s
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
        if name.startswith("steer_f_"):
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
            ctrl_state = {"stall_start": -1.0, "recover_until": -1.0, "flipped": 0.0}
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


"""MuJoCo rigid-body physics adapter for the General Invention Lab (#127).

Generates parametric MuJoCo MJCF XML (`<mujoco>`) from a STRIDER-M (#100)
genome + environment profile and evaluates rigid-body dynamics through the
`PhysicsEvaluator` interface.

When the `mujoco` Python package is installed, executes a live MuJoCo
simulation (`MjModel.from_xml_string` + `mj_step`). When `mujoco` is absent
(e.g., lightweight CI), validates the generated MJCF XML structure and falls
back cleanly to the plugin's analytical rigid-body evaluator.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from typing import Any

from invention_lab.contracts import validate_environment, validate_fitness
from invention_lab.physics import PhysicsEvaluator
from invention_lab.plugins.base import InventionPlugin

try:
    import mujoco as _mujoco  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional runtime dependency
    _mujoco = None


def mujoco_available() -> bool:
    """Return True if the `mujoco` Python package is importable."""
    return _mujoco is not None


def build_strider_mjcf(genome: dict[str, Any], environment: dict[str, Any]) -> str:
    """Build a parametric MuJoCo MJCF XML string for STRIDER-M (#100)."""
    p = genome["parameters"]
    r = environment["regime"]

    g = float(r["gravity_m_s2"])
    wb = float(p["wheelbase_m"])
    tw = float(p["track_width_m"])
    wr = float(p["wheel_radius_m"])
    dh = float(p["deck_height_m"])
    stiff = float(p["suspension_stiffness_kn_m"]) * 1000.0
    n_wheels = int(p["wheel_count"])
    payload_kg = float(p["payload_capacity_kg"])
    torque = float(p["motor_torque_nm"])

    chassis_mass = max(80.0, 120.0 + wb * tw * 42.0 + float(p["battery_kwh"]) * 6.5)
    half_x = wb * 0.5
    half_y = tw * 0.5
    half_z = 0.14
    z0 = max(wr + 0.15, dh)

    # Wheel longitudinal positions (2 axles for 4-wheel, 3 axles for 6-wheel)
    xs = [-half_x, half_x] if n_wheels == 4 else [-half_x, 0.0, half_x]
    ys = [-half_y, half_y]

    friction = max(0.35, 0.85 - 0.35 * float(r["dust_abrasion_index"]))
    wheel_bodies = []
    actuators = []
    idx = 0
    for axle_i, xi in enumerate(xs):
        is_front = axle_i == len(xs) - 1
        is_rear = axle_i == 0
        is_corner = is_front or is_rear
        for yi in ys:
            idx += 1
            side = "l" if yi < 0 else "r"
            wname = f"wheel_{idx}_{side}"
            j_susp = f"susp_{idx}_{side}"
            j_steer = f"steer_{idx}_{side}"
            j_drive = f"drive_{idx}_{side}"
            steer_joint = (
                f'        <joint name="{j_steer}" type="hinge" axis="0 0 1" '
                f'range="-0.55 0.55" damping="8.0"/>\n'
                if is_corner
                else ""
            )
            wheel_bodies.append(
                f'      <body name="{wname}" pos="{xi:.4f} {yi:.4f} {-dh * 0.45:.4f}">\n'
                f'        <joint name="{j_susp}" type="slide" axis="0 0 1" '
                f'range="-0.18 0.18" stiffness="{stiff:.1f}" damping="{stiff * 0.08:.1f}"/>\n'
                f'{steer_joint}'
                f'        <joint name="{j_drive}" type="hinge" axis="0 1 0" damping="1.5"/>\n'
                f'        <geom type="cylinder" size="{wr:.4f} 0.09" euler="1.5708 0 0" '
                f'mass="14.0" friction="{friction:.3f} 0.01 0.001" rgba="0.22 0.25 0.30 1"/>\n'
                f'      </body>'
            )
            actuators.append(
                f'    <motor name="act_{idx}_{side}" joint="{j_drive}" '
                f'ctrlrange="-{torque:.2f} {torque:.2f}" gear="1"/>'
            )
            if is_corner:
                pos_tag = "f" if is_front else "r"
                actuators.append(
                    f'    <position name="steer_{pos_tag}_{idx}_{side}" joint="{j_steer}" '
                    f'kp="180" ctrlrange="-0.55 0.55"/>'
                )

    xml = (
        f'<mujoco model="strider_m_100">\n'
        f'  <compiler angle="radian" inertiafromgeom="true"/>\n'
        f'  <option timestep="0.005" gravity="0 0 -{g:.5f}"/>\n'
        f'  <asset>\n'
        f'    <texture name="grid_tex" type="2d" builtin="checker" rgb1="0.28 0.30 0.34" '
        f'rgb2="0.42 0.44 0.48" width="512" height="512" mark="edge" markrgb="0.7 0.7 0.7"/>\n'
        f'    <material name="grid_mat" texture="grid_tex" texrepeat="25 25" reflectance="0.1"/>\n'
        f'  </asset>\n'
        f'  <worldbody>\n'
        f'    <light pos="4 -6 14" dir="-0.4 0.6 -1" diffuse="0.9 0.9 0.9"/>\n'
        f'    <geom name="terrain" type="plane" size="18 18 0.1" material="grid_mat" '
        f'friction="{friction:.3f} 0.01 0.001"/>\n'
        f'    <!-- Perimeter fences (24m x 24m bounded test arena) -->\n'
        f'    <geom name="fence_n" type="box" pos="0 12 0.6" size="12.2 0.18 0.6" rgba="0.75 0.28 0.22 1"/>\n'
        f'    <geom name="fence_s" type="box" pos="0 -12 0.6" size="12.2 0.18 0.6" rgba="0.75 0.28 0.22 1"/>\n'
        f'    <geom name="fence_e" type="box" pos="12 0 0.6" size="0.18 12.2 0.6" rgba="0.75 0.28 0.22 1"/>\n'
        f'    <geom name="fence_w" type="box" pos="-12 0 0.6" size="0.18 12.2 0.6" rgba="0.75 0.28 0.22 1"/>\n'
        f'    <!-- Varied obstacle zones inside the arena -->\n'
        f'    <geom name="ridge_east" type="box" pos="5.5 0.0 0.04" size="0.65 2.4 0.04" rgba="0.55 0.45 0.35 1"/>\n'
        f'    <geom name="ramp_north" type="box" pos="0.0 6.0 0.06" size="2.2 0.85 0.06" euler="0.10 0 0" rgba="0.48 0.52 0.58 1"/>\n'
        f'    <geom name="rock_nw_1" type="sphere" pos="-5.0 5.0 0.04" size="0.22" rgba="0.45 0.42 0.38 1"/>\n'
        f'    <geom name="rock_nw_2" type="sphere" pos="-6.0 4.2 0.05" size="0.26" rgba="0.42 0.39 0.35 1"/>\n'
        f'    <geom name="bump_south" type="box" pos="0.0 -5.5 0.07" size="2.4 0.5 0.07" rgba="0.58 0.48 0.34 1"/>\n'
        f'    <geom name="washboard_w1" type="box" pos="-5.5 -2.0 0.05" size="0.35 2.0 0.05" rgba="0.50 0.46 0.40 1"/>\n'
        f'    <geom name="washboard_w2" type="box" pos="-6.8 -2.0 0.05" size="0.35 2.0 0.05" rgba="0.50 0.46 0.40 1"/>\n'
        f'    <!-- Tip-over hazard obstacles (steep wedges & tall boulders) -->\n'
        f'    <geom name="hazard_wedge_ne" type="box" pos="3.8 3.8 0.35" size="1.4 0.9 0.35" euler="0.58 0 0.4" rgba="0.90 0.35 0.15 1"/>\n'
        f'    <geom name="hazard_wedge_sw" type="box" pos="-3.8 -4.5 0.38" size="1.5 0.85 0.38" euler="-0.62 0 -0.3" rgba="0.90 0.35 0.15 1"/>\n'
        f'    <geom name="hazard_boulder_1" type="sphere" pos="3.2 -3.2 0.25" size="0.55" rgba="0.85 0.45 0.12 1"/>\n'
        f'    <geom name="hazard_boulder_2" type="sphere" pos="-2.8 2.6 0.28" size="0.58" rgba="0.85 0.45 0.12 1"/>\n'
        f'    <geom name="hazard_boulder_3" type="sphere" pos="0.5 1.8 0.22" size="0.48" rgba="0.85 0.45 0.12 1"/>\n'
        f'    <body name="chassis" pos="0 0 {z0:.4f}">\n'
        f'      <freejoint name="chassis_free"/>\n'
        f'      <camera name="front_cam" pos="{half_x + 0.08:.4f} 0 {half_z + 0.36:.4f}" '
        f'xyaxes="0 -1 0 0.25 0 0.97" fovy="65"/>\n'
        f'      <site name="lidar_l2" pos="{half_x + 0.05:.4f} 0.35 0.12" euler="0 1.5708 0.70" size="0.03" rgba="0 1 0 0.7"/>\n'
        f'      <site name="lidar_l1" pos="{half_x + 0.05:.4f} 0.18 0.12" euler="0 1.5708 0.35" size="0.03" rgba="0 1 0 0.7"/>\n'
        f'      <site name="lidar_c"  pos="{half_x + 0.05:.4f} 0.00 0.12" euler="0 1.5708 0.00" size="0.03" rgba="0 1 0 0.7"/>\n'
        f'      <site name="lidar_r1" pos="{half_x + 0.05:.4f} -0.18 0.12" euler="0 1.5708 -0.35" size="0.03" rgba="0 1 0 0.7"/>\n'
        f'      <site name="lidar_r2" pos="{half_x + 0.05:.4f} -0.35 0.12" euler="0 1.5708 -0.70" size="0.03" rgba="0 1 0 0.7"/>\n'
        f'      <geom name="chassis_deck" type="box" size="{half_x:.4f} {half_y * 0.82:.4f} {half_z:.4f}" '
        f'mass="{chassis_mass:.2f}" rgba="0.20 0.55 0.85 1"/>\n'
        f'      <body name="latch_payload" pos="0 0 {half_z + 0.18:.4f}">\n'
        f'        <geom name="payload_box" type="box" size="{half_x * 0.55:.4f} {half_y * 0.55:.4f} 0.16" '
        f'mass="{payload_kg:.2f}" rgba="0.85 0.58 0.18 1"/>\n'
        f'      </body>\n'
        + "\n".join(wheel_bodies)
        + "\n    </body>\n"
        f'  </worldbody>\n'
        f'  <actuator>\n'
        + "\n".join(actuators)
        + "\n  </actuator>\n"
        f'  <sensor>\n'
        f'    <rangefinder name="rf_l2" site="lidar_l2" cutoff="12.0"/>\n'
        f'    <rangefinder name="rf_l1" site="lidar_l1" cutoff="12.0"/>\n'
        f'    <rangefinder name="rf_c"  site="lidar_c"  cutoff="12.0"/>\n'
        f'    <rangefinder name="rf_r1" site="lidar_r1" cutoff="12.0"/>\n'
        f'    <rangefinder name="rf_r2" site="lidar_r2" cutoff="12.0"/>\n'
        f'  </sensor>\n'
        f'</mujoco>\n'
    )
    # Always verify well-formed XML
    ET.fromstring(xml)
    return xml


class MuJoCoPhysicsEvaluator(PhysicsEvaluator):
    """MuJoCo rigid-body evaluator with clean analytical fallback when mujoco is absent."""

    backend_id: str = "mujoco-phase2"

    def evaluate(
        self,
        genome: dict[str, Any],
        environment: dict[str, Any],
        plugin: InventionPlugin,
    ) -> dict[str, Any]:
        plugin.validate_genome(genome)
        validate_environment(environment)

        mjcf_xml = build_strider_mjcf(genome, environment)
        fitness = plugin.evaluate_analytical(genome, environment)

        if _mujoco is not None:
            model = _mujoco.MjModel.from_xml_string(mjcf_xml)
            data = _mujoco.MjData(model)
            for _ in range(120):
                _mujoco.mj_step(model, data)
            # Extract settling height & uprightness from chassis quaternion
            qw = float(data.qpos[3]) if len(data.qpos) >= 7 else 1.0
            upright = math.isfinite(qw) and abs(qw) > 0.7
            if not upright:
                fitness["gates"]["structural_stress"]["passed"] = False
                fitness["qualified"] = False
                fitness["disqualification_reasons"].append(
                    "structural_stress: MuJoCo dynamic rollout tipped over"
                )
            fitness["evaluator_backend"] = self.backend_id
        else:
            fitness["evaluator_backend"] = "mujoco-analytical-fallback"

        if "body_preset" not in fitness:
            fitness["body_preset"] = environment["body_preset"]
        return validate_fitness(fitness)


__all__ = [
    "MuJoCoPhysicsEvaluator",
    "build_strider_mjcf",
    "mujoco_available",
]


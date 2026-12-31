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
            side = "r" if yi < 0 else "l"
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

    # 360-degree 16-beam LiDAR ring (every 22.5 deg), tilted slightly downward to detect low boulders & wedges
    lidar_sites = []
    lidar_sensors = []
    n_beams = 16
    for bi in range(n_beams):
        ang = (2.0 * math.pi * bi) / n_beams
        sx = 0.16 * math.cos(ang)
        sy = 0.16 * math.sin(ang)
        lidar_sites.append(
            f'      <site name="lidar_{bi:02d}" pos="{sx:.4f} {sy:.4f} {half_z + 0.48:.4f}" '
            f'zaxis="{math.cos(ang):.4f} {math.sin(ang):.4f} -0.06" size="0.02" rgba="0 1 0.6 0.8"/>'
        )
        lidar_sensors.append(
            f'    <rangefinder name="rf_{bi:02d}" site="lidar_{bi:02d}" cutoff="14.0"/>'
        )

    # Second LiDAR array mounted on the rear trunk/bumper (5 beams covering rear +-60 deg)
    trunk_angles = (-1.05, -0.52, 0.0, 0.52, 1.05)
    for ti, tang in enumerate(trunk_angles):
        az = math.pi + tang  # Rearward (-X) fan
        ty = 0.28 * math.sin(tang)
        lidar_sites.append(
            f'      <site name="trunk_lidar_{ti}" pos="{-half_x - 0.06:.4f} {ty:.4f} 0.02" '
            f'zaxis="{math.cos(az):.4f} {math.sin(az):.4f} -0.05" size="0.025" rgba="1 0.85 0 0.9"/>'
        )
        lidar_sensors.append(
            f'    <rangefinder name="rf_trunk_{ti}" site="trunk_lidar_{ti}" cutoff="10.0"/>'
        )

    # Third LiDAR array mounted on the front bumper (5 beams covering front +-60 deg for nearby low boulders)
    for fi, fang in enumerate(trunk_angles):
        fy = 0.28 * math.sin(fang)
        lidar_sites.append(
            f'      <site name="front_lidar_{fi}" pos="{half_x + 0.06:.4f} {fy:.4f} 0.02" '
            f'zaxis="{math.cos(fang):.4f} {math.sin(fang):.4f} -0.05" size="0.025" rgba="0.2 0.85 1 0.9"/>'
        )
        lidar_sensors.append(
            f'    <rangefinder name="rf_front_{fi}" site="front_lidar_{fi}" cutoff="10.0"/>'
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
        f'    <light pos="4 -6 18" dir="-0.4 0.6 -1" diffuse="0.9 0.9 0.9"/>\n'
        f'    <geom name="terrain" type="plane" size="22 22 0.1" material="grid_mat" '
        f'friction="{friction:.3f} 0.01 0.001"/>\n'
        f'    <!-- Perimeter fences (32m x 32m open test arena) -->\n'
        f'    <geom name="fence_n" type="box" pos="0 16 0.6" size="16.2 0.18 0.6" rgba="0.75 0.28 0.22 1"/>\n'
        f'    <geom name="fence_s" type="box" pos="0 -16 0.6" size="16.2 0.18 0.6" rgba="0.75 0.28 0.22 1"/>\n'
        f'    <geom name="fence_e" type="box" pos="16 0 0.6" size="0.18 16.2 0.6" rgba="0.75 0.28 0.22 1"/>\n'
        f'    <geom name="fence_w" type="box" pos="-16 0 0.6" size="0.18 16.2 0.6" rgba="0.75 0.28 0.22 1"/>\n'
        f'    <!-- Spaced-out obstacles & hazards with wide navigable lanes -->\n'
        f'    <geom name="hazard_wedge_ne" type="box" pos="5.5 7.5 0.35" size="1.4 0.9 0.35" euler="0.58 0 0.4" rgba="0.90 0.35 0.15 1"/>\n'
        f'    <geom name="hazard_wedge_sw" type="box" pos="-5.5 -7.5 0.38" size="1.5 0.85 0.38" euler="-0.62 0 -0.3" rgba="0.90 0.35 0.15 1"/>\n'
        f'    <geom name="hazard_boulder_1" type="sphere" pos="4.5 -7.0 0.25" size="0.55" rgba="0.85 0.45 0.12 1"/>\n'
        f'    <geom name="hazard_boulder_2" type="sphere" pos="-2.0 8.5 0.28" size="0.58" rgba="0.85 0.45 0.12 1"/>\n'
        f'    <geom name="hazard_boulder_3" type="sphere" pos="0.0 2.0 0.22" size="0.48" rgba="0.85 0.45 0.12 1"/>\n'
        f'    <!-- Pitfall crater hazards (dark sinkholes to avoid) -->\n'
        f'    <geom name="pitfall_1" type="cylinder" pos="-2.5 -4.5 0.01" size="1.15 0.01" rgba="0.06 0.05 0.07 1" contype="0" conaffinity="0"/>\n'
        f'    <geom name="pitfall_2" type="cylinder" pos="8.0 8.0 0.01" size="1.15 0.01" rgba="0.06 0.05 0.07 1" contype="0" conaffinity="0"/>\n'
        f'    <!-- Source Box (blue tray) & Destination Box (gold tray) for Pick-and-Place -->\n'
        f'    <geom name="src_floor" type="box" pos="10.0 -1.0 0.02" size="0.95 0.95 0.02" rgba="0.18 0.35 0.65 1"/>\n'
        f'    <geom name="src_w1" type="box" pos="10.0 0.0 0.14" size="1.0 0.05 0.14" rgba="0.20 0.50 0.90 1"/>\n'
        f'    <geom name="src_w2" type="box" pos="10.0 -2.0 0.14" size="1.0 0.05 0.14" rgba="0.20 0.50 0.90 1"/>\n'
        f'    <geom name="src_w3" type="box" pos="11.0 -1.0 0.14" size="0.05 1.0 0.14" rgba="0.20 0.50 0.90 1"/>\n'
        f'    <geom name="dst_floor" type="box" pos="-10.0 5.5 0.02" size="0.95 0.95 0.02" rgba="0.65 0.50 0.15 1"/>\n'
        f'    <geom name="dst_w1" type="box" pos="-10.0 6.5 0.14" size="1.0 0.05 0.14" rgba="0.95 0.72 0.18 1"/>\n'
        f'    <geom name="dst_w2" type="box" pos="-10.0 4.5 0.14" size="1.0 0.05 0.14" rgba="0.95 0.72 0.18 1"/>\n'
        f'    <geom name="dst_w3" type="box" pos="-11.0 5.5 0.14" size="0.05 1.0 0.14" rgba="0.95 0.72 0.18 1"/>\n'
        f'    <site name="beacon_dest" pos="-10.0 5.5 0.45" size="0.18" rgba="1.0 0.85 0.15 0.85"/>\n'
        f'    <!-- 3 Green Cargo Objects with Transponder Beacons ("I am here") -->\n'
        f'    <body name="cargo_0" pos="9.8 -0.6 0.22"><freejoint name="cargo_0_j"/><geom type="box" size="0.16 0.16 0.16" mass="2.0" rgba="0.12 0.92 0.32 1"/><site name="beacon_cargo_0" pos="0 0 0.22" size="0.09" rgba="0.2 1.0 0.4 0.95"/></body>\n'
        f'    <body name="cargo_1" pos="10.2 -1.0 0.22"><freejoint name="cargo_1_j"/><geom type="box" size="0.16 0.16 0.16" mass="2.0" rgba="0.12 0.92 0.32 1"/><site name="beacon_cargo_1" pos="0 0 0.22" size="0.09" rgba="0.2 1.0 0.4 0.95"/></body>\n'
        f'    <body name="cargo_2" pos="9.8 -1.4 0.22"><freejoint name="cargo_2_j"/><geom type="box" size="0.16 0.16 0.16" mass="2.0" rgba="0.12 0.92 0.32 1"/><site name="beacon_cargo_2" pos="0 0 0.22" size="0.09" rgba="0.2 1.0 0.4 0.95"/></body>\n'
        f'    <body name="chassis" pos="0 0 {z0:.4f}">\n'
        f'      <freejoint name="chassis_free"/>\n'
        f'      <camera name="front_cam" pos="{half_x + 0.08:.4f} 0 {half_z + 0.36:.4f}" '
        f'xyaxes="0 -1 0 0.25 0 0.97" fovy="65"/>\n'
        f'      <geom name="lidar_turret" type="cylinder" pos="0 0 {half_z + 0.42:.4f}" size="0.14 0.06" '
        f'mass="2.0" rgba="0.12 0.14 0.18 1"/>\n'
        + "\n".join(lidar_sites)
        + "\n"
        f'      <geom name="chassis_deck" type="box" size="{half_x:.4f} {half_y * 0.82:.4f} {half_z:.4f}" '
        f'mass="{chassis_mass:.2f}" rgba="0.20 0.55 0.85 1"/>\n'
        f'      <body name="latch_payload" pos="0 0 {half_z + 0.18:.4f}">\n'
        f'        <geom name="payload_box" type="box" size="{half_x * 0.55:.4f} {half_y * 0.55:.4f} 0.16" '
        f'mass="{payload_kg:.2f}" rgba="0.85 0.58 0.18 1"/>\n'
        f'        <!-- Mounted CORA-M Articulated Manipulator Arm -->\n'
        f'        <body name="cora_base" pos="{half_x * 0.45:.4f} 0 0.20">\n'
        f'          <joint name="cora_yaw" type="hinge" axis="0 0 1" range="-2.6 2.6" damping="4.0"/>\n'
        f'          <geom name="cora_turret" type="cylinder" size="0.14 0.08" mass="6.0" rgba="0.25 0.30 0.38 1"/>\n'
        f'          <body name="cora_upper" pos="0 0 0.08">\n'
        f'            <joint name="cora_shoulder" type="hinge" axis="0 1 0" range="-1.2 1.4" damping="4.0"/>\n'
        f'            <geom name="cora_upper_link" type="capsule" fromto="0 0 0 0 0 0.72" size="0.065" mass="5.0" rgba="0.90 0.92 0.96 1"/>\n'
        f'            <body name="cora_forearm" pos="0 0 0.72">\n'
        f'              <joint name="cora_elbow" type="hinge" axis="0 1 0" range="-2.1 2.1" damping="3.0"/>\n'
        f'              <geom name="cora_forearm_link" type="capsule" fromto="0 0 0 0.65 0 0" size="0.052" mass="3.5" rgba="0.20 0.72 0.95 1"/>\n'
        f'              <body name="cora_toolhead" pos="0.65 0 0">\n'
        f'                <joint name="cora_wrist" type="hinge" axis="0 1 0" range="-1.6 1.6" damping="1.5"/>'  # noqa
        f'                <geom name="cora_nozzle" type="cylinder" pos="0.10 0 0" euler="0 1.5708 0" size="0.045 0.10" mass="1.5" rgba="0.15 0.95 0.80 1"/>\n'
        f'                <!-- Fixed finger of the two-finger gripper -->\n'
        f'                <geom name="cora_finger_fixed" type="box" pos="0.15 0.030 0" size="0.015 0.012 0.05" mass="0.2" rgba="0.10 0.70 0.60 1"/>\n'
        f'                <!-- Actuated jaw finger, slides on Y to open/close the gripper -->\n'
        f'                <body name="cora_jaw" pos="0.15 0 0">\n'
        f'                  <joint name="cora_gripper" type="slide" axis="0 1 0" range="-0.035 0.035" damping="1.0"/>'  # noqa
        f'                  <geom name="cora_finger_jaw" type="box" pos="0 0 0" size="0.015 0.012 0.05" mass="0.2" rgba="0.10 0.80 0.70 1"/>\n'
        f'                </body>\n'
        f'                <!-- Grasp target site at the gripper tips -->\n'
        f'                <site name="cora_grasp_site" pos="0.20 0 0" size="0.010" rgba="1.0 1.0 0.0 1.0"/>\n'
        f'              </body>\n' # noqa
        f'            </body>\n'
        f'          </body>\n'
        f'        </body>\n'
        f'      </body>\n'
        + "\n".join(wheel_bodies)
        + "\n    </body>\n"
        f'  </worldbody>\n'
        # Weld equality constraints for physical cargo grasp/release (#133)
        f'  <equality name=\"weld_cargo_0\" type=\"weld\" body1=\"cora_toolhead\" body2=\"cargo_0\" active=\"false\" solref=\"0.002 1\" solimp=\"0.9 0.95 0.001 0.5 2\"/>\n'
        f'  <equality name=\"weld_cargo_1\" type=\"weld\" body1=\"cora_toolhead\" body2=\"cargo_1\" active=\"false\" solref=\"0.002 1\" solimp=\"0.9 0.95 0.001 0.5 2\"/>\n'
        f'  <equality name=\"weld_cargo_2\" type=\"weld\" body1=\"cora_toolhead\" body2=\"cargo_2\" active=\"false\" solref=\"0.002 1\" solimp=\"0.9 0.95 0.001 0.5 2\"/>\n'
        f'  <actuator>\n'
        + "\n".join(actuators)
        + '\n    <position name="cora_act_yaw" joint="cora_yaw" kp="80" ctrlrange="-2.6 2.6"/>\n'
        + '    <position name="cora_act_shoulder" joint="cora_shoulder" kp="120" ctrlrange="-1.2 1.4"/>\n'
        + '    <position name="cora_act_elbow" joint="cora_elbow" kp="90" ctrlrange="-2.1 2.1"/>\n'
        + '    <position name="cora_act_wrist" joint="cora_wrist" kp="50" ctrlrange="-1.6 1.6"/>\n'
        + '    <position name="cora_act_gripper" joint="cora_gripper" kp="40" ctrlrange="-0.035 0.035"/>\n'
        + f'  </actuator>\n'
        f'  <sensor>\n'
        + "\n".join(lidar_sensors)
        + "\n  </sensor>\n"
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


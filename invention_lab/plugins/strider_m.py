"""STRIDER-M v2 Transporter (#100) plugin for the General Invention Lab (#127).

Models the articulated robotic transporter chassis, suspension, wheel drive,
and kinematic latch deck across Arctic Permafrost, Equatorial / Arid, and
Lunar (0.16g) / Martian (0.38g) environments.
"""

from __future__ import annotations

import copy
import math
from typing import Any

from invention_lab.contracts import (
    ContractValidationError,
    validate_environment,
    validate_genome as validate_genome_contract,
)
from invention_lab.plugins.base import InventionPlugin, MapElitesAxisSpec, ParameterSpec

STRIDER_MATERIAL_CATALOGS: dict[str, dict[str, dict[str, Any]]] = {
    "chassis_alloy": {
        "al_6061_t6": {"density_kg_m3": 2700.0, "yield_mpa": 276.0, "ee_mj_kg": 155.0},
        "ti_6al_4v": {"density_kg_m3": 4430.0, "yield_mpa": 880.0, "ee_mj_kg": 360.0},
        "cfrp_al_hybrid": {"density_kg_m3": 1850.0, "yield_mpa": 520.0, "ee_mj_kg": 240.0},
    },
    "wheel_tread": {
        "arctic_rubber_cleat": {"abrasion_res": 0.75, "temp_min_c": -55.0, "temp_max_c": 65.0},
        "nitinol_mesh_tire": {"abrasion_res": 1.35, "temp_min_c": -200.0, "temp_max_c": 140.0},
        "sintered_ti_grouser": {"abrasion_res": 1.25, "temp_min_c": -190.0, "temp_max_c": 130.0},
    },
    "electronics_shield": {
        "al_graded_z": {"areal_factor": 1.0, "ee_mj_kg": 170.0},
        "hdpe_borated_al": {"areal_factor": 1.45, "ee_mj_kg": 135.0},
    },
    "seal_system": {
        "epdm_single_lip": {"mult": 0.65},
        "fvmq_ptfe_eptfe": {"mult": 1.15},
        "ptfe_mos2_labyrinth": {"mult": 1.45},
    },
}

STRIDER_PARAM_SPECS: tuple[ParameterSpec, ...] = (
    ParameterSpec("wheelbase_m", "float", 1.6, 4.2, 2.6, unit="m"),
    ParameterSpec("track_width_m", "float", 1.2, 3.0, 1.9, unit="m"),
    ParameterSpec("wheel_radius_m", "float", 0.22, 0.55, 0.35, unit="m"),
    ParameterSpec("deck_height_m", "float", 0.45, 1.15, 0.68, unit="m"),
    ParameterSpec("suspension_stiffness_kn_m", "float", 12.0, 95.0, 42.0, unit="kN/m"),
    ParameterSpec("wheel_count", "choice", choices=(4, 6), default=6),
    ParameterSpec("payload_capacity_kg", "float", 150.0, 1400.0, 550.0, unit="kg"),
    ParameterSpec("motor_torque_nm", "float", 80.0, 650.0, 280.0, unit="N*m"),
    ParameterSpec("battery_kwh", "float", 8.0, 65.0, 28.0, unit="kWh"),
    ParameterSpec("seal_stages", "int", 1, 4, 3),
    ParameterSpec("shield_thickness_mm", "float", 4.0, 45.0, 14.0, unit="mm"),
)


class StriderMPlugin(InventionPlugin):
    """STRIDER-M v2 Transporter (#100) plugin backed by MuJoCo / analytical rigid-body dynamics."""

    invention_id = "strider-m-100"
    plugin_version = "1.0.0"
    display_name = "STRIDER-M v2 Transporter (#100)"

    def __init__(self) -> None:
        self._param_map = {spec.name: spec for spec in STRIDER_PARAM_SPECS}

    def parameter_specs(self) -> tuple[ParameterSpec, ...]:
        return STRIDER_PARAM_SPECS

    def material_catalogs(self) -> dict[str, dict[str, dict[str, Any]]]:
        return copy.deepcopy(STRIDER_MATERIAL_CATALOGS)

    def descriptor_axes(self) -> tuple[MapElitesAxisSpec, ...]:
        return (
            MapElitesAxisSpec("stability_ratio", 1.2, 4.5, 8, unit="ratio"),
            MapElitesAxisSpec("specific_payload_ratio", 0.3, 3.2, 8, unit="kg/kg"),
        )

    def baseline_genome(
        self,
        profile_id: str | None = None,
        body_preset: str | None = None,
        seed: int = 100,
    ) -> dict[str, Any]:
        is_space = profile_id == "lunar_martian" or body_preset in ("lunar_0.16g", "martian_0.38g")
        preset_tag = body_preset or profile_id or "earth_arctic"
        return {
            "schema_version": "1.0.0",
            "genome_id": f"strider-m-100-{preset_tag}-base-s{seed}",
            "invention_id": self.invention_id,
            "plugin_version": self.plugin_version,
            "parameters": {
                "wheelbase_m": 2.8 if is_space else 2.6,
                "track_width_m": 2.1 if is_space else 1.95,
                "wheel_radius_m": 0.38,
                "deck_height_m": 0.65,
                "suspension_stiffness_kn_m": 26.0 if is_space else 48.0,
                "wheel_count": 6,
                "payload_capacity_kg": 620.0 if is_space else 520.0,
                "motor_torque_nm": 240.0 if is_space else 320.0,
                "battery_kwh": 32.0,
                "seal_stages": 4 if is_space else 3,
                "shield_thickness_mm": 32.0 if is_space else 10.0,
            },
            "materials": {
                "chassis_alloy": "ti_6al_4v" if is_space else "al_6061_t6",
                "wheel_tread": "nitinol_mesh_tire" if is_space else "sintered_ti_grouser",
                "electronics_shield": "hdpe_borated_al" if is_space else "al_graded_z",
                "seal_system": "ptfe_mos2_labyrinth" if is_space else "fvmq_ptfe_eptfe",
            },
            "metadata": {
                "generation": 0,
                "seed": int(seed),
                "parent_ids": [],
                "origin": "seed",
                "notes": "Baseline STRIDER-M v2 transporter (#100)",
            },
        }

    def seed_genomes(
        self,
        profile_id: str | None = None,
        body_preset: str | None = None,
        seed: int = 100,
    ) -> list[dict[str, Any]]:
        base = self.baseline_genome(profile_id=profile_id, body_preset=body_preset, seed=seed)
        seeds = [base]

        compact = copy.deepcopy(base)
        compact["genome_id"] = f"{base['genome_id']}-compact"
        compact["parameters"].update(
            {
                "wheelbase_m": 2.1,
                "track_width_m": 1.65,
                "wheel_count": 4,
                "payload_capacity_kg": 340.0,
                "battery_kwh": 18.0,
            }
        )
        seeds.append(compact)

        heavy = copy.deepcopy(base)
        heavy["genome_id"] = f"{base['genome_id']}-heavy"
        heavy["parameters"].update(
            {
                "wheelbase_m": 3.5,
                "track_width_m": 2.55,
                "wheel_count": 6,
                "payload_capacity_kg": 1050.0,
                "motor_torque_nm": 480.0,
                "battery_kwh": 48.0,
            }
        )
        seeds.append(heavy)
        return seeds

    def validate_genome(self, genome: dict[str, Any]) -> dict[str, Any]:
        validate_genome_contract(genome)
        errors: list[str] = []
        if genome.get("invention_id") != self.invention_id:
            errors.append(f"genome.invention_id: expected '{self.invention_id}'")

        params = genome["parameters"]
        materials = genome["materials"]
        for pname, spec in self._param_map.items():
            if pname not in params:
                errors.append(f"genome.parameters: missing required parameter '{pname}'")
            else:
                errors.extend(spec.validate_value(params[pname], prefix="genome.parameters"))
        for extra in sorted(set(params.keys()) - set(self._param_map.keys())):
            errors.append(f"genome.parameters: unexpected parameter '{extra}'")

        for slot, catalog in STRIDER_MATERIAL_CATALOGS.items():
            if slot not in materials:
                errors.append(f"genome.materials: missing required slot '{slot}'")
            elif materials[slot] not in catalog:
                errors.append(f"genome.materials.{slot}: unknown material '{materials[slot]}'")

        if errors:
            raise ContractValidationError("genome", errors)
        return genome

    def evaluate_analytical(
        self,
        genome: dict[str, Any],
        environment: dict[str, Any],
    ) -> dict[str, Any]:
        self.validate_genome(genome)
        validate_environment(environment)

        p = genome["parameters"]
        m = genome["materials"]
        r = environment["regime"]
        t = environment["survival_thresholds"]

        wb = float(p["wheelbase_m"])
        tw = float(p["track_width_m"])
        wr = float(p["wheel_radius_m"])
        dh = float(p["deck_height_m"])
        n_wheels = int(p["wheel_count"])
        payload_kg = float(p["payload_capacity_kg"])
        torque = float(p["motor_torque_nm"])
        battery_kwh = float(p["battery_kwh"])
        stages = int(p["seal_stages"])
        shield_mm = float(p["shield_thickness_mm"])

        alloy = STRIDER_MATERIAL_CATALOGS["chassis_alloy"][m["chassis_alloy"]]
        tread = STRIDER_MATERIAL_CATALOGS["wheel_tread"][m["wheel_tread"]]
        shield = STRIDER_MATERIAL_CATALOGS["electronics_shield"][m["electronics_shield"]]
        seal = STRIDER_MATERIAL_CATALOGS["seal_system"][m["seal_system"]]

        g = float(r["gravity_m_s2"])
        chassis_mass = 95.0 + wb * tw * 0.015 * alloy["density_kg_m3"] + n_wheels * 14.0 + battery_kwh * 6.2 + shield_mm * 1.8
        total_mass = chassis_mass + payload_kg
        embodied_energy_mj = chassis_mass * alloy["ee_mj_kg"] * 0.45 + battery_kwh * 420.0

        # Gate 1: Structural & Tip-Over Stability + Torque Margin
        cg_height = dh * 0.72 + 0.15 * (payload_kg / max(1.0, total_mass))
        static_stability_fos = (tw * 0.5) / max(0.15, cg_height * math.tan(math.radians(22.0)))
        required_torque = (total_mass * g * 0.28 * wr) / max(1, n_wheels)
        torque_fos = torque / max(1.0, required_torque)
        structural_fos = min(static_stability_fos, torque_fos)
        structural_passed = structural_fos >= float(t["min_structural_fos"])

        # Gate 2: Avionics & Battery Thermal Envelope
        t_min_amb = float(r["ambient_temp_min_c"])
        t_max_amb = float(r["ambient_temp_max_c"])
        tread_ok = t_min_amb >= tread["temp_min_c"] and t_max_amb <= tread["temp_max_c"]
        core_temp = 19.5 + 0.04 * (t_max_amb + t_min_amb) * 0.5
        thermal_passed = (
            tread_ok
            and float(t["min_internal_temp_c"]) <= core_temp <= float(t["max_internal_temp_c"])
        )
        thermal_margin = (
            min(core_temp - float(t["min_internal_temp_c"]), float(t["max_internal_temp_c"]) - core_temp)
            if tread_ok
            else -15.0
        )

        # Gate 3: Electronics Radiation Shielding
        areal_g_cm2 = (shield_mm * 0.27) * shield["areal_factor"]
        dose_msv = float(r["radiation_unshielded_msv_yr"]) * math.exp(-areal_g_cm2 / 4.8)
        radiation_passed = dose_msv <= float(t["max_radiation_dose_msv_yr"])

        # Gate 4: Dust / Grime / Regolith Abrasion Seal
        dust_penalty = 0.55 + float(r["dust_abrasion_index"]) * 1.15 + float(r["electrostatic_regolith_kv"]) * 0.14
        seal_index = (stages * seal["mult"] * tread["abrasion_res"]) / max(0.5, dust_penalty)
        dust_passed = seal_index >= float(t["min_dust_seal_margin"])

        # Objectives
        fab_time_hr = 42.0 + wb * tw * 9.5 + n_wheels * 4.5 + stages * 3.0
        mtbf_hr = (12500.0 + stages * 2100.0 + shield_mm * 140.0) * tread["abrasion_res"] / (
            1.0 + float(r["dust_abrasion_index"]) * 0.4 + float(r["freeze_thaw_cycles_yr"]) * 0.001
        )

        reasons: list[str] = []
        if not structural_passed:
            reasons.append(f"structural_stress: FoS={structural_fos:.2f} < {t['min_structural_fos']}")
        if not thermal_passed:
            reasons.append(f"thermal_envelope: core={core_temp:.1f} C, tread_ok={tread_ok}")
        if not radiation_passed:
            reasons.append(f"radiation_shielding: dose={dose_msv:.2f} > {t['max_radiation_dose_msv_yr']} mSv/yr")
        if not dust_passed:
            reasons.append(f"dust_grime_abrasion: seal_index={seal_index:.2f} < {t['min_dust_seal_margin']}")

        return {
            "schema_version": "1.0.0",
            "genome_id": genome["genome_id"],
            "invention_id": self.invention_id,
            "profile_id": environment["profile_id"],
            "body_preset": environment["body_preset"],
            "evaluator_backend": "analytical-phase1",
            "qualified": len(reasons) == 0,
            "disqualification_reasons": reasons,
            "gates": {
                "structural_stress": {
                    "passed": structural_passed,
                    "metric": round(structural_fos, 4),
                    "limit": float(t["min_structural_fos"]),
                    "unit": "FoS",
                    "margin": round(structural_fos - float(t["min_structural_fos"]), 4),
                    "detail": f"Stability FoS={static_stability_fos:.2f}, torque FoS={torque_fos:.2f}",
                },
                "thermal_envelope": {
                    "passed": thermal_passed,
                    "metric": round(core_temp, 2),
                    "limit": [float(t["min_internal_temp_c"]), float(t["max_internal_temp_c"])],
                    "unit": "C",
                    "margin": round(thermal_margin, 2),
                    "detail": f"Avionics core={core_temp:.1f} C, tread_temp_ok={tread_ok}",
                },
                "radiation_shielding": {
                    "passed": radiation_passed,
                    "metric": round(dose_msv, 4),
                    "limit": float(t["max_radiation_dose_msv_yr"]),
                    "unit": "mSv/yr",
                    "margin": round(float(t["max_radiation_dose_msv_yr"]) - dose_msv, 4),
                    "detail": f"Shield={shield_mm:.1f} mm ({areal_g_cm2:.2f} g/cm2), dose={dose_msv:.2f} mSv/yr",
                },
                "dust_grime_abrasion": {
                    "passed": dust_passed,
                    "metric": round(seal_index, 4),
                    "limit": float(t["min_dust_seal_margin"]),
                    "unit": "seal_index",
                    "margin": round(seal_index - float(t["min_dust_seal_margin"]), 4),
                    "detail": f"{stages}-stage {m['seal_system']} + {m['wheel_tread']} seal_index={seal_index:.2f}",
                },
            },
            "objectives": {
                "mass_embodied_energy": {
                    "mass_kg": round(chassis_mass, 2),
                    "embodied_energy_mj": round(embodied_energy_mj, 2),
                    "score": round(embodied_energy_mj, 2),
                    "direction": "minimize",
                },
                "fabrication_time_hr": {
                    "value": round(fab_time_hr, 2),
                    "unit": "hr",
                    "direction": "minimize",
                },
                "durability_mtbf_hr": {
                    "value": round(mtbf_hr, 2),
                    "unit": "hr",
                    "direction": "maximize",
                },
                "functional_output": {
                    "payload_kg": round(payload_kg, 2),
                    "score": round(payload_kg, 2),
                    "unit": "kg",
                    "direction": "maximize",
                },
            },
            "descriptors": {
                "stability_ratio": round(tw / max(0.2, dh), 4),
                "specific_payload_ratio": round(payload_kg / max(1.0, chassis_mass), 4),
            },
            "pareto": {"rank": 1, "crowding_distance": 1.0},
        }

    def build_fieldcraft_spec(
        self,
        genome: dict[str, Any],
        environment: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "invention_id": self.invention_id,
            "note": "STRIDER-M primary physics backend is MuJoCo (invention_lab.mujoco_adapter.build_strider_mjcf)",
            "wheelbase_m": float(genome["parameters"]["wheelbase_m"]),
            "track_width_m": float(genome["parameters"]["track_width_m"]),
            "gravity_m_s2": float(environment["regime"]["gravity_m_s2"]),
        }


__all__ = ["STRIDER_MATERIAL_CATALOGS", "STRIDER_PARAM_SPECS", "StriderMPlugin"]

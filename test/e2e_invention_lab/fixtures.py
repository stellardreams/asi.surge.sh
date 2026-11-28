"""Deterministic fixtures for Manna Vault (#119) E2E tests."""

from __future__ import annotations

import copy
import json
from typing import Any

_BASE_PARAMETERS: dict[str, Any] = {
    "vault_length_m": 20.0,
    "inner_radius_m": 5.5,
    "rammed_earth_thickness_m": 0.55,
    "adobe_vault_thickness_m": 0.35,
    "regolith_shield_thickness_m": 0.0,
    "insulation_thickness_m": 0.14,
    "portal_area_m2": 16.64,
    "aeroponic_towers": 36,
    "aeroponic_tiers": 4,
    "seal_stages": 3,
    "buttress_pitch_m": 4.0,
    "geopolymer_binder_pct": 12.0,
}

_BASE_MATERIALS: dict[str, str] = {
    "primary_shell": "geopolymer_rammed_earth",
    "inner_liner": "adobe_cob_vault",
    "insulation": "aerogel_composite",
    "seal_system": "fvmq_ptfe_eptfe",
}


def reference_manna_vault_genome(
    overrides: dict[str, Any] | None = None,
    material_overrides: dict[str, str] | None = None,
    genome_id: str = "mv-119-ref-001",
    origin: str = "manual",
) -> dict[str, Any]:
    """Return a valid Manna Vault (#119) reference genome matching PROJECT.md § IC 1."""
    params = copy.deepcopy(_BASE_PARAMETERS)
    if overrides:
        params.update(overrides)

    materials = copy.deepcopy(_BASE_MATERIALS)
    if material_overrides:
        materials.update(material_overrides)

    return {
        "schema_version": "1.0.0",
        "genome_id": genome_id,
        "invention_id": "manna-vault-119",
        "plugin_version": "1.0.0",
        "parameters": params,
        "materials": materials,
        "metadata": {
            "generation": 0,
            "seed": 42,
            "parent_ids": [],
            "origin": origin,
        },
    }


def shielded_lunar_genome(
    overrides: dict[str, Any] | None = None,
    genome_id: str = "mv-119-lunar-shielded-001",
) -> dict[str, Any]:
    """Return a regolith-shielded, 3-stage-sealed Lunar/Martian Manna Vault genome."""
    merged = {
        "regolith_shield_thickness_m": 2.0,
        "insulation_thickness_m": 0.22,
        "seal_stages": 3,
        "rammed_earth_thickness_m": 0.55,
        "adobe_vault_thickness_m": 0.35,
        "geopolymer_binder_pct": 14.0,
    }
    if overrides:
        merged.update(overrides)
    return reference_manna_vault_genome(
        overrides=merged,
        material_overrides={"seal_system": "fvmq_ptfe_eptfe"},
        genome_id=genome_id,
        origin="manual",
    )


def thin_structural_fail_genome() -> dict[str, Any]:
    """Return a genome tuned to breach the structural_stress gate."""
    return reference_manna_vault_genome(
        overrides={
            "rammed_earth_thickness_m": 0.10,
            "adobe_vault_thickness_m": 0.08,
            "inner_radius_m": 8.0,
            "buttress_pitch_m": 10.0,
            "geopolymer_binder_pct": 2.0,
            "regolith_shield_thickness_m": 1.5,
        },
        genome_id="mv-119-fail-structural-001",
    )


def poor_thermal_fail_genome() -> dict[str, Any]:
    """Return a genome tuned to breach the thermal_envelope gate."""
    return reference_manna_vault_genome(
        overrides={
            "insulation_thickness_m": 0.005,
            "rammed_earth_thickness_m": 0.20,
            "adobe_vault_thickness_m": 0.10,
            "geopolymer_binder_pct": 4.0,
        },
        genome_id="mv-119-fail-thermal-001",
    )


def unshielded_radiation_fail_genome() -> dict[str, Any]:
    """Return a well-insulated/sealed unshielded genome that fails radiation off-world."""
    return reference_manna_vault_genome(
        overrides={
            "regolith_shield_thickness_m": 0.0,
            "insulation_thickness_m": 0.22,
            "seal_stages": 3,
        },
        genome_id="mv-119-fail-radiation-001",
    )


def single_stage_dust_fail_genome() -> dict[str, Any]:
    """Return a genome with single-stage sealing that fails dust_grime_abrasion in dusty regimes."""
    return reference_manna_vault_genome(
        overrides={
            "seal_stages": 1,
            "regolith_shield_thickness_m": 2.0,
            "insulation_thickness_m": 0.22,
        },
        genome_id="mv-119-fail-dust-001",
    )


_ENVIRONMENT_TEMPLATES: dict[tuple[str, str], dict[str, Any]] = {
    ("arctic_permafrost", "earth_arctic"): {
        "name": "Arctic Permafrost (Custom)",
        "description": "Sub-zero permafrost regime with heavy snow overburden and freeze-thaw cycling.",
        "regime": {
            "gravity_m_s2": 9.80665,
            "ambient_temp_min_c": -40.0,
            "ambient_temp_max_c": 8.0,
            "internal_target_min_c": 14.0,
            "internal_target_max_c": 26.0,
            "freeze_thaw_cycles_yr": 220,
            "atmospheric_pressure_kpa": 101.325,
            "snow_overburden_kpa": 15.0,
            "wind_gust_m_s": 55.0,
            "solar_flux_w_m2": 450.0,
            "radiation_unshielded_msv_yr": 0.6,
            "dust_abrasion_index": 0.25,
            "dust_particle_um": 50.0,
            "electrostatic_regolith_kv": 0.0,
            "soil_bearing_limit_kpa": 25.0,
        },
    },
    ("equatorial_arid", "earth_arid"): {
        "name": "Equatorial / Arid (Custom)",
        "description": "High-insolation arid regime with fine dust/grime ingress and diurnal expansion.",
        "regime": {
            "gravity_m_s2": 9.80665,
            "ambient_temp_min_c": 12.0,
            "ambient_temp_max_c": 45.0,
            "internal_target_min_c": 14.0,
            "internal_target_max_c": 26.0,
            "freeze_thaw_cycles_yr": 0,
            "atmospheric_pressure_kpa": 101.325,
            "snow_overburden_kpa": 0.0,
            "wind_gust_m_s": 40.0,
            "solar_flux_w_m2": 1050.0,
            "radiation_unshielded_msv_yr": 0.8,
            "dust_abrasion_index": 0.78,
            "dust_particle_um": 10.0,
            "electrostatic_regolith_kv": 0.0,
            "soil_bearing_limit_kpa": 120.0,
        },
    },
    ("lunar_martian", "lunar_0.16g"): {
        "name": "Lunar South Pole 0.16g (Custom)",
        "description": "Vacuum lunar surface with cosmic radiation, extreme delta-T, and electrostatic regolith.",
        "regime": {
            "gravity_m_s2": 1.625,
            "ambient_temp_min_c": -180.0,
            "ambient_temp_max_c": 110.0,
            "internal_target_min_c": 14.0,
            "internal_target_max_c": 26.0,
            "freeze_thaw_cycles_yr": 26,
            "atmospheric_pressure_kpa": 0.0,
            "snow_overburden_kpa": 0.0,
            "wind_gust_m_s": 0.0,
            "solar_flux_w_m2": 1361.0,
            "radiation_unshielded_msv_yr": 420.0,
            "dust_abrasion_index": 0.95,
            "dust_particle_um": 20.0,
            "electrostatic_regolith_kv": 4.5,
            "soil_bearing_limit_kpa": 80.0,
        },
    },
    ("lunar_martian", "martian_0.38g"): {
        "name": "Martian Planitia 0.38g (Custom)",
        "description": "Low-pressure CO2 Martian surface with fine abrasive dust and solar/cosmic radiation.",
        "regime": {
            "gravity_m_s2": 3.721,
            "ambient_temp_min_c": -125.0,
            "ambient_temp_max_c": 22.0,
            "internal_target_min_c": 14.0,
            "internal_target_max_c": 26.0,
            "freeze_thaw_cycles_yr": 365,
            "atmospheric_pressure_kpa": 0.61,
            "snow_overburden_kpa": 0.0,
            "wind_gust_m_s": 30.0,
            "solar_flux_w_m2": 590.0,
            "radiation_unshielded_msv_yr": 240.0,
            "dust_abrasion_index": 0.85,
            "dust_particle_um": 5.0,
            "electrostatic_regolith_kv": 1.8,
            "soil_bearing_limit_kpa": 100.0,
        },
    },
}

_DEFAULT_PRESET_FOR_PROFILE: dict[str, str] = {
    "arctic_permafrost": "earth_arctic",
    "equatorial_arid": "earth_arid",
    "lunar_martian": "lunar_0.16g",
}

_DEFAULT_THRESHOLDS: dict[str, float] = {
    "min_structural_fos": 1.5,
    "max_bearing_pressure_kpa": 25.0,
    "min_internal_temp_c": 10.0,
    "max_internal_temp_c": 30.0,
    "max_thermal_cycle_stress_ratio": 0.85,
    "max_radiation_dose_msv_yr": 50.0,
    "min_dust_seal_margin": 1.0,
}


def custom_environment_payload(
    profile_id: str = "arctic_permafrost",
    body_preset: str | None = None,
    regime_overrides: dict[str, Any] | None = None,
    threshold_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a schema-valid custom environment.json payload with optional overrides."""
    resolved_preset = body_preset or _DEFAULT_PRESET_FOR_PROFILE.get(profile_id, "earth_arctic")
    template = _ENVIRONMENT_TEMPLATES.get((profile_id, resolved_preset))
    if template is None:
        template = _ENVIRONMENT_TEMPLATES[("arctic_permafrost", "earth_arctic")]

    regime = copy.deepcopy(template["regime"])
    if regime_overrides:
        regime.update(regime_overrides)

    thresholds = copy.deepcopy(_DEFAULT_THRESHOLDS)
    if resolved_preset != "earth_arctic" and "soil_bearing_limit_kpa" in regime:
        thresholds["max_bearing_pressure_kpa"] = regime["soil_bearing_limit_kpa"]
    if threshold_overrides:
        thresholds.update(threshold_overrides)

    return {
        "schema_version": "1.0.0",
        "profile_id": profile_id,
        "name": template["name"],
        "body_preset": resolved_preset,
        "description": template["description"],
        "regime": regime,
        "survival_thresholds": thresholds,
    }


def malformed_genome_cases() -> dict[str, str]:
    """Return labeled invalid genome JSON strings covering all contract boundary errors."""
    cases: dict[str, str] = {}

    nan_doc = reference_manna_vault_genome(genome_id="mv-bad-nan")
    nan_doc["parameters"]["vault_length_m"] = "__NAN_SENTINEL__"
    cases["nan_float"] = json.dumps(nan_doc).replace('"__NAN_SENTINEL__"', "NaN")

    inf_doc = reference_manna_vault_genome(genome_id="mv-bad-inf")
    inf_doc["parameters"]["vault_length_m"] = "__INF_SENTINEL__"
    cases["inf_float"] = json.dumps(inf_doc).replace('"__INF_SENTINEL__"', "Infinity")

    cases["truncated_json"] = '{"schema_version": "1.0.0", "genome_id": "mv-truncated"'
    cases["empty_object"] = "{}"

    missing_len = reference_manna_vault_genome(genome_id="mv-bad-missing-len")
    del missing_len["parameters"]["vault_length_m"]
    cases["missing_vault_length"] = json.dumps(missing_len)

    wrong_towers = reference_manna_vault_genome(
        overrides={"aeroponic_towers": 36.7},
        genome_id="mv-bad-towers-float",
    )
    cases["wrong_type_towers_float"] = json.dumps(wrong_towers)

    neg_len = reference_manna_vault_genome(
        overrides={"vault_length_m": -5.0},
        genome_id="mv-bad-neg-len",
    )
    cases["negative_length"] = json.dumps(neg_len)

    zero_rad = reference_manna_vault_genome(
        overrides={"inner_radius_m": 0.0},
        genome_id="mv-bad-zero-radius",
    )
    cases["zero_radius"] = json.dumps(zero_rad)

    high_binder = reference_manna_vault_genome(
        overrides={"geopolymer_binder_pct": 120.0},
        genome_id="mv-bad-binder",
    )
    cases["excessive_binder_pct"] = json.dumps(high_binder)

    zero_seals = reference_manna_vault_genome(
        overrides={"seal_stages": 0},
        genome_id="mv-bad-seals",
    )
    cases["zero_seal_stages"] = json.dumps(zero_seals)

    bad_ver = reference_manna_vault_genome(genome_id="mv-bad-schema-ver")
    bad_ver["schema_version"] = "99.0.0"
    cases["unknown_schema_version"] = json.dumps(bad_ver)

    bad_inv = reference_manna_vault_genome(genome_id="mv-bad-invention")
    bad_inv["invention_id"] = "warp-drive-999"
    cases["unknown_invention_id"] = json.dumps(bad_inv)

    bad_mat = reference_manna_vault_genome(
        material_overrides={"primary_shell": "unobtainium_999"},
        genome_id="mv-bad-material",
    )
    cases["unknown_material"] = json.dumps(bad_mat)

    return cases

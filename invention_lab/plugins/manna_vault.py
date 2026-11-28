"""Manna Vault (#119) Reference Invention Plugin for the General Invention Lab.

Grounded in:
- `cad_and_blender/freecad/amu_surface/surface_manna_machine_v1.py`
- `plans/plan-earthen-bio-habitats.md`
- `plans/SPACE_FLOURISHING_FRAMEWORK.md` (zero insect farming invariant)
- `cad_and_blender/tangency_eval/manna_vault_thermal_structural_sim.json`
"""

from __future__ import annotations

import copy
import math
import re
from typing import Any

from invention_lab.contracts import (
    SCHEMA_VERSION,
    ContractValidationError,
    validate_environment,
    validate_genome as validate_genome_contract,
)
from invention_lab.plugins.base import InventionPlugin, MapElitesAxisSpec, ParameterSpec

FORBIDDEN_INSECT_TOKENS: tuple[str, ...] = (
    "insect",
    "entomo",
    "cricket",
    "mealworm",
    "bsf",
    "black_soldier_fly",
    "larvae",
    "larva",
    "maggot",
    "chitin_feed",
    "silkworm",
    "locust",
    "grasshopper",
    "cockroach",
)

_NEGATED_INSECT_RE = re.compile(
    r"\b(?:zero|no|non|without|excluding|excludes|exclude|ban|banned|free\s+of)\s*[-_ ]*"
    r"(?:insect(?:s|[-_ ]*farming)?|entomo\w*|cricket\w*|mealworm\w*|bsf|larvae?)\b"
    r"|\binsect[-_ ]*free\b",
    re.IGNORECASE,
)

_FORBIDDEN_TOKEN_RE = re.compile(
    r"(?:^|[^a-z0-9])("
    + "|".join(re.escape(tok) for tok in FORBIDDEN_INSECT_TOKENS)
    + r"s?)(?:$|[^a-z0-9])",
    re.IGNORECASE,
)

PRIMARY_SHELL_CATALOG: dict[str, dict[str, Any]] = {
    "geopolymer_rammed_earth": {
        "rho": 2150.0,
        "E": 4500.0,
        "nu": 0.22,
        "sigma_c": 18.5,
        "sigma_t": 2.20,
        "k": 0.65,
        "cp": 920.0,
        "alpha": 8.5e-6,
        "emb_e": 0.85,
        "rate": 1.60,
        "freeze_thaw": 0.92,
        "mtbf_mult": 1.15,
    },
    "lime_pozzolan_rammed_earth": {
        "rho": 1950.0,
        "E": 2400.0,
        "nu": 0.24,
        "sigma_c": 9.5,
        "sigma_t": 0.95,
        "k": 0.58,
        "cp": 900.0,
        "alpha": 1.05e-5,
        "emb_e": 0.48,
        "rate": 1.90,
        "freeze_thaw": 0.45,
        "mtbf_mult": 0.80,
    },
    "sintered_basalt_cermet": {
        "rho": 2950.0,
        "E": 78000.0,
        "nu": 0.24,
        "sigma_c": 320.0,
        "sigma_t": 185.0,
        "k": 2.15,
        "cp": 840.0,
        "alpha": 7.8e-6,
        "emb_e": 4.20,
        "rate": 0.45,
        "freeze_thaw": 0.98,
        "mtbf_mult": 1.40,
    },
    "stabilized_permafrost_earth": {
        "rho": 2050.0,
        "E": 3200.0,
        "nu": 0.23,
        "sigma_c": 13.5,
        "sigma_t": 1.50,
        "k": 0.62,
        "cp": 940.0,
        "alpha": 9.2e-6,
        "emb_e": 0.62,
        "rate": 1.75,
        "freeze_thaw": 0.78,
        "mtbf_mult": 0.98,
    },
}

INNER_LINER_CATALOG: dict[str, dict[str, Any]] = {
    "adobe_cob_vault": {
        "rho": 1650.0,
        "E": 1200.0,
        "nu": 0.25,
        "sigma_c": 5.5,
        "sigma_t": 0.70,
        "k": 0.38,
        "cp": 1050.0,
        "alpha": 9.0e-6,
        "emb_e": 0.25,
        "rate": 1.25,
        "mtbf_mult": 0.85,
    },
    "geopolymer_shotcrete_liner": {
        "rho": 2100.0,
        "E": 12000.0,
        "nu": 0.21,
        "sigma_c": 28.0,
        "sigma_t": 3.20,
        "k": 0.82,
        "cp": 900.0,
        "alpha": 8.0e-6,
        "emb_e": 1.35,
        "rate": 1.50,
        "mtbf_mult": 1.10,
    },
    "cryo_316l_clad_adobe": {
        "rho": 2250.0,
        "E": 24000.0,
        "nu": 0.26,
        "sigma_c": 42.0,
        "sigma_t": 18.00,
        "k": 0.75,
        "cp": 880.0,
        "alpha": 9.5e-6,
        "emb_e": 2.60,
        "rate": 0.90,
        "mtbf_mult": 1.30,
    },
}

INSULATION_CATALOG: dict[str, dict[str, Any]] = {
    "aerogel_composite": {
        "rho": 130.0,
        "k_base": 0.018,
        "cp": 1000.0,
        "emb_e": 48.0,
        "rate": 4.5,
        "T_min": -200.0,
        "T_max": 450.0,
        "mtbf_mult": 1.15,
    },
    "cellulose_straw_bale": {
        "rho": 110.0,
        "k_base": 0.042,
        "cp": 1800.0,
        "emb_e": 1.8,
        "rate": 8.0,
        "T_min": -55.0,
        "T_max": 85.0,
        "mtbf_mult": 0.70,
    },
    "mli_perlite_vacuum": {
        "rho": 95.0,
        "k_base": 0.009,
        "cp": 840.0,
        "emb_e": 65.0,
        "rate": 2.5,
        "T_min": -220.0,
        "T_max": 300.0,
        "mtbf_mult": 1.12,
    },
    "foam_glass_regolith": {
        "rho": 165.0,
        "k_base": 0.045,
        "cp": 850.0,
        "emb_e": 12.0,
        "rate": 5.5,
        "T_min": -200.0,
        "T_max": 400.0,
        "mtbf_mult": 1.25,
    },
}

SEAL_SYSTEM_CATALOG: dict[str, dict[str, Any]] = {
    "fvmq_ptfe_eptfe": {
        "eff": 1.35,
        "abrasion_res": 1.30,
        "esd_dissip": 0.95,
        "T_min": -200.0,
        "T_max": 250.0,
        "mass_stage_kg": 42.0,
        "ee_stage_mj": 2400.0,
        "hr_stage": 6.0,
        "mtbf_mult": 1.25,
    },
    "epdm_double_lip": {
        "eff": 0.85,
        "abrasion_res": 0.78,
        "esd_dissip": 0.35,
        "T_min": -45.0,
        "T_max": 120.0,
        "mass_stage_kg": 28.0,
        "ee_stage_mj": 950.0,
        "hr_stage": 3.0,
        "mtbf_mult": 0.80,
    },
    "ptfe_mos2_labyrinth": {
        "eff": 1.55,
        "abrasion_res": 1.60,
        "esd_dissip": 1.40,
        "T_min": -220.0,
        "T_max": 260.0,
        "mass_stage_kg": 56.0,
        "ee_stage_mj": 3800.0,
        "hr_stage": 9.5,
        "mtbf_mult": 1.40,
    },
}

MANNA_VAULT_MATERIAL_CATALOGS: dict[str, dict[str, dict[str, Any]]] = {
    "primary_shell": PRIMARY_SHELL_CATALOG,
    "inner_liner": INNER_LINER_CATALOG,
    "insulation": INSULATION_CATALOG,
    "seal_system": SEAL_SYSTEM_CATALOG,
}

MANNA_VAULT_PARAMETERS: tuple[ParameterSpec, ...] = (
    ParameterSpec(
        name="vault_length_m",
        kind="float",
        low=8.0,
        high=36.0,
        default=20.0,
        unit="m",
        description="Habitat longitudinal length",
    ),
    ParameterSpec(
        name="inner_radius_m",
        kind="float",
        low=2.5,
        high=7.5,
        default=5.5,
        unit="m",
        description="Clear internal catenary/arch radius",
    ),
    ParameterSpec(
        name="rammed_earth_thickness_m",
        kind="float",
        low=0.15,
        high=1.20,
        default=0.55,
        unit="m",
        description="Outer monolithic rammed earth / shield shell thickness",
    ),
    ParameterSpec(
        name="adobe_vault_thickness_m",
        kind="float",
        low=0.10,
        high=0.80,
        default=0.35,
        unit="m",
        description="Inner 3D-printed earthen vault / liner thickness",
    ),
    ParameterSpec(
        name="regolith_shield_thickness_m",
        kind="float",
        low=0.0,
        high=3.00,
        default=0.0,
        unit="m",
        description="In-situ sintered/packed regolith overburden thickness",
    ),
    ParameterSpec(
        name="insulation_thickness_m",
        kind="float",
        low=0.01,
        high=0.45,
        default=0.12,
        unit="m",
        description="Thermal insulation layer thickness",
    ),
    ParameterSpec(
        name="portal_area_m2",
        kind="float",
        low=4.0,
        high=28.0,
        default=16.64,
        unit="m2",
        description="Rover/equipment airlock portal cross-sectional area (5.20 x 3.20 m baseline)",
    ),
    ParameterSpec(
        name="aeroponic_towers",
        kind="int",
        low=8,
        high=84,
        default=36,
        unit="towers",
        description="Vertical aeroponic polyculture towers (zero insects)",
    ),
    ParameterSpec(
        name="aeroponic_tiers",
        kind="int",
        low=2,
        high=7,
        default=4,
        unit="tiers",
        description="Foliage tiers per aeroponic tower",
    ),
    ParameterSpec(
        name="seal_stages",
        kind="int",
        low=1,
        high=5,
        default=3,
        unit="stages",
        description="Multi-stage labyrinth / gasket dust seal barriers",
    ),
    ParameterSpec(
        name="buttress_pitch_m",
        kind="float",
        low=2.0,
        high=8.0,
        default=4.0,
        unit="m",
        description="Lateral buttress and thermosiphon pile spacing",
    ),
    ParameterSpec(
        name="geopolymer_binder_pct",
        kind="float",
        low=4.0,
        high=20.0,
        default=12.0,
        unit="pct",
        description="Potassium-silicate alkali-activated geopolymer binder weight %",
    ),
    ParameterSpec(
        name="active_thermal_loop",
        kind="bool",
        default=True,
        unit="bool",
        description="Closed-loop heat pump and dehumidification HVAC loop",
    ),
)

MANNA_VAULT_AXES: tuple[MapElitesAxisSpec, ...] = (
    MapElitesAxisSpec(
        name="shell_areal_density_g_cm2",
        min_val=50.0,
        max_val=400.0,
        bins=8,
        unit="g/cm2",
        description="Effective radiation and thermal mass areal density of vault shell",
    ),
    MapElitesAxisSpec(
        name="specific_yield_kg_per_m3",
        min_val=5.0,
        max_val=30.0,
        bins=8,
        unit="kg/(m3*yr)",
        description="Annual polyculture crop yield per habitable m3",
    ),
)


def _r(value: float, digits: int = 6) -> float:
    val = round(float(value), digits)
    return 0.0 if val == 0.0 else val


def _contains_forbidden_insect_token(text: str, *, allow_negated: bool = False) -> str | None:
    cleaned = _NEGATED_INSECT_RE.sub(" ", text) if allow_negated else text
    match = _FORBIDDEN_TOKEN_RE.search(cleaned)
    if match:
        return match.group(1).lower()
    lowered = cleaned.lower()
    for tok in ("insect", "entomo", "cricket", "mealworm", "black_soldier_fly", "larvae", "maggot"):
        if tok in lowered:
            return tok
    return None


class MannaVaultPlugin(InventionPlugin):
    """Reference plugin for Manna Vault (#119) — Zero-insect polyculture earthen habitat."""

    invention_id = "manna-vault-119"
    plugin_version = "1.0.0"
    display_name = "Manna Vault (#119) — Earthen Polyculture Habitat"

    def __init__(self) -> None:
        self._param_map = {spec.name: spec for spec in MANNA_VAULT_PARAMETERS}

    def parameter_specs(self) -> tuple[ParameterSpec, ...]:
        return MANNA_VAULT_PARAMETERS

    def material_catalogs(self) -> dict[str, dict[str, dict[str, Any]]]:
        return MANNA_VAULT_MATERIAL_CATALOGS

    def descriptor_axes(self) -> tuple[MapElitesAxisSpec, ...]:
        return MANNA_VAULT_AXES

    def baseline_genome(
        self,
        profile_id: str | None = None,
        body_preset: str | None = None,
        seed: int = 42,
    ) -> dict[str, Any]:
        is_space = (
            profile_id == "lunar_martian"
            or body_preset in ("lunar_0.16g", "martian_0.38g")
            or profile_id in ("lunar_0.16g", "martian_0.38g")
        )
        is_arid = profile_id == "equatorial_arid" or body_preset == "earth_arid"

        params: dict[str, Any] = {
            "vault_length_m": 20.0,
            "inner_radius_m": 5.5,
            "rammed_earth_thickness_m": 0.55,
            "adobe_vault_thickness_m": 0.35,
            "regolith_shield_thickness_m": 0.85 if is_space else 0.0,
            "insulation_thickness_m": 0.16 if is_space else 0.12,
            "portal_area_m2": 12.0 if is_space else 16.64,
            "aeroponic_towers": 36,
            "aeroponic_tiers": 4,
            "seal_stages": 4 if (is_space or is_arid) else 3,
            "buttress_pitch_m": 4.0,
            "geopolymer_binder_pct": 12.0,
            "active_thermal_loop": True,
        }
        materials = {
            "primary_shell": "geopolymer_rammed_earth",
            "inner_liner": "cryo_316l_clad_adobe" if is_space else "adobe_cob_vault",
            "insulation": "mli_perlite_vacuum" if is_space else "aerogel_composite",
            "seal_system": "ptfe_mos2_labyrinth" if is_space else "fvmq_ptfe_eptfe",
        }
        gid_tag = body_preset or profile_id or "baseline"
        gid_tag = re.sub(r"[^A-Za-z0-9._-]+", "-", gid_tag)
        return {
            "schema_version": SCHEMA_VERSION,
            "genome_id": f"mv-119-{gid_tag}-001",
            "invention_id": self.invention_id,
            "plugin_version": self.plugin_version,
            "parameters": params,
            "materials": materials,
            "metadata": {
                "generation": 0,
                "seed": int(seed),
                "parent_ids": [],
                "origin": "seed",
                "notes": "Baseline Manna Vault (#119) configuration (plant-only closed-loop aeroponics)",
            },
        }

    def seed_genomes(
        self,
        profile_id: str | None = None,
        body_preset: str | None = None,
        seed: int = 42,
    ) -> list[dict[str, Any]]:
        """Return diverse valid seed genomes covering low-mass, balanced, and high-yield corners."""
        base = self.baseline_genome(profile_id=profile_id, body_preset=body_preset, seed=seed)
        seeds: list[dict[str, Any]] = [base]

        is_space = (
            profile_id == "lunar_martian"
            or body_preset in ("lunar_0.16g", "martian_0.38g")
            or profile_id in ("lunar_0.16g", "martian_0.38g")
        )

        # Seed 2: Lightweight compact high-efficiency unit
        compact = copy.deepcopy(base)
        compact["genome_id"] = f"{base['genome_id']}-compact"
        compact["parameters"].update(
            {
                "vault_length_m": 12.0,
                "inner_radius_m": 3.8,
                "rammed_earth_thickness_m": 0.40,
                "adobe_vault_thickness_m": 0.25,
                "regolith_shield_thickness_m": 0.65 if is_space else 0.0,
                "insulation_thickness_m": 0.14 if is_space else 0.10,
                "portal_area_m2": 8.5,
                "aeroponic_towers": 18,
                "aeroponic_tiers": 4,
                "seal_stages": 4 if is_space else 3,
                "buttress_pitch_m": 3.0,
                "geopolymer_binder_pct": 14.0,
            }
        )
        seeds.append(compact)

        # Seed 3: High-yield agricultural polyculture vault
        high_yield = copy.deepcopy(base)
        high_yield["genome_id"] = f"{base['genome_id']}-highyield"
        high_yield["parameters"].update(
            {
                "vault_length_m": 30.0,
                "inner_radius_m": 6.6,
                "rammed_earth_thickness_m": 0.70,
                "adobe_vault_thickness_m": 0.42,
                "regolith_shield_thickness_m": 1.15 if is_space else 0.15,
                "insulation_thickness_m": 0.22 if is_space else 0.18,
                "portal_area_m2": 14.0,
                "aeroponic_towers": 64,
                "aeroponic_tiers": 6,
                "seal_stages": 5 if is_space else 4,
                "buttress_pitch_m": 2.8,
                "geopolymer_binder_pct": 16.0,
            }
        )
        high_yield["materials"].update(
            {
                "primary_shell": "sintered_basalt_cermet" if is_space else "geopolymer_rammed_earth",
                "inner_liner": "cryo_316l_clad_adobe" if is_space else "geopolymer_shotcrete_liner",
                "seal_system": "ptfe_mos2_labyrinth",
            }
        )
        seeds.append(high_yield)

        # Seed 4: Low embodied-energy terrestrial / moderate regolith shield variant
        low_ee = copy.deepcopy(base)
        low_ee["genome_id"] = f"{base['genome_id']}-lowee"
        low_ee["parameters"].update(
            {
                "vault_length_m": 16.0,
                "inner_radius_m": 4.8,
                "rammed_earth_thickness_m": 0.50,
                "adobe_vault_thickness_m": 0.30,
                "regolith_shield_thickness_m": 0.90 if is_space else 0.0,
                "insulation_thickness_m": 0.18,
                "portal_area_m2": 10.0,
                "aeroponic_towers": 28,
                "aeroponic_tiers": 5,
                "seal_stages": 4 if is_space else 3,
                "buttress_pitch_m": 3.2,
                "geopolymer_binder_pct": 10.5,
            }
        )
        low_ee["materials"].update(
            {
                "primary_shell": "geopolymer_rammed_earth" if is_space else "stabilized_permafrost_earth",
                "inner_liner": "geopolymer_shotcrete_liner" if is_space else "adobe_cob_vault",
                "insulation": "foam_glass_regolith",
                "seal_system": "fvmq_ptfe_eptfe",
            }
        )
        seeds.append(low_ee)

        # Seed 5: High-durability deep-shielding fortress
        fortress = copy.deepcopy(base)
        fortress["genome_id"] = f"{base['genome_id']}-fortress"
        fortress["parameters"].update(
            {
                "vault_length_m": 24.0,
                "inner_radius_m": 5.2,
                "rammed_earth_thickness_m": 0.85,
                "adobe_vault_thickness_m": 0.45,
                "regolith_shield_thickness_m": 1.60 if is_space else 0.25,
                "insulation_thickness_m": 0.26,
                "portal_area_m2": 9.0,
                "aeroponic_towers": 44,
                "aeroponic_tiers": 5,
                "seal_stages": 5,
                "buttress_pitch_m": 2.4,
                "geopolymer_binder_pct": 17.5,
            }
        )
        fortress["materials"].update(
            {
                "primary_shell": "sintered_basalt_cermet",
                "inner_liner": "cryo_316l_clad_adobe",
                "insulation": "aerogel_composite",
                "seal_system": "ptfe_mos2_labyrinth",
            }
        )
        seeds.append(fortress)

        return seeds

    def validate_genome(self, genome: dict[str, Any]) -> dict[str, Any]:
        validate_genome_contract(genome)
        errors: list[str] = []

        if genome.get("invention_id") != self.invention_id:
            errors.append(
                f"genome.invention_id: expected '{self.invention_id}', got {genome.get('invention_id')!r}"
            )

        # Zero insect farming invariant across genome_id, parameters, materials, and metadata
        gid = genome.get("genome_id", "")
        if isinstance(gid, str):
            hit = _contains_forbidden_insect_token(gid)
            if hit:
                errors.append(
                    f"genome.genome_id: forbidden insect-farming reference '{hit}' violates SPACE_FLOURISHING_FRAMEWORK"
                )

        params = genome.get("parameters", {})
        for k, v in params.items():
            if isinstance(k, str):
                hit = _contains_forbidden_insect_token(k)
                if hit:
                    errors.append(
                        f"genome.parameters.{k}: forbidden insect-farming key '{hit}' violates SPACE_FLOURISHING_FRAMEWORK"
                    )
            if isinstance(v, str):
                hit = _contains_forbidden_insect_token(v)
                if hit:
                    errors.append(
                        f"genome.parameters.{k}: forbidden insect-farming value '{hit}' violates SPACE_FLOURISHING_FRAMEWORK"
                    )

        materials = genome.get("materials", {})
        for k, v in materials.items():
            if isinstance(k, str):
                hit = _contains_forbidden_insect_token(k)
                if hit:
                    errors.append(
                        f"genome.materials.{k}: forbidden insect-farming key '{hit}'"
                    )
            if isinstance(v, str):
                hit = _contains_forbidden_insect_token(v)
                if hit:
                    errors.append(
                        f"genome.materials.{k}: forbidden insect-farming material '{hit}'"
                    )

        meta = genome.get("metadata", {})
        notes = meta.get("notes")
        if isinstance(notes, str):
            hit = _contains_forbidden_insect_token(notes, allow_negated=True)
            if hit:
                errors.append(
                    f"genome.metadata.notes: forbidden insect-farming reference '{hit}' violates SPACE_FLOURISHING_FRAMEWORK"
                )

        expected_param_names = set(self._param_map.keys())
        optional_param_names = {"active_thermal_loop"}
        actual_param_names = set(params.keys())
        for missing in sorted((expected_param_names - optional_param_names) - actual_param_names):
            errors.append(f"genome.parameters: missing required Manna Vault parameter '{missing}'")
        for extra in sorted(actual_param_names - expected_param_names):
            errors.append(f"genome.parameters: unexpected parameter '{extra}' for Manna Vault")

        for pname, spec in self._param_map.items():
            if pname in params:
                errors.extend(spec.validate_value(params[pname], prefix="genome.parameters"))

        expected_mat_slots = set(MANNA_VAULT_MATERIAL_CATALOGS.keys())
        actual_mat_slots = set(materials.keys())
        for missing in sorted(expected_mat_slots - actual_mat_slots):
            errors.append(f"genome.materials: missing required material slot '{missing}'")
        for extra in sorted(actual_mat_slots - expected_mat_slots):
            errors.append(f"genome.materials: unexpected material slot '{extra}'")

        for slot, catalog in MANNA_VAULT_MATERIAL_CATALOGS.items():
            if slot in materials:
                mat_id = materials[slot]
                if mat_id not in catalog:
                    errors.append(
                        f"genome.materials.{slot}: unknown material '{mat_id}'. "
                        f"Expected one of: {sorted(catalog.keys())}"
                    )

        if errors:
            raise ContractValidationError("genome", errors)
        return genome

    def evaluate_analytical(
        self,
        genome: dict[str, Any],
        environment: dict[str, Any],
    ) -> dict[str, Any]:
        """Compute deterministic closed-form physics for Manna Vault (#119).

        Mirrors `lab/engine.js` equations 1:1 using only standard math operations.
        """
        self.validate_genome(genome)
        validate_environment(environment)

        p = genome["parameters"]
        mats = genome["materials"]
        regime = environment["regime"]
        thresholds = environment["survival_thresholds"]

        L = float(p["vault_length_m"])
        R = float(p["inner_radius_m"])
        t_re = float(p["rammed_earth_thickness_m"])
        t_ad = float(p["adobe_vault_thickness_m"])
        t_reg = float(p["regolith_shield_thickness_m"])
        t_ins = float(p["insulation_thickness_m"])
        A_port = float(p["portal_area_m2"])
        towers = int(p["aeroponic_towers"])
        tiers = int(p["aeroponic_tiers"])
        stages = int(p["seal_stages"])
        pitch = float(p["buttress_pitch_m"])
        binder = float(p["geopolymer_binder_pct"])
        active = bool(p.get("active_thermal_loop", True))

        shell = PRIMARY_SHELL_CATALOG[mats["primary_shell"]]
        liner = INNER_LINER_CATALOG[mats["inner_liner"]]
        ins = INSULATION_CATALOG[mats["insulation"]]
        seal = SEAL_SYSTEM_CATALOG[mats["seal_system"]]

        g = float(regime["gravity_m_s2"])
        T_amb_min = float(regime["ambient_temp_min_c"])
        T_amb_max = float(regime["ambient_temp_max_c"])
        T_tgt_min = float(regime["internal_target_min_c"])
        T_tgt_max = float(regime["internal_target_max_c"])
        freeze_thaw = int(regime["freeze_thaw_cycles_yr"])
        P_atm = float(regime["atmospheric_pressure_kpa"])
        snow_kpa = float(regime["snow_overburden_kpa"])
        wind_ms = float(regime["wind_gust_m_s"])
        solar_wm2 = float(regime["solar_flux_w_m2"])
        rad_unshielded = float(regime["radiation_unshielded_msv_yr"])
        dust_idx = float(regime["dust_abrasion_index"])
        dust_um = float(regime["dust_particle_um"])
        esd_kv = float(regime["electrostatic_regolith_kv"])
        soil_limit_kpa = float(regime["soil_bearing_limit_kpa"])

        min_fos_req = float(thresholds["min_structural_fos"])
        max_bearing_kpa = float(thresholds["max_bearing_pressure_kpa"])
        min_in_temp = float(thresholds["min_internal_temp_c"])
        max_in_temp = float(thresholds["max_internal_temp_c"])
        max_cycle_ratio = float(thresholds["max_thermal_cycle_stress_ratio"])
        max_rad_dose = float(thresholds["max_radiation_dose_msv_yr"])
        min_dust_margin = float(thresholds["min_dust_seal_margin"])

        # 1. Geometry & Mass
        R_out = R + t_ad + t_ins + t_re
        V_ad = math.pi * (R + 0.5 * t_ad) * t_ad * L + max(0.0, 0.5 * math.pi * R * R - A_port) * t_ad
        V_ins = math.pi * (R + t_ad + 0.5 * t_ins) * t_ins * L + max(0.0, 0.5 * math.pi * R * R - A_port) * t_ins
        n_buttresses = 2.0 * (math.floor(L / pitch) + 1.0)
        V_buttress = n_buttresses * (1.10 * 0.75 * 0.75 * R)
        V_re = (
            0.65 * math.pi * (R + t_ad + t_ins + 0.5 * t_re) * t_re * L
            + max(0.0, 0.5 * math.pi * R_out * R_out - A_port) * t_re * 0.8
            + V_buttress
        )
        V_reg = (
            math.pi * (R_out + 0.5 * t_reg) * t_reg * L
            + 0.5 * math.pi * ((R_out + t_reg) ** 2 - R_out ** 2) * t_reg
        )
        V_slab = (2.0 * R + 2.0 * t_re) * L * 0.20

        mass_re = V_re * shell["rho"]
        mass_ad = V_ad * liner["rho"]
        mass_ins = V_ins * ins["rho"]
        mass_reg = V_reg * 1800.0
        mass_slab = V_slab * 2200.0
        mass_internal = (
            towers * tiers * 38.0
            + stages * seal["mass_stage_kg"]
            + (1800.0 if active else 350.0)
            + 2500.0
        )
        total_mass_kg = mass_re + mass_ad + mass_ins + mass_reg + mass_slab + mass_internal

        # 2. Gate 1: structural_stress
        binder_factor = min(1.35, max(0.35, (binder / 12.0) ** 0.75))
        buttress_factor = 1.0 + 0.25 * (4.0 / pitch)
        sc_eff = shell["sigma_c"] * binder_factor
        st_eff = liner["sigma_t"] + 0.35 * shell["sigma_t"] * binder_factor

        p_snow = 0.65 * snow_kpa
        p_wind = 0.613 * (wind_ms ** 2) / 1000.0 * 0.8
        p_reg = t_reg * 1800.0 * g / 1000.0
        p_dead = (0.65 * t_re * shell["rho"] + t_ad * liner["rho"]) * g / 1000.0
        p_ext = p_snow + p_wind + p_reg + p_dead

        portal_conc = 1.0 + 0.65 * (A_port / max(10.0, math.pi * R * 4.0))
        sigma_comp_mpa = (
            p_ext * R / max(0.05, 0.8 * t_re + 0.6 * t_ad) * 3.8 * portal_conc / buttress_factor
        ) / 1000.0
        fos_comp = sc_eff / max(0.01, sigma_comp_mpa)

        p_int_target = 70.0 if P_atm < 20.0 else P_atm
        net_p_tens = max(0.0, (p_int_target - P_atm) - (p_reg + p_dead))
        if net_p_tens == 0.0:
            fos_tens = 50.0
        else:
            sigma_tens_mpa = (net_p_tens * R / max(0.05, t_ad + 0.5 * t_re) * portal_conc) / 1000.0
            fos_tens = st_eff / max(0.005, sigma_tens_mpa)

        A_footing = (2.0 * R_out + 2.4) * (L + 1.6)
        pile_share = min(0.50, 0.38 * (4.0 / pitch)) if soil_limit_kpa <= 35.0 else 0.15
        bearing_kpa = (
            (total_mass_kg * g / 1000.0 + (p_snow + 0.3 * p_wind) * (2.0 * R_out * L))
            * (1.0 - pile_share)
        ) / A_footing
        fos_bearing = min_fos_req * (max_bearing_kpa / max(0.1, bearing_kpa))

        fos_metric = min(fos_comp, fos_tens, fos_bearing)
        struct_passed = fos_metric >= min_fos_req
        struct_margin = fos_metric - min_fos_req

        # 3. Gate 2: thermal_envelope
        A_env = math.pi * (R + t_ad + 0.5 * t_re) * L + math.pi * (R_out ** 2)
        k_ins_eff = ins["k_base"] * (
            2.5 if (mats["insulation"] == "mli_perlite_vacuum" and P_atm > 10.0) else 1.0
        )
        k_reg = 0.15 if P_atm < 2.0 else 0.45
        R_wall = (
            0.75 * t_re / shell["k"]
            + t_ad / liner["k"]
            + t_ins / k_ins_eff
            + t_reg / k_reg
            + 0.17
        )
        R_portal = 0.25 + 0.22 * stages
        f_port = min(0.45, A_port / max(20.0, A_env))
        UA = max(1.0, ((1.0 - f_port) / R_wall + f_port / R_portal) * A_env)
        C_th = (
            mass_re * shell["cp"]
            + mass_ad * liner["cp"]
            + mass_ins * ins["cp"]
            + mass_reg * 840.0
        )
        tau_hr = C_th / UA / 3600.0
        period_hr = 336.0 if environment["body_preset"] == "lunar_0.16g" else 24.0
        damp = 1.0 / math.sqrt(1.0 + (2.0 * math.pi * tau_hr / period_hr) ** 2)

        T_mean = 0.5 * (T_amb_min + T_amb_max)
        T_amp = 0.5 * (T_amb_max - T_amb_min)
        sol_gain = (solar_wm2 * 0.22) / (18.0 if P_atm > 10.0 else 6.0)
        T_ext_eff_min = T_mean - T_amp * damp
        T_ext_eff_max = T_mean + (T_amp + 0.45 * sol_gain) * damp

        T_free_cold = T_ext_eff_min + (towers * tiers * 12.0) / UA
        T_free_hot = T_ext_eff_max + (towers * tiers * 36.0) / UA
        Q_hvac = 24000.0 if active else 0.0
        hvac_delta = Q_hvac / UA

        if T_free_cold < T_tgt_min:
            T_in_min = min(T_tgt_min, T_free_cold + hvac_delta)
        else:
            T_in_min = T_free_cold

        if T_free_hot > T_tgt_max:
            T_in_max = max(T_tgt_max, T_free_hot - hvac_delta)
        else:
            T_in_max = T_free_hot

        delta_T_wall = max(abs(T_in_min - T_amb_min), abs(T_amb_max - T_in_max))
        cycle_ratio = (
            shell["E"] * (abs(shell["alpha"] - liner["alpha"]) + 0.3 * shell["alpha"]) * delta_T_wall * 0.65
            / max(1.0, sc_eff)
        ) + (freeze_thaw / 250.0) * (1.0 - shell["freeze_thaw"])

        T_ins_min = min(T_ext_eff_min, 0.5 * (T_amb_min + T_ext_eff_min))
        T_ins_max = max(T_ext_eff_max, 0.5 * (T_amb_max + T_ext_eff_max))
        ins_margin = min(T_ins_min - ins["T_min"], ins["T_max"] - T_ins_max)
        ins_compat = ins_margin >= 0.0

        cold_margin = T_in_min - min_in_temp
        hot_margin = max_in_temp - T_in_max
        temp_margin = min(cold_margin, hot_margin)

        therm_passed = (temp_margin >= 0.0) and (cycle_ratio <= max_cycle_ratio) and ins_compat
        therm_metric = T_in_min if cold_margin <= hot_margin else T_in_max
        if not ins_compat:
            therm_margin = min(temp_margin, ins_margin, -0.1)
        elif cycle_ratio > max_cycle_ratio:
            therm_margin = min(temp_margin, -abs(cycle_ratio - max_cycle_ratio) * 10.0 - 0.01)
        else:
            therm_margin = temp_margin

        # 4. Gate 3: radiation_shielding
        shell_areal_density = 0.1 * (
            0.85 * t_re * shell["rho"]
            + t_ad * liner["rho"]
            + t_ins * ins["rho"]
            + t_reg * 1800.0
        )
        portal_leak = 0.25 * (A_port / max(50.0, A_env))
        rad_dose = rad_unshielded * (math.exp(-shell_areal_density / 120.0) + portal_leak)
        rad_passed = rad_dose <= max_rad_dose
        rad_margin = max_rad_dose - rad_dose

        # 5. Gate 4: dust_grime_abrasion
        temp_compat = 1.0 if (T_amb_min >= seal["T_min"] and T_amb_max <= seal["T_max"]) else 0.25
        portal_perim = 4.0 * math.sqrt(A_port)
        fine_dust_penalty = 0.18 if (dust_um <= 15.0 and dust_idx > 0.5) else 0.0
        challenge = (
            0.55
            + 1.35 * dust_idx
            + 0.22 * esd_kv
            + 0.008 * wind_ms
            + fine_dust_penalty
        ) * ((portal_perim / 16.32) ** 0.35)
        capacity = (
            (0.75 + 0.55 * stages)
            * seal["eff"]
            * (0.65 + 0.35 * seal["abrasion_res"])
            * (0.75 + 0.25 * seal["esd_dissip"])
            * temp_compat
        )
        seal_index = capacity / max(0.1, challenge)
        dust_passed = seal_index >= min_dust_margin
        dust_margin = seal_index - min_dust_margin

        # 6. 4 Pareto Objectives & Descriptors
        embodied_energy_mj = (
            mass_re * shell["emb_e"] * (0.7 + 0.025 * binder)
            + mass_ad * liner["emb_e"]
            + mass_ins * ins["emb_e"]
            + mass_reg * 0.08
            + mass_slab * 0.65
            + stages * seal["ee_stage_mj"]
            + towers * tiers * 180.0
            + (14000.0 if active else 2000.0)
        )
        fabrication_time_hr = (
            V_re / shell["rate"]
            + V_ad / liner["rate"]
            + V_ins / ins["rate"]
            + V_reg / 4.5
            + V_slab / 6.0
            + stages * seal["hr_stage"]
            + towers * 0.8
            + (18.0 if active else 4.0)
        )
        fos_clamp = max(0.3, min(1.5, fos_metric / 3.0))
        durability_mtbf_hr = (
            32000.0
            * shell["mtbf_mult"]
            * liner["mtbf_mult"]
            * ins["mtbf_mult"]
            * seal["mtbf_mult"]
            * (0.7 + 0.12 * stages)
            * fos_clamp
        ) / (1.0 + 0.6 * dust_idx + 0.15 * esd_kv + 0.002 * freeze_thaw)

        habitable_volume_m3 = 0.5 * math.pi * (R ** 2) * L
        space_ok = min(1.0, (habitable_volume_m3 * 0.48) / max(1.0, towers * tiers * 1.45))
        crop_yield_kg_yr = towers * tiers * 96.0 * space_ok * (1.0 if active else 0.72)
        specific_yield = crop_yield_kg_yr / max(1.0, habitable_volume_m3)

        gates = {
            "structural_stress": {
                "passed": struct_passed,
                "metric": _r(fos_metric, 4),
                "limit": _r(min_fos_req, 4),
                "unit": "FoS",
                "margin": _r(struct_margin, 4),
                "detail": (
                    f"Arch compressive FoS={fos_comp:.2f}, hoop tension FoS={fos_tens:.2f}, "
                    f"bearing FoS={fos_bearing:.2f} (bearing={bearing_kpa:.1f} kPa)"
                ),
            },
            "thermal_envelope": {
                "passed": therm_passed,
                "metric": _r(therm_metric, 4),
                "limit": [_r(min_in_temp, 4), _r(max_in_temp, 4)],
                "unit": "C",
                "margin": _r(therm_margin, 4),
                "detail": (
                    f"Core range [{T_in_min:.1f}, {T_in_max:.1f}] C, "
                    f"cycle_stress_ratio={cycle_ratio:.3f}/{max_cycle_ratio:.2f}, "
                    f"ins_compat={ins_compat}"
                ),
            },
            "radiation_shielding": {
                "passed": rad_passed,
                "metric": _r(rad_dose, 4),
                "limit": _r(max_rad_dose, 4),
                "unit": "mSv/yr",
                "margin": _r(rad_margin, 4),
                "detail": (
                    f"Areal density={shell_areal_density:.1f} g/cm2, "
                    f"portal_leak={portal_leak:.4f}, dose={rad_dose:.2f} mSv/yr"
                ),
            },
            "dust_grime_abrasion": {
                "passed": dust_passed,
                "metric": _r(seal_index, 4),
                "limit": _r(min_dust_margin, 4),
                "unit": "seal_index",
                "margin": _r(dust_margin, 4),
                "detail": (
                    f"{stages}-stage {mats['seal_system']} seal_index={seal_index:.2f} "
                    f"(temp_compat={temp_compat:.2f})"
                ),
            },
        }

        disqualification_reasons: list[str] = []
        for gname in (
            "structural_stress",
            "thermal_envelope",
            "radiation_shielding",
            "dust_grime_abrasion",
        ):
            gobj = gates[gname]
            if not gobj["passed"]:
                disqualification_reasons.append(f"{gname}: {gobj['detail']}")

        qualified = len(disqualification_reasons) == 0

        return {
            "schema_version": SCHEMA_VERSION,
            "genome_id": genome["genome_id"],
            "invention_id": self.invention_id,
            "profile_id": environment["profile_id"],
            "body_preset": environment["body_preset"],
            "evaluator_backend": "analytical-phase1",
            "qualified": qualified,
            "disqualification_reasons": disqualification_reasons,
            "gates": gates,
            "objectives": {
                "mass_embodied_energy": {
                    "mass_kg": _r(total_mass_kg, 2),
                    "embodied_energy_mj": _r(embodied_energy_mj, 2),
                    "score": _r(embodied_energy_mj, 2),
                    "direction": "minimize",
                },
                "fabrication_time_hr": {
                    "value": _r(fabrication_time_hr, 2),
                    "unit": "hr",
                    "direction": "minimize",
                },
                "durability_mtbf_hr": {
                    "value": _r(durability_mtbf_hr, 2),
                    "unit": "hr",
                    "direction": "maximize",
                },
                "functional_output": {
                    "habitable_volume_m3": _r(habitable_volume_m3, 2),
                    "crop_yield_kg_yr": _r(crop_yield_kg_yr, 2),
                    "score": _r(crop_yield_kg_yr, 2),
                    "unit": "kg_yr",
                    "direction": "maximize",
                    "crop_mode": "aeroponic_polyculture_plant_only",
                    "biota_policy": "plant_only_closed_loop",
                },
            },
            "descriptors": {
                "shell_areal_density_g_cm2": _r(shell_areal_density, 3),
                "specific_yield_kg_per_m3": _r(specific_yield, 3),
            },
        }

    def build_fieldcraft_spec(
        self,
        genome: dict[str, Any],
        environment: dict[str, Any],
    ) -> dict[str, Any]:
        """Build plugin-neutral FieldCraft coupled thermal-structural FEA specification."""
        self.validate_genome(genome)
        validate_environment(environment)

        p = genome["parameters"]
        mats = genome["materials"]
        regime = environment["regime"]
        thresholds = environment["survival_thresholds"]

        shell = PRIMARY_SHELL_CATALOG[mats["primary_shell"]]
        R_in_mm = round(float(p["inner_radius_m"]) * 1000.0, 2)
        t_re_mm = round(float(p["rammed_earth_thickness_m"]) * 1000.0, 2)
        R_out_mm = round(R_in_mm + t_re_mm, 2)
        R_mid_mm = round(0.5 * (R_in_mm + R_out_mm), 2)
        slice_mm = 1000.0

        binder = float(p["geopolymer_binder_pct"])
        binder_factor = min(1.35, max(0.35, (binder / 12.0) ** 0.75))
        allowable_stress_mpa = (shell["sigma_c"] * binder_factor) / float(thresholds["min_structural_fos"])

        g_mm_s2 = round(float(regime["gravity_m_s2"]) * 1000.0, 2)
        p_snow_mpa = float(regime["snow_overburden_kpa"]) * 0.001
        p_wind_mpa = 0.613 * (float(regime["wind_gust_m_s"]) ** 2) * 0.8e-6
        p_reg_mpa = float(p["regolith_shield_thickness_m"]) * 1800.0 * float(regime["gravity_m_s2"]) * 1e-6
        ext_pressure_mpa = round(p_snow_mpa + p_wind_mpa + p_reg_mpa, 6)

        t_ext_c = float(regime["ambient_temp_min_c"])
        t_int_c = float(regime["internal_target_min_c"])
        t_ref_c = round(0.5 * (float(regime["ambient_temp_min_c"]) + float(regime["ambient_temp_max_c"])), 2)

        return {
            "invention_id": self.invention_id,
            "genome_id": genome["genome_id"],
            "profile_id": environment["profile_id"],
            "body_preset": environment["body_preset"],
            "units": "mm-t-s-N-MPa",
            "body_name": "MannaVaultArch",
            "step_name": "CoupledThermalStructuralStep",
            "mesh_block": {
                "body": "MannaVaultArch",
                "kind": "hex20",
                "corners": [
                    [R_in_mm, 0.0, 0.0],
                    [R_out_mm, 0.0, 0.0],
                    [R_out_mm, slice_mm, 0.0],
                    [R_in_mm, slice_mm, 0.0],
                    [0.0, 0.0, R_in_mm],
                    [0.0, 0.0, R_out_mm],
                    [0.0, slice_mm, R_out_mm],
                    [0.0, slice_mm, R_in_mm],
                ],
                "divisions": [4, 4, 16],
                "edges": [
                    {"corners": [1, 5], "arc": {"center": [0.0, 0.0, 0.0]}},
                    {"corners": [2, 6], "arc": {"center": [0.0, 0.0, 0.0]}},
                    {"corners": [3, 7], "arc": {"center": [0.0, slice_mm, 0.0]}},
                    {"corners": [4, 8], "arc": {"center": [0.0, slice_mm, 0.0]}},
                ],
                "faces": {
                    "1": "footing_face",
                    "2": "crown_face",
                    "4": "extrados_face",
                    "6": "intrados_face",
                },
            },
            "sets": [
                {"name": "vault_body", "geometry": [{"body": "MannaVaultArch"}]},
                {"name": "footing_set", "geometry": [{"body": "MannaVaultArch", "face": "footing_face"}]},
                {"name": "crown_set", "geometry": [{"body": "MannaVaultArch", "face": "crown_face"}]},
                {"name": "extrados_set", "geometry": [{"body": "MannaVaultArch", "face": "extrados_face"}]},
                {"name": "intrados_set", "geometry": [{"body": "MannaVaultArch", "face": "intrados_face"}]},
            ],
            "material": {
                "name": mats["primary_shell"],
                "elastic": {"type": "isotropic", "young": shell["E"], "poisson": shell["nu"]},
                "density": shell["rho"] * 1e-12,
                "thermal": {
                    "conductivity": shell["k"],
                    "expansion": shell["alpha"],
                    "reference_temperature": t_ref_c,
                    "specific_heat": shell["cp"] * 1e6,
                },
            },
            "section": {
                "name": "VaultEnvelopeSection",
                "set": "vault_body",
                "material": mats["primary_shell"],
                "kind": {"type": "solid"},
            },
            "boundary_conditions": [
                {"name": "ClampFooting", "type": "fixed", "target": {"set": "footing_set"}},
                {"name": "CrownSymmetry", "type": "symmetry", "target": {"set": "crown_set"}, "plane": "x"},
                {
                    "name": "ExteriorThermalBC",
                    "type": "temperature",
                    "target": {"set": "extrados_set"},
                    "value": t_ext_c,
                },
                {
                    "name": "PolycultureInteriorThermalBC",
                    "type": "temperature",
                    "target": {"set": "intrados_set"},
                    "value": t_int_c,
                },
            ],
            "loads": [
                {"name": "VaultSelfWeight", "type": "gravity", "acceleration": [0.0, 0.0, -g_mm_s2]},
                {
                    "name": "OverburdenPressure",
                    "type": "pressure",
                    "set": "extrados_set",
                    "magnitude": ext_pressure_mpa,
                },
            ],
            "probes": [
                [0.0, 500.0, R_in_mm],
                [0.0, 500.0, R_mid_mm],
                [0.0, 500.0, R_out_mm],
                [R_in_mm, 500.0, 0.0],
                [R_out_mm, 500.0, 0.0],
            ],
            "allowable_stress_mpa": round(allowable_stress_mpa, 4),
            "sigma_c_eff_mpa": round(shell["sigma_c"] * binder_factor, 4),
        }


__all__ = [
    "FORBIDDEN_INSECT_TOKENS",
    "INNER_LINER_CATALOG",
    "INSULATION_CATALOG",
    "MANNA_VAULT_AXES",
    "MANNA_VAULT_MATERIAL_CATALOGS",
    "MANNA_VAULT_PARAMETERS",
    "MannaVaultPlugin",
    "PRIMARY_SHELL_CATALOG",
    "SEAL_SYSTEM_CATALOG",
]

#!/usr/bin/env python3
"""
test/test_invention_lab_contracts.py
Unit and schema-parity tests for Milestone M1 of the General Invention Lab:
  1. JSON Schemas (Draft 2020-12 & Draft-07 compatibility, local $defs only)
  2. Swappable environment profiles & loader (arctic_permafrost, equatorial_arid, lunar_martian)
  3. Genome contract validation (Manna Vault #119, STRIDER-M #100, AMU #5, malformed rejections)
  4. Environment contract validation & cross-field semantic checks
  5. Fitness contract validation (gates, objectives, flexible functional_output, pareto)
  6. Archive contract validation (multi-profile, pareto_front, map_elites)
  7. Strict parity between contracts.py and jsonschema (Draft202012Validator & Draft7Validator)
"""

from __future__ import annotations

import copy
import json
import math
import os
import sys
import unittest
from pathlib import Path

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from invention_lab import (  # noqa: E402
    SCHEMA_VERSION,
    ContractValidationError,
    get_environment_path,
    list_environments,
    load_environment,
    load_json_strict,
    load_schema,
    parse_json_strict,
    validate_archive,
    validate_environment,
    validate_fitness,
    validate_genome,
)

try:
    import jsonschema  # type: ignore
    from jsonschema import Draft7Validator, Draft202012Validator  # type: ignore
except ImportError:  # pragma: no cover - absent in Python 3.11.9 pyenv
    jsonschema = None
    Draft7Validator = None
    Draft202012Validator = None


def make_manna_vault_genome(genome_id: str = "mv-119-baseline-001") -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "genome_id": genome_id,
        "invention_id": "manna-vault-119",
        "plugin_version": "1.0.0",
        "parameters": {
            "vault_length_m": 20.0,
            "inner_radius_m": 5.5,
            "rammed_earth_thickness_m": 0.55,
            "adobe_vault_thickness_m": 0.35,
            "regolith_shield_thickness_m": 0.0,
            "insulation_thickness_m": 0.12,
            "portal_area_m2": 16.64,
            "aeroponic_towers": 36,
            "aeroponic_tiers": 4,
            "seal_stages": 3,
            "buttress_pitch_m": 4.0,
            "geopolymer_binder_pct": 12.0,
            "active_thermal_loop": True,
        },
        "materials": {
            "primary_shell": "geopolymer_rammed_earth",
            "inner_liner": "adobe_cob_vault",
            "insulation": "aerogel_composite",
            "seal_system": "fvmq_ptfe_eptfe",
        },
        "metadata": {
            "generation": 0,
            "seed": 42,
            "parent_ids": [],
            "origin": "seed",
            "notes": "Baseline Manna Vault (#119) configuration from surface_manna_machine_v1.py",
        },
    }


def make_strider_genome() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "genome_id": "strider-m-100-ref-01",
        "invention_id": "strider-m-100",
        "plugin_version": "0.1.0",
        "parameters": {
            "rover_length_m": 7.6,
            "rover_width_m": 4.8,
            "track_width_m": 1.25,
            "dock_collar_radius_m": 0.68,
            "latch_pins": 6,
            "sealed_bearings": True,
        },
        "materials": {
            "chassis": "ti_6al_4v",
            "seal_system": "fvmq_ptfe_eptfe",
        },
        "metadata": {
            "generation": 1,
            "seed": 100,
            "parent_ids": ["strider-m-100-seed-00"],
            "origin": "manual",
        },
    }


def make_amu_genome() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "genome_id": "amu-5-ref-01",
        "invention_id": "amu-5",
        "plugin_version": "0.1.0",
        "parameters": {
            "hull_length_m": 17.92,
            "hull_radius_m": 6.0,
            "whipple_layers": 3,
            "cryo_radiator_area_m2": 48.0,
        },
        "materials": {
            "pressure_hull": "al_li_2195",
            "thermal_break": "g10_cr_thermal_break",
        },
        "metadata": {
            "generation": 0,
            "seed": 5,
            "parent_ids": [],
            "origin": "nsga2",
        },
    }


def make_valid_fitness(
    *,
    genome_id: str = "mv-119-baseline-001",
    invention_id: str = "manna-vault-119",
    profile_id: str = "arctic_permafrost",
    body_preset: str = "earth_arctic",
    qualified: bool = True,
    scalar_thermal_limit: bool = False,
) -> dict:
    thermal_limit: float | list[float] = 20.0 if scalar_thermal_limit else [10.0, 30.0]
    structural_passed = qualified
    reasons = [] if qualified else ["structural_stress: FoS 1.12 < min_structural_fos 1.50"]
    return {
        "schema_version": SCHEMA_VERSION,
        "genome_id": genome_id,
        "invention_id": invention_id,
        "profile_id": profile_id,
        "body_preset": body_preset,
        "evaluator_backend": "analytical-phase1",
        "qualified": qualified,
        "disqualification_reasons": reasons,
        "gates": {
            "structural_stress": {
                "passed": structural_passed,
                "metric": 4.21 if structural_passed else 1.12,
                "limit": 1.5,
                "unit": "FoS",
                "margin": 2.71 if structural_passed else -0.38,
                "detail": "Rammed earth + buttress arch compressive FoS under snow/wind load",
            },
            "thermal_envelope": {
                "passed": True,
                "metric": 18.4,
                "limit": thermal_limit,
                "unit": "C",
                "margin": 8.4,
                "detail": "Passive thermal mass buffers extreme swing within safe range",
            },
            "radiation_shielding": {
                "passed": True,
                "metric": 0.42,
                "limit": 50.0,
                "unit": "mSv/yr",
                "margin": 49.58,
                "detail": "Earth + adobe areal density attenuates ambient dose",
            },
            "dust_grime_abrasion": {
                "passed": True,
                "metric": 1.85,
                "limit": 1.0,
                "unit": "seal_index",
                "margin": 0.85,
                "detail": "3-stage FVMQ/PTFE/ePTFE labyrinth seal margin",
            },
        },
        "objectives": {
            "mass_embodied_energy": {
                "mass_kg": 185400.0,
                "embodied_energy_mj": 212000.0,
                "score": 212000.0,
                "direction": "minimize",
            },
            "fabrication_time_hr": {
                "value": 168.5,
                "unit": "hr",
                "direction": "minimize",
            },
            "durability_mtbf_hr": {
                "value": 48500.0,
                "unit": "hr",
                "direction": "maximize",
            },
            "functional_output": {
                "habitable_volume_m3": 942.0,
                "crop_yield_kg_yr": 14400.0,
                "score": 14400.0,
                "unit": "kg_yr",
                "direction": "maximize",
            },
        },
        "pareto": {
            "rank": 1,
            "crowding_distance": 1.42,
        },
        "descriptors": {
            "shell_areal_density_g_cm2": 193.5,
            "specific_yield_kg_per_m3": 15.29,
        },
    }


def make_valid_archive() -> dict:
    env_arctic = load_environment("arctic_permafrost")
    env_arid = load_environment("equatorial_arid")
    env_lunar = load_environment("lunar_martian", variant="lunar_0.16g")
    env_mars = load_environment("lunar_martian", variant="martian_0.38g")

    g_arctic = make_manna_vault_genome("mv-119-arctic-001")
    f_arctic = make_valid_fitness(
        genome_id="mv-119-arctic-001",
        profile_id="arctic_permafrost",
        body_preset="earth_arctic",
    )
    cand_arctic = {
        "genome": g_arctic,
        "fitness": f_arctic,
        "cell_id": "3:4",
        "bin_indices": [3, 4],
    }

    g_arid = make_manna_vault_genome("mv-119-arid-001")
    f_arid = make_valid_fitness(
        genome_id="mv-119-arid-001",
        profile_id="equatorial_arid",
        body_preset="earth_arid",
    )
    cand_arid = {"genome": g_arid, "fitness": f_arid, "cell_id": "2:3", "bin_indices": [2, 3]}

    g_lunar = make_manna_vault_genome("mv-119-lunar-001")
    f_lunar = make_valid_fitness(
        genome_id="mv-119-lunar-001",
        profile_id="lunar_martian",
        body_preset="lunar_0.16g",
    )
    cand_lunar = {"genome": g_lunar, "fitness": f_lunar, "cell_id": "5:4", "bin_indices": [5, 4]}

    g_mars = make_manna_vault_genome("mv-119-mars-001")
    f_mars = make_valid_fitness(
        genome_id="mv-119-mars-001",
        profile_id="lunar_martian",
        body_preset="martian_0.38g",
    )
    cand_mars = {"genome": g_mars, "fitness": f_mars, "cell_id": "4:4", "bin_indices": [4, 4]}

    axes = [
        {"name": "shell_areal_density_g_cm2", "min": 50.0, "max": 400.0, "bins": 8},
        {"name": "specific_yield_kg_per_m3", "min": 5.0, "max": 30.0, "bins": 8},
    ]

    def _profile_block(env: dict, cand: dict) -> dict:
        return {
            "environment": env,
            "candidates": [cand],
            "pareto_front": [cand],
            "map_elites": {
                "axes": copy.deepcopy(axes),
                "cells": {cand["cell_id"]: cand},
                "coverage": 1.0 / 64.0,
                "qd_score": 14400.0,
            },
            "stats": {
                "total_evaluated": 1,
                "qualified_count": 1,
                "pareto_count": 1,
                "map_elites_coverage": 1.0 / 64.0,
            },
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "invention_id": "manna-vault-119",
        "plugin_version": "1.0.0",
        "evaluator_backend": "analytical-phase1",
        "generated_at": "2026-11-28T05:40:00Z",
        "profiles": {
            "arctic_permafrost": _profile_block(env_arctic, cand_arctic),
            "equatorial_arid": _profile_block(env_arid, cand_arid),
            "lunar_0.16g": _profile_block(env_lunar, cand_lunar),
            "martian_0.38g": _profile_block(env_mars, cand_mars),
        },
        "candidates": [cand_arctic, cand_arid, cand_lunar, cand_mars],
        "pareto_front": [cand_arctic, cand_arid, cand_lunar, cand_mars],
        "map_elites": {
            "axes": copy.deepcopy(axes),
            "cells": {"3:4": cand_arctic, "2:3": cand_arid, "5:4": cand_lunar, "4:4": cand_mars},
            "coverage": 4.0 / 64.0,
            "qd_score": 57600.0,
        },
        "metadata": {"seed": 42, "source": "unit-test"},
    }


class TestSchemas(unittest.TestCase):
    """Verify all 4 JSON schemas exist, parse cleanly, and pass Draft 2020-12 & Draft-07 checks."""

    SCHEMA_NAMES = ("genome", "environment", "fitness", "archive")

    def test_all_schemas_exist_and_use_draft_2020_12(self) -> None:
        schemas_dir = Path(REPO_ROOT) / "schemas"
        for name in self.SCHEMA_NAMES:
            path = schemas_dir / f"{name}.schema.json"
            self.assertTrue(path.is_file(), f"Missing schema file: {path}")
            schema = load_schema(name)
            self.assertEqual(schema.get("$schema"), "https://json-schema.org/draft/2020-12/schema")
            # Ensure no external $ref (all refs must be local #/$defs/...)
            raw_text = path.read_text(encoding="utf-8")
            parsed = json.loads(raw_text)
            refs = []

            def _collect_refs(node: object) -> None:
                if isinstance(node, dict):
                    if "$ref" in node and isinstance(node["$ref"], str):
                        refs.append(node["$ref"])
                    for v in node.values():
                        _collect_refs(v)
                elif isinstance(node, list):
                    for item in node:
                        _collect_refs(item)

            _collect_refs(parsed)
            for ref in refs:
                self.assertTrue(ref.startswith("#/$defs/"), f"External or non-local $ref '{ref}' in {name}")

    @unittest.skipUnless(jsonschema is not None, "jsonschema not installed in this Python interpreter")
    def test_schemas_pass_draft_2020_12_and_draft_07_meta_validation(self) -> None:
        for name in self.SCHEMA_NAMES:
            schema = load_schema(name)
            Draft202012Validator.check_schema(schema)
            Draft7Validator.check_schema(schema)

    def test_load_schema_rejects_unknown_name(self) -> None:
        with self.assertRaises(ValueError):
            load_schema("unknown_contract")


class TestEnvironmentLoader(unittest.TestCase):
    """Verify swappable environment discovery, variant resolution, and error handling."""

    def test_list_environments_base_and_variants(self) -> None:
        base = list_environments()
        self.assertEqual(base, ["arctic_permafrost", "equatorial_arid", "lunar_martian"])
        with_variants = list_environments(include_variants=True)
        self.assertEqual(
            with_variants,
            ["arctic_permafrost", "equatorial_arid", "lunar_martian", "lunar_0.16g", "martian_0.38g"],
        )

    def test_get_environment_path_resolves_and_rejects_unknown(self) -> None:
        for pid in ("arctic_permafrost", "equatorial_arid", "lunar_martian", "lunar_0.16g", "martian_0.38g"):
            p = get_environment_path(pid)
            self.assertTrue(p.is_file(), f"Expected file for {pid}: {p}")
        with self.assertRaises(ValueError):
            get_environment_path("jupiter_cloud_deck")

    def test_load_all_three_profiles_and_variants(self) -> None:
        arctic = load_environment("arctic_permafrost")
        self.assertEqual(arctic["profile_id"], "arctic_permafrost")
        self.assertEqual(arctic["body_preset"], "earth_arctic")
        self.assertEqual(arctic["regime"]["ambient_temp_min_c"], -40.0)
        self.assertEqual(arctic["regime"]["gravity_m_s2"], 9.80665)
        self.assertEqual(arctic["regime"]["snow_overburden_kpa"], 15.0)
        self.assertNotIn("variants", arctic)

        arid = load_environment("equatorial_arid")
        self.assertEqual(arid["profile_id"], "equatorial_arid")
        self.assertEqual(arid["body_preset"], "earth_arid")
        self.assertEqual(arid["regime"]["ambient_temp_max_c"], 45.0)
        self.assertEqual(arid["regime"]["solar_flux_w_m2"], 1050.0)
        self.assertEqual(arid["regime"]["dust_abrasion_index"], 0.78)

        lunar_default = load_environment("lunar_martian")
        self.assertEqual(lunar_default["profile_id"], "lunar_martian")
        self.assertEqual(lunar_default["body_preset"], "lunar_0.16g")
        self.assertEqual(lunar_default["regime"]["gravity_m_s2"], 1.625)
        self.assertEqual(lunar_default["regime"]["radiation_unshielded_msv_yr"], 420.0)
        self.assertEqual(lunar_default["regime"]["electrostatic_regolith_kv"], 4.5)
        self.assertNotIn("variants", lunar_default)

        lunar_explicit = load_environment("lunar_martian", variant="lunar_0.16g")
        self.assertEqual(lunar_explicit["body_preset"], "lunar_0.16g")
        self.assertEqual(lunar_explicit["regime"]["gravity_m_s2"], 1.625)

        mars_variant = load_environment("lunar_martian", variant="martian_0.38g")
        self.assertEqual(mars_variant["profile_id"], "lunar_martian")
        self.assertEqual(mars_variant["body_preset"], "martian_0.38g")
        self.assertEqual(mars_variant["regime"]["gravity_m_s2"], 3.721)
        self.assertEqual(mars_variant["regime"]["atmospheric_pressure_kpa"], 0.61)
        self.assertEqual(mars_variant["regime"]["radiation_unshielded_msv_yr"], 240.0)

        mars_shorthand = load_environment("martian_0.38g")
        self.assertEqual(mars_shorthand, mars_variant)

    def test_load_environment_rejects_invalid_profile_or_variant(self) -> None:
        with self.assertRaises(ValueError):
            load_environment("venus_sulfuric")
        with self.assertRaises(ValueError):
            load_environment("lunar_martian", variant="europa_ice")
        with self.assertRaises(ValueError):
            load_environment("arctic_permafrost", variant="lunar_0.16g")
        with self.assertRaises(ValueError):
            load_environment("martian_0.38g", variant="lunar_0.16g")


class TestGenomeContract(unittest.TestCase):
    """Verify genome validation across reference inventions and malformed inputs."""

    def test_accepts_manna_vault_strider_and_amu_genomes(self) -> None:
        for genome in (make_manna_vault_genome(), make_strider_genome(), make_amu_genome()):
            self.assertIs(validate_genome(genome), genome)

    def test_rejects_strict_json_nonfinite_constants(self) -> None:
        for bad_const in ("NaN", "Infinity", "-Infinity"):
            raw = json.dumps(make_manna_vault_genome()).replace("20.0", bad_const, 1)
            with self.assertRaises(ContractValidationError):
                parse_json_strict(raw, schema_name="genome")

    def test_rejects_malformed_genomes(self) -> None:
        # Non-dict root
        with self.assertRaises(ContractValidationError):
            validate_genome(["not", "a", "dict"])  # type: ignore[arg-type]

        # Missing required key
        missing = make_manna_vault_genome()
        del missing["materials"]
        with self.assertRaises(ContractValidationError):
            validate_genome(missing)

        # Extra top-level key
        extra = make_manna_vault_genome()
        extra["unexpected_field"] = 123
        with self.assertRaises(ContractValidationError):
            validate_genome(extra)

        # Wrong schema_version
        bad_ver = make_manna_vault_genome()
        bad_ver["schema_version"] = "2.0.0"
        with self.assertRaises(ContractValidationError):
            validate_genome(bad_ver)

        # Empty / invalid genome_id
        empty_id = make_manna_vault_genome("")
        with self.assertRaises(ContractValidationError):
            validate_genome(empty_id)

        # Non-finite float in parameters
        nan_param = make_manna_vault_genome()
        nan_param["parameters"]["vault_length_m"] = math.nan
        with self.assertRaises(ContractValidationError):
            validate_genome(nan_param)

        inf_param = make_manna_vault_genome()
        inf_param["parameters"]["inner_radius_m"] = math.inf
        with self.assertRaises(ContractValidationError):
            validate_genome(inf_param)

        # Bool masquerading as int in metadata.generation / seed
        bool_gen = make_manna_vault_genome()
        bool_gen["metadata"]["generation"] = True
        with self.assertRaises(ContractValidationError):
            validate_genome(bool_gen)

        # Negative generation
        neg_gen = make_manna_vault_genome()
        neg_gen["metadata"]["generation"] = -1
        with self.assertRaises(ContractValidationError):
            validate_genome(neg_gen)

        # Invalid origin
        bad_origin = make_manna_vault_genome()
        bad_origin["metadata"]["origin"] = "random_hack"
        with self.assertRaises(ContractValidationError):
            validate_genome(bad_origin)

        # Empty parameters / materials
        empty_params = make_manna_vault_genome()
        empty_params["parameters"] = {}
        with self.assertRaises(ContractValidationError):
            validate_genome(empty_params)

        empty_mats = make_manna_vault_genome()
        empty_mats["materials"] = {}
        with self.assertRaises(ContractValidationError):
            validate_genome(empty_mats)

        # Non-string / invalid material ID
        bad_mat = make_manna_vault_genome()
        bad_mat["materials"]["primary_shell"] = 42
        with self.assertRaises(ContractValidationError):
            validate_genome(bad_mat)

        # Trailing newline rejected by \Z regexes (IDs, semver, materials)
        for field, bad_val in (
            ("genome_id", "mv-119-baseline-001\n"),
            ("invention_id", "manna-vault-119\n"),
            ("plugin_version", "1.0.0\n"),
        ):
            nl_genome = make_manna_vault_genome()
            nl_genome[field] = bad_val
            with self.assertRaises(ContractValidationError, msg=f"trailing newline accepted for {field}"):
                validate_genome(nl_genome)

        nl_mat = make_manna_vault_genome()
        nl_mat["materials"]["primary_shell"] = "geopolymer_rammed_earth\n"
        with self.assertRaises(ContractValidationError):
            validate_genome(nl_mat)

        # Unicode digits rejected by re.ASCII
        unicode_ver = make_manna_vault_genome()
        unicode_ver["plugin_version"] = "١.٠.٠"
        with self.assertRaises(ContractValidationError):
            validate_genome(unicode_ver)

        # Mixed int/str extra keys raise ContractValidationError (never TypeError)
        mixed_root = make_manna_vault_genome()
        mixed_root[1] = "int-key"  # type: ignore[index]
        mixed_root["extra"] = "str-key"
        with self.assertRaises(ContractValidationError):
            validate_genome(mixed_root)

        mixed_meta = make_manna_vault_genome()
        mixed_meta["metadata"][1] = "int-key"
        mixed_meta["metadata"]["extra"] = "str-key"
        with self.assertRaises(ContractValidationError):
            validate_genome(mixed_meta)

        # Intentional Python int strictness: whole-number floats rejected on integer fields
        float_gen = make_manna_vault_genome()
        float_gen["metadata"]["generation"] = 0.0
        with self.assertRaises(ContractValidationError):
            validate_genome(float_gen)

        float_seed = make_manna_vault_genome()
        float_seed["metadata"]["seed"] = 42.0
        with self.assertRaises(ContractValidationError):
            validate_genome(float_seed)


class TestEnvironmentContract(unittest.TestCase):
    """Verify environment schema bounds, bool/NaN guards, and semantic consistency."""

    def test_raw_environment_files_including_variants_validate(self) -> None:
        for pid in list_environments():
            raw = load_json_strict(get_environment_path(pid), schema_name="environment")
            self.assertIs(validate_environment(raw), raw)

    def test_rejects_semantic_and_structural_violations(self) -> None:
        base = load_environment("arctic_permafrost")

        # ambient_temp_min_c >= ambient_temp_max_c
        bad_temp = copy.deepcopy(base)
        bad_temp["regime"]["ambient_temp_min_c"] = 10.0
        bad_temp["regime"]["ambient_temp_max_c"] = 5.0
        with self.assertRaises(ContractValidationError):
            validate_environment(bad_temp)

        # internal_target_min_c < min_internal_temp_c
        bad_target = copy.deepcopy(base)
        bad_target["regime"]["internal_target_min_c"] = 8.0
        with self.assertRaises(ContractValidationError):
            validate_environment(bad_target)

        # max_bearing_pressure_kpa > soil_bearing_limit_kpa
        bad_bearing = copy.deepcopy(base)
        bad_bearing["survival_thresholds"]["max_bearing_pressure_kpa"] = 30.0
        with self.assertRaises(ContractValidationError):
            validate_environment(bad_bearing)

        # Negative gravity / snow / pressure
        bad_grav = copy.deepcopy(base)
        bad_grav["regime"]["gravity_m_s2"] = 0.0
        with self.assertRaises(ContractValidationError):
            validate_environment(bad_grav)

        bad_snow = copy.deepcopy(base)
        bad_snow["regime"]["snow_overburden_kpa"] = -1.0
        with self.assertRaises(ContractValidationError):
            validate_environment(bad_snow)

        # dust_abrasion_index > 1.0
        bad_dust = copy.deepcopy(base)
        bad_dust["regime"]["dust_abrasion_index"] = 1.05
        with self.assertRaises(ContractValidationError):
            validate_environment(bad_dust)

        # bool masquerading as int/float
        bool_ft = copy.deepcopy(base)
        bool_ft["regime"]["freeze_thaw_cycles_yr"] = True
        with self.assertRaises(ContractValidationError):
            validate_environment(bool_ft)

        bool_grav = copy.deepcopy(base)
        bool_grav["regime"]["gravity_m_s2"] = True
        with self.assertRaises(ContractValidationError):
            validate_environment(bool_grav)

        # NaN in numeric field
        nan_solar = copy.deepcopy(base)
        nan_solar["regime"]["solar_flux_w_m2"] = math.nan
        with self.assertRaises(ContractValidationError):
            validate_environment(nan_solar)

        # Mismatched profile_id vs body_preset
        mismatch = copy.deepcopy(base)
        mismatch["body_preset"] = "lunar_0.16g"
        with self.assertRaises(ContractValidationError):
            validate_environment(mismatch)

        # Invalid profile_id
        bad_pid = copy.deepcopy(base)
        bad_pid["profile_id"] = "europa_ocean"
        with self.assertRaises(ContractValidationError):
            validate_environment(bad_pid)


class TestFitnessContract(unittest.TestCase):
    """Verify fitness contract including flexible functional_output and gate consistency."""

    def test_accepts_qualified_disqualified_and_scalar_or_range_limits(self) -> None:
        f_ok = make_valid_fitness(qualified=True, scalar_thermal_limit=False)
        self.assertEqual(validate_fitness(f_ok), f_ok)

        f_scalar = make_valid_fitness(qualified=True, scalar_thermal_limit=True)
        self.assertEqual(validate_fitness(f_scalar), f_scalar)

        f_disq = make_valid_fitness(qualified=False)
        self.assertEqual(validate_fitness(f_disq), f_disq)

    def test_accepts_future_plugin_functional_output_metrics(self) -> None:
        f_strider = make_valid_fitness(
            genome_id="strider-m-100-ref-01",
            invention_id="strider-m-100",
            profile_id="lunar_martian",
            body_preset="lunar_0.16g",
        )
        f_strider["objectives"]["functional_output"] = {
            "score": 18500.0,
            "unit": "kg_km",
            "direction": "maximize",
            "payload_capacity_kg": 2500.0,
            "range_km": 7.4,
            "mobility_class": "tracked_articulated",
        }
        self.assertEqual(validate_fitness(f_strider), f_strider)

    def test_rejects_malformed_and_inconsistent_fitness(self) -> None:
        # Missing gate
        missing_gate = make_valid_fitness()
        del missing_gate["gates"]["radiation_shielding"]
        with self.assertRaises(ContractValidationError):
            validate_fitness(missing_gate)

        # qualified=True with failed gate
        contradiction = make_valid_fitness(qualified=True)
        contradiction["gates"]["structural_stress"]["passed"] = False
        with self.assertRaises(ContractValidationError):
            validate_fitness(contradiction)

        # qualified=False with empty disqualification_reasons
        no_reasons = make_valid_fitness(qualified=False)
        no_reasons["disqualification_reasons"] = []
        with self.assertRaises(ContractValidationError):
            validate_fitness(no_reasons)

        # Wrong objective direction
        bad_dir = make_valid_fitness()
        bad_dir["objectives"]["mass_embodied_energy"]["direction"] = "maximize"
        with self.assertRaises(ContractValidationError):
            validate_fitness(bad_dir)

        # Negative mass / fabrication time
        neg_mass = make_valid_fitness()
        neg_mass["objectives"]["mass_embodied_energy"]["mass_kg"] = -1.0
        with self.assertRaises(ContractValidationError):
            validate_fitness(neg_mass)

        neg_fab = make_valid_fitness()
        neg_fab["objectives"]["fabrication_time_hr"]["value"] = -0.1
        with self.assertRaises(ContractValidationError):
            validate_fitness(neg_fab)

        # Bool in gate metric
        bool_metric = make_valid_fitness()
        bool_metric["gates"]["dust_grime_abrasion"]["metric"] = True
        with self.assertRaises(ContractValidationError):
            validate_fitness(bool_metric)

        # NaN / Inf in margin or crowding_distance
        nan_margin = make_valid_fitness()
        nan_margin["gates"]["structural_stress"]["margin"] = math.nan
        with self.assertRaises(ContractValidationError):
            validate_fitness(nan_margin)

        inf_cd = make_valid_fitness()
        inf_cd["pareto"]["crowding_distance"] = math.inf
        with self.assertRaises(ContractValidationError):
            validate_fitness(inf_cd)

        # Inverted thermal limit range
        bad_range = make_valid_fitness()
        bad_range["gates"]["thermal_envelope"]["limit"] = [30.0, 10.0]
        with self.assertRaises(ContractValidationError):
            validate_fitness(bad_range)

        # functional_output rejects empty, whitespace-only, and non-string extra keys
        for bad_key in ("", "   ", 123):
            bad_fout = make_valid_fitness()
            bad_fout["objectives"]["functional_output"][bad_key] = 45.0  # type: ignore[index]
            with self.assertRaises(ContractValidationError, msg=f"accepted bad functional_output key {bad_key!r}"):
                validate_fitness(bad_fout)

        # Mixed int/str extra keys raise ContractValidationError (never TypeError)
        mixed_fit = make_valid_fitness()
        mixed_fit[1] = "int-key"  # type: ignore[index]
        mixed_fit["extra"] = "str-key"
        with self.assertRaises(ContractValidationError):
            validate_fitness(mixed_fit)


class TestArchiveContract(unittest.TestCase):
    """Verify archive validation across profiles, candidates, pareto_front, and map_elites."""

    def test_accepts_valid_multi_profile_archive(self) -> None:
        archive = make_valid_archive()
        self.assertEqual(validate_archive(archive), archive)

    def test_rejects_malformed_archives(self) -> None:
        # Empty profiles
        empty_prof = make_valid_archive()
        empty_prof["profiles"] = {}
        with self.assertRaises(ContractValidationError):
            validate_archive(empty_prof)

        # Mismatched genome_id between genome and fitness
        bad_gid = make_valid_archive()
        bad_gid["profiles"]["arctic_permafrost"]["candidates"][0]["fitness"]["genome_id"] = "wrong-id"
        with self.assertRaises(ContractValidationError):
            validate_archive(bad_gid)

        # Invalid nested genome
        bad_nested_genome = make_valid_archive()
        del bad_nested_genome["profiles"]["equatorial_arid"]["candidates"][0]["genome"]["parameters"]
        with self.assertRaises(ContractValidationError):
            validate_archive(bad_nested_genome)

        # Invalid map_elites axis (min >= max or bins < 1)
        bad_axis_bounds = make_valid_archive()
        bad_axis_bounds["profiles"]["arctic_permafrost"]["map_elites"]["axes"][0]["min"] = 500.0
        with self.assertRaises(ContractValidationError):
            validate_archive(bad_axis_bounds)

        bad_axis_bins = make_valid_archive()
        bad_axis_bins["profiles"]["arctic_permafrost"]["map_elites"]["axes"][0]["bins"] = 0
        with self.assertRaises(ContractValidationError):
            validate_archive(bad_axis_bins)

        # Trailing newline and Unicode digits in archive metadata
        nl_arch_iid = make_valid_archive()
        nl_arch_iid["invention_id"] = "manna-vault-119\n"
        with self.assertRaises(ContractValidationError):
            validate_archive(nl_arch_iid)

        nl_arch_ver = make_valid_archive()
        nl_arch_ver["plugin_version"] = "1.0.0\n"
        with self.assertRaises(ContractValidationError):
            validate_archive(nl_arch_ver)

        uni_arch_ver = make_valid_archive()
        uni_arch_ver["plugin_version"] = "١.٠.٠"
        with self.assertRaises(ContractValidationError):
            validate_archive(uni_arch_ver)

        # Profile-key vs environment mismatch (base profile key and body preset key)
        bad_prof_base = make_valid_archive()
        bad_prof_base["profiles"]["equatorial_arid"]["environment"] = load_environment("arctic_permafrost")
        with self.assertRaises(ContractValidationError):
            validate_archive(bad_prof_base)

        bad_prof_lunar = make_valid_archive()
        bad_prof_lunar["profiles"]["lunar_0.16g"]["environment"] = load_environment(
            "lunar_martian", variant="martian_0.38g"
        )
        with self.assertRaises(ContractValidationError):
            validate_archive(bad_prof_lunar)

        bad_prof_mars = make_valid_archive()
        bad_prof_mars["profiles"]["martian_0.38g"]["environment"] = load_environment("arctic_permafrost")
        with self.assertRaises(ContractValidationError):
            validate_archive(bad_prof_mars)

        # Out-of-bounds and wrong-length bin_indices (profile-level and top-level)
        oob_bins = make_valid_archive()
        oob_bins["profiles"]["arctic_permafrost"]["candidates"][0]["bin_indices"] = [8, 0]
        with self.assertRaises(ContractValidationError):
            validate_archive(oob_bins)

        wrong_len_bins = make_valid_archive()
        wrong_len_bins["profiles"]["arctic_permafrost"]["pareto_front"][0]["bin_indices"] = [1]
        with self.assertRaises(ContractValidationError):
            validate_archive(wrong_len_bins)

        top_oob_bins = make_valid_archive()
        top_oob_bins["candidates"][0]["bin_indices"] = [0, 99]
        with self.assertRaises(ContractValidationError):
            validate_archive(top_oob_bins)

        # cell_id != cell_key inside map_elites.cells
        bad_cell_id = make_valid_archive()
        bad_cell_id["profiles"]["arctic_permafrost"]["map_elites"]["cells"]["3:4"]["cell_id"] = "9:9"
        with self.assertRaises(ContractValidationError):
            validate_archive(bad_cell_id)

        top_bad_cell_id = make_valid_archive()
        top_bad_cell_id["map_elites"]["cells"]["3:4"]["cell_id"] = "0:0"
        with self.assertRaises(ContractValidationError):
            validate_archive(top_bad_cell_id)

        # stats counts inconsistency
        bad_stats_qual = make_valid_archive()
        bad_stats_qual["profiles"]["arctic_permafrost"]["stats"]["total_evaluated"] = 1
        bad_stats_qual["profiles"]["arctic_permafrost"]["stats"]["qualified_count"] = 5
        with self.assertRaises(ContractValidationError):
            validate_archive(bad_stats_qual)

        bad_stats_pareto = make_valid_archive()
        bad_stats_pareto["profiles"]["arctic_permafrost"]["stats"]["qualified_count"] = 1
        bad_stats_pareto["profiles"]["arctic_permafrost"]["stats"]["pareto_count"] = 2
        with self.assertRaises(ContractValidationError):
            validate_archive(bad_stats_pareto)

        # Mixed int/str extra keys raise ContractValidationError (never TypeError)
        mixed_arch = make_valid_archive()
        mixed_arch[1] = "int-key"  # type: ignore[index]
        mixed_arch["extra"] = "str-key"
        with self.assertRaises(ContractValidationError):
            validate_archive(mixed_arch)


@unittest.skipUnless(jsonschema is not None, "jsonschema not installed in this Python interpreter")
class TestJsonSchemaParity(unittest.TestCase):
    """Guarantee parity between contracts.py validators and JSON Schemas (Draft 2020-12 & Draft-07)."""

    def _assert_both_accept(self, schema_name: str, payload: dict) -> None:
        schema = load_schema(schema_name)
        Draft202012Validator(schema).validate(payload)
        Draft7Validator(schema).validate(payload)

    def _assert_both_reject(self, schema_name: str, payload: dict, contract_fn) -> None:
        schema = load_schema(schema_name)
        with self.assertRaises(jsonschema.ValidationError):
            Draft202012Validator(schema).validate(payload)
        with self.assertRaises(jsonschema.ValidationError):
            Draft7Validator(schema).validate(payload)
        with self.assertRaises(ContractValidationError):
            contract_fn(payload)

    def test_positive_fixtures_match_draft202012_and_draft7(self) -> None:
        for g in (make_manna_vault_genome(), make_strider_genome(), make_amu_genome()):
            validate_genome(g)
            self._assert_both_accept("genome", g)

        for pid in list_environments():
            raw_env = load_json_strict(get_environment_path(pid), schema_name="environment")
            validate_environment(raw_env)
            self._assert_both_accept("environment", raw_env)

        for variant in ("lunar_0.16g", "martian_0.38g"):
            resolved = load_environment("lunar_martian", variant=variant)
            self._assert_both_accept("environment", resolved)

        for f in (
            make_valid_fitness(qualified=True, scalar_thermal_limit=False),
            make_valid_fitness(qualified=True, scalar_thermal_limit=True),
            make_valid_fitness(qualified=False),
        ):
            validate_fitness(f)
            self._assert_both_accept("fitness", f)

        f_strider = make_valid_fitness(
            genome_id="strider-m-100-ref-01",
            invention_id="strider-m-100",
            profile_id="lunar_martian",
            body_preset="lunar_0.16g",
        )
        f_strider["objectives"]["functional_output"] = {
            "score": 18500.0,
            "unit": "kg_km",
            "direction": "maximize",
            "payload_capacity_kg": 2500.0,
            "mobility_class": "tracked",
        }
        validate_fitness(f_strider)
        self._assert_both_accept("fitness", f_strider)

        arch = make_valid_archive()
        validate_archive(arch)
        self._assert_both_accept("archive", arch)

    def test_negative_fixtures_rejected_by_both_contracts_and_jsonschema(self) -> None:
        bad_genome = make_manna_vault_genome()
        bad_genome["metadata"]["generation"] = True
        self._assert_both_reject("genome", bad_genome, validate_genome)

        bad_genome_extra = make_manna_vault_genome()
        bad_genome_extra["extra"] = 1
        self._assert_both_reject("genome", bad_genome_extra, validate_genome)

        bad_env = load_environment("arctic_permafrost")
        bad_env["regime"]["dust_abrasion_index"] = 1.5
        self._assert_both_reject("environment", bad_env, validate_environment)

        bad_env_bool = load_environment("equatorial_arid")
        bad_env_bool["regime"]["freeze_thaw_cycles_yr"] = False
        self._assert_both_reject("environment", bad_env_bool, validate_environment)

        bad_fitness = make_valid_fitness()
        bad_fitness["gates"]["structural_stress"]["limit"] = [1.0, 2.0, 3.0]
        self._assert_both_reject("fitness", bad_fitness, validate_fitness)

        bad_fitness_dir = make_valid_fitness()
        bad_fitness_dir["objectives"]["durability_mtbf_hr"]["direction"] = "minimize"
        self._assert_both_reject("fitness", bad_fitness_dir, validate_fitness)

        bad_archive = make_valid_archive()
        bad_archive["profiles"] = {}
        self._assert_both_reject("archive", bad_archive, validate_archive)

    def test_unicode_digits_and_whitespace_strings_and_keys_parity(self) -> None:
        # Unicode digits in semver rejected by both contracts.py and JSON Schemas
        uni_genome = make_manna_vault_genome()
        uni_genome["plugin_version"] = "١.٠.٠"
        self._assert_both_reject("genome", uni_genome, validate_genome)

        uni_archive = make_valid_archive()
        uni_archive["plugin_version"] = "١.٠.٠"
        self._assert_both_reject("archive", uni_archive, validate_archive)

        # Whitespace-only strings rejected by both contracts.py and JSON Schemas
        ws_parent = make_manna_vault_genome()
        ws_parent["metadata"]["parent_ids"] = ["   "]
        self._assert_both_reject("genome", ws_parent, validate_genome)

        for field in ("name", "description"):
            ws_env = load_environment("arctic_permafrost")
            ws_env[field] = "   "
            self._assert_both_reject("environment", ws_env, validate_environment)

        ws_var_env = load_json_strict(get_environment_path("lunar_martian"), schema_name="environment")
        ws_var_env["variants"]["lunar_0.16g"]["name"] = "   "
        self._assert_both_reject("environment", ws_var_env, validate_environment)

        for field in ("genome_id", "invention_id", "evaluator_backend"):
            ws_fit = make_valid_fitness()
            ws_fit[field] = "   "
            self._assert_both_reject("fitness", ws_fit, validate_fitness)

        ws_reason = make_valid_fitness(qualified=False)
        ws_reason["disqualification_reasons"] = ["   "]
        self._assert_both_reject("fitness", ws_reason, validate_fitness)

        for gfield in ("unit", "detail"):
            ws_gate = make_valid_fitness()
            ws_gate["gates"]["structural_stress"][gfield] = "   "
            self._assert_both_reject("fitness", ws_gate, validate_fitness)

        ws_fout_unit = make_valid_fitness()
        ws_fout_unit["objectives"]["functional_output"]["unit"] = "   "
        self._assert_both_reject("fitness", ws_fout_unit, validate_fitness)

        for afield in ("evaluator_backend", "generated_at"):
            ws_arch = make_valid_archive()
            ws_arch[afield] = "   "
            self._assert_both_reject("archive", ws_arch, validate_archive)

        ws_cell_id = make_valid_archive()
        ws_cell_id["profiles"]["arctic_permafrost"]["candidates"][0]["cell_id"] = "   "
        self._assert_both_reject("archive", ws_cell_id, validate_archive)

        ws_axis_name = make_valid_archive()
        ws_axis_name["profiles"]["arctic_permafrost"]["map_elites"]["axes"][0]["name"] = "   "
        self._assert_both_reject("archive", ws_axis_name, validate_archive)

        # Empty and whitespace-only keys in open object maps rejected by both contracts.py and JSON Schemas
        for bad_key in ("", "   "):
            bad_params = make_manna_vault_genome()
            bad_params["parameters"][bad_key] = 1.0
            self._assert_both_reject("genome", bad_params, validate_genome)

            bad_mats = make_manna_vault_genome()
            bad_mats["materials"][bad_key] = "aerogel_composite"
            self._assert_both_reject("genome", bad_mats, validate_genome)

            bad_vars = load_json_strict(get_environment_path("lunar_martian"), schema_name="environment")
            bad_vars["variants"][bad_key] = copy.deepcopy(bad_vars["variants"]["lunar_0.16g"])
            self._assert_both_reject("environment", bad_vars, validate_environment)

            bad_desc = make_valid_fitness()
            bad_desc["descriptors"][bad_key] = 1.0
            self._assert_both_reject("fitness", bad_desc, validate_fitness)

            bad_fout = make_valid_fitness()
            bad_fout["objectives"]["functional_output"][bad_key] = 1.0
            self._assert_both_reject("fitness", bad_fout, validate_fitness)

            bad_profs = make_valid_archive()
            bad_profs["profiles"][bad_key] = copy.deepcopy(bad_profs["profiles"]["arctic_permafrost"])
            self._assert_both_reject("archive", bad_profs, validate_archive)

            bad_cells = make_valid_archive()
            cand_copy = copy.deepcopy(bad_cells["profiles"]["arctic_permafrost"]["candidates"][0])
            bad_cells["profiles"]["arctic_permafrost"]["map_elites"]["cells"][bad_key] = cand_copy
            self._assert_both_reject("archive", bad_cells, validate_archive)


if __name__ == "__main__":
    unittest.main()

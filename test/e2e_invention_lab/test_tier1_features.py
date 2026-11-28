"""Tier 1 E2E Tests: Feature Coverage (35 tests: T1-E1-01 .. T1-E7-05).

Strictly opaque-box verification against public schemas, environment profiles,
CLI subprocesses (`python3 -m invention_lab.cli`), and the static web playground
(`/lab/`) via headless Chromium CDP.
"""

from __future__ import annotations

import json
import math
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

import jsonschema

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from test.e2e_invention_lab.cdp_driver import HeadlessCDPSession, LocalStaticServer
from test.e2e_invention_lab.fixtures import reference_manna_vault_genome, shielded_lunar_genome
from test.e2e_invention_lab.harness import (
    INVENTION_LAB_DIR,
    LAB_DIR,
    REPO_ROOT,
    SCHEMAS_DIR,
    SCRIPTS_DIR,
    InventionLabCLI,
    assert_all_finite,
    assert_deb_constraint_domination,
    assert_pareto_nondominated,
    assert_valid_fitness_contract,
    assert_zero_insect_farming,
    load_strict_json,
    validate_with_schema,
)


def _require_cli_available(cli: InventionLabCLI) -> None:
    proc = cli.run(["--help"], timeout=15.0)
    if proc.returncode != 0:
        raise AssertionError(
            f"python3 -m invention_lab.cli --help failed (rc={proc.returncode}): "
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        )


def _write_json(path: Path, payload: Any) -> Path:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _extract_profile_bucket(
    archive: dict[str, Any],
    profile_id: str,
    preset: str | None = None,
) -> dict[str, Any]:
    profiles = archive.get("profiles")
    if not isinstance(profiles, dict) or not profiles:
        raise AssertionError("Archive missing non-empty 'profiles' mapping")

    if preset is not None:
        for entry in profiles.values():
            env = entry.get("environment", {})
            if env.get("profile_id") == profile_id and env.get("body_preset") == preset:
                return entry
        if preset in profiles:
            return profiles[preset]

    for key, entry in profiles.items():
        env = entry.get("environment", {})
        if env.get("profile_id") == profile_id or env.get("body_preset") == profile_id or key == profile_id:
            return entry

    raise AssertionError(
        f"Profile {profile_id!r} (preset={preset!r}) not found in archive.profiles: {list(profiles.keys())}"
    )


def _switch_profile_in_lab(
    cdp: HeadlessCDPSession,
    profile_id: str,
    preset: str | None = None,
) -> str:
    """Discover and activate a profile/preset control in `/lab/` by accessible text/value/label."""
    profile_tokens_map = {
        "arctic_permafrost": ["arctic_permafrost", "arctic", "permafrost"],
        "equatorial_arid": ["equatorial_arid", "equatorial", "arid"],
        "lunar_martian": ["lunar_martian", "lunar / martian", "lunar/martian", "lunar-martian"],
    }
    preset_tokens_map = {
        "lunar_0.16g": ["lunar_0.16g", "0.16g", "0.16", "1.625", "moon"],
        "martian_0.38g": ["martian_0.38g", "0.38g", "0.38", "3.721", "mars"],
    }
    profile_tokens = profile_tokens_map.get(profile_id, [profile_id])
    preset_tokens = preset_tokens_map.get(preset, [preset]) if preset else []

    def _run_select(tokens: list[str], exact_id: str, skip_lunar_martian: bool) -> str:
        js = f"""
        (() => {{
            const exactId = {json.dumps(exact_id.lower())};
            const tokens = {json.dumps([t.lower() for t in tokens])};
            const skipLunarMartian = {json.dumps(skip_lunar_martian)};

            const isVisible = (el) => {{
                const style = window.getComputedStyle(el);
                if (style.display === 'none' || style.visibility === 'hidden') return false;
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
            }};

            const isLunarMartianContainer = (val, textBlob, dataset) => {{
                if ((val || '').toLowerCase() === 'lunar_martian') return true;
                if (
                    dataset &&
                    (dataset.profile || '').toLowerCase() === 'lunar_martian' &&
                    !(dataset.preset || '') &&
                    !(dataset.bodyPreset || '')
                ) return true;
                if (/lunar\\s*\\/\\s*martian/i.test(textBlob || '')) return true;
                return false;
            }};

            const selects = Array.from(document.querySelectorAll('select')).filter(isVisible);
            const clickables = Array.from(
                document.querySelectorAll(
                    'button, [role="tab"], [role="button"], [role="radio"], input[type="radio"], label, [data-profile], [data-preset], [data-body-preset]'
                )
            ).filter(isVisible);

            // 1. Exact value / dataset match before substring matching
            for (const sel of selects) {{
                for (const opt of sel.options) {{
                    const optVal = (opt.value || '').toLowerCase();
                    const ds = opt.dataset || {{}};
                    if (skipLunarMartian && isLunarMartianContainer(optVal, opt.textContent || '', ds)) continue;
                    if (
                        optVal === exactId ||
                        (ds.profile || '').toLowerCase() === exactId ||
                        (ds.profileId || '').toLowerCase() === exactId ||
                        (ds.preset || '').toLowerCase() === exactId ||
                        (ds.bodyPreset || '').toLowerCase() === exactId
                    ) {{
                        if (sel.value !== opt.value) {{
                            sel.value = opt.value;
                            sel.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
                        }}
                        return 'select:' + opt.value;
                    }}
                }}
            }}

            for (const el of clickables) {{
                const elVal = (el.getAttribute('value') || el.value || '').toLowerCase();
                const ds = el.dataset || {{}};
                if (skipLunarMartian && isLunarMartianContainer(elVal, el.textContent || '', ds)) continue;
                if (
                    elVal === exactId ||
                    (ds.profile || '').toLowerCase() === exactId ||
                    (ds.profileId || '').toLowerCase() === exactId ||
                    (ds.preset || '').toLowerCase() === exactId ||
                    (ds.bodyPreset || '').toLowerCase() === exactId
                ) {{
                    el.click();
                    return 'click:' + (el.textContent || elVal).trim();
                }}
            }}

            // 2. Substring token match (strictly skipping lunar_martian container for sub-presets)
            const matchesAny = (raw) => {{
                const s = (raw || '').toLowerCase();
                return tokens.some(t => s.includes(t));
            }};

            for (const sel of selects) {{
                for (const opt of sel.options) {{
                    const optVal = (opt.value || '').toLowerCase();
                    const ds = opt.dataset || {{}};
                    const blob = [
                        opt.value,
                        opt.textContent,
                        opt.getAttribute('aria-label'),
                        ds.profile,
                        ds.profileId,
                        ds.preset,
                        ds.bodyPreset,
                    ].join(' ');
                    if (skipLunarMartian && isLunarMartianContainer(optVal, blob, ds)) continue;
                    if (matchesAny(blob)) {{
                        if (sel.value !== opt.value) {{
                            sel.value = opt.value;
                            sel.dispatchEvent(new Event('input', {{ bubbles: true }}));
                            sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
                        }}
                        return 'select:' + opt.value;
                    }}
                }}
            }}

            for (const el of clickables) {{
                const elVal = (el.getAttribute('value') || el.value || '').toLowerCase();
                const ds = el.dataset || {{}};
                const blob = [
                    el.textContent,
                    el.getAttribute('aria-label'),
                    elVal,
                    ds.profile,
                    ds.profileId,
                    ds.preset,
                    ds.bodyPreset,
                ].join(' ');
                if (skipLunarMartian && isLunarMartianContainer(elVal, blob, ds)) continue;
                if (matchesAny(blob)) {{
                    el.click();
                    return 'click:' + (el.textContent || elVal).trim();
                }}
            }}
            return '';
        }})()
        """
        return str(cdp.eval_js(js) or "")

    if preset is None:
        activated = _run_select(profile_tokens, profile_id, skip_lunar_martian=False)
        if not activated:
            raise AssertionError(f"Could not find profile control matching {profile_id!r} in /lab/")
        cdp.drain_events(0.3)
        return activated

    prof_activated = _run_select(profile_tokens, profile_id, skip_lunar_martian=False)
    if prof_activated:
        cdp.drain_events(0.2)
    preset_activated = _run_select(preset_tokens, preset, skip_lunar_martian=True)
    if not preset_activated:
        raise AssertionError(
            f"Could not find sub-preset control matching {preset!r} (tokens={preset_tokens!r}) in /lab/; "
            f"profile_step={prof_activated!r}"
        )
    cdp.drain_events(0.3)
    return f"{prof_activated}>{preset_activated}" if prof_activated else preset_activated


def _click_lab_button(cdp: HeadlessCDPSession, pattern: str, description: str) -> str:
    js = f"""
    (() => {{
        const rx = new RegExp({json.dumps(pattern)}, 'i');
        const els = Array.from(document.querySelectorAll('button, [role="button"], a[download], a'));
        for (const el of els) {{
            const label = [
                el.textContent || '',
                el.getAttribute('aria-label') || '',
                el.getAttribute('title') || '',
                el.dataset ? (el.dataset.action || '') : '',
            ].join(' ').trim();
            if (rx.test(label)) {{
                el.click();
                return label;
            }}
        }}
        return '';
    }})()
    """
    clicked = cdp.eval_js(js)
    if not clicked:
        raise AssertionError(f"Could not find {description} button matching /{pattern}/i in /lab/")
    cdp.drain_events(0.25)
    return str(clicked)


class TestTier1E1Contracts(unittest.TestCase):
    """Tier 1 — E1: Contract Schema Validation."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t1_e1_01_valid_genome_passes_validation(self) -> None:
        """T1-E1-01: Reference Manna Vault (#119) genome.json passes schema & CLI validation."""
        genome = reference_manna_vault_genome()
        validate_with_schema(genome, "genome.schema.json")
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e1_01_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", genome)
            proc = self.cli.validate("genome", gpath)
            self.assertEqual(
                proc.returncode,
                0,
                f"CLI validate genome failed: stdout={proc.stdout!r}, stderr={proc.stderr!r}",
            )

    def test_t1_e1_02_valid_environments_pass_validation(self) -> None:
        """T1-E1-02: All 3 swappable environment.json profiles pass schema & CLI validation."""
        env_dir = INVENTION_LAB_DIR / "environments"
        expected_profiles = ("arctic_permafrost", "equatorial_arid", "lunar_martian")
        for profile_id in expected_profiles:
            env_path = env_dir / f"{profile_id}.json"
            self.assertTrue(env_path.is_file(), f"Missing environment file: {env_path}")
            payload = load_strict_json(env_path)
            validate_with_schema(payload, "environment.schema.json")

        _require_cli_available(self.cli)
        for profile_id in expected_profiles:
            env_path = env_dir / f"{profile_id}.json"
            proc = self.cli.validate("environment", env_path)
            self.assertEqual(
                proc.returncode,
                0,
                f"CLI validate environment {profile_id} failed: {proc.stderr or proc.stdout}",
            )

    def test_t1_e1_03_valid_fitness_emitted_by_cli_passes_validation(self) -> None:
        """T1-E1-03: CLI-evaluated fitness.json passes schema and contract validation."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e1_03_") as tmp:
            tmp_dir = Path(tmp)
            gpath = _write_json(tmp_dir / "genome.json", reference_manna_vault_genome())
            fpath = tmp_dir / "fitness.json"
            proc, fitness = self.cli.evaluate(gpath, profile="arctic_permafrost", out_path=fpath)
            self.assertEqual(proc.returncode, 0, f"CLI evaluate failed: {proc.stderr or proc.stdout}")
            self.assertIsNotNone(fitness, "CLI evaluate did not produce parseable fitness JSON")
            assert fitness is not None
            assert_valid_fitness_contract(
                fitness,
                expected_profile_id="arctic_permafrost",
                require_descriptors=True,
            )
            if not fpath.is_file():
                _write_json(fpath, fitness)
            vproc = self.cli.validate("fitness", fpath)
            self.assertEqual(vproc.returncode, 0, f"CLI validate fitness failed: {vproc.stderr or vproc.stdout}")

    def test_t1_e1_04_valid_archive_passes_validation(self) -> None:
        """T1-E1-04: Pre-computed static archive JSON passes archive.schema.json and CLI validation."""
        archive_path = LAB_DIR / "data" / "manna_vault_archive.json"
        self.assertTrue(archive_path.is_file(), f"Missing static archive: {archive_path}")
        archive = load_strict_json(archive_path)
        validate_with_schema(archive, "archive.schema.json")
        self.assertGreater(len(archive["profiles"]), 0)
        for pid, bucket in archive["profiles"].items():
            self.assertGreater(len(bucket["candidates"]), 0, f"Profile {pid} has no candidates")

        _require_cli_available(self.cli)
        vproc = self.cli.validate("archive", archive_path)
        self.assertEqual(vproc.returncode, 0, f"CLI validate archive failed: {vproc.stderr or vproc.stdout}")

    def test_t1_e1_05_schema_files_are_valid_json_schemas(self) -> None:
        """T1-E1-05: All 4 JSON Schema files exist and validate under Draft 2020-12."""
        required = (
            "genome.schema.json",
            "environment.schema.json",
            "fitness.schema.json",
            "archive.schema.json",
        )
        for name in required:
            schema_path = SCHEMAS_DIR / name
            self.assertTrue(schema_path.is_file(), f"Missing schema file: {schema_path}")
            schema = load_strict_json(schema_path)
            self.assertIsInstance(schema, dict)
            self.assertEqual(schema.get("type"), "object")
            jsonschema.Draft202012Validator.check_schema(schema)


class TestTier1E2Environments(unittest.TestCase):
    """Tier 1 — E2: Swappable Environment Profiles."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t1_e2_01_load_arctic_permafrost_profile(self) -> None:
        """T1-E2-01: Load arctic_permafrost profile and verify physical constants."""
        profiles = self.cli.profiles()
        self.assertIn("arctic_permafrost", profiles)
        env = profiles["arctic_permafrost"]
        validate_with_schema(env, "environment.schema.json")
        self.assertEqual(env["profile_id"], "arctic_permafrost")
        reg = env["regime"]
        self.assertTrue(math.isclose(reg["gravity_m_s2"], 9.80665, rel_tol=1e-3))
        self.assertLessEqual(reg["ambient_temp_min_c"], -40.0)
        self.assertGreaterEqual(reg["snow_overburden_kpa"], 15.0)
        self.assertGreaterEqual(reg["freeze_thaw_cycles_yr"], 180)
        self.assertLessEqual(reg["soil_bearing_limit_kpa"], 25.0)

    def test_t1_e2_02_load_equatorial_arid_profile(self) -> None:
        """T1-E2-02: Load equatorial_arid profile and verify thermal/dust constants."""
        profiles = self.cli.profiles()
        self.assertIn("equatorial_arid", profiles)
        env = profiles["equatorial_arid"]
        validate_with_schema(env, "environment.schema.json")
        self.assertEqual(env["profile_id"], "equatorial_arid")
        reg = env["regime"]
        self.assertTrue(math.isclose(reg["gravity_m_s2"], 9.80665, rel_tol=1e-3))
        self.assertGreaterEqual(reg["ambient_temp_max_c"], 45.0)
        self.assertGreaterEqual(reg["solar_flux_w_m2"], 1000.0)
        self.assertGreaterEqual(reg["dust_abrasion_index"], 0.7)
        self.assertLessEqual(reg["dust_particle_um"], 15.0)

    def test_t1_e2_03_load_lunar_martian_default_lunar_016g(self) -> None:
        """T1-E2-03: Load lunar_martian default (lunar_0.16g) profile."""
        profiles = self.cli.profiles()
        self.assertIn("lunar_martian", profiles)
        env = profiles["lunar_martian"]
        validate_with_schema(env, "environment.schema.json")
        self.assertEqual(env["profile_id"], "lunar_martian")
        self.assertEqual(env["body_preset"], "lunar_0.16g")
        reg = env["regime"]
        self.assertGreaterEqual(reg["gravity_m_s2"], 1.60)
        self.assertLessEqual(reg["gravity_m_s2"], 1.65)
        self.assertEqual(reg["atmospheric_pressure_kpa"], 0.0)
        self.assertLessEqual(reg["ambient_temp_min_c"], -175.0)
        self.assertGreaterEqual(reg["ambient_temp_max_c"], 105.0)
        self.assertGreaterEqual(reg["radiation_unshielded_msv_yr"], 400.0)
        self.assertGreater(reg["electrostatic_regolith_kv"], 0.0)

    def test_t1_e2_04_load_lunar_martian_mars_038g_sub_preset(self) -> None:
        """T1-E2-04: Load lunar_martian Mars sub-preset (martian_0.38g)."""
        profiles = self.cli.profiles()
        self.assertIn("lunar_martian", profiles)
        env = profiles["lunar_martian"]
        variants = env.get("variants", {})
        self.assertIn("martian_0.38g", variants, f"Missing martian_0.38g variant in {list(variants.keys())}")
        mars = variants["martian_0.38g"]
        self.assertEqual(mars.get("body_preset"), "martian_0.38g")
        reg = mars["regime"]
        self.assertGreaterEqual(reg["gravity_m_s2"], 3.70)
        self.assertLessEqual(reg["gravity_m_s2"], 3.75)
        self.assertGreaterEqual(reg["atmospheric_pressure_kpa"], 0.55)
        self.assertLessEqual(reg["atmospheric_pressure_kpa"], 0.70)
        self.assertLessEqual(reg["ambient_temp_min_c"], -120.0)
        self.assertGreaterEqual(reg["radiation_unshielded_msv_yr"], 200.0)

    def test_t1_e2_05_static_lab_environments_json_bundles_all_profiles(self) -> None:
        """T1-E2-05: Static lab/data/environments.json bundles all 3 profiles consistently."""
        bundle_path = LAB_DIR / "data" / "environments.json"
        self.assertTrue(bundle_path.is_file(), f"Missing static environments bundle: {bundle_path}")
        bundle = load_strict_json(bundle_path)
        self.assertIsInstance(bundle, dict)
        env_map = bundle.get("profiles", bundle)
        for pid in ("arctic_permafrost", "equatorial_arid", "lunar_martian"):
            self.assertIn(pid, env_map, f"Missing {pid} in lab/data/environments.json")
            validate_with_schema(env_map[pid], "environment.schema.json")
        lm = env_map["lunar_martian"]
        self.assertIn("martian_0.38g", lm.get("variants", {}), "Missing martian_0.38g in lab/data/environments.json")


class TestTier1E3PluginAndFieldcraft(unittest.TestCase):
    """Tier 1 — E3: Manna Vault (#119) Plugin & FieldCraft Adapter."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t1_e3_01_manna_vault_plugin_evaluates_reference_cad_geometry(self) -> None:
        """T1-E3-01: Manna Vault (#119) plugin registers and evaluates reference CAD geometry."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e3_01_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", reference_manna_vault_genome())
            fpath = Path(tmp) / "fitness.json"
            proc, fitness = self.cli.evaluate(gpath, profile="arctic_permafrost", out_path=fpath)
            self.assertEqual(proc.returncode, 0, f"Evaluate failed: {proc.stderr or proc.stdout}")
            self.assertIsNotNone(fitness)
            assert fitness is not None
            assert_valid_fitness_contract(fitness, expected_profile_id="arctic_permafrost")
            self.assertEqual(fitness["invention_id"], "manna-vault-119")
            self.assertTrue(fitness["qualified"], f"Expected reference genome qualified: {fitness['disqualification_reasons']}")
            self.assertGreaterEqual(fitness["gates"]["structural_stress"]["metric"], 1.5)

    def test_t1_e3_02_fieldcraft_adapter_emits_declarative_command_pipeline(self) -> None:
        """T1-E3-02: FieldCraft adapter emits valid declarative JSON command pipeline."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e3_02_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", reference_manna_vault_genome())
            fc_path = Path(tmp) / "fieldcraft_job.json"
            proc, cmds = self.cli.export_fieldcraft(gpath, profile="arctic_permafrost", out_path=fc_path)
            self.assertEqual(proc.returncode, 0, f"FieldCraft export failed: {proc.stderr or proc.stdout}")
            self.assertIsInstance(cmds, list)
            assert cmds is not None
            self.assertGreater(len(cmds), 0)
            for item in cmds:
                self.assertIsInstance(item, dict)
                self.assertIsInstance(item.get("command"), str)
                self.assertIsInstance(item.get("params"), dict)
            cmd_names = {item["command"] for item in cmds}
            expected = {
                "model.units",
                "mesh.block",
                "model.material.create",
                "model.boundary_condition.create",
                "model.load.create",
                "model.step.create",
                "solve.static",
                "solve.probe",
            }
            missing = expected - cmd_names
            self.assertFalse(missing, f"FieldCraft pipeline missing required commands: {sorted(missing)}")

    def test_t1_e3_03_fieldcraft_job_units_and_material_constants(self) -> None:
        """T1-E3-03: FieldCraft job units and material constants match thermal-structural conventions."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e3_03_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", reference_manna_vault_genome())
            fc_path = Path(tmp) / "fieldcraft_job.json"
            proc, cmds = self.cli.export_fieldcraft(gpath, profile="arctic_permafrost", out_path=fc_path)
            self.assertEqual(proc.returncode, 0, f"FieldCraft export failed: {proc.stderr or proc.stdout}")
            assert cmds is not None

            units_cmds = [c for c in cmds if c["command"] == "model.units"]
            self.assertTrue(units_cmds, "Missing model.units command")
            self.assertEqual(units_cmds[0]["params"].get("system"), "mm-t-s-N-MPa")

            mesh_cmds = [c for c in cmds if c["command"] == "mesh.block"]
            self.assertTrue(mesh_cmds, "Missing mesh.block command")
            self.assertTrue(any(c["params"].get("kind") == "hex20" for c in mesh_cmds))

            mat_cmds = [c for c in cmds if c["command"] == "model.material.create"]
            self.assertTrue(mat_cmds, "Missing model.material.create command")
            geo_mat = next(
                (c["params"] for c in mat_cmds if "elastic" in c["params"] and "thermal" in c["params"]),
                None,
            )
            self.assertIsNotNone(geo_mat, "No material with both elastic and thermal blocks found")
            assert geo_mat is not None
            self.assertEqual(geo_mat["elastic"].get("type"), "isotropic")
            self.assertGreater(geo_mat["elastic"].get("young", 0.0), 0.0)
            self.assertGreater(geo_mat["elastic"].get("poisson", 0.0), 0.0)
            self.assertGreater(geo_mat.get("density", 0.0), 0.0)
            self.assertGreater(geo_mat["thermal"].get("conductivity", 0.0), 0.0)
            self.assertGreater(geo_mat["thermal"].get("expansion", 0.0), 0.0)
            self.assertGreater(geo_mat["thermal"].get("specific_heat", 0.0), 0.0)

    def test_t1_e3_04_fieldcraft_job_coupled_temperature_displacement_bcs(self) -> None:
        """T1-E3-04: FieldCraft job includes coupled temperature-displacement step and BCs/loads."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e3_04_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", reference_manna_vault_genome())
            fc_path = Path(tmp) / "fieldcraft_job.json"
            proc, cmds = self.cli.export_fieldcraft(gpath, profile="arctic_permafrost", out_path=fc_path)
            self.assertEqual(proc.returncode, 0, f"FieldCraft export failed: {proc.stderr or proc.stdout}")
            assert cmds is not None

            bcs = [c["params"] for c in cmds if c["command"] == "model.boundary_condition.create"]
            bc_types = {bc.get("type") for bc in bcs}
            self.assertIn("fixed", bc_types, "Missing fixed footing boundary condition")
            self.assertIn("temperature", bc_types, "Missing thermal boundary condition")
            temp_bcs = [bc for bc in bcs if bc.get("type") == "temperature"]
            self.assertGreaterEqual(len(temp_bcs), 2, "Expected exterior and interior temperature BCs")

            loads = [c["params"] for c in cmds if c["command"] == "model.load.create"]
            load_types = {ld.get("type") for ld in loads}
            self.assertIn("gravity", load_types, "Missing gravity load")
            self.assertIn("pressure", load_types, "Missing overburden pressure load")

            steps = [c["params"] for c in cmds if c["command"] == "model.step.create"]
            coupled = [
                st for st in steps
                if st.get("procedure", {}).get("type") == "coupled_temperature_displacement"
            ]
            self.assertTrue(coupled, "Missing coupled_temperature_displacement step")
            self.assertGreater(len(coupled[0].get("boundary_conditions", [])), 0)
            self.assertGreater(len(coupled[0].get("loads", [])), 0)

    def test_t1_e3_05_extensibility_contract_invention_id_dispatch(self) -> None:
        """T1-E3-05: Envelope schema is invention-agnostic and CLI dispatches via invention_id."""
        schema = load_strict_json(SCHEMAS_DIR / "genome.schema.json")
        inv_prop = schema["properties"]["invention_id"]
        self.assertNotIn("enum", inv_prop, "genome.schema.json must not hardcode invention_id enum")
        self.assertIn("pattern", inv_prop)
        params_prop = schema["properties"]["parameters"]
        self.assertNotIn("required", params_prop, "genome.schema.json must not hardcode Manna-specific parameters")

        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e3_05_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", reference_manna_vault_genome())
            proc, fitness = self.cli.evaluate(gpath, profile="arctic_permafrost", out_path=Path(tmp) / "fit.json")
            self.assertEqual(proc.returncode, 0, f"Plugin dispatch evaluate failed: {proc.stderr or proc.stdout}")
            assert fitness is not None
            self.assertEqual(fitness["invention_id"], "manna-vault-119")


class TestTier1E4SurvivalGates(unittest.TestCase):
    """Tier 1 — E4: Four Hard Survival Gates."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t1_e4_01_all_four_gates_pass_for_arctic_reference(self) -> None:
        """T1-E4-01: All 4 survival gates pass for well-dimensioned Arctic Manna Vault."""
        _require_cli_available(self.cli)
        genome = reference_manna_vault_genome(
            overrides={
                "rammed_earth_thickness_m": 0.55,
                "insulation_thickness_m": 0.14,
                "seal_stages": 3,
                "geopolymer_binder_pct": 12.0,
            }
        )
        with tempfile.TemporaryDirectory(prefix="t1_e4_01_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", genome)
            proc, fitness = self.cli.evaluate(gpath, profile="arctic_permafrost", out_path=Path(tmp) / "fit.json")
            self.assertEqual(proc.returncode, 0, f"Evaluate failed: {proc.stderr or proc.stdout}")
            assert fitness is not None
            assert_valid_fitness_contract(fitness, expected_profile_id="arctic_permafrost")
            self.assertTrue(fitness["qualified"])
            self.assertEqual(fitness["disqualification_reasons"], [])
            for gname, gate in fitness["gates"].items():
                self.assertTrue(gate["passed"], f"Expected gate {gname} to pass: {gate}")
                self.assertGreaterEqual(gate["margin"], 0.0, f"Expected non-negative margin for {gname}")

    def test_t1_e4_02_structural_stress_gate_computes_fos_and_margin(self) -> None:
        """T1-E4-02: structural_stress gate computes FoS, margin, and responds to overburden."""
        _require_cli_available(self.cli)
        base = reference_manna_vault_genome()
        heavy = reference_manna_vault_genome(
            overrides={"regolith_shield_thickness_m": 1.5},
            genome_id="mv-119-heavy-001",
        )
        with tempfile.TemporaryDirectory(prefix="t1_e4_02_") as tmp:
            p1 = _write_json(Path(tmp) / "g1.json", base)
            p2 = _write_json(Path(tmp) / "g2.json", heavy)
            proc1, f1 = self.cli.evaluate(p1, profile="arctic_permafrost", out_path=Path(tmp) / "f1.json")
            proc2, f2 = self.cli.evaluate(p2, profile="arctic_permafrost", out_path=Path(tmp) / "f2.json")
            self.assertEqual(proc1.returncode, 0)
            self.assertEqual(proc2.returncode, 0)
            assert f1 is not None and f2 is not None
            g1 = f1["gates"]["structural_stress"]
            g2 = f2["gates"]["structural_stress"]
            self.assertEqual(g1["unit"], "FoS")
            self.assertTrue(g1["detail"].strip())
            self.assertLess(g2["metric"], g1["metric"], "Heavy overburden should reduce structural FoS")

    def test_t1_e4_03_thermal_envelope_gate_maintains_safe_interior(self) -> None:
        """T1-E4-03: thermal_envelope gate maintains safe interior [10°C, 30°C] across Arctic & Arid."""
        _require_cli_available(self.cli)
        genome = reference_manna_vault_genome(overrides={"insulation_thickness_m": 0.18})
        with tempfile.TemporaryDirectory(prefix="t1_e4_03_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", genome)
            for pid in ("arctic_permafrost", "equatorial_arid"):
                proc, fitness = self.cli.evaluate(gpath, profile=pid, out_path=Path(tmp) / f"{pid}.json")
                self.assertEqual(proc.returncode, 0)
                assert fitness is not None
                th = fitness["gates"]["thermal_envelope"]
                self.assertTrue(th["passed"], f"Thermal gate failed on {pid}: {th}")
                self.assertGreaterEqual(th["metric"], 10.0)
                self.assertLessEqual(th["metric"], 30.0)
                self.assertEqual(th["limit"], [10.0, 30.0])

    def test_t1_e4_04_radiation_shielding_gate_passes_with_regolith_offworld(self) -> None:
        """T1-E4-04: radiation_shielding gate passes with adequate regolith overburden on Moon & Mars."""
        _require_cli_available(self.cli)
        genome = shielded_lunar_genome(overrides={"regolith_shield_thickness_m": 2.0})
        with tempfile.TemporaryDirectory(prefix="t1_e4_04_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", genome)
            for preset in ("lunar_0.16g", "martian_0.38g"):
                proc, fitness = self.cli.evaluate(
                    gpath,
                    profile="lunar_martian",
                    preset=preset,
                    out_path=Path(tmp) / f"{preset}.json",
                )
                self.assertEqual(proc.returncode, 0, f"Evaluate failed for {preset}: {proc.stderr or proc.stdout}")
                assert fitness is not None
                rad = fitness["gates"]["radiation_shielding"]
                self.assertTrue(rad["passed"], f"Radiation gate failed on {preset}: {rad}")
                self.assertLessEqual(rad["metric"], 50.0)

    def test_t1_e4_05_dust_grime_abrasion_gate_passes_with_3_stage_sealing(self) -> None:
        """T1-E4-05: dust_grime_abrasion gate passes with 3-stage fvmq_ptfe_eptfe sealing."""
        _require_cli_available(self.cli)
        genome = shielded_lunar_genome()
        with tempfile.TemporaryDirectory(prefix="t1_e4_05_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", genome)
            for pid, preset in (("equatorial_arid", None), ("lunar_martian", "lunar_0.16g")):
                proc, fitness = self.cli.evaluate(
                    gpath,
                    profile=pid,
                    preset=preset,
                    out_path=Path(tmp) / f"{pid}.json",
                )
                self.assertEqual(proc.returncode, 0)
                assert fitness is not None
                dust = fitness["gates"]["dust_grime_abrasion"]
                self.assertTrue(dust["passed"], f"Dust gate failed on {pid}: {dust}")
                self.assertGreaterEqual(dust["metric"], 1.0)
                self.assertGreaterEqual(dust["margin"], 0.0)


class TestTier1E5Objectives(unittest.TestCase):
    """Tier 1 — E5: Four Pareto Optimization Objectives."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t1_e5_01_mass_embodied_energy_scales_with_geometry(self) -> None:
        """T1-E5-01: mass_embodied_energy scales monotonically with vault length and wall thickness."""
        _require_cli_available(self.cli)
        small = reference_manna_vault_genome(
            overrides={"vault_length_m": 15.0, "rammed_earth_thickness_m": 0.45},
            genome_id="mv-small",
        )
        large = reference_manna_vault_genome(
            overrides={"vault_length_m": 25.0, "rammed_earth_thickness_m": 0.60},
            genome_id="mv-large",
        )
        with tempfile.TemporaryDirectory(prefix="t1_e5_01_") as tmp:
            p1 = _write_json(Path(tmp) / "s.json", small)
            p2 = _write_json(Path(tmp) / "l.json", large)
            proc1, f1 = self.cli.evaluate(p1, profile="arctic_permafrost", out_path=Path(tmp) / "fs.json")
            proc2, f2 = self.cli.evaluate(p2, profile="arctic_permafrost", out_path=Path(tmp) / "fl.json")
            self.assertEqual(proc1.returncode, 0)
            self.assertEqual(proc2.returncode, 0)
            assert f1 is not None and f2 is not None
            m1 = f1["objectives"]["mass_embodied_energy"]
            m2 = f2["objectives"]["mass_embodied_energy"]
            self.assertEqual(m1["direction"], "minimize")
            self.assertGreater(m2["mass_kg"], m1["mass_kg"])
            self.assertGreater(m2["embodied_energy_mj"], m1["embodied_energy_mj"])
            self.assertGreater(m2["score"], m1["score"])

    def test_t1_e5_02_fabrication_time_scales_with_volume(self) -> None:
        """T1-E5-02: fabrication_time_hr scales with printable adobe vault thickness and length."""
        _require_cli_available(self.cli)
        small = reference_manna_vault_genome(
            overrides={"vault_length_m": 15.0, "adobe_vault_thickness_m": 0.25},
            genome_id="mv-fab-small",
        )
        large = reference_manna_vault_genome(
            overrides={"vault_length_m": 25.0, "adobe_vault_thickness_m": 0.45},
            genome_id="mv-fab-large",
        )
        with tempfile.TemporaryDirectory(prefix="t1_e5_02_") as tmp:
            p1 = _write_json(Path(tmp) / "s.json", small)
            p2 = _write_json(Path(tmp) / "l.json", large)
            proc1, f1 = self.cli.evaluate(p1, profile="arctic_permafrost", out_path=Path(tmp) / "fs.json")
            proc2, f2 = self.cli.evaluate(p2, profile="arctic_permafrost", out_path=Path(tmp) / "fl.json")
            self.assertEqual(proc1.returncode, 0)
            self.assertEqual(proc2.returncode, 0)
            assert f1 is not None and f2 is not None
            t1 = f1["objectives"]["fabrication_time_hr"]
            t2 = f2["objectives"]["fabrication_time_hr"]
            self.assertEqual(t1["direction"], "minimize")
            self.assertEqual(t1["unit"], "hr")
            self.assertGreater(t2["value"], t1["value"])

    def test_t1_e5_03_durability_mtbf_increases_with_protection(self) -> None:
        """T1-E5-03: durability_mtbf_hr increases with higher seal stages and geopolymer binder."""
        _require_cli_available(self.cli)
        low_prot = reference_manna_vault_genome(
            overrides={"seal_stages": 2, "geopolymer_binder_pct": 8.0},
            genome_id="mv-dur-low",
        )
        high_prot = reference_manna_vault_genome(
            overrides={"seal_stages": 3, "geopolymer_binder_pct": 14.0},
            genome_id="mv-dur-high",
        )
        with tempfile.TemporaryDirectory(prefix="t1_e5_03_") as tmp:
            p1 = _write_json(Path(tmp) / "low.json", low_prot)
            p2 = _write_json(Path(tmp) / "high.json", high_prot)
            proc1, f1 = self.cli.evaluate(p1, profile="equatorial_arid", out_path=Path(tmp) / "fl.json")
            proc2, f2 = self.cli.evaluate(p2, profile="equatorial_arid", out_path=Path(tmp) / "fh.json")
            self.assertEqual(proc1.returncode, 0)
            self.assertEqual(proc2.returncode, 0)
            assert f1 is not None and f2 is not None
            d1 = f1["objectives"]["durability_mtbf_hr"]
            d2 = f2["objectives"]["durability_mtbf_hr"]
            self.assertEqual(d1["direction"], "maximize")
            self.assertGreater(d2["value"], d1["value"])

    def test_t1_e5_04_functional_output_scales_with_aeroponic_capacity(self) -> None:
        """T1-E5-04: functional_output scales with aeroponic towers and tiers."""
        _require_cli_available(self.cli)
        low_cap = reference_manna_vault_genome(
            overrides={"aeroponic_towers": 24, "aeroponic_tiers": 3},
            genome_id="mv-cap-low",
        )
        high_cap = reference_manna_vault_genome(
            overrides={"aeroponic_towers": 40, "aeroponic_tiers": 5},
            genome_id="mv-cap-high",
        )
        with tempfile.TemporaryDirectory(prefix="t1_e5_04_") as tmp:
            p1 = _write_json(Path(tmp) / "low.json", low_cap)
            p2 = _write_json(Path(tmp) / "high.json", high_cap)
            proc1, f1 = self.cli.evaluate(p1, profile="arctic_permafrost", out_path=Path(tmp) / "fl.json")
            proc2, f2 = self.cli.evaluate(p2, profile="arctic_permafrost", out_path=Path(tmp) / "fh.json")
            self.assertEqual(proc1.returncode, 0)
            self.assertEqual(proc2.returncode, 0)
            assert f1 is not None and f2 is not None
            o1 = f1["objectives"]["functional_output"]
            o2 = f2["objectives"]["functional_output"]
            self.assertEqual(o1["direction"], "maximize")
            self.assertGreater(o2["score"], o1["score"])
            if "crop_yield_kg_yr" in o1 and "crop_yield_kg_yr" in o2:
                self.assertGreater(o2["crop_yield_kg_yr"], o1["crop_yield_kg_yr"])

    def test_t1_e5_05_descriptors_and_zero_insect_farming_compliance(self) -> None:
        """T1-E5-05: Descriptors are positive finite and outputs contain zero insect-farming terms."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e5_05_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", reference_manna_vault_genome())
            proc, fitness = self.cli.evaluate(gpath, profile="arctic_permafrost", out_path=Path(tmp) / "fit.json")
            self.assertEqual(proc.returncode, 0)
            assert fitness is not None
            assert_valid_fitness_contract(fitness, "arctic_permafrost", require_descriptors=True)
            desc = fitness["descriptors"]
            self.assertGreater(desc.get("shell_areal_density_g_cm2", 0.0), 0.0)
            self.assertGreater(desc.get("specific_yield_kg_per_m3", 0.0), 0.0)
            assert_zero_insect_farming(fitness)
            assert_zero_insect_farming(self.cli.profiles())


class TestTier1E6EvolutionAndArchive(unittest.TestCase):
    """Tier 1 — E6: NSGA-II / MAP-Elites Evolution & Static Archive Generation."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t1_e6_01_nsga2_produces_valid_nondominated_pareto_front(self) -> None:
        """T1-E6-01: NSGA-II evolution produces qualified non-dominated rank-1 Pareto front."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e6_01_") as tmp:
            arc_path = Path(tmp) / "archive.json"
            proc, archive = self.cli.evolve(
                profile="arctic_permafrost",
                population=24,
                generations=8,
                seed=42,
                out_path=arc_path,
            )
            self.assertEqual(proc.returncode, 0, f"Evolve failed: {proc.stderr or proc.stdout}")
            assert archive is not None
            validate_with_schema(archive, "archive.schema.json")
            bucket = _extract_profile_bucket(archive, "arctic_permafrost")
            candidates = bucket["candidates"]
            self.assertGreater(len(candidates), 0)
            rank1_q = [
                c for c in candidates
                if c["fitness"]["qualified"] and c["fitness"].get("pareto", {}).get("rank") == 1
            ]
            self.assertGreater(len(rank1_q), 0, "Expected at least one qualified rank-1 Pareto candidate")
            assert_pareto_nondominated(rank1_q)
            assert_deb_constraint_domination(candidates)

    def test_t1_e6_02_map_elites_populates_distinct_niche_cells(self) -> None:
        """T1-E6-02: MAP-Elites behavioral archive populates distinct niche cells."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e6_02_") as tmp:
            arc_path = Path(tmp) / "archive.json"
            proc, archive = self.cli.evolve(
                profile="arctic_permafrost",
                population=24,
                generations=8,
                seed=42,
                out_path=arc_path,
            )
            self.assertEqual(proc.returncode, 0, f"Evolve failed: {proc.stderr or proc.stdout}")
            assert archive is not None
            bucket = _extract_profile_bucket(archive, "arctic_permafrost")
            grid = bucket["map_elites"]
            axes = grid["axes"]
            cells = grid["cells"]
            self.assertGreaterEqual(len(axes), 2)
            self.assertGreaterEqual(len(cells), 2, "Expected multiple distinct MAP-Elites cells populated")
            axis_names = {a["name"] for a in axes}
            self.assertIn("shell_areal_density_g_cm2", axis_names)
            self.assertIn("specific_yield_kg_per_m3", axis_names)
            for cell_id, cand in cells.items():
                self.assertIn("genome", cand, f"Cell {cell_id} missing genome")
                self.assertIn("fitness", cand, f"Cell {cell_id} missing fitness")
                assert_valid_fitness_contract(cand["fitness"], "arctic_permafrost", require_descriptors=True)

    def test_t1_e6_03_deterministic_reproducibility_with_fixed_seed(self) -> None:
        """T1-E6-03: Identical CLI evolution runs with fixed --seed produce identical results."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e6_03_") as tmp:
            p1 = Path(tmp) / "run1.json"
            p2 = Path(tmp) / "run2.json"
            proc1, a1 = self.cli.evolve(
                profile="equatorial_arid",
                population=16,
                generations=6,
                seed=123,
                out_path=p1,
            )
            proc2, a2 = self.cli.evolve(
                profile="equatorial_arid",
                population=16,
                generations=6,
                seed=123,
                out_path=p2,
            )
            self.assertEqual(proc1.returncode, 0)
            self.assertEqual(proc2.returncode, 0)
            assert a1 is not None and a2 is not None
            b1 = _extract_profile_bucket(a1, "equatorial_arid")
            b2 = _extract_profile_bucket(a2, "equatorial_arid")
            self.assertEqual(b1["candidates"], b2["candidates"])
            self.assertEqual(b1["pareto_front"], b2["pareto_front"])
            self.assertEqual(b1["map_elites"], b2["map_elites"])

    def test_t1_e6_04_precomputed_static_archive_covers_all_environments(self) -> None:
        """T1-E6-04: Pre-computed lab/data/manna_vault_archive.json covers all environment profiles."""
        archive_path = LAB_DIR / "data" / "manna_vault_archive.json"
        self.assertTrue(archive_path.is_file(), f"Missing static archive: {archive_path}")
        archive = load_strict_json(archive_path)
        validate_with_schema(archive, "archive.schema.json")
        assert_zero_insect_farming(archive)

        for required_pid in ("arctic_permafrost", "equatorial_arid", "lunar_martian"):
            bucket = _extract_profile_bucket(archive, required_pid)
            qualified = [c for c in bucket["candidates"] if c["fitness"]["qualified"]]
            self.assertGreater(len(qualified), 0, f"Static archive {required_pid} has 0 qualified candidates")

    def test_t1_e6_05_generate_lab_archive_script_emits_valid_json(self) -> None:
        """T1-E6-05: scripts/generate_lab_archive.py regenerates clean schema-valid JSON in temp dir."""
        script_path = SCRIPTS_DIR / "generate_lab_archive.py"
        self.assertTrue(script_path.is_file(), f"Missing archive generator script: {script_path}")
        with tempfile.TemporaryDirectory(prefix="t1_e6_05_") as tmp:
            out_dir = Path(tmp)
            proc = self.cli.run_generate_archive(out_dir=out_dir)
            self.assertEqual(
                proc.returncode,
                0,
                f"generate_lab_archive.py failed: stdout={proc.stdout!r}, stderr={proc.stderr!r}",
            )
            archive_file = out_dir / "manna_vault_archive.json"
            env_file = out_dir / "environments.json"
            self.assertTrue(archive_file.is_file(), f"Missing generated {archive_file}")
            self.assertTrue(env_file.is_file(), f"Missing generated {env_file}")
            archive = load_strict_json(archive_file)
            validate_with_schema(archive, "archive.schema.json")
            env_bundle = load_strict_json(env_file)
            self.assertIsInstance(env_bundle, dict)


class TestTier1E7WebPlayground(unittest.TestCase):
    """Tier 1 — E7: Zero-Backend Static Web Playground (/lab/) & CLI Parity."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t1_e7_01_lab_loads_cleanly_zero_errors_zero_external_calls(self) -> None:
        """T1-E7-01: /lab/ HTTP load renders UI with zero errors and zero external calls."""
        self.assertTrue((LAB_DIR / "index.html").is_file(), f"Missing {LAB_DIR / 'index.html'}")
        with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession() as cdp:
            cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
            cdp.assert_clean_runtime()
            cdp.assert_zero_external_requests("127.0.0.1")
            lab_reqs = [r for r in srv.requests if r["path"].rstrip("/") == "/lab" or r["path"] == "/lab/index.html"]
            self.assertTrue(any(r["status"] == 200 for r in lab_reqs), f"Expected HTTP 200 for /lab/, got {srv.requests}")
            body_len = cdp.eval_js("(document.body && document.body.innerText || '').trim().length")
            self.assertGreater(body_len, 40, "/lab/ rendered empty body")

    def test_t1_e7_02_lab_loads_precomputed_static_archive_on_startup(self) -> None:
        """T1-E7-02: /lab/ loads pre-computed static archive and renders candidates/gates on startup."""
        self.assertTrue((LAB_DIR / "index.html").is_file(), f"Missing {LAB_DIR / 'index.html'}")
        with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession() as cdp:
            cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
            cdp.wait_for(
                "document.querySelectorAll('table tbody tr, [data-candidate-id], [role=\"row\"], .candidate-card, .candidate-row').length > 0 "
                "|| /mv-|qualified|structural|thermal/i.test(document.body.innerText || '')",
                timeout=15.0,
            )
            cdp.assert_clean_runtime()
            fetched_archive = any("manna_vault_archive.json" in r["url"] for r in cdp.network_requests)
            self.assertTrue(fetched_archive, "Expected /lab/ to fetch manna_vault_archive.json on startup")
            text = cdp.eval_js("document.body.innerText")
            self.assertRegex(text, re.compile(r"structural|thermal|radiation|dust|pareto|qualified", re.I))

    def test_t1_e7_03_lab_profile_switcher_updates_environment_and_candidates(self) -> None:
        """T1-E7-03: /lab/ profile switcher updates environment telemetry and candidates."""
        self.assertTrue((LAB_DIR / "index.html").is_file(), f"Missing {LAB_DIR / 'index.html'}")
        with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession() as cdp:
            cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
            cdp.wait_for("(document.body.innerText || '').trim().length > 40", timeout=15.0)
            initial_text = cdp.eval_js("document.body.innerText")

            _switch_profile_in_lab(cdp, "equatorial_arid")
            cdp.wait_for("/45|1050|arid|equatorial/i.test(document.body.innerText || '')", timeout=10.0)
            arid_text = cdp.eval_js("document.body.innerText")
            self.assertNotEqual(arid_text, initial_text)

            _switch_profile_in_lab(cdp, "lunar_martian", preset="lunar_0.16g")
            cdp.wait_for("/1\\.62|0\\.16|420|-180/i.test(document.body.innerText || '')", timeout=10.0)
            lunar_text = cdp.eval_js("document.body.innerText")

            _switch_profile_in_lab(cdp, "lunar_martian", preset="martian_0.38g")
            cdp.wait_for("/3\\.72|0\\.38|240/i.test(document.body.innerText || '')", timeout=10.0)
            martian_text = cdp.eval_js("document.body.innerText")
            self.assertNotEqual(martian_text, lunar_text)
            cdp.assert_clean_runtime()

    def test_t1_e7_04_lab_runs_live_in_browser_js_evolution(self) -> None:
        """T1-E7-04: /lab/ runs live in-browser JS evolution without backend calls."""
        self.assertTrue((LAB_DIR / "index.html").is_file(), f"Missing {LAB_DIR / 'index.html'}")
        with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession() as cdp:
            cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
            cdp.wait_for("(document.body.innerText || '').trim().length > 40", timeout=15.0)
            before_text = cdp.eval_js("document.body.innerText || ''")
            before_rows = cdp.eval_js(
                "document.querySelectorAll('table tbody tr, [data-candidate-id], [role=\"row\"], .candidate-card, .candidate-row').length"
            )
            req_count_before = len(cdp.network_requests)

            _click_lab_button(cdp, r"\bevolve\b|run\s+evolution|optimize", "live evolution")
            cdp.wait_for(
                f"(document.body.innerText || '') !== {json.dumps(before_text)} "
                f"|| document.querySelectorAll('table tbody tr, [data-candidate-id], [role=\"row\"], .candidate-card, .candidate-row').length !== {int(before_rows)} "
                "|| /generation\\s*[:#]?\\s*[1-9]\\d*/i.test(document.body.innerText || '')",
                timeout=15.0,
            )
            cdp.drain_events(0.5)
            cdp.assert_clean_runtime()
            cdp.assert_zero_external_requests("127.0.0.1")
            new_reqs = cdp.network_requests[req_count_before:]
            self.assertFalse(
                any("/api/" in r["url"] for r in new_reqs),
                f"Unexpected backend API requests during live JS evolution: {new_reqs}",
            )

    def test_t1_e7_05_lab_exports_valid_genome_json(self) -> None:
        """T1-E7-05: /lab/ exports a valid genome.json passing schema and Python CLI validation."""
        self.assertTrue((LAB_DIR / "index.html").is_file(), f"Missing {LAB_DIR / 'index.html'}")
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t1_e7_05_") as tmp:
            dl_dir = Path(tmp) / "downloads"
            with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession(download_dir=dl_dir) as cdp:
                cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
                cdp.wait_for("(document.body.innerText || '').trim().length > 40", timeout=15.0)
                # Ensure a candidate is selected if selection rows exist
                cdp.eval_js(
                    """
                    (() => {
                        const row = document.querySelector('table tbody tr, [data-candidate-id], .candidate-card, .candidate-row');
                        if (row) row.click();
                    })()
                    """
                )
                cdp.drain_events(0.2)
                _click_lab_button(cdp, r"export.*genome|download.*genome|genome\.json", "export genome.json")
                exported_path = cdp.wait_for_download("genome", timeout=10.0)
                cdp.assert_clean_runtime()

            genome = load_strict_json(exported_path)
            assert_all_finite(genome)
            validate_with_schema(genome, "genome.schema.json")
            vproc = self.cli.validate("genome", exported_path)
            self.assertEqual(vproc.returncode, 0, f"Exported genome.json failed CLI validation: {vproc.stderr or vproc.stdout}")


if __name__ == "__main__":
    unittest.main()

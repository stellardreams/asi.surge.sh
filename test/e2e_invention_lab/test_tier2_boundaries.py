"""Tier 2 E2E Tests: Boundary & Corner Cases (35 tests: T2-E1-01 .. T2-E7-05).

Strictly opaque-box boundary value analysis (BVA) and corner-case verification
against public schemas, CLI subprocesses (`python3 -m invention_lab.cli`), and
the static web playground (`/lab/`) via headless Chromium CDP.
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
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
from test.e2e_invention_lab.fixtures import (
    custom_environment_payload,
    malformed_genome_cases,
    poor_thermal_fail_genome,
    reference_manna_vault_genome,
    shielded_lunar_genome,
    single_stage_dust_fail_genome,
    thin_structural_fail_genome,
    unshielded_radiation_fail_genome,
)
from test.e2e_invention_lab.harness import (
    FIELDCRAFT_DEFAULT_BIN,
    LAB_DIR,
    REPO_ROOT,
    InventionLabCLI,
    _extract_flags,
    assert_all_finite,
    assert_deb_constraint_domination,
    assert_valid_fitness_contract,
    load_strict_json,
    loads_strict_json,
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


def _assert_clean_cli_rejection(
    test: unittest.TestCase,
    proc: subprocess.CompletedProcess[str],
    context: str,
    *,
    allow_argparse_type_error: bool = False,
) -> None:
    test.assertNotEqual(proc.returncode, 0, f"Expected non-zero exit code for {context}, got 0")
    combined = (proc.stderr + "\n" + proc.stdout).strip()
    test.assertNotIn("ModuleNotFoundError", combined, f"Missing module error during {context}: {combined}")
    test.assertNotIn("Traceback (most recent call last)", combined, f"Unhandled traceback during {context}: {combined}")
    test.assertTrue(len(combined) > 0, f"Expected descriptive error output for {context}")
    for marker in (
        "unrecognized arguments:",
        "invalid choice:",
        "the following arguments are required:",
    ):
        test.assertNotIn(
            marker,
            combined,
            f"CLI invocation syntax error ({marker!r}) masquerading as domain rejection during {context}: {combined}",
        )
    if not allow_argparse_type_error:
        for type_marker in ("invalid int value:", "invalid float value:"):
            test.assertNotIn(
                type_marker,
                combined,
                f"Unexpected argparse type error ({type_marker!r}) during {context}: {combined}",
            )


def _switch_profile_in_lab(
    cdp: HeadlessCDPSession,
    profile_id: str,
    preset: str | None = None,
) -> str:
    """Discover and activate a profile/preset control in `/lab/` safely."""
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
        return activated

    prof_activated = _run_select(profile_tokens, profile_id, skip_lunar_martian=False)
    if prof_activated:
        cdp.drain_events(0.15)
    preset_activated = _run_select(preset_tokens, preset, skip_lunar_martian=True)
    if not preset_activated:
        raise AssertionError(
            f"Could not find sub-preset control matching {preset!r} (tokens={preset_tokens!r}) in /lab/; "
            f"profile_step={prof_activated!r}"
        )
    return f"{prof_activated}>{preset_activated}" if prof_activated else preset_activated


class TestTier2E1ContractBoundaries(unittest.TestCase):
    """Tier 2 — E1: Contract Schema Boundary & Rejection Cases."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t2_e1_01_reject_nan_and_infinity_in_genome_and_environment(self) -> None:
        """T2-E1-01: Reject NaN and Infinity in genome.json and environment.json."""
        _require_cli_available(self.cli)
        malformed = malformed_genome_cases()
        with tempfile.TemporaryDirectory(prefix="t2_e1_01_") as tmp:
            tmp_dir = Path(tmp)
            for label in ("nan_float", "inf_float"):
                p = tmp_dir / f"{label}.json"
                p.write_text(malformed[label], encoding="utf-8")
                proc = self.cli.validate("genome", p)
                _assert_clean_cli_rejection(self, proc, f"genome {label}")

            env_nan = custom_environment_payload("arctic_permafrost")
            env_nan["regime"]["gravity_m_s2"] = "__NAN_SENTINEL__"
            env_nan_path = tmp_dir / "env_nan.json"
            env_nan_path.write_text(json.dumps(env_nan).replace('"__NAN_SENTINEL__"', "NaN"), encoding="utf-8")
            _assert_clean_cli_rejection(self, self.cli.validate("environment", env_nan_path), "environment NaN")

            env_inf = custom_environment_payload("arctic_permafrost")
            env_inf["regime"]["gravity_m_s2"] = "__INF_SENTINEL__"
            env_inf_path = tmp_dir / "env_inf.json"
            env_inf_path.write_text(json.dumps(env_inf).replace('"__INF_SENTINEL__"', "Infinity"), encoding="utf-8")
            _assert_clean_cli_rejection(self, self.cli.validate("environment", env_inf_path), "environment Infinity")

    def test_t2_e1_02_reject_malformed_json_syntax_and_empty_object(self) -> None:
        """T2-E1-02: Reject truncated JSON, empty string, and empty object {} without crashing."""
        _require_cli_available(self.cli)
        malformed = malformed_genome_cases()
        with tempfile.TemporaryDirectory(prefix="t2_e1_02_") as tmp:
            tmp_dir = Path(tmp)
            for name, content in (
                ("truncated", malformed["truncated_json"]),
                ("empty_object", malformed["empty_object"]),
                ("empty_text", ""),
            ):
                p = tmp_dir / f"{name}.json"
                p.write_text(content, encoding="utf-8")
                proc = self.cli.validate("genome", p)
                _assert_clean_cli_rejection(self, proc, f"genome {name}")

    def test_t2_e1_03_reject_missing_required_fields_and_wrong_types(self) -> None:
        """T2-E1-03: Reject missing required parameter and wrong primitive types."""
        _require_cli_available(self.cli)
        malformed = malformed_genome_cases()
        bad_str_thick = reference_manna_vault_genome(
            overrides={"rammed_earth_thickness_m": "thick"},
            genome_id="mv-bad-str-thick",
        )
        with tempfile.TemporaryDirectory(prefix="t2_e1_03_") as tmp:
            tmp_dir = Path(tmp)
            cases = {
                "missing_vault_length": malformed["missing_vault_length"],
                "wrong_type_towers_float": malformed["wrong_type_towers_float"],
                "wrong_type_thickness_str": json.dumps(bad_str_thick),
            }
            for label, payload in cases.items():
                p = tmp_dir / f"{label}.json"
                p.write_text(payload, encoding="utf-8")
                proc = self.cli.validate("genome", p)
                _assert_clean_cli_rejection(self, proc, f"genome {label}")

    def test_t2_e1_04_reject_out_of_bounds_parameter_values(self) -> None:
        """T2-E1-04: Reject negative length, zero radius, >100% binder, and 0 seal stages."""
        _require_cli_available(self.cli)
        malformed = malformed_genome_cases()
        with tempfile.TemporaryDirectory(prefix="t2_e1_04_") as tmp:
            tmp_dir = Path(tmp)
            for label in ("negative_length", "zero_radius", "excessive_binder_pct", "zero_seal_stages"):
                p = tmp_dir / f"{label}.json"
                p.write_text(malformed[label], encoding="utf-8")
                proc = self.cli.validate("genome", p)
                _assert_clean_cli_rejection(self, proc, f"genome {label}")

    def test_t2_e1_05_reject_unknown_schema_version_invention_id_and_material(self) -> None:
        """T2-E1-05: Reject unknown schema_version, unknown invention_id, and unknown material."""
        _require_cli_available(self.cli)
        malformed = malformed_genome_cases()
        with tempfile.TemporaryDirectory(prefix="t2_e1_05_") as tmp:
            tmp_dir = Path(tmp)
            for label in ("unknown_schema_version", "unknown_invention_id", "unknown_material"):
                p = tmp_dir / f"{label}.json"
                p.write_text(malformed[label], encoding="utf-8")
                proc = self.cli.validate("genome", p)
                _assert_clean_cli_rejection(self, proc, f"genome {label}")


class TestTier2E2EnvironmentBoundaries(unittest.TestCase):
    """Tier 2 — E2: Environment Profile Boundary & Corner Cases."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t2_e2_01_reject_unknown_profile_id_and_invalid_preset(self) -> None:
        """T2-E2-01: Reject unknown profile ID and invalid sub-preset without silent fallback."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e2_01_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", reference_manna_vault_genome())
            proc_prof, fit_prof = self.cli.evaluate(
                gpath,
                profile="venus_surface",
                out_path=Path(tmp) / "bad_prof.json",
            )
            _assert_clean_cli_rejection(self, proc_prof, "unknown profile venus_surface")
            self.assertIsNone(fit_prof)

            proc_pre, fit_pre = self.cli.evaluate(
                gpath,
                profile="lunar_martian",
                preset="jupiter_2.5g",
                out_path=Path(tmp) / "bad_pre.json",
            )
            _assert_clean_cli_rejection(self, proc_pre, "unknown preset jupiter_2.5g")
            self.assertIsNone(fit_pre)

    def test_t2_e2_02_extreme_vacuum_and_zero_wind_no_division_by_zero(self) -> None:
        """T2-E2-02: Vacuum (0.0 kPa) and zero wind (0.0 m/s) in lunar_0.16g yield finite fitness."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e2_02_") as tmp:
            gpath = _write_json(Path(tmp) / "genome.json", shielded_lunar_genome())
            proc, fitness = self.cli.evaluate(
                gpath,
                profile="lunar_martian",
                preset="lunar_0.16g",
                out_path=Path(tmp) / "fit.json",
            )
            self.assertEqual(proc.returncode, 0, f"Lunar vacuum evaluate failed: {proc.stderr or proc.stdout}")
            assert fitness is not None
            assert_valid_fitness_contract(fitness, expected_profile_id="lunar_martian")
            assert_all_finite(fitness)

    def test_t2_e2_03_gravity_step_change_016g_vs_038g_vs_1g(self) -> None:
        """T2-E2-03: Structural FoS scales monotonically across 0.16g, 0.38g, and 1.0g gravity."""
        _require_cli_available(self.cli)
        genome = shielded_lunar_genome()
        with tempfile.TemporaryDirectory(prefix="t2_e2_03_") as tmp:
            tmp_dir = Path(tmp)
            gpath = _write_json(tmp_dir / "genome.json", genome)
            fos_by_gravity: list[float] = []
            for label, grav in (("lunar", 1.625), ("mars", 3.721), ("earth", 9.80665)):
                env_payload = custom_environment_payload(
                    profile_id="lunar_martian",
                    body_preset="lunar_0.16g",
                    regime_overrides={"gravity_m_s2": grav},
                    threshold_overrides={"max_bearing_pressure_kpa": 500.0},
                )
                validate_with_schema(env_payload, "environment.schema.json")
                epath = _write_json(tmp_dir / f"env_{label}.json", env_payload)
                proc, fit = self.cli.evaluate(gpath, env_path=epath, out_path=tmp_dir / f"fit_{label}.json")
                self.assertEqual(proc.returncode, 0, f"Evaluate failed at {grav} m/s^2: {proc.stderr or proc.stdout}")
                assert fit is not None
                fos_by_gravity.append(float(fit["gates"]["structural_stress"]["metric"]))

            self.assertGreater(fos_by_gravity[0], fos_by_gravity[1], f"Expected 0.16g FoS > 0.38g FoS: {fos_by_gravity}")
            self.assertGreater(fos_by_gravity[1], fos_by_gravity[2], f"Expected 0.38g FoS > 1.0g FoS: {fos_by_gravity}")

    def test_t2_e2_04_low_soil_bearing_limit_disqualifies_heavy_vault(self) -> None:
        """T2-E2-04: Custom low max_bearing_pressure_kpa (5.0 kPa) disqualifies heavy earthen vault."""
        _require_cli_available(self.cli)
        heavy = shielded_lunar_genome()
        env_payload = custom_environment_payload(
            profile_id="arctic_permafrost",
            regime_overrides={"soil_bearing_limit_kpa": 5.0},
            threshold_overrides={"max_bearing_pressure_kpa": 5.0},
        )
        validate_with_schema(env_payload, "environment.schema.json")
        with tempfile.TemporaryDirectory(prefix="t2_e2_04_") as tmp:
            tmp_dir = Path(tmp)
            gpath = _write_json(tmp_dir / "genome.json", heavy)
            epath = _write_json(tmp_dir / "env.json", env_payload)
            proc, fit = self.cli.evaluate(gpath, env_path=epath, out_path=tmp_dir / "fit.json")
            self.assertEqual(proc.returncode, 0, f"Evaluate failed: {proc.stderr or proc.stdout}")
            assert fit is not None
            assert_valid_fitness_contract(fit, expected_profile_id="arctic_permafrost")
            self.assertFalse(fit["gates"]["structural_stress"]["passed"])
            self.assertFalse(fit["qualified"])
            self.assertGreater(len(fit["disqualification_reasons"]), 0)

    def test_t2_e2_05_extreme_lunar_temperature_swing_290k(self) -> None:
        """T2-E2-05: Extreme ΔT=290K (-180°C to +110°C) impacts thermal stress vs mild ΔT=20K."""
        _require_cli_available(self.cli)
        genome = shielded_lunar_genome(overrides={"insulation_thickness_m": 0.08})
        mild_env = custom_environment_payload(
            profile_id="lunar_martian",
            body_preset="lunar_0.16g",
            regime_overrides={"ambient_temp_min_c": 0.0, "ambient_temp_max_c": 20.0},
        )
        extreme_env = custom_environment_payload(
            profile_id="lunar_martian",
            body_preset="lunar_0.16g",
            regime_overrides={"ambient_temp_min_c": -180.0, "ambient_temp_max_c": 110.0},
        )
        with tempfile.TemporaryDirectory(prefix="t2_e2_05_") as tmp:
            tmp_dir = Path(tmp)
            gpath = _write_json(tmp_dir / "genome.json", genome)
            ep_mild = _write_json(tmp_dir / "mild.json", mild_env)
            ep_ext = _write_json(tmp_dir / "ext.json", extreme_env)
            p1, f_mild = self.cli.evaluate(gpath, env_path=ep_mild, out_path=tmp_dir / "f_mild.json")
            p2, f_ext = self.cli.evaluate(gpath, env_path=ep_ext, out_path=tmp_dir / "f_ext.json")
            self.assertEqual(p1.returncode, 0)
            self.assertEqual(p2.returncode, 0)
            assert f_mild is not None and f_ext is not None
            differs = (
                f_ext["gates"]["thermal_envelope"]["margin"] < f_mild["gates"]["thermal_envelope"]["margin"]
                or f_ext["objectives"]["durability_mtbf_hr"]["value"] < f_mild["objectives"]["durability_mtbf_hr"]["value"]
            )
            self.assertTrue(
                differs,
                f"Expected ΔT=290K swing to tighten thermal margin or reduce MTBF vs ΔT=20K: mild={f_mild['gates']['thermal_envelope']}, ext={f_ext['gates']['thermal_envelope']}",
            )


class TestTier2E3FieldcraftBoundaries(unittest.TestCase):
    """Tier 2 — E3: Manna Vault Plugin & FieldCraft Adapter Boundaries."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t2_e3_01_fieldcraft_export_rejects_invalid_genome(self) -> None:
        """T2-E3-01: FieldCraft export rejects out-of-bounds genome without writing partial output."""
        _require_cli_available(self.cli)
        bad = reference_manna_vault_genome(overrides={"vault_length_m": -1.0}, genome_id="mv-fc-bad")
        with tempfile.TemporaryDirectory(prefix="t2_e3_01_") as tmp:
            tmp_dir = Path(tmp)
            gpath = _write_json(tmp_dir / "bad_genome.json", bad)
            fc_out = tmp_dir / "fieldcraft_out.json"
            proc, cmds = self.cli.export_fieldcraft(gpath, profile="arctic_permafrost", out_path=fc_out)
            _assert_clean_cli_rejection(self, proc, "fieldcraft export invalid genome")
            self.assertIsNone(cmds)
            self.assertFalse(fc_out.exists(), "Failed FieldCraft export must not write partial output file")

    def test_t2_e3_02_fieldcraft_export_zero_vs_thick_regolith(self) -> None:
        """T2-E3-02: FieldCraft export reflects 0.0m vs 2.0m regolith overburden in loads/geometry."""
        _require_cli_available(self.cli)
        g_zero = reference_manna_vault_genome(overrides={"regolith_shield_thickness_m": 0.0}, genome_id="mv-reg-0")
        g_thick = reference_manna_vault_genome(overrides={"regolith_shield_thickness_m": 2.0}, genome_id="mv-reg-2")
        with tempfile.TemporaryDirectory(prefix="t2_e3_02_") as tmp:
            tmp_dir = Path(tmp)
            p0 = _write_json(tmp_dir / "g0.json", g_zero)
            p2 = _write_json(tmp_dir / "g2.json", g_thick)
            proc0, c0 = self.cli.export_fieldcraft(p0, profile="lunar_martian", preset="lunar_0.16g", out_path=tmp_dir / "fc0.json")
            proc2, c2 = self.cli.export_fieldcraft(p2, profile="lunar_martian", preset="lunar_0.16g", out_path=tmp_dir / "fc2.json")
            self.assertEqual(proc0.returncode, 0)
            self.assertEqual(proc2.returncode, 0)
            assert c0 is not None and c2 is not None
            self.assertNotEqual(c0, c2, "2.0m regolith shield must change exported FieldCraft job")
            pressures_0 = [c["params"].get("magnitude", 0.0) for c in c0 if c["command"] == "model.load.create" and c["params"].get("type") == "pressure"]
            pressures_2 = [c["params"].get("magnitude", 0.0) for c in c2 if c["command"] == "model.load.create" and c["params"].get("type") == "pressure"]
            self.assertGreater(sum(pressures_2), sum(pressures_0), f"Expected higher overburden pressure for 2.0m regolith: {pressures_0} vs {pressures_2}")

    def test_t2_e3_03_fieldcraft_export_preserves_gravity_vectors(self) -> None:
        """T2-E3-03: FieldCraft export accurately scales gravity vector across 0.16g, 0.38g, 1.0g."""
        _require_cli_available(self.cli)
        genome = shielded_lunar_genome()
        targets = (
            ("lunar_martian", "lunar_0.16g", 1625.0),
            ("lunar_martian", "martian_0.38g", 3721.0),
            ("arctic_permafrost", None, 9806.65),
        )
        with tempfile.TemporaryDirectory(prefix="t2_e3_03_") as tmp:
            tmp_dir = Path(tmp)
            gpath = _write_json(tmp_dir / "genome.json", genome)
            for pid, preset, expected_mag_mm_s2 in targets:
                proc, cmds = self.cli.export_fieldcraft(
                    gpath,
                    profile=pid,
                    preset=preset,
                    out_path=tmp_dir / f"{preset or pid}.json",
                )
                self.assertEqual(proc.returncode, 0)
                assert cmds is not None
                grav_loads = [
                    c["params"] for c in cmds
                    if c["command"] == "model.load.create" and c["params"].get("type") == "gravity"
                ]
                self.assertTrue(grav_loads, f"Missing gravity load for {preset or pid}")
                accel = grav_loads[0]["acceleration"]
                self.assertEqual(len(accel), 3)
                self.assertLess(accel[2], 0.0)
                self.assertAlmostEqual(abs(accel[2]), expected_mag_mm_s2, delta=expected_mag_mm_s2 * 0.02)

    def test_t2_e3_04_fieldcraft_export_handles_portal_area_edge_values(self) -> None:
        """T2-E3-04: FieldCraft export and evaluation handle min vs max portal_area_m2 cleanly."""
        _require_cli_available(self.cli)
        small_portal = reference_manna_vault_genome(overrides={"portal_area_m2": 10.0}, genome_id="mv-port-min")
        large_portal = reference_manna_vault_genome(overrides={"portal_area_m2": 28.0}, genome_id="mv-port-max")
        with tempfile.TemporaryDirectory(prefix="t2_e3_04_") as tmp:
            tmp_dir = Path(tmp)
            p_min = _write_json(tmp_dir / "g_min.json", small_portal)
            p_max = _write_json(tmp_dir / "g_max.json", large_portal)
            fc_p1, cmds1 = self.cli.export_fieldcraft(p_min, profile="arctic_permafrost", out_path=tmp_dir / "fc1.json")
            fc_p2, cmds2 = self.cli.export_fieldcraft(p_max, profile="arctic_permafrost", out_path=tmp_dir / "fc2.json")
            self.assertEqual(fc_p1.returncode, 0)
            self.assertEqual(fc_p2.returncode, 0)
            self.assertIsInstance(cmds1, list)
            self.assertIsInstance(cmds2, list)

            ev1, f1 = self.cli.evaluate(p_min, profile="arctic_permafrost", out_path=tmp_dir / "ev1.json")
            ev2, f2 = self.cli.evaluate(p_max, profile="arctic_permafrost", out_path=tmp_dir / "ev2.json")
            self.assertEqual(ev1.returncode, 0)
            self.assertEqual(ev2.returncode, 0)
            assert f1 is not None and f2 is not None
            self.assertLess(
                f2["gates"]["structural_stress"]["metric"],
                f1["gates"]["structural_stress"]["metric"],
                "Larger portal cutout should reduce structural FoS",
            )

    def test_t2_e3_05_optional_live_fieldcraft_cli_schema_smoke_check(self) -> None:
        """T2-E3-05: FieldCraft JSON contract passes unconditionally; validate against fieldcraft-cli if present."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e3_05_") as tmp:
            tmp_dir = Path(tmp)
            gpath = _write_json(tmp_dir / "genome.json", reference_manna_vault_genome())
            fc_path = tmp_dir / "job.json"
            proc, cmds = self.cli.export_fieldcraft(gpath, profile="arctic_permafrost", out_path=fc_path)
            self.assertEqual(proc.returncode, 0, f"FieldCraft export failed: {proc.stderr or proc.stdout}")
            self.assertIsInstance(cmds, list)
            assert cmds is not None
            self.assertGreater(len(cmds), 0)
            for entry in cmds:
                self.assertIn("command", entry)
                self.assertIn("params", entry)

            which_bin = shutil.which("fieldcraft-cli")
            fc_bin = FIELDCRAFT_DEFAULT_BIN if FIELDCRAFT_DEFAULT_BIN.is_file() else (Path(which_bin) if which_bin else None)
            if fc_bin is None:
                return

            schema_proc = subprocess.run(
                [str(fc_bin), "commands", "--json"],
                capture_output=True,
                text=True,
                timeout=30.0,
            )
            self.assertEqual(schema_proc.returncode, 0, f"fieldcraft-cli commands --json failed: {schema_proc.stderr}")
            cmd_specs = loads_strict_json(schema_proc.stdout)
            spec_map = {item["id"]: item.get("schema") for item in cmd_specs if isinstance(item, dict) and "id" in item}
            for step in cmds:
                cmd_name = step["command"]
                self.assertIn(cmd_name, spec_map, f"Exported FieldCraft command {cmd_name!r} unknown to fieldcraft-cli")
                if isinstance(spec_map[cmd_name], dict):
                    jsonschema.validate(instance=step["params"], schema=spec_map[cmd_name])


class TestTier2E4SurvivalGateBoundaries(unittest.TestCase):
    """Tier 2 — E4: Survival Gate Threshold Boundary Cases."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t2_e4_01_structural_stress_below_vs_above_fos_threshold(self) -> None:
        """T2-E4-01: structural_stress fails below min_structural_fos and passes at/above threshold."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e4_01_") as tmp:
            tmp_dir = Path(tmp)
            p_fail = _write_json(tmp_dir / "fail.json", thin_structural_fail_genome())
            proc_fail, f_fail = self.cli.evaluate(p_fail, profile="arctic_permafrost", out_path=tmp_dir / "f_fail.json")
            self.assertEqual(proc_fail.returncode, 0)
            assert f_fail is not None
            assert_valid_fitness_contract(f_fail, "arctic_permafrost")
            self.assertFalse(f_fail["gates"]["structural_stress"]["passed"])
            self.assertFalse(f_fail["qualified"])

            p_ref = _write_json(tmp_dir / "ref.json", reference_manna_vault_genome())
            proc_ref, f_ref = self.cli.evaluate(p_ref, profile="arctic_permafrost", out_path=tmp_dir / "f_ref.json")
            self.assertEqual(proc_ref.returncode, 0)
            assert f_ref is not None
            ref_fos = float(f_ref["gates"]["structural_stress"]["metric"])
            self.assertGreaterEqual(ref_fos, 1.5)

            env_above = custom_environment_payload(
                "arctic_permafrost",
                threshold_overrides={"min_structural_fos": min(99.0, round(ref_fos + 0.05, 4))},
            )
            env_below = custom_environment_payload(
                "arctic_permafrost",
                threshold_overrides={"min_structural_fos": max(1.0, round(ref_fos - 0.05, 4))},
            )
            ep_above = _write_json(tmp_dir / "env_above.json", env_above)
            ep_below = _write_json(tmp_dir / "env_below.json", env_below)
            _, fit_above = self.cli.evaluate(p_ref, env_path=ep_above, out_path=tmp_dir / "fit_above.json")
            _, fit_below = self.cli.evaluate(p_ref, env_path=ep_below, out_path=tmp_dir / "fit_below.json")
            assert fit_above is not None and fit_below is not None
            self.assertFalse(fit_above["gates"]["structural_stress"]["passed"])
            self.assertFalse(fit_above["qualified"])
            self.assertTrue(fit_below["gates"]["structural_stress"]["passed"])

    def test_t2_e4_02_thermal_envelope_cold_and_hot_breach(self) -> None:
        """T2-E4-02: thermal_envelope fails on cold (-40°C) and hot (+45°C/+1050W/m²) breaches."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e4_02_") as tmp:
            tmp_dir = Path(tmp)
            p_poor = _write_json(tmp_dir / "poor_thermal.json", poor_thermal_fail_genome())
            proc_cold, f_cold = self.cli.evaluate(p_poor, profile="arctic_permafrost", out_path=tmp_dir / "cold.json")
            self.assertEqual(proc_cold.returncode, 0)
            assert f_cold is not None
            assert_valid_fitness_contract(f_cold, "arctic_permafrost")
            self.assertFalse(f_cold["gates"]["thermal_envelope"]["passed"])
            self.assertFalse(f_cold["qualified"])

            proc_hot, f_hot = self.cli.evaluate(p_poor, profile="equatorial_arid", out_path=tmp_dir / "hot.json")
            self.assertEqual(proc_hot.returncode, 0)
            assert f_hot is not None
            assert_valid_fitness_contract(f_hot, "equatorial_arid")
            self.assertFalse(f_hot["gates"]["thermal_envelope"]["passed"])
            self.assertFalse(f_hot["qualified"])

    def test_t2_e4_03_radiation_shielding_breach_vs_pass(self) -> None:
        """T2-E4-03: Unshielded vault (>50 mSv/yr) fails radiation_shielding on Lunar; 2.0m shield passes."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e4_03_") as tmp:
            tmp_dir = Path(tmp)
            p_un = _write_json(tmp_dir / "unshielded.json", unshielded_radiation_fail_genome())
            p_sh = _write_json(tmp_dir / "shielded.json", shielded_lunar_genome())
            _, f_un = self.cli.evaluate(p_un, profile="lunar_martian", preset="lunar_0.16g", out_path=tmp_dir / "f_un.json")
            _, f_sh = self.cli.evaluate(p_sh, profile="lunar_martian", preset="lunar_0.16g", out_path=tmp_dir / "f_sh.json")
            assert f_un is not None and f_sh is not None
            self.assertGreater(f_un["gates"]["radiation_shielding"]["metric"], 50.0)
            self.assertFalse(f_un["gates"]["radiation_shielding"]["passed"])
            self.assertFalse(f_un["qualified"])
            self.assertLessEqual(f_sh["gates"]["radiation_shielding"]["metric"], 50.0)
            self.assertTrue(f_sh["gates"]["radiation_shielding"]["passed"])

    def test_t2_e4_04_dust_grime_abrasion_breach_vs_pass(self) -> None:
        """T2-E4-04: Single-stage seal fails dust_grime_abrasion in dusty regimes; 3-stage passes."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e4_04_") as tmp:
            tmp_dir = Path(tmp)
            p_bad = _write_json(tmp_dir / "bad_dust.json", single_stage_dust_fail_genome())
            p_ok = _write_json(tmp_dir / "ok_dust.json", shielded_lunar_genome())
            for pid, preset in (("lunar_martian", "lunar_0.16g"), ("equatorial_arid", None)):
                _, f_bad = self.cli.evaluate(p_bad, profile=pid, preset=preset, out_path=tmp_dir / f"bad_{pid}.json")
                _, f_ok = self.cli.evaluate(p_ok, profile=pid, preset=preset, out_path=tmp_dir / f"ok_{pid}.json")
                assert f_bad is not None and f_ok is not None
                self.assertLess(f_bad["gates"]["dust_grime_abrasion"]["metric"], 1.0)
                self.assertFalse(f_bad["gates"]["dust_grime_abrasion"]["passed"])
                self.assertFalse(f_bad["qualified"])
                self.assertGreaterEqual(f_ok["gates"]["dust_grime_abrasion"]["metric"], 1.0)
                self.assertTrue(f_ok["gates"]["dust_grime_abrasion"]["passed"])

    def test_t2_e4_05_single_gate_failure_disqualifies_when_other_three_pass(self) -> None:
        """T2-E4-05: 3 passing gates + 1 failing gate sets qualified=False and records reason."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e4_05_") as tmp:
            gpath = _write_json(Path(tmp) / "unshielded.json", unshielded_radiation_fail_genome())
            proc, fit = self.cli.evaluate(
                gpath,
                profile="lunar_martian",
                preset="lunar_0.16g",
                out_path=Path(tmp) / "fit.json",
            )
            self.assertEqual(proc.returncode, 0)
            assert fit is not None
            assert_valid_fitness_contract(fit, "lunar_martian")
            gates = fit["gates"]
            self.assertTrue(gates["structural_stress"]["passed"], f"Expected structural pass: {gates['structural_stress']}")
            self.assertTrue(gates["thermal_envelope"]["passed"], f"Expected thermal pass: {gates['thermal_envelope']}")
            self.assertTrue(gates["dust_grime_abrasion"]["passed"], f"Expected dust pass: {gates['dust_grime_abrasion']}")
            self.assertFalse(gates["radiation_shielding"]["passed"])
            self.assertFalse(fit["qualified"])
            self.assertGreaterEqual(len(fit["disqualification_reasons"]), 1)
            self.assertTrue(any("rad" in r.lower() for r in fit["disqualification_reasons"]))


class TestTier2E5ObjectiveBoundaries(unittest.TestCase):
    """Tier 2 — E5: Pareto Objective Boundary Cases."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t2_e5_01_extreme_min_vs_max_bounds_stay_finite_positive(self) -> None:
        """T2-E5-01: Small and large extreme geometries emit finite strictly positive objectives."""
        _require_cli_available(self.cli)
        small = reference_manna_vault_genome(
            overrides={
                "vault_length_m": 8.0,
                "inner_radius_m": 3.5,
                "rammed_earth_thickness_m": 0.25,
                "adobe_vault_thickness_m": 0.15,
                "regolith_shield_thickness_m": 0.0,
                "insulation_thickness_m": 0.02,
                "aeroponic_towers": 8,
                "aeroponic_tiers": 2,
            },
            genome_id="mv-extreme-min",
        )
        large = reference_manna_vault_genome(
            overrides={
                "vault_length_m": 40.0,
                "inner_radius_m": 8.0,
                "rammed_earth_thickness_m": 1.0,
                "adobe_vault_thickness_m": 0.6,
                "regolith_shield_thickness_m": 2.5,
                "insulation_thickness_m": 0.40,
                "aeroponic_towers": 80,
                "aeroponic_tiers": 6,
            },
            genome_id="mv-extreme-max",
        )
        with tempfile.TemporaryDirectory(prefix="t2_e5_01_") as tmp:
            tmp_dir = Path(tmp)
            for label, doc in (("min", small), ("max", large)):
                p = _write_json(tmp_dir / f"{label}.json", doc)
                proc, fit = self.cli.evaluate(p, profile="arctic_permafrost", out_path=tmp_dir / f"fit_{label}.json")
                self.assertEqual(proc.returncode, 0, f"Evaluate failed for {label}: {proc.stderr or proc.stdout}")
                assert fit is not None
                assert_valid_fitness_contract(fit, "arctic_permafrost")
                objs = fit["objectives"]
                self.assertGreater(objs["mass_embodied_energy"]["mass_kg"], 0.0)
                self.assertGreater(objs["mass_embodied_energy"]["score"], 0.0)
                self.assertGreater(objs["fabrication_time_hr"]["value"], 0.0)
                self.assertGreater(objs["durability_mtbf_hr"]["value"], 0.0)
                self.assertGreater(objs["functional_output"]["score"], 0.0)

    def test_t2_e5_02_aeroponic_towers_volumetric_packing_bound(self) -> None:
        """T2-E5-02: Overcrowded aeroponic towers inside compact vault never crash or emit negative values."""
        _require_cli_available(self.cli)
        packed = reference_manna_vault_genome(
            overrides={
                "vault_length_m": 10.0,
                "inner_radius_m": 3.5,
                "aeroponic_towers": 120,
                "aeroponic_tiers": 6,
            },
            genome_id="mv-packed-towers",
        )
        with tempfile.TemporaryDirectory(prefix="t2_e5_02_") as tmp:
            p = _write_json(Path(tmp) / "packed.json", packed)
            proc, fit = self.cli.evaluate(p, profile="arctic_permafrost", out_path=Path(tmp) / "fit.json")
            if proc.returncode != 0:
                _assert_clean_cli_rejection(self, proc, "overcrowded aeroponic towers")
            else:
                assert fit is not None
                assert_valid_fitness_contract(fit, "arctic_permafrost")
                func = fit["objectives"]["functional_output"]
                if "habitable_volume_m3" in func:
                    self.assertGreater(func["habitable_volume_m3"], 0.0)

    def test_t2_e5_03_mass_embodied_energy_reflects_material_choice(self) -> None:
        """T2-E5-03: Changing material selections alters embodied energy, mass, or durability."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e5_03_") as tmp:
            tmp_dir = Path(tmp)
            proc, archive = self.cli.evolve(
                profile="arctic_permafrost",
                population=24,
                generations=6,
                seed=7,
                out_path=tmp_dir / "arc.json",
            )
            self.assertEqual(proc.returncode, 0)
            assert archive is not None
            bucket = _extract_profile_bucket(archive, "arctic_permafrost")
            seen_mats: list[dict[str, str]] = []
            seen_keys: set[tuple[tuple[str, str], ...]] = set()
            for cand in bucket["candidates"]:
                mats = cand["genome"]["materials"]
                key = tuple(sorted(mats.items()))
                if key not in seen_keys:
                    seen_keys.add(key)
                    seen_mats.append(mats)

            self.assertGreaterEqual(len(seen_mats), 2, "Evolution should explore >= 2 distinct material combinations")
            g1 = reference_manna_vault_genome(material_overrides=seen_mats[0], genome_id="mv-mat-a")
            g2 = reference_manna_vault_genome(material_overrides=seen_mats[1], genome_id="mv-mat-b")
            _, f1 = self.cli.evaluate(_write_json(tmp_dir / "g1.json", g1), profile="arctic_permafrost", out_path=tmp_dir / "f1.json")
            _, f2 = self.cli.evaluate(_write_json(tmp_dir / "g2.json", g2), profile="arctic_permafrost", out_path=tmp_dir / "f2.json")
            assert f1 is not None and f2 is not None
            changed = (
                f1["objectives"]["mass_embodied_energy"] != f2["objectives"]["mass_embodied_energy"]
                or f1["objectives"]["durability_mtbf_hr"] != f2["objectives"]["durability_mtbf_hr"]
            )
            self.assertTrue(changed, f"Distinct materials {seen_mats[0]} vs {seen_mats[1]} yielded identical objectives")

    def test_t2_e5_04_durability_mtbf_varies_with_environment_harshness(self) -> None:
        """T2-E5-04: durability_mtbf_hr of identical genome varies measurably across environments."""
        _require_cli_available(self.cli)
        genome = shielded_lunar_genome()
        with tempfile.TemporaryDirectory(prefix="t2_e5_04_") as tmp:
            tmp_dir = Path(tmp)
            gpath = _write_json(tmp_dir / "genome.json", genome)
            mtbfs: list[float] = []
            for pid, preset in (
                ("arctic_permafrost", None),
                ("equatorial_arid", None),
                ("lunar_martian", "lunar_0.16g"),
            ):
                proc, fit = self.cli.evaluate(gpath, profile=pid, preset=preset, out_path=tmp_dir / f"{pid}.json")
                self.assertEqual(proc.returncode, 0)
                assert fit is not None
                mtbfs.append(float(fit["objectives"]["durability_mtbf_hr"]["value"]))
            self.assertGreater(len(set(mtbfs)), 1, f"MTBF should vary across environments, got {mtbfs}")

    def test_t2_e5_05_degenerate_zero_span_crowding_no_zero_division(self) -> None:
        """T2-E5-05: Small/degenerate populations compute finite crowding distances without ZeroDivisionError."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e5_05_") as tmp:
            for pop in (4, 6):
                proc, archive = self.cli.evolve(
                    profile="arctic_permafrost",
                    population=pop,
                    generations=1,
                    seed=1,
                    out_path=Path(tmp) / f"arc_{pop}.json",
                )
                self.assertEqual(proc.returncode, 0, f"Evolve failed for pop={pop}: {proc.stderr or proc.stdout}")
                assert archive is not None
                validate_with_schema(archive, "archive.schema.json")
                assert_all_finite(archive)


class TestTier2E6EvolutionBoundaries(unittest.TestCase):
    """Tier 2 — E6: NSGA-II / MAP-Elites Evolution Boundary Cases."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t2_e6_01_constrained_nsga2_deb_feasibility_preference(self) -> None:
        """T2-E6-01: Qualified candidates strictly outrank all disqualified candidates (Deb domination)."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e6_01_") as tmp:
            proc, archive = self.cli.evolve(
                profile="lunar_martian",
                preset="lunar_0.16g",
                population=24,
                generations=8,
                seed=42,
                out_path=Path(tmp) / "arc.json",
            )
            self.assertEqual(proc.returncode, 0)
            assert archive is not None
            bucket = _extract_profile_bucket(archive, "lunar_martian", preset="lunar_0.16g")
            assert_deb_constraint_domination(bucket["candidates"])

    def test_t2_e6_02_minimum_population_pop4_gen1_edge_run(self) -> None:
        """T2-E6-02: Minimum population (pop=4, gen=1) completes cleanly with schema-valid archive."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e6_02_") as tmp:
            arc_path = Path(tmp) / "min_arc.json"
            proc, archive = self.cli.evolve(
                profile="arctic_permafrost",
                population=4,
                generations=1,
                seed=42,
                out_path=arc_path,
            )
            self.assertEqual(proc.returncode, 0, f"pop=4 gen=1 failed: {proc.stderr or proc.stdout}")
            assert archive is not None
            validate_with_schema(archive, "archive.schema.json")
            for cand in _extract_profile_bucket(archive, "arctic_permafrost")["candidates"]:
                cd = cand["fitness"].get("pareto", {}).get("crowding_distance", 0.0)
                self.assertGreaterEqual(cd, 0.0)

    def test_t2_e6_03_json_safety_of_crowding_distance_no_infinity(self) -> None:
        """T2-E6-03: Serialized archive JSON never emits raw Infinity or NaN in crowding_distance."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e6_03_") as tmp:
            arc_path = Path(tmp) / "arc_safe.json"
            proc, archive = self.cli.evolve(
                profile="equatorial_arid",
                population=20,
                generations=6,
                seed=99,
                out_path=arc_path,
            )
            self.assertEqual(proc.returncode, 0)
            assert archive is not None
            raw_text = arc_path.read_text(encoding="utf-8") if arc_path.is_file() else proc.stdout
            parsed = loads_strict_json(raw_text)
            assert_all_finite(parsed)
            for cand in _extract_profile_bucket(parsed, "equatorial_arid")["candidates"]:
                pareto = cand["fitness"].get("pareto", {})
                if "crowding_distance" in pareto:
                    self.assertGreaterEqual(pareto["crowding_distance"], 0.0)

    def test_t2_e6_04_reject_invalid_evolution_cli_arguments(self) -> None:
        """T2-E6-04: Reject --population 0, --generations -1, and non-integer --seed."""
        _require_cli_available(self.cli)
        subcmd = self.cli._resolve_subcommand(("evolve", "optimize", "run", "nsga2"))
        flags = _extract_flags(self.cli.get_subcommand_help(subcmd))
        prof_flag = self.cli._pick_flag(flags, ("--profile", "--profile-id", "--env", "--environment", "-p")) or "--profile"
        pop_flag = self.cli._pick_flag(flags, ("--population", "--pop", "--pop-size")) or "--population"
        gen_flag = self.cli._pick_flag(flags, ("--generations", "--gen", "--gens")) or "--generations"
        seed_flag = self.cli._pick_flag(flags, ("--seed", "-s")) or "--seed"

        bad_arg_sets = (
            ([subcmd, prof_flag, "arctic_permafrost", pop_flag, "0", gen_flag, "2", seed_flag, "1"], "population=0", False),
            ([subcmd, prof_flag, "arctic_permafrost", pop_flag, "8", gen_flag, "-1", seed_flag, "1"], "generations=-1", False),
            ([subcmd, prof_flag, "arctic_permafrost", pop_flag, "8", gen_flag, "2", seed_flag, "not_an_int"], "seed=not_an_int", True),
        )
        for args, label, allow_type_err in bad_arg_sets:
            proc = self.cli.run(args)
            _assert_clean_cli_rejection(
                self,
                proc,
                f"evolve invalid {label}",
                allow_argparse_type_error=allow_type_err,
            )

    def test_t2_e6_05_map_elites_lunar_vs_arctic_areal_density_adaptation(self) -> None:
        """T2-E6-05: Lunar elites exhibit higher regolith shielding & areal density than Arctic elites."""
        _require_cli_available(self.cli)
        with tempfile.TemporaryDirectory(prefix="t2_e6_05_") as tmp:
            tmp_dir = Path(tmp)
            p_lun, a_lun = self.cli.evolve(
                profile="lunar_martian",
                preset="lunar_0.16g",
                population=24,
                generations=10,
                seed=42,
                out_path=tmp_dir / "lun.json",
            )
            p_arc, a_arc = self.cli.evolve(
                profile="arctic_permafrost",
                population=24,
                generations=10,
                seed=42,
                out_path=tmp_dir / "arc.json",
            )
            self.assertEqual(p_lun.returncode, 0)
            self.assertEqual(p_arc.returncode, 0)
            assert a_lun is not None and a_arc is not None

            lun_bucket = _extract_profile_bucket(a_lun, "lunar_martian", preset="lunar_0.16g")
            arc_bucket = _extract_profile_bucket(a_arc, "arctic_permafrost")
            lun_q = [c for c in lun_bucket["candidates"] if c["fitness"]["qualified"]]
            arc_q = [c for c in arc_bucket["candidates"] if c["fitness"]["qualified"]]
            self.assertGreater(len(lun_q), 0, "Expected qualified Lunar candidates")
            self.assertGreater(len(arc_q), 0, "Expected qualified Arctic candidates")

            min_lun_shield = min(c["genome"]["parameters"]["regolith_shield_thickness_m"] for c in lun_q)
            self.assertGreater(min_lun_shield, 0.0, "Qualified Lunar candidates must carry regolith shielding")
            mean_lun_areal = sum(c["fitness"]["descriptors"]["shell_areal_density_g_cm2"] for c in lun_q) / len(lun_q)
            min_arc_areal = min(c["fitness"]["descriptors"]["shell_areal_density_g_cm2"] for c in arc_q)
            self.assertGreater(mean_lun_areal, min_arc_areal)


class TestTier2E7PlaygroundBoundaries(unittest.TestCase):
    """Tier 2 — E7: Static Web Playground (/lab/) Boundary & Hygiene Cases."""

    def test_t2_e7_01_lab_rapid_profile_switching_no_stale_state(self) -> None:
        """T2-E7-01: Rapid profile switching leaves zero JS/console errors and consistent final state."""
        self.assertTrue((LAB_DIR / "index.html").is_file(), f"Missing {LAB_DIR / 'index.html'}")
        with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession() as cdp:
            cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
            cdp.wait_for("(document.body.innerText || '').trim().length > 40", timeout=15.0)
            for profile_id, preset in (
                ("equatorial_arid", None),
                ("lunar_martian", "lunar_0.16g"),
                ("lunar_martian", "martian_0.38g"),
                ("arctic_permafrost", None),
            ):
                _switch_profile_in_lab(cdp, profile_id, preset=preset)
                cdp.drain_events(0.1)
            cdp.wait_for("/arctic|permafrost|-40|9\\.81/i.test(document.body.innerText || '')", timeout=10.0)
            cdp.assert_clean_runtime()
            final_text = cdp.eval_js("document.body.innerText")
            self.assertRegex(final_text, re.compile(r"arctic|permafrost", re.I))

    def test_t2_e7_02_lab_displays_disqualified_candidates_clearly(self) -> None:
        """T2-E7-02: /lab/ clearly renders disqualified status when gates are breached."""
        self.assertTrue((LAB_DIR / "index.html").is_file(), f"Missing {LAB_DIR / 'index.html'}")
        with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession() as cdp:
            cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
            cdp.wait_for("(document.body.innerText || '').trim().length > 40", timeout=15.0)
            _switch_profile_in_lab(cdp, "lunar_martian", preset="lunar_0.16g")
            cdp.drain_events(0.3)

            # Try dialing regolith shield / seal inputs to minimum if interactive parameter controls exist
            cdp.eval_js(
                """
                (() => {
                    const inputs = Array.from(document.querySelectorAll('input[type="range"], input[type="number"]'));
                    for (const inp of inputs) {
                        const label = [inp.name, inp.id, inp.getAttribute('aria-label'), inp.dataset ? inp.dataset.param : ''].join(' ').toLowerCase();
                        if (label.includes('regolith') || label.includes('shield') || label.includes('seal')) {
                            inp.value = inp.min || '0';
                            inp.dispatchEvent(new Event('input', { bubbles: true }));
                            inp.dispatchEvent(new Event('change', { bubbles: true }));
                        }
                    }
                })()
                """
            )
            cdp.drain_events(0.4)
            text = cdp.eval_js("document.body.innerText")
            self.assertRegex(
                text,
                re.compile(r"disqualif|fail|breach|unshielded|rejected", re.I),
                "Expected /lab/ UI to display disqualified/failing gate indicators on breached candidate",
            )
            cdp.assert_clean_runtime()

    def test_t2_e7_03_lab_relative_asset_paths_work_with_no_404s(self) -> None:
        """T2-E7-03: All /lab/ CSS/JS/JSON assets resolve locally with status < 400 and zero 404s."""
        self.assertTrue((LAB_DIR / "index.html").is_file(), f"Missing {LAB_DIR / 'index.html'}")
        with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession() as cdp:
            cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.2)
            cdp.wait_for("(document.body.innerText || '').trim().length > 40", timeout=15.0)
            cdp.assert_clean_runtime()
            self.assertEqual(cdp.http_error_responses, [])
            self.assertEqual(cdp.failed_requests, [])
            paths = {r["path"] for r in srv.requests}
            self.assertTrue(any(p.endswith(".css") for p in paths), f"Expected CSS asset loaded under /lab/: {paths}")
            self.assertTrue(any(p.endswith(".js") for p in paths), f"Expected JS asset loaded under /lab/: {paths}")
            self.assertTrue(any(p.endswith(".json") for p in paths), f"Expected JSON data asset loaded under /lab/: {paths}")
            self.assertTrue(all(r["status"] < 400 for r in srv.requests), f"HTTP >= 400 detected: {srv.requests}")

    def test_t2_e7_04_lab_zero_analytics_fonts_or_external_script_tags(self) -> None:
        """T2-E7-04: lab/index.html and live network log contain zero external CDN/analytics/font calls."""
        index_path = LAB_DIR / "index.html"
        self.assertTrue(index_path.is_file(), f"Missing {index_path}")
        html = index_path.read_text(encoding="utf-8")
        forbidden_hosts = (
            "fonts.googleapis.com",
            "fonts.gstatic.com",
            "googletagmanager.com",
            "google-analytics.com",
            "clarity.ms",
            "cdn.jsdelivr.net",
            "unpkg.com",
            "cdnjs.cloudflare.com",
        )
        for host in forbidden_hosts:
            self.assertNotIn(host, html.lower(), f"Forbidden external host {host!r} found in lab/index.html")
        self.assertNotRegex(
            html,
            re.compile(r"""<(?:script|link)\b[^>]+(?:src|href)\s*=\s*["']https?://""", re.I),
            "lab/index.html must not load external http(s) scripts or stylesheets",
        )

        with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession() as cdp:
            cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
            cdp.assert_zero_external_requests("127.0.0.1")
            cdp.assert_clean_runtime()

    def test_t2_e7_05_lab_responsive_viewport_mobile_and_desktop(self) -> None:
        """T2-E7-05: /lab/ renders cleanly with clickable controls at 1440x900 and 390x844."""
        self.assertTrue((LAB_DIR / "index.html").is_file(), f"Missing {LAB_DIR / 'index.html'}")
        with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession(viewport=(1440, 900)) as cdp:
            cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
            cdp.wait_for("(document.body.innerText || '').trim().length > 40", timeout=15.0)
            for label, w, h in (("desktop", 1440, 900), ("mobile", 390, 844)):
                cdp.set_viewport(w, h)
                cdp.drain_events(0.3)
                cdp.assert_clean_runtime()
                metrics = cdp.eval_js(
                    """
                    (() => {
                        const btns = Array.from(document.querySelectorAll('button, select'));
                        const visible = btns.filter(el => {
                            const r = el.getBoundingClientRect();
                            return r.width > 0 && r.height > 0;
                        });
                        return {
                            visibleCount: visible.length,
                            scrollWidth: document.documentElement.scrollWidth,
                            innerWidth: window.innerWidth,
                        };
                    })()
                    """
                )
                self.assertGreater(metrics["visibleCount"], 0, f"No visible controls at {label} ({w}x{h})")
                self.assertLessEqual(
                    metrics["scrollWidth"],
                    metrics["innerWidth"] + 24,
                    f"Severe horizontal overflow at {label} ({w}x{h}): {metrics}",
                )


if __name__ == "__main__":
    unittest.main()

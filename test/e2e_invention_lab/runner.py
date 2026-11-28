"""Unified E2E test runner and infrastructure self-check CLI."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from .cdp_driver import HeadlessCDPSession, LocalStaticServer
from .fixtures import (
    custom_environment_payload,
    malformed_genome_cases,
    poor_thermal_fail_genome,
    reference_manna_vault_genome,
    shielded_lunar_genome,
    single_stage_dust_fail_genome,
    thin_structural_fail_genome,
    unshielded_radiation_fail_genome,
)
from .harness import (
    assert_all_finite,
    assert_deb_constraint_domination,
    assert_fitness_parity,
    assert_pareto_nondominated,
    assert_valid_fitness_contract,
    assert_zero_insect_farming,
    load_strict_json,
    loads_strict_json,
    validate_with_schema,
)

_TIER_PATTERNS: dict[str, str] = {
    "1": "test_tier1_*.py",
    "2": "test_tier2_*.py",
    "3": "test_tier3_*.py",
    "4": "test_tier4_*.py",
    "all": "test_tier*.py",
}


def _sample_fitness(
    genome_id: str = "mv-119-ref-001",
    *,
    qualified: bool = True,
    rank: int = 1,
    mass_score: float = 212000.0,
    fab_hr: float = 168.5,
    mtbf_hr: float = 48500.0,
    yield_score: float = 14400.0,
    structural_passed: bool = True,
) -> dict[str, Any]:
    reasons = [] if qualified else ["structural_stress: FoS 1.12 < 1.50"]
    return {
        "schema_version": "1.0.0",
        "genome_id": genome_id,
        "invention_id": "manna-vault-119",
        "profile_id": "arctic_permafrost",
        "body_preset": "earth_arctic",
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
                "detail": "Rammed-earth + adobe catenary shell factor of safety",
            },
            "thermal_envelope": {
                "passed": True,
                "metric": 18.4,
                "limit": [10.0, 30.0],
                "unit": "C",
                "margin": 8.4,
                "detail": "Internal steady-state temperature within safe plant envelope",
            },
            "radiation_shielding": {
                "passed": True,
                "metric": 0.42,
                "limit": 50.0,
                "unit": "mSv/yr",
                "margin": 49.58,
                "detail": "Effective annual cosmic + terrestrial dose",
            },
            "dust_grime_abrasion": {
                "passed": True,
                "metric": 1.85,
                "limit": 1.0,
                "unit": "seal_index",
                "margin": 0.85,
                "detail": "Multi-stage FVMQ/PTFE/ePTFE seal index",
            },
        },
        "objectives": {
            "mass_embodied_energy": {
                "mass_kg": 185400.0,
                "embodied_energy_mj": mass_score,
                "score": mass_score,
                "direction": "minimize",
            },
            "fabrication_time_hr": {
                "value": fab_hr,
                "unit": "hr",
                "direction": "minimize",
            },
            "durability_mtbf_hr": {
                "value": mtbf_hr,
                "unit": "hr",
                "direction": "maximize",
            },
            "functional_output": {
                "habitable_volume_m3": 942.0,
                "crop_yield_kg_yr": yield_score,
                "score": yield_score,
                "unit": "kg_yr",
                "direction": "maximize",
            },
        },
        "pareto": {
            "rank": rank,
            "crowding_distance": 1.42,
        },
        "descriptors": {
            "shell_areal_density_g_cm2": 193.5,
            "specific_yield_kg_per_m3": 15.29,
        },
    }


def _expect_raises(exc_type: type[BaseException], fn: Any, *args: Any, **kwargs: Any) -> None:
    try:
        fn(*args, **kwargs)
    except exc_type:
        return
    raise AssertionError(f"Expected {exc_type.__name__} from {fn.__name__}, but no exception was raised")


def run_self_check(verbose: bool = False) -> int:
    """Verify harness, fixture generators, and headless Chromium CDP driver."""
    checks: list[tuple[str, Any]] = []

    def check_harness_strict_json_and_finite() -> None:
        valid = loads_strict_json('{"a": 1.5, "b": [2, 3]}')
        assert valid == {"a": 1.5, "b": [2, 3]}
        for bad in ('{"x": NaN}', '{"x": Infinity}', '{"x": -Infinity}'):
            _expect_raises(ValueError, loads_strict_json, bad)
        _expect_raises(AssertionError, assert_all_finite, {"nested": [1.0, float("nan")]})
        _expect_raises(AssertionError, assert_all_finite, {"nested": float("inf")})

    def check_harness_schema_and_fitness() -> None:
        ref = reference_manna_vault_genome()
        validate_with_schema(ref, "genome.schema.json")
        _expect_raises(FileNotFoundError, validate_with_schema, ref, "nonexistent.schema.json")
        broken = dict(ref)
        broken["schema_version"] = "2.0.0"
        _expect_raises(AssertionError, validate_with_schema, broken, "genome.schema.json")

        fit_ok = _sample_fitness()
        assert_valid_fitness_contract(
            fit_ok,
            expected_profile_id="arctic_permafrost",
            require_pareto=True,
            require_descriptors=True,
        )
        fit_bad = _sample_fitness(qualified=True, structural_passed=False)
        _expect_raises(AssertionError, assert_valid_fitness_contract, fit_bad)

    def check_harness_pareto_and_deb() -> None:
        # Non-dominated trade-off: f1 lighter/faster, f2 higher durability/yield
        f1 = _sample_fitness("g1", rank=1, mass_score=180000.0, fab_hr=150.0, mtbf_hr=40000.0, yield_score=12000.0)
        f2 = _sample_fitness("g2", rank=1, mass_score=220000.0, fab_hr=190.0, mtbf_hr=55000.0, yield_score=16500.0)
        assert_pareto_nondominated([f1, f2])

        # f_dom dominates f_weak across all 4 objectives
        f_weak = _sample_fitness("g3", rank=1, mass_score=250000.0, fab_hr=210.0, mtbf_hr=35000.0, yield_score=11000.0)
        _expect_raises(AssertionError, assert_pareto_nondominated, [f1, f_weak])

        f_disq = _sample_fitness("g4", qualified=False, rank=2, structural_passed=False)
        assert_deb_constraint_domination([f1, f2, f_disq])

        f_bad_deb = _sample_fitness("g5", qualified=False, rank=1, structural_passed=False)
        _expect_raises(AssertionError, assert_deb_constraint_domination, [f1, f_bad_deb])

    def check_harness_insect_and_parity() -> None:
        assert_zero_insect_farming({"crops": ["potato", "soybean", "kale", "wheat"]})
        for bad_term in ("cricket flour", "mealworm", "black soldier fly", "entomophagy"):
            _expect_raises(AssertionError, assert_zero_insect_farming, {"crop": bad_term})

        py_fit = _sample_fitness()
        js_fit = _sample_fitness()
        js_fit["objectives"]["mass_embodied_energy"]["score"] = 212005.0  # ~2.36e-5 rel diff
        assert_fitness_parity(js_fit, py_fit, rel_tol=1e-4)

        js_div = _sample_fitness()
        js_div["objectives"]["fabrication_time_hr"]["value"] = 200.0
        _expect_raises(AssertionError, assert_fitness_parity, js_div, py_fit, rel_tol=1e-4)

    def check_fixtures() -> None:
        for fn in (
            reference_manna_vault_genome,
            shielded_lunar_genome,
            thin_structural_fail_genome,
            poor_thermal_fail_genome,
            unshielded_radiation_fail_genome,
            single_stage_dust_fail_genome,
        ):
            genome = fn()
            validate_with_schema(genome, "genome.schema.json")
            assert_zero_insect_farming(genome)

        for prof, preset in (
            ("arctic_permafrost", "earth_arctic"),
            ("equatorial_arid", "earth_arid"),
            ("lunar_martian", "lunar_0.16g"),
            ("lunar_martian", "martian_0.38g"),
        ):
            env = custom_environment_payload(prof, preset)
            validate_with_schema(env, "environment.schema.json")

        malformed = malformed_genome_cases()
        expected_labels = {
            "nan_float",
            "inf_float",
            "truncated_json",
            "empty_object",
            "missing_vault_length",
            "wrong_type_towers_float",
            "negative_length",
            "zero_radius",
            "excessive_binder_pct",
            "zero_seal_stages",
            "unknown_schema_version",
            "unknown_invention_id",
            "unknown_material",
        }
        assert set(malformed.keys()) == expected_labels, f"Unexpected malformed keys: {set(malformed.keys())}"

        for label in ("nan_float", "inf_float", "truncated_json"):
            _expect_raises((ValueError, json.JSONDecodeError), loads_strict_json, malformed[label])
        for label in ("empty_object", "unknown_schema_version"):
            parsed = loads_strict_json(malformed[label])
            _expect_raises(AssertionError, validate_with_schema, parsed, "genome.schema.json")

    def check_cdp_driver() -> None:
        sample_payload = reference_manna_vault_genome(genome_id="cdp-selfcheck-001")
        with tempfile.TemporaryDirectory(prefix="e2e_selfcheck_") as tmp:
            root = Path(tmp) / "site"
            dl_dir = Path(tmp) / "downloads"
            root.mkdir(parents=True)

            (root / "helper.js").write_text(
                "window.__HELPER_READY = true;\n"
                "export function getGreeting() { return 'CDP-OK'; }\n",
                encoding="utf-8",
            )
            payload_json = json.dumps(sample_payload)
            (root / "index.html").write_text(
                f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>CDP Self-Check</title>
</head>
<body>
  <div id="status">loading</div>
  <button id="export-btn" type="button">Export</button>
  <script type="module">
    import {{ getGreeting }} from './helper.js';
    const el = document.getElementById('status');
    el.textContent = getGreeting();
    document.getElementById('export-btn').addEventListener('click', () => {{
      const blob = new Blob([{json.dumps(payload_json)}], {{ type: 'application/json' }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'selfcheck-genome.json';
      document.body.appendChild(a);
      a.click();
      a.remove();
    }});
  </script>
</body>
</html>
""",
                encoding="utf-8",
            )

            with LocalStaticServer(root) as srv, HeadlessCDPSession(download_dir=dl_dir) as cdp:
                cdp.navigate(f"{srv.base_url}/index.html", wait_idle_s=0.5)
                cdp.wait_for("document.getElementById('status').textContent === 'CDP-OK'")
                status_text = cdp.eval_js("document.getElementById('status').textContent")
                assert status_text == "CDP-OK", f"Unexpected DOM text: {status_text!r}"

                cdp.assert_zero_external_requests()
                cdp.assert_clean_runtime()

                requested_urls = {r["url"] for r in cdp.network_requests}
                assert any(u.endswith("/index.html") for u in requested_urls), requested_urls
                assert any(u.endswith("/helper.js") for u in requested_urls), requested_urls

                cdp.eval_js("document.getElementById('export-btn').click()")
                downloaded = cdp.wait_for_download("genome", timeout=10.0)
                dl_data = load_strict_json(downloaded)
                assert dl_data["genome_id"] == "cdp-selfcheck-001", dl_data

                cdp.set_viewport(390, 844)
                width = cdp.eval_js("window.innerWidth")
                assert width == 390, f"Expected viewport width 390, got {width!r}"

                cdp.eval_js("console.error('intentional-selfcheck-error')")
                cdp.drain_events(0.2)
                assert len(cdp.console_errors) >= 1, "Expected console_errors to capture error"
                _expect_raises(AssertionError, cdp.assert_clean_runtime)

    checks.extend(
        [
            ("harness.strict_json_and_finite", check_harness_strict_json_and_finite),
            ("harness.schema_and_fitness", check_harness_schema_and_fitness),
            ("harness.pareto_and_deb", check_harness_pareto_and_deb),
            ("harness.insect_and_parity", check_harness_insect_and_parity),
            ("fixtures.all_generators", check_fixtures),
            ("cdp_driver.http_ws_download_console", check_cdp_driver),
        ]
    )

    failures = 0
    for name, fn in checks:
        try:
            fn()
            if verbose:
                print(f"[PASS] {name}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"[FAIL] {name}: {exc}", file=sys.stderr)

    print(f"Self-check summary: {len(checks) - failures}/{len(checks)} passed")
    return 0 if failures == 0 else 1


def run_tiers(tier: str, verbose: bool = False) -> int:
    """Discover and execute unittest modules for the requested tier."""
    pkg_dir = Path(__file__).resolve().parent
    pattern = _TIER_PATTERNS[tier]
    matched_files = sorted(pkg_dir.glob(pattern))
    if not matched_files:
        print(
            f"ERROR: No test files matching {pattern!r} found under {pkg_dir}",
            file=sys.stderr,
        )
        return 2

    loader = unittest.TestLoader()
    suite = loader.discover(
        start_dir=str(pkg_dir),
        pattern=pattern,
        top_level_dir=str(pkg_dir.parents[1]),
    )
    test_count = suite.countTestCases()
    if test_count == 0:
        print(f"ERROR: Discovered 0 test cases for tier {tier!r}", file=sys.stderr)
        return 2

    runner = unittest.TextTestRunner(verbosity=2 if verbose else 1)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Opaque-box E2E test runner for the General Invention Lab."
    )
    parser.add_argument(
        "--tier",
        choices=("1", "2", "3", "4", "all"),
        default="all",
        help="Test tier to execute (default: all).",
    )
    parser.add_argument(
        "--self-check",
        action="store_true",
        help="Verify harness, fixtures, and headless Chromium CDP driver without running tier tests.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Verbose output.",
    )
    args = parser.parse_args(argv)

    if args.self_check:
        return run_self_check(verbose=args.verbose)
    return run_tiers(tier=args.tier, verbose=args.verbose)


if __name__ == "__main__":
    raise SystemExit(main())

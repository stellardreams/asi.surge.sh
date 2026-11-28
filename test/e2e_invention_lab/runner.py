"""Unified E2E test runner and infrastructure self-check CLI."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

from .cdp_driver import HeadlessCDPSession, LocalStaticServer, StdlibWebSocketClient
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
    InventionLabCLI,
    _extract_subcommands,
    _extract_usage_positionals,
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

        # (a) Gate passed/margin/metric/limit consistency regressions
        fit_neg_margin = _sample_fitness()
        fit_neg_margin["gates"]["structural_stress"]["margin"] = -0.25
        _expect_raises(AssertionError, assert_valid_fitness_contract, fit_neg_margin)

        fit_pos_margin_fail = _sample_fitness(qualified=False, structural_passed=False)
        fit_pos_margin_fail["gates"]["structural_stress"]["margin"] = 1.25
        _expect_raises(AssertionError, assert_valid_fitness_contract, fit_pos_margin_fail)

        fit_struct_oob = _sample_fitness()
        fit_struct_oob["gates"]["structural_stress"]["metric"] = 0.8
        fit_struct_oob["gates"]["structural_stress"]["margin"] = 0.1
        _expect_raises(AssertionError, assert_valid_fitness_contract, fit_struct_oob)

        fit_rad_oob = _sample_fitness()
        fit_rad_oob["gates"]["radiation_shielding"]["metric"] = 65.0
        fit_rad_oob["gates"]["radiation_shielding"]["margin"] = 0.1
        _expect_raises(AssertionError, assert_valid_fitness_contract, fit_rad_oob)

        fit_dust_oob = _sample_fitness()
        fit_dust_oob["gates"]["dust_grime_abrasion"]["metric"] = 0.5
        fit_dust_oob["gates"]["dust_grime_abrasion"]["margin"] = 0.1
        _expect_raises(AssertionError, assert_valid_fitness_contract, fit_dust_oob)

        fit_therm_oob = _sample_fitness()
        fit_therm_oob["gates"]["thermal_envelope"]["metric"] = 35.0
        fit_therm_oob["gates"]["thermal_envelope"]["margin"] = 0.1
        _expect_raises(AssertionError, assert_valid_fitness_contract, fit_therm_oob)

        # Thermal gate can fail on cycle stress ratio even with in-range steady-state temp
        fit_therm_cycle_fail = _sample_fitness(qualified=False, structural_passed=True)
        fit_therm_cycle_fail["disqualification_reasons"] = ["thermal_cycle_stress_ratio > 1.0"]
        fit_therm_cycle_fail["gates"]["thermal_envelope"]["passed"] = False
        fit_therm_cycle_fail["gates"]["thermal_envelope"]["metric"] = 18.4
        fit_therm_cycle_fail["gates"]["thermal_envelope"]["margin"] = -0.2
        assert_valid_fitness_contract(fit_therm_cycle_fail)

    def check_harness_pareto_and_deb() -> None:
        # Non-dominated trade-off: f1 lighter/faster, f2 higher durability/yield
        f1 = _sample_fitness("g1", rank=1, mass_score=180000.0, fab_hr=150.0, mtbf_hr=40000.0, yield_score=12000.0)
        f2 = _sample_fitness("g2", rank=1, mass_score=220000.0, fab_hr=190.0, mtbf_hr=55000.0, yield_score=16500.0)
        assert_pareto_nondominated([f1, f2])

        # f_dom dominates f_weak across all 4 objectives
        f_weak = _sample_fitness("g3", rank=1, mass_score=250000.0, fab_hr=210.0, mtbf_hr=35000.0, yield_score=11000.0)
        _expect_raises(AssertionError, assert_pareto_nondominated, [f1, f_weak])

        # (c) Crossed Pareto rank: qualified rank=2 strictly dominating rank=1 must fail
        f_rank2_dom = _sample_fitness(
            "g_r2_dom",
            qualified=True,
            rank=2,
            mass_score=150000.0,
            fab_hr=120.0,
            mtbf_hr=60000.0,
            yield_score=18000.0,
        )
        _expect_raises(AssertionError, assert_pareto_nondominated, [f1, f2, f_rank2_dom])

        # Disqualified rank=2 with better objectives is allowed under Deb constraint domination
        f_disq = _sample_fitness(
            "g4",
            qualified=False,
            rank=2,
            mass_score=140000.0,
            fab_hr=100.0,
            mtbf_hr=60000.0,
            yield_score=19000.0,
            structural_passed=False,
        )
        assert_pareto_nondominated([f1, f2, f_disq])
        assert_deb_constraint_domination([f1, f2, f_disq])

        f_bad_deb = _sample_fitness("g5", qualified=False, rank=1, structural_passed=False)
        _expect_raises(AssertionError, assert_deb_constraint_domination, [f1, f_bad_deb])

    def check_harness_insect_and_parity() -> None:
        assert_zero_insect_farming(
            {
                "crops": ["potato", "soybean", "kale", "wheat"],
                "notes": "intersection bisect dissect cricketer polyculture",
            }
        )
        for bad_term in (
            "cricket flour",
            "mealworm",
            "black soldier fly",
            "entomophagy",
            "black_soldier_fly",
            "cricket_flour",
            "mealworm_protein",
            "insect_meal",
            "black-soldier-fly",
        ):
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

    def check_cli_parsing_and_validate() -> None:
        # (d) Usage positional extraction for 1-positional vs 2-positional validate
        pos_1_custom = _extract_usage_positionals(
            "usage: invention-lab validate [-h] file\n\nValidate JSON against schema.",
            subcmd="validate",
        )
        assert pos_1_custom == ["file"], f"Unexpected 1-pos custom prog: {pos_1_custom!r}"

        pos_1_module = _extract_usage_positionals(
            "usage: python3 -m invention_lab.cli validate [-h] file",
            subcmd="validate",
        )
        assert pos_1_module == ["file"], f"Unexpected 1-pos module prog: {pos_1_module!r}"

        pos_2_custom = _extract_usage_positionals(
            "usage: invention-lab validate [-h] kind file",
            subcmd="validate",
        )
        assert pos_2_custom == ["kind", "file"], f"Unexpected 2-pos custom prog: {pos_2_custom!r}"

        pos_2_module = _extract_usage_positionals(
            "usage: python3 -m invention_lab.cli validate [-h] {genome,environment,fitness,archive} file",
            subcmd="validate",
        )
        assert len(pos_2_module) == 2 and pos_2_module[1] == "file", f"Unexpected 2-pos module: {pos_2_module!r}"

        # Multiline wrapped {sub1,sub2,...} usage block extraction
        wrapped_help = (
            "usage: invention-lab [-h]\n"
            "                     {validate,evaluate,\n"
            "                      evolve,export-fieldcraft,\n"
            "                      profiles}\n"
            "                     ...\n\n"
            "options:\n"
            "  -h, --help  show this help message and exit\n"
        )
        subs = _extract_subcommands(wrapped_help)
        assert subs == ["validate", "evaluate", "evolve", "export-fieldcraft", "profiles"], subs

        # --env-file precedence over --env in _append_env_flags
        cli_helper = InventionLabCLI()
        built_args: list[str] = []
        cli_helper._append_env_flags(
            built_args,
            {"--env", "--environment", "--env-file", "--profile"},
            profile="arctic_permafrost",
            preset=None,
            env_path="/tmp/custom_env.json",
        )
        assert "--env-file" in built_args and "--env" not in built_args, built_args

        # Genuine subprocess CLI test for both 1-positional and 2-positional validate
        for mode in ("one_pos", "two_pos"):
            with tempfile.TemporaryDirectory(prefix=f"e2e_cli_{mode}_") as tmp:
                pkg = Path(tmp) / "invention_lab"
                pkg.mkdir(parents=True)
                (pkg / "__init__.py").write_text("", encoding="utf-8")
                target_file = Path(tmp) / "genome.json"
                target_file.write_text('{"ok": true}', encoding="utf-8")
                if mode == "one_pos":
                    cli_src = (
                        "import argparse\n"
                        "p = argparse.ArgumentParser(prog='invention-lab')\n"
                        "sp = p.add_subparsers(dest='cmd', required=True)\n"
                        "v = sp.add_parser('validate', help='Validate JSON against schema')\n"
                        "v.add_argument('file')\n"
                        "args = p.parse_args()\n"
                        "print(args.file)\n"
                    )
                else:
                    cli_src = (
                        "import argparse\n"
                        "p = argparse.ArgumentParser(prog='invention-lab')\n"
                        "sp = p.add_subparsers(dest='cmd', required=True)\n"
                        "v = sp.add_parser('validate', help='Validate JSON against schema')\n"
                        "v.add_argument('kind', choices=['genome', 'environment', 'fitness', 'archive'])\n"
                        "v.add_argument('file')\n"
                        "args = p.parse_args()\n"
                        "print(args.kind, args.file)\n"
                    )
                (pkg / "cli.py").write_text(cli_src, encoding="utf-8")
                cli = InventionLabCLI(repo_root=Path(tmp))
                proc = cli.validate("genome", target_file)
                assert proc.returncode == 0, f"{mode} validate failed: rc={proc.returncode}, stderr={proc.stderr!r}"

    def check_ws_fragmented_interleaved_ping() -> None:
        # (e) Fragmented WS message with interleaved 0x9 Ping (and 0xA Pong)
        ws_magic = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
        received_pong: dict[str, Any] = {}
        server_errors: list[str] = []

        def _make_server_frame(fin: bool, opcode: int, payload: bytes) -> bytes:
            b1 = (0x80 if fin else 0x00) | (opcode & 0x0F)
            n = len(payload)
            if n >= 126:
                raise ValueError("Self-check helper expects payload < 126 bytes")
            return bytes([b1, n]) + payload

        def _read_exact_sock(conn: socket.socket, n: int) -> bytes:
            buf = bytearray()
            while len(buf) < n:
                chunk = conn.recv(n - len(buf))
                if not chunk:
                    raise EOFError("Unexpected EOF reading client WS frame")
                buf.extend(chunk)
            return bytes(buf)

        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = int(srv.getsockname()[1])

        def _serve_once() -> None:
            try:
                conn, _ = srv.accept()
                with conn:
                    conn.settimeout(5.0)
                    raw = bytearray()
                    while b"\r\n\r\n" not in raw:
                        chunk = conn.recv(4096)
                        if not chunk:
                            return
                        raw.extend(chunk)
                    key = ""
                    for line in raw.decode("latin-1").splitlines():
                        if line.lower().startswith("sec-websocket-key:"):
                            key = line.split(":", 1)[1].strip()
                            break
                    accept = base64.b64encode(
                        hashlib.sha1(key.encode("ascii") + ws_magic).digest()
                    ).decode("ascii")
                    conn.sendall(
                        (
                            "HTTP/1.1 101 Switching Protocols\r\n"
                            "Upgrade: websocket\r\n"
                            "Connection: Upgrade\r\n"
                            f"Sec-WebSocket-Accept: {accept}\r\n"
                            "\r\n"
                        ).encode("ascii")
                    )

                    # Send text fragment 1 ("hello "), interleaved Ping ("PING"), Pong ("PONG"), continuation ("world")
                    conn.sendall(_make_server_frame(False, 0x1, b"hello "))
                    conn.sendall(_make_server_frame(True, 0x9, b"PING"))
                    conn.sendall(_make_server_frame(True, 0xA, b"PONG"))
                    conn.sendall(_make_server_frame(True, 0x0, b"world"))

                    # Expect masked Pong (0xA) frame with payload b"PING" from client
                    cb1, cb2 = _read_exact_sock(conn, 2)
                    c_opcode = cb1 & 0x0F
                    c_masked = (cb2 & 0x80) != 0
                    c_len = cb2 & 0x7F
                    c_mask = _read_exact_sock(conn, 4) if c_masked else b""
                    c_payload = _read_exact_sock(conn, c_len) if c_len else b""
                    if c_masked:
                        c_payload = bytes(b ^ c_mask[i % 4] for i, b in enumerate(c_payload))
                    received_pong["opcode"] = c_opcode
                    received_pong["payload"] = c_payload
            except Exception as exc:  # noqa: BLE001
                server_errors.append(repr(exc))

        thread = threading.Thread(target=_serve_once, daemon=True)
        thread.start()
        try:
            ws = StdlibWebSocketClient(f"ws://127.0.0.1:{port}/", timeout=5.0)
            try:
                text = ws.recv_text(timeout=5.0)
                assert text == "hello world", f"Expected 'hello world', got {text!r}"
            finally:
                ws.close()
            thread.join(timeout=5.0)
            assert not server_errors, f"WS self-check server errors: {server_errors}"
            assert received_pong.get("opcode") == 0xA, received_pong
            assert received_pong.get("payload") == b"PING", received_pong
        finally:
            srv.close()

    checks.extend(
        [
            ("harness.strict_json_and_finite", check_harness_strict_json_and_finite),
            ("harness.schema_and_fitness", check_harness_schema_and_fitness),
            ("harness.pareto_and_deb", check_harness_pareto_and_deb),
            ("harness.insect_and_parity", check_harness_insect_and_parity),
            ("harness.cli_parsing_and_validate", check_cli_parsing_and_validate),
            ("fixtures.all_generators", check_fixtures),
            ("cdp_driver.http_ws_download_console", check_cdp_driver),
            ("cdp_driver.ws_fragmented_interleaved_ping", check_ws_fragmented_interleaved_ping),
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

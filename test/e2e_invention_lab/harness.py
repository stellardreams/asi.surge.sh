"""Shared opaque-box test harness, strict JSON helpers, CLI wrapper, and assertions."""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import jsonschema

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
SCHEMAS_DIR: Path = REPO_ROOT / "schemas"
LAB_DIR: Path = REPO_ROOT / "lab"
INVENTION_LAB_DIR: Path = REPO_ROOT / "invention_lab"
SCRIPTS_DIR: Path = REPO_ROOT / "scripts"
FIELDCRAFT_DEFAULT_BIN: Path = (
    Path.home()
    / ".local"
    / "opt"
    / "tangency-labs"
    / "fieldcraft"
    / "fieldcraft-0.7.0-linux-x86_64"
    / "bin"
    / "fieldcraft-cli"
)

REQUIRED_GATES: tuple[str, ...] = (
    "structural_stress",
    "thermal_envelope",
    "radiation_shielding",
    "dust_grime_abrasion",
)

REQUIRED_OBJECTIVES: tuple[str, ...] = (
    "mass_embodied_energy",
    "fabrication_time_hr",
    "durability_mtbf_hr",
    "functional_output",
)

_FORBIDDEN_INSECT_RE = re.compile(
    r"(?<![A-Za-z0-9])("
    r"insects?|"
    r"crickets?|"
    r"mealworms?|"
    r"black[\s_-]+soldier[\s_-]+fl(?:y|ies)|"
    r"entomophagy|"
    r"larvae?|"
    r"silkworms?|"
    r"locusts?|"
    r"grasshoppers?|"
    r"tenebrio"
    r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def _reject_json_constant(constant: str) -> Any:
    raise ValueError(f"Non-finite JSON constant rejected: {constant!r}")


def assert_all_finite(obj: Any, path: str = "$") -> None:
    """Recursively verify that no float anywhere in obj is NaN or +/-Infinity."""
    if isinstance(obj, bool):
        return
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise AssertionError(f"Non-finite float at {path}: {obj!r}")
        return
    if isinstance(obj, int) or obj is None or isinstance(obj, str):
        return
    if isinstance(obj, dict):
        for key, value in obj.items():
            assert_all_finite(key, f"{path}.<key:{key!r}>")
            assert_all_finite(value, f"{path}.{key}")
        return
    if isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            assert_all_finite(item, f"{path}[{idx}]")
        return
    raise TypeError(f"Unsupported non-JSON type at {path}: {type(obj).__name__}")


def loads_strict_json(text: str) -> Any:
    """Parse JSON while strictly rejecting NaN, Infinity, and -Infinity."""
    if not isinstance(text, str):
        raise TypeError(f"Expected str for JSON text, got {type(text).__name__}")
    data = json.loads(text, parse_constant=_reject_json_constant)
    assert_all_finite(data)
    return data


def load_strict_json(path: str | os.PathLike[str]) -> Any:
    """Read a UTF-8 JSON file and parse strictly without NaN/Infinity."""
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"JSON file not found: {file_path}")
    return loads_strict_json(file_path.read_text(encoding="utf-8"))


def validate_with_schema(payload: Any, schema_name: str) -> None:
    """Validate payload against schemas/<schema_name> using Draft 2020-12."""
    schema_path = SCHEMAS_DIR / schema_name
    if not schema_path.is_file():
        raise FileNotFoundError(f"Schema file not found: {schema_path}")

    assert_all_finite(payload)
    schema = load_strict_json(schema_path)
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(payload), key=lambda err: list(err.path))
    if errors:
        formatted = []
        for err in errors[:5]:
            loc = ".".join(str(p) for p in err.path) or "$"
            formatted.append(f"{loc}: {err.message}")
        raise AssertionError(
            f"Schema validation failed against {schema_name} ({len(errors)} error(s)): "
            + "; ".join(formatted)
        )


def _join_usage_blocks(help_text: str) -> str:
    blocks: list[str] = []
    current: list[str] = []
    in_usage = False
    for line in help_text.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("usage:"):
            if current:
                blocks.append(" ".join(current))
            current = [stripped]
            in_usage = True
        elif in_usage:
            if not stripped or not line[:1].isspace():
                blocks.append(" ".join(current))
                current = []
                in_usage = False
            else:
                current.append(stripped)
    if current:
        blocks.append(" ".join(current))
    return "\n".join(blocks)


def _extract_subcommands(help_text: str) -> list[str]:
    commands: list[str] = []
    seen: set[str] = set()

    subcmd_group_re = re.compile(
        r"\{\s*([A-Za-z0-9_-]+(?:\s*,\s*[A-Za-z0-9_-]+)*)\s*\}"
    )
    usage_joined = _join_usage_blocks(help_text)
    for source in (usage_joined, help_text):
        for match in subcmd_group_re.finditer(source):
            for token in match.group(1).split(","):
                tok = token.strip()
                if tok and tok not in seen:
                    seen.add(tok)
                    commands.append(tok)

    for line in help_text.splitlines():
        m = re.match(r"^\s{2,8}([a-z][a-z0-9_-]{1,32})\s{2,}\S", line)
        if m:
            tok = m.group(1)
            if tok not in seen:
                seen.add(tok)
                commands.append(tok)
    return commands


def _extract_flags(help_text: str) -> set[str]:
    return set(re.findall(r"(?<![A-Za-z0-9_-])(--[A-Za-z0-9][A-Za-z0-9_-]*|-[A-Za-z])", help_text))


def _extract_usage_positionals(help_text: str, subcmd: str | None = None) -> list[str]:
    usage_blob = _join_usage_blocks(help_text)
    if not usage_blob:
        return []
    # Only inspect the first usage block if multiple exist
    first_usage = usage_blob.splitlines()[0]
    # Remove optional bracketed flag/arg groups like [-p PROFILE] or [--out [OUT]]
    cleaned = first_usage
    while True:
        updated = re.sub(r"\[[^\[\]]*\]", " ", cleaned)
        if updated == cleaned:
            break
        cleaned = updated

    tokens = cleaned.split()
    if tokens and tokens[0].lower() == "usage:":
        tokens = tokens[1:]

    # Strip leading program / `python3 -m module` prefix
    if (
        len(tokens) >= 3
        and Path(tokens[0]).name.lower().startswith("python")
        and tokens[1] == "-m"
    ):
        tokens = tokens[3:]
    elif tokens:
        tokens = tokens[1:]

    # Strip everything up to and including subcmd so only post-subcmd positionals remain
    if subcmd is not None:
        sub_idx: int | None = None
        for idx, tok in enumerate(tokens):
            if tok == subcmd:
                sub_idx = idx
                break
        if sub_idx is None:
            sub_lower = subcmd.lower()
            for idx, tok in enumerate(tokens):
                if tok.lower() == sub_lower:
                    sub_idx = idx
                    break
        if sub_idx is not None:
            tokens = tokens[sub_idx + 1 :]

    positionals: list[str] = []
    skip_next = False
    for tok in tokens:
        if skip_next:
            skip_next = False
            continue
        if tok.startswith("-"):
            if "=" not in tok:
                skip_next = True
            continue
        positionals.append(tok)
    return positionals


class InventionLabCLI:
    """Opaque-box subprocess wrapper around `python3 -m invention_lab.cli`."""

    def __init__(self, repo_root: Path = REPO_ROOT, timeout: float = 60.0) -> None:
        self.repo_root = Path(repo_root)
        self.timeout = timeout
        self._root_help_cache: str | None = None
        self._subcommands_cache: list[str] | None = None
        self._subcommand_help_cache: dict[str, str] = {}

    def _build_env(self) -> dict[str, str]:
        env = os.environ.copy()
        existing = env.get("PYTHONPATH", "")
        repo_str = str(self.repo_root)
        if existing:
            parts = existing.split(os.pathsep)
            if repo_str not in parts:
                env["PYTHONPATH"] = f"{repo_str}{os.pathsep}{existing}"
        else:
            env["PYTHONPATH"] = repo_str
        return env

    def run(
        self,
        args: list[str],
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, "-m", "invention_lab.cli", *args]
        return subprocess.run(
            cmd,
            cwd=str(self.repo_root),
            env=self._build_env(),
            capture_output=True,
            text=True,
            timeout=timeout or self.timeout,
        )

    def discover_subcommands(self) -> list[str]:
        if self._subcommands_cache is not None:
            return list(self._subcommands_cache)
        proc = self.run(["--help"], timeout=15.0)
        if proc.returncode == 0:
            self._root_help_cache = proc.stdout + "\n" + proc.stderr
            self._subcommands_cache = _extract_subcommands(self._root_help_cache)
        else:
            self._root_help_cache = ""
            self._subcommands_cache = []
        return list(self._subcommands_cache)

    def get_subcommand_help(self, subcommand: str) -> str:
        if subcommand not in self._subcommand_help_cache:
            proc = self.run([subcommand, "--help"], timeout=15.0)
            self._subcommand_help_cache[subcommand] = (
                (proc.stdout + "\n" + proc.stderr) if proc.returncode == 0 else ""
            )
        return self._subcommand_help_cache[subcommand]

    def _resolve_subcommand(self, candidates: tuple[str, ...]) -> str:
        discovered = self.discover_subcommands()
        lower_map = {cmd.lower(): cmd for cmd in discovered}
        for cand in candidates:
            if cand.lower() in lower_map:
                return lower_map[cand.lower()]
        for cand in candidates:
            norm = cand.lower().replace("-", "_")
            for cmd in discovered:
                if cmd.lower().replace("-", "_") == norm:
                    return cmd
        return candidates[0]

    @staticmethod
    def _pick_flag(flags: set[str], candidates: tuple[str, ...]) -> str | None:
        for cand in candidates:
            if cand in flags:
                return cand
        return None

    @staticmethod
    def _parse_json_output(
        proc: subprocess.CompletedProcess[str],
        out_path: str | os.PathLike[str] | None = None,
    ) -> Any:
        if proc.returncode != 0:
            return None
        if out_path is not None:
            p = Path(out_path)
            if p.is_file():
                try:
                    return load_strict_json(p)
                except (json.JSONDecodeError, ValueError, AssertionError):
                    return None
        text = proc.stdout.strip()
        if not text:
            return None
        try:
            return loads_strict_json(text)
        except (json.JSONDecodeError, ValueError, AssertionError):
            return None

    def validate(
        self,
        kind: str,
        file_path: str | os.PathLike[str],
    ) -> subprocess.CompletedProcess[str]:
        subcmd = self._resolve_subcommand(("validate", "check", "verify"))
        help_text = self.get_subcommand_help(subcmd)
        flags = _extract_flags(help_text)
        args: list[str] = [subcmd]

        kind_flag = self._pick_flag(flags, ("--kind", "--type", "--schema", "-k", "-t"))
        file_flag = self._pick_flag(flags, ("--file", "--input", "--path", "-f", "-i"))

        if kind_flag:
            args.extend([kind_flag, kind])
        else:
            pos = _extract_usage_positionals(help_text, subcmd=subcmd)
            if len(pos) >= 2:
                args.append(kind)

        if file_flag:
            args.extend([file_flag, str(file_path)])
        else:
            args.append(str(file_path))

        return self.run(args)

    def _append_env_flags(
        self,
        args: list[str],
        flags: set[str],
        profile: str | None,
        preset: str | None,
        env_path: str | os.PathLike[str] | None,
    ) -> None:
        if env_path is not None:
            env_flag = self._pick_flag(
                flags,
                ("--env-file", "--environment-file", "--env-path", "--env", "--environment", "-e"),
            )
            if env_flag:
                args.extend([env_flag, str(env_path)])
        if profile is not None:
            prof_flag = self._pick_flag(
                flags,
                ("--profile", "--profile-id", "--env", "--environment", "-p"),
            )
            if prof_flag and (env_path is None or prof_flag not in ("--env", "--environment")):
                args.extend([prof_flag, profile])
        if preset is not None:
            preset_flag = self._pick_flag(
                flags,
                ("--preset", "--body-preset", "--variant", "--sub-preset"),
            )
            if preset_flag:
                args.extend([preset_flag, preset])

    def evaluate(
        self,
        genome_path: str | os.PathLike[str],
        profile: str | None = None,
        preset: str | None = None,
        env_path: str | os.PathLike[str] | None = None,
        out_path: str | os.PathLike[str] | None = None,
    ) -> tuple[subprocess.CompletedProcess[str], dict[str, Any] | None]:
        subcmd = self._resolve_subcommand(("evaluate", "eval", "assess"))
        help_text = self.get_subcommand_help(subcmd)
        flags = _extract_flags(help_text)
        args: list[str] = [subcmd]

        genome_flag = self._pick_flag(flags, ("--genome", "--input", "-g", "-i"))
        if genome_flag:
            args.extend([genome_flag, str(genome_path)])
        else:
            args.append(str(genome_path))

        self._append_env_flags(args, flags, profile, preset, env_path)

        if out_path is not None:
            out_flag = self._pick_flag(flags, ("--out", "--output", "-o"))
            if out_flag:
                args.extend([out_flag, str(out_path)])

        proc = self.run(args)
        parsed = self._parse_json_output(proc, out_path=out_path)
        return proc, parsed if isinstance(parsed, dict) else None

    def evolve(
        self,
        profile: str | None = None,
        preset: str | None = None,
        env_path: str | os.PathLike[str] | None = None,
        population: int = 24,
        generations: int = 8,
        seed: int = 42,
        out_path: str | os.PathLike[str] | None = None,
    ) -> tuple[subprocess.CompletedProcess[str], dict[str, Any] | None]:
        subcmd = self._resolve_subcommand(("evolve", "optimize", "run", "nsga2"))
        help_text = self.get_subcommand_help(subcmd)
        flags = _extract_flags(help_text)
        args: list[str] = [subcmd]

        self._append_env_flags(args, flags, profile, preset, env_path)

        pop_flag = self._pick_flag(flags, ("--population", "--pop", "--pop-size"))
        if pop_flag:
            args.extend([pop_flag, str(population)])

        gen_flag = self._pick_flag(flags, ("--generations", "--gen", "--gens"))
        if gen_flag:
            args.extend([gen_flag, str(generations)])

        seed_flag = self._pick_flag(flags, ("--seed", "-s"))
        if seed_flag:
            args.extend([seed_flag, str(seed)])

        if out_path is not None:
            out_flag = self._pick_flag(flags, ("--out", "--output", "-o"))
            if out_flag:
                args.extend([out_flag, str(out_path)])

        proc = self.run(args)
        parsed = self._parse_json_output(proc, out_path=out_path)
        return proc, parsed if isinstance(parsed, dict) else None

    def export_fieldcraft(
        self,
        genome_path: str | os.PathLike[str],
        profile: str | None = None,
        preset: str | None = None,
        env_path: str | os.PathLike[str] | None = None,
        out_path: str | os.PathLike[str] | None = None,
    ) -> tuple[subprocess.CompletedProcess[str], list[dict[str, Any]] | None]:
        subcmd = self._resolve_subcommand(
            ("export-fieldcraft", "fieldcraft", "export_fieldcraft", "export")
        )
        help_text = self.get_subcommand_help(subcmd)
        flags = _extract_flags(help_text)
        args: list[str] = [subcmd]

        genome_flag = self._pick_flag(flags, ("--genome", "--input", "-g", "-i"))
        if genome_flag:
            args.extend([genome_flag, str(genome_path)])
        else:
            args.append(str(genome_path))

        self._append_env_flags(args, flags, profile, preset, env_path)

        if out_path is not None:
            out_flag = self._pick_flag(flags, ("--out", "--output", "-o"))
            if out_flag:
                args.extend([out_flag, str(out_path)])

        proc = self.run(args)
        parsed = self._parse_json_output(proc, out_path=out_path)
        return proc, parsed if isinstance(parsed, list) else None

    def profiles(self) -> dict[str, dict[str, Any]]:
        """List/load environment profiles via CLI or `invention_lab/environments/*.json`."""
        discovered = self.discover_subcommands()
        for cand in ("profiles", "environments", "envs", "list-profiles", "list_profiles"):
            if cand in discovered:
                help_text = self.get_subcommand_help(cand)
                flags = _extract_flags(help_text)
                args = [cand]
                json_flag = self._pick_flag(flags, ("--json",))
                if json_flag:
                    args.append(json_flag)
                proc = self.run(args, timeout=15.0)
                if proc.returncode == 0 and proc.stdout.strip():
                    try:
                        parsed = loads_strict_json(proc.stdout.strip())
                        if isinstance(parsed, dict) and all(
                            isinstance(v, dict) and "regime" in v for v in parsed.values()
                        ):
                            return parsed
                        if isinstance(parsed, list) and all(
                            isinstance(v, dict) and "profile_id" in v for v in parsed
                        ):
                            return {item["profile_id"]: item for item in parsed}
                    except (json.JSONDecodeError, ValueError, AssertionError):
                        pass

        env_dir = INVENTION_LAB_DIR / "environments"
        if not env_dir.is_dir():
            raise FileNotFoundError(f"Environments directory not found: {env_dir}")
        loaded: dict[str, dict[str, Any]] = {}
        for path in sorted(env_dir.glob("*.json")):
            data = load_strict_json(path)
            if isinstance(data, dict) and "profile_id" in data:
                loaded[data["profile_id"]] = data
        if not loaded:
            raise FileNotFoundError(f"No environment JSON files found under: {env_dir}")
        return loaded

    def run_generate_archive(
        self,
        out_dir: str | os.PathLike[str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Run `scripts/generate_lab_archive.py`, routing to `out_dir` if supported."""
        script_path = SCRIPTS_DIR / "generate_lab_archive.py"
        if not script_path.is_file():
            raise FileNotFoundError(f"Archive generator script not found: {script_path}")

        help_proc = subprocess.run(
            [sys.executable, str(script_path), "--help"],
            cwd=str(self.repo_root),
            env=self._build_env(),
            capture_output=True,
            text=True,
            timeout=15.0,
        )
        help_text = (help_proc.stdout + "\n" + help_proc.stderr) if help_proc.returncode == 0 else ""
        flags = _extract_flags(help_text)

        args: list[str] = []
        if out_dir is not None:
            out_flag = self._pick_flag(
                flags,
                ("--out-dir", "--output-dir", "--data-dir", "--out", "--output", "-o"),
            )
            if not out_flag:
                raise RuntimeError(
                    "scripts/generate_lab_archive.py does not expose an output-dir flag in --help"
                )
            args.extend([out_flag, str(out_dir)])

        return subprocess.run(
            [sys.executable, str(script_path), *args],
            cwd=str(self.repo_root),
            env=self._build_env(),
            capture_output=True,
            text=True,
            timeout=max(self.timeout, 120.0),
        )


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def assert_valid_fitness_contract(
    fitness: dict[str, Any],
    expected_profile_id: str | None = None,
    require_pareto: bool = False,
    require_descriptors: bool = False,
) -> None:
    """Verify full structural, numeric, gate, and objective contract on a fitness dict."""
    if not isinstance(fitness, dict):
        raise AssertionError(f"Fitness payload must be dict, got {type(fitness).__name__}")

    assert_all_finite(fitness)

    if fitness.get("schema_version") != "1.0.0":
        raise AssertionError(f"Unexpected schema_version: {fitness.get('schema_version')!r}")

    if expected_profile_id is not None and fitness.get("profile_id") != expected_profile_id:
        raise AssertionError(
            f"Expected profile_id={expected_profile_id!r}, got {fitness.get('profile_id')!r}"
        )

    qualified = fitness.get("qualified")
    if not isinstance(qualified, bool):
        raise AssertionError(f"'qualified' must be bool, got {qualified!r}")

    reasons = fitness.get("disqualification_reasons")
    if not isinstance(reasons, list) or not all(isinstance(r, str) and r.strip() for r in reasons):
        raise AssertionError(f"'disqualification_reasons' must be list[non-empty str], got {reasons!r}")

    gates = fitness.get("gates")
    if not isinstance(gates, dict):
        raise AssertionError("'gates' must be a dict")

    all_gates_passed = True
    for gate_name in REQUIRED_GATES:
        gate = gates.get(gate_name)
        if not isinstance(gate, dict):
            raise AssertionError(f"Missing required gate: {gate_name}")
        passed = gate.get("passed")
        if not isinstance(passed, bool):
            raise AssertionError(f"Gate {gate_name}.passed must be bool, got {passed!r}")
        if not passed:
            all_gates_passed = False
        metric = gate.get("metric")
        if not _is_number(metric):
            raise AssertionError(f"Gate {gate_name}.metric must be numeric, got {metric!r}")
        limit = gate.get("limit")
        valid_limit = _is_number(limit) or (
            isinstance(limit, list) and len(limit) == 2 and all(_is_number(x) for x in limit)
        )
        if not valid_limit:
            raise AssertionError(f"Gate {gate_name}.limit invalid: {limit!r}")
        if not isinstance(gate.get("unit"), str) or not gate["unit"]:
            raise AssertionError(f"Gate {gate_name}.unit must be non-empty str")
        margin = gate.get("margin")
        if not _is_number(margin):
            raise AssertionError(f"Gate {gate_name}.margin must be numeric")
        if not isinstance(gate.get("detail"), str) or not gate["detail"]:
            raise AssertionError(f"Gate {gate_name}.detail must be non-empty str")

        if passed:
            if margin < 0:
                raise AssertionError(
                    f"Gate {gate_name} has passed=True but negative margin={margin}"
                )
            if gate_name in ("structural_stress", "dust_grime_abrasion"):
                if not _is_number(limit):
                    raise AssertionError(
                        f"Gate {gate_name}.limit must be scalar number, got {limit!r}"
                    )
                if metric < limit:
                    raise AssertionError(
                        f"Gate {gate_name} has passed=True but metric={metric} < limit={limit}"
                    )
            elif gate_name == "radiation_shielding":
                if not _is_number(limit):
                    raise AssertionError(
                        f"Gate {gate_name}.limit must be scalar number, got {limit!r}"
                    )
                if metric > limit:
                    raise AssertionError(
                        f"Gate {gate_name} has passed=True but metric={metric} > limit={limit}"
                    )
            elif gate_name == "thermal_envelope":
                if not (isinstance(limit, list) and len(limit) == 2):
                    raise AssertionError(
                        f"Gate {gate_name}.limit must be [min, max], got {limit!r}"
                    )
                if not (limit[0] <= metric <= limit[1]):
                    raise AssertionError(
                        f"Gate {gate_name} has passed=True but metric={metric} outside limit={limit!r}"
                    )
        else:
            if margin > 0:
                raise AssertionError(
                    f"Gate {gate_name} has passed=False but positive margin={margin}"
                )

    if qualified and not all_gates_passed:
        raise AssertionError("qualified=True despite one or more failing gates")
    if not qualified and all_gates_passed:
        raise AssertionError("qualified=False despite all 4 gates passing")
    if not qualified and len(reasons) == 0:
        raise AssertionError("qualified=False requires non-empty disqualification_reasons")
    if qualified and len(reasons) != 0:
        raise AssertionError(f"qualified=True should have empty disqualification_reasons, got {reasons!r}")

    objectives = fitness.get("objectives")
    if not isinstance(objectives, dict):
        raise AssertionError("'objectives' must be a dict")
    for obj_name in REQUIRED_OBJECTIVES:
        if not isinstance(objectives.get(obj_name), dict):
            raise AssertionError(f"Missing required objective: {obj_name}")

    mass_obj = objectives["mass_embodied_energy"]
    if mass_obj.get("direction") != "minimize":
        raise AssertionError("mass_embodied_energy.direction must be 'minimize'")
    for key in ("mass_kg", "embodied_energy_mj", "score"):
        if not _is_number(mass_obj.get(key)) or mass_obj[key] < 0:
            raise AssertionError(f"mass_embodied_energy.{key} invalid: {mass_obj.get(key)!r}")

    fab_obj = objectives["fabrication_time_hr"]
    if fab_obj.get("direction") != "minimize" or fab_obj.get("unit") != "hr":
        raise AssertionError(f"fabrication_time_hr metadata invalid: {fab_obj!r}")
    if not _is_number(fab_obj.get("value")) or fab_obj["value"] < 0:
        raise AssertionError(f"fabrication_time_hr.value invalid: {fab_obj.get('value')!r}")

    dur_obj = objectives["durability_mtbf_hr"]
    if dur_obj.get("direction") != "maximize" or dur_obj.get("unit") != "hr":
        raise AssertionError(f"durability_mtbf_hr metadata invalid: {dur_obj!r}")
    if not _is_number(dur_obj.get("value")) or dur_obj["value"] < 0:
        raise AssertionError(f"durability_mtbf_hr.value invalid: {dur_obj.get('value')!r}")

    func_obj = objectives["functional_output"]
    if func_obj.get("direction") != "maximize" or not isinstance(func_obj.get("unit"), str) or not func_obj["unit"]:
        raise AssertionError(f"functional_output metadata invalid: {func_obj!r}")
    if not _is_number(func_obj.get("score")) or func_obj["score"] < 0:
        raise AssertionError(f"functional_output.score invalid: {func_obj.get('score')!r}")

    pareto = fitness.get("pareto")
    if pareto is None:
        if require_pareto:
            raise AssertionError("Missing required 'pareto' block")
    else:
        if not isinstance(pareto, dict):
            raise AssertionError("'pareto' must be a dict")
        rank = pareto.get("rank")
        if not isinstance(rank, int) or isinstance(rank, bool) or rank < 1:
            raise AssertionError(f"pareto.rank must be int >= 1, got {rank!r}")
        cd = pareto.get("crowding_distance")
        if not _is_number(cd) or cd < 0:
            raise AssertionError(f"pareto.crowding_distance must be finite >= 0, got {cd!r}")

    descriptors = fitness.get("descriptors")
    if descriptors is None:
        if require_descriptors:
            raise AssertionError("Missing required 'descriptors' block")
    else:
        if not isinstance(descriptors, dict) or not descriptors:
            raise AssertionError("'descriptors' must be a non-empty dict")
        for k, v in descriptors.items():
            if not isinstance(k, str) or not _is_number(v):
                raise AssertionError(f"Descriptor {k!r} must map to finite number, got {v!r}")

    if (SCHEMAS_DIR / "fitness.schema.json").is_file():
        validate_with_schema(fitness, "fitness.schema.json")


def _extract_fitness(item: dict[str, Any]) -> dict[str, Any]:
    if "fitness" in item and isinstance(item["fitness"], dict):
        return item["fitness"]
    return item


def _objective_min_vector(fitness: dict[str, Any]) -> tuple[float, float, float, float]:
    objs = fitness["objectives"]
    return (
        float(objs["mass_embodied_energy"]["score"]),
        float(objs["fabrication_time_hr"]["value"]),
        -float(objs["durability_mtbf_hr"]["value"]),
        -float(objs["functional_output"]["score"]),
    )


def assert_pareto_nondominated(items: list[dict[str, Any]]) -> None:
    """Verify no rank-1 item strictly dominates another rank-1 item across all 4 objectives."""
    if not items:
        raise AssertionError("assert_pareto_nondominated received an empty list")

    fitnesses = [_extract_fitness(item) for item in items]
    has_pareto = any("pareto" in f for f in fitnesses)
    if has_pareto:
        rank1 = [f for f in fitnesses if f.get("pareto", {}).get("rank") == 1]
    else:
        rank1 = fitnesses

    if not rank1:
        raise AssertionError("No rank-1 items found in Pareto front")

    vectors = [(_objective_min_vector(f), f.get("genome_id", f"idx-{i}")) for i, f in enumerate(rank1)]
    for i, (vec_a, id_a) in enumerate(vectors):
        for j, (vec_b, id_b) in enumerate(vectors):
            if i == j:
                continue
            if all(a <= b for a, b in zip(vec_a, vec_b)) and any(a < b for a, b in zip(vec_a, vec_b)):
                raise AssertionError(
                    f"Rank-1 Pareto violation: {id_a} {vec_a} strictly dominates {id_b} {vec_b}"
                )

    if has_pareto:
        higher_qualified = [
            f
            for f in fitnesses
            if isinstance(f.get("pareto"), dict)
            and isinstance(f["pareto"].get("rank"), int)
            and not isinstance(f["pareto"].get("rank"), bool)
            and f["pareto"]["rank"] > 1
            and f.get("qualified", True) is True
        ]
        if higher_qualified:
            hq_vectors = [
                (_objective_min_vector(f), f.get("genome_id", f"idx-{i}"), f["pareto"]["rank"])
                for i, f in enumerate(higher_qualified)
            ]
            for vec_h, id_h, rank_h in hq_vectors:
                for vec_1, id_1 in vectors:
                    if all(a <= b for a, b in zip(vec_h, vec_1)) and any(
                        a < b for a, b in zip(vec_h, vec_1)
                    ):
                        raise AssertionError(
                            f"Crossed Pareto rank violation: qualified rank-{rank_h} item "
                            f"{id_h} {vec_h} strictly dominates rank-1 item {id_1} {vec_1}"
                        )


def assert_deb_constraint_domination(candidates: list[dict[str, Any]]) -> None:
    """Verify every qualified candidate has strictly lower pareto.rank than any disqualified candidate."""
    if not candidates:
        raise AssertionError("assert_deb_constraint_domination received an empty list")

    qualified_ranks: list[int] = []
    disqualified_ranks: list[int] = []
    for idx, item in enumerate(candidates):
        fit = _extract_fitness(item)
        if "pareto" not in fit or "rank" not in fit["pareto"]:
            raise AssertionError(f"Candidate {idx} missing pareto.rank")
        rank = fit["pareto"]["rank"]
        if fit["qualified"]:
            qualified_ranks.append(rank)
        else:
            disqualified_ranks.append(rank)

    if qualified_ranks and disqualified_ranks:
        max_q = max(qualified_ranks)
        min_d = min(disqualified_ranks)
        if not (max_q < min_d):
            raise AssertionError(
                f"Deb constraint-domination violated: max qualified rank ({max_q}) >= "
                f"min disqualified rank ({min_d})"
            )


def assert_zero_insect_farming(data: Any) -> None:
    """Verify serialized text contains zero insect-farming terminology."""
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    match = _FORBIDDEN_INSECT_RE.search(text)
    if match:
        raise AssertionError(
            f"Forbidden insect-farming term {match.group(0)!r} found in output"
        )


def assert_fitness_parity(
    js_fitness: dict[str, Any],
    py_fitness: dict[str, Any],
    rel_tol: float = 1e-4,
    abs_tol: float = 1e-6,
) -> None:
    """Verify JS and Python fitness evaluations agree on gates and all 4 objectives."""
    assert_all_finite(js_fitness)
    assert_all_finite(py_fitness)

    if js_fitness.get("qualified") != py_fitness.get("qualified"):
        raise AssertionError(
            f"Parity mismatch on qualified: JS={js_fitness.get('qualified')} vs PY={py_fitness.get('qualified')}"
        )

    for gate_name in REQUIRED_GATES:
        jg = js_fitness["gates"][gate_name]
        pg = py_fitness["gates"][gate_name]
        if jg["passed"] != pg["passed"]:
            raise AssertionError(
                f"Parity mismatch on gate {gate_name}.passed: JS={jg['passed']} vs PY={pg['passed']}"
            )
        if not math.isclose(jg["metric"], pg["metric"], rel_tol=rel_tol, abs_tol=abs_tol):
            raise AssertionError(
                f"Parity mismatch on gate {gate_name}.metric: JS={jg['metric']} vs PY={pg['metric']}"
            )

    jo = js_fitness["objectives"]
    po = py_fitness["objectives"]
    checks = [
        ("mass_embodied_energy.mass_kg", jo["mass_embodied_energy"]["mass_kg"], po["mass_embodied_energy"]["mass_kg"]),
        (
            "mass_embodied_energy.embodied_energy_mj",
            jo["mass_embodied_energy"]["embodied_energy_mj"],
            po["mass_embodied_energy"]["embodied_energy_mj"],
        ),
        ("mass_embodied_energy.score", jo["mass_embodied_energy"]["score"], po["mass_embodied_energy"]["score"]),
        ("fabrication_time_hr.value", jo["fabrication_time_hr"]["value"], po["fabrication_time_hr"]["value"]),
        ("durability_mtbf_hr.value", jo["durability_mtbf_hr"]["value"], po["durability_mtbf_hr"]["value"]),
        ("functional_output.score", jo["functional_output"]["score"], po["functional_output"]["score"]),
    ]
    for label, jv, pv in checks:
        if not math.isclose(jv, pv, rel_tol=rel_tol, abs_tol=abs_tol):
            raise AssertionError(f"Parity mismatch on {label}: JS={jv} vs PY={pv}")

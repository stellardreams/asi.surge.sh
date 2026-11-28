"""Command-line interface for the General Invention Lab (Phase 1).

Usage examples::

    python3 -m invention_lab.cli validate --kind genome --file genome.json
    python3 -m invention_lab.cli evaluate --genome genome.json --profile arctic_permafrost --out fitness.json
    python3 -m invention_lab.cli evaluate --genome genome.json --profile lunar_martian --preset martian_0.38g
    python3 -m invention_lab.cli evolve --profile equatorial_arid --population 24 --generations 8 --seed 42 --out archive.json
    python3 -m invention_lab.cli export-fieldcraft --genome genome.json --profile arctic_permafrost --out job.json
    python3 -m invention_lab.cli profiles --json

Exit codes: 0 success, 1 contract/validation failure, 2 usage error (argparse).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from invention_lab.contracts import (
    ContractValidationError,
    load_json_strict,
    validate_archive,
    validate_environment,
    validate_fitness,
    validate_genome,
)
from invention_lab.environments import list_environments, load_environment
from invention_lab.evolution import build_archive
from invention_lab.fieldcraft_adapter import FieldCraftAdapter
from invention_lab.physics import AnalyticalPhysicsEvaluator
from invention_lab.plugins import UnknownPluginError, get_plugin

_VALIDATORS = {
    "genome": validate_genome,
    "environment": validate_environment,
    "fitness": validate_fitness,
    "archive": validate_archive,
}


def _emit(payload: Any, out: str | None) -> None:
    text = json.dumps(payload, indent=2, allow_nan=False)
    if out:
        out_path = Path(out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    sys.stdout.write(text + "\n")


def _resolve_environment(args: argparse.Namespace) -> dict[str, Any]:
    """Resolve the runtime environment from --env-file or --profile/--preset."""
    env_file = getattr(args, "env_file", None)
    preset = getattr(args, "preset", None)
    if env_file:
        raw = load_json_strict(env_file, schema_name="environment")
        validate_environment(raw)
        runtime = dict(raw)
        variants = runtime.pop("variants", None)
        if preset is not None:
            if not isinstance(variants, dict) or preset not in variants:
                raise ValueError(f"Unknown preset '{preset}' in environment file {env_file}")
            for key in ("name", "body_preset", "description", "regime", "survival_thresholds"):
                if key in variants[preset]:
                    runtime[key] = variants[preset][key]
        validate_environment(runtime)
        return runtime
    profile = getattr(args, "profile", None) or "arctic_permafrost"
    return load_environment(profile, variant=preset)


def _load_genome(path: str) -> dict[str, Any]:
    genome = load_json_strict(path, schema_name="genome")
    validate_genome(genome)
    return genome


def cmd_validate(args: argparse.Namespace) -> int:
    validator = _VALIDATORS[args.kind]
    payload = load_json_strict(args.file, schema_name=args.kind)
    validator(payload)
    if args.kind == "genome":
        # Plugin-level validation (parameter ranges, material catalogs, policy invariants).
        get_plugin(payload["invention_id"]).validate_genome(payload)
    sys.stdout.write(f"OK: {args.file} is a valid {args.kind}.json\n")
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    genome = _load_genome(args.genome)
    env = _resolve_environment(args)
    plugin = get_plugin(genome["invention_id"])
    fitness = AnalyticalPhysicsEvaluator().evaluate(genome, env, plugin)
    _emit(fitness, args.out)
    return 0


def cmd_evolve(args: argparse.Namespace) -> int:
    env = _resolve_environment(args)
    plugin = get_plugin(args.invention)
    key = str(env.get("body_preset") if args.preset else env["profile_id"])
    if args.env_file and not args.profile and not args.preset:
        key = str(env["profile_id"])
    archive = build_archive(
        plugin,
        [(key, env)],
        population_size=args.population,
        generations=args.generations,
        seed=args.seed,
        generated_at=args.generated_at,
    )
    _emit(archive, args.out)
    return 0


def cmd_export_fieldcraft(args: argparse.Namespace) -> int:
    genome = _load_genome(args.genome)
    env = _resolve_environment(args)
    plugin = get_plugin(genome["invention_id"])
    commands = FieldCraftAdapter().build_fieldcraft_job(genome, env, plugin)
    _emit(commands, args.out)
    return 0


def cmd_profiles(args: argparse.Namespace) -> int:
    from invention_lab.environments import get_environment_path

    profiles = {
        pid: load_json_strict(get_environment_path(pid), schema_name="environment")
        for pid in list_environments()
    }
    if args.json:
        sys.stdout.write(json.dumps(profiles, indent=2, allow_nan=False) + "\n")
    else:
        for pid, env in profiles.items():
            variants = ", ".join(sorted((env.get("variants") or {}).keys()))
            suffix = f" (variants: {variants})" if variants else ""
            sys.stdout.write(f"{pid}: {env['name']}{suffix}\n")
    return 0


def _add_env_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--profile", choices=list_environments(include_variants=True), help="environment profile id")
    p.add_argument("--preset", help="body preset / variant (e.g. lunar_0.16g, martian_0.38g)")
    p.add_argument("--env-file", help="path to a custom environment.json (overrides --profile)")


def _positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be >= 1, got {value}")
    return value


def _non_negative_int(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError(f"must be >= 0, got {value}")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m invention_lab.cli",
        description="General Invention Lab Phase 1: contract validation, analytical evaluation, NSGA-II/MAP-Elites evolution.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="validate a genome/environment/fitness/archive JSON file")
    p_val.add_argument("--kind", required=True, choices=sorted(_VALIDATORS))
    p_val.add_argument("--file", required=True)
    p_val.set_defaults(func=cmd_validate)

    p_eval = sub.add_parser("evaluate", help="evaluate a genome.json and emit fitness.json")
    p_eval.add_argument("--genome", required=True)
    _add_env_args(p_eval)
    p_eval.add_argument("--out")
    p_eval.set_defaults(func=cmd_evaluate)

    p_evo = sub.add_parser("evolve", help="run constrained NSGA-II + MAP-Elites and emit archive.json")
    _add_env_args(p_evo)
    p_evo.add_argument("--invention", default="manna-vault-119")
    p_evo.add_argument("--population", type=_positive_int, default=24)
    p_evo.add_argument("--generations", type=_non_negative_int, default=8)
    p_evo.add_argument("--seed", type=int, default=42)
    p_evo.add_argument("--generated-at", default="1970-01-01T00:00:00Z",
                       help="archive timestamp (fixed default keeps seeded runs byte-reproducible)")
    p_evo.add_argument("--out")
    p_evo.set_defaults(func=cmd_evolve)

    p_fc = sub.add_parser("export-fieldcraft", help="emit a declarative fieldcraft-cli job for a genome")
    p_fc.add_argument("--genome", required=True)
    _add_env_args(p_fc)
    p_fc.add_argument("--out")
    p_fc.set_defaults(func=cmd_export_fieldcraft)

    p_prof = sub.add_parser("profiles", help="list the swappable environment profiles")
    p_prof.add_argument("--json", action="store_true")
    p_prof.set_defaults(func=cmd_profiles)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (ContractValidationError, UnknownPluginError, ValueError, KeyError, FileNotFoundError, OSError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

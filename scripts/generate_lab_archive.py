#!/usr/bin/env python3
"""Regenerate the static General Invention Lab playground data (`lab/data/`).

Writes:
  - environments.json        : bundle of all swappable environment profiles (with variants)
  - manna_vault_archive.json : pre-computed NSGA-II / MAP-Elites archive covering
                               arctic_permafrost, equatorial_arid, lunar_0.16g and martian_0.38g

The archive is deterministic for a given --seed / --population / --generations /
--generated-at, so regenerating with defaults reproduces the committed file.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from invention_lab.contracts import load_json_strict, validate_archive  # noqa: E402
from invention_lab.environments import get_environment_path, list_environments, load_environment  # noqa: E402
from invention_lab.evolution import build_archive  # noqa: E402
from invention_lab.plugins import get_plugin  # noqa: E402

ARCHIVE_TARGETS: tuple[tuple[str, str, str | None], ...] = (
    ("arctic_permafrost", "arctic_permafrost", None),
    ("equatorial_arid", "equatorial_arid", None),
    ("lunar_0.16g", "lunar_martian", "lunar_0.16g"),
    ("martian_0.38g", "lunar_martian", "martian_0.38g"),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", default=str(REPO_ROOT / "lab" / "data"))
    parser.add_argument("--population", type=int, default=24)
    parser.add_argument("--generations", type=int, default=10)
    parser.add_argument("--seed", type=int, default=119)
    parser.add_argument("--generated-at", default="2026-11-28T00:00:00Z")
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    bundle = {
        "schema_version": "1.0.0",
        "profiles": {
            pid: load_json_strict(get_environment_path(pid), schema_name="environment")
            for pid in list_environments()
        },
    }
    (out_dir / "environments.json").write_text(
        json.dumps(bundle, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )

    targets = [(key, load_environment(pid, variant=preset)) for key, pid, preset in ARCHIVE_TARGETS]
    archive = build_archive(
        get_plugin("manna-vault-119"),
        targets,
        population_size=args.population,
        generations=args.generations,
        seed=args.seed,
        generated_at=args.generated_at,
    )
    validate_archive(archive)
    (out_dir / "manna_vault_archive.json").write_text(
        json.dumps(archive, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8"
    )

    strider_archive = build_archive(
        get_plugin("strider-m-100"),
        targets,
        population_size=args.population,
        generations=args.generations,
        seed=args.seed,
        generated_at=args.generated_at,
    )
    validate_archive(strider_archive)
    (out_dir / "strider_m_archive.json").write_text(
        json.dumps(strider_archive, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8"
    )

    for key, bucket in archive["profiles"].items():
        stats = bucket["stats"]
        print(
            f"{key}: evaluated={stats['total_evaluated']} qualified={stats['qualified_count']} "
            f"pareto={stats['pareto_count']} coverage={stats['map_elites_coverage']}"
        )
    print(
        f"wrote {out_dir / 'environments.json'}, {out_dir / 'manna_vault_archive.json'}, "
        f"and {out_dir / 'strider_m_archive.json'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

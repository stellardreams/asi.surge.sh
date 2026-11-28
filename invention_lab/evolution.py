"""Pure-Python 3 stdlib Constrained NSGA-II + MAP-Elites Evolution Engine.

Implements:
- Deb constraint-domination (feasible dominates infeasible; lower normalized
  constraint violation wins among infeasible candidates)
- Fast non-dominated sorting across the 4 General Invention Lab objectives
- Finite-clamped crowding distance (`CROWDING_DISTANCE_SENTINEL = 1e9`)
- Binary tournament selection, SBX/blend crossover, clamped Gaussian mutation
- MAP-Elites behavioral diversity grid archive
"""

from __future__ import annotations

import copy
import math
import random
import re
from datetime import datetime, timezone
from typing import Any

from invention_lab.contracts import (
    GATE_NAMES,
    SCHEMA_VERSION,
    validate_archive,
    validate_environment,
)
from invention_lab.physics import AnalyticalPhysicsEvaluator, PhysicsEvaluator
from invention_lab.plugins.base import InventionPlugin, MapElitesAxisSpec, ParameterSpec

CROWDING_DISTANCE_SENTINEL = 1e9


def objective_vector(fitness: dict[str, Any]) -> tuple[float, float, float, float]:
    """Return the 4-objective minimization vector for NSGA-II sorting.

    Objectives:
    1. minimize `mass_embodied_energy.score`
    2. minimize `fabrication_time_hr.value`
    3. maximize `durability_mtbf_hr.value` -> minimize `-value`
    4. maximize `functional_output.score` -> minimize `-score`
    """
    objs = fitness["objectives"]
    return (
        float(objs["mass_embodied_energy"]["score"]),
        float(objs["fabrication_time_hr"]["value"]),
        -float(objs["durability_mtbf_hr"]["value"]),
        -float(objs["functional_output"]["score"]),
    )


def constraint_violation(fitness: dict[str, Any]) -> float:
    """Compute normalized total constraint violation across all 4 hard survival gates.

    Returns `0.0` when `fitness["qualified"]` is `True`.
    """
    if fitness.get("qualified"):
        return 0.0

    gates = fitness["gates"]
    total = 0.0
    for gname in GATE_NAMES:
        gate = gates[gname]
        if gate["passed"]:
            continue
        limit = gate["limit"]
        if isinstance(limit, list) and len(limit) == 2:
            scale = max(0.5 * (float(limit[1]) - float(limit[0])), 1.0)
        else:
            scale = max(abs(float(limit)), 1.0)
        margin = float(gate["margin"])
        total += max(1e-6, -margin / scale)
    return total


def deb_dominates(fit_a: dict[str, Any], fit_b: dict[str, Any]) -> bool:
    """Deb's constrained-domination relation: returns True iff `fit_a` dominates `fit_b`."""
    a_ok = bool(fit_a["qualified"])
    b_ok = bool(fit_b["qualified"])

    if a_ok and not b_ok:
        return True
    if not a_ok and b_ok:
        return False
    if not a_ok and not b_ok:
        return constraint_violation(fit_a) < constraint_violation(fit_b)

    va = objective_vector(fit_a)
    vb = objective_vector(fit_b)
    return all(x <= y for x, y in zip(va, vb)) and any(x < y for x, y in zip(va, vb))


def fast_nondominated_sort(fitnesses: list[dict[str, Any]]) -> list[list[int]]:
    """Standard O(M * N^2) Deb fast non-dominated sort over `fitnesses`."""
    n = len(fitnesses)
    if n == 0:
        return []

    dominates_list: list[list[int]] = [[] for _ in range(n)]
    dom_count: list[int] = [0] * n
    fronts: list[list[int]] = [[]]

    for p in range(n):
        fit_p = fitnesses[p]
        for q in range(p + 1, n):
            fit_q = fitnesses[q]
            if deb_dominates(fit_p, fit_q):
                dominates_list[p].append(q)
                dom_count[q] += 1
            elif deb_dominates(fit_q, fit_p):
                dominates_list[q].append(p)
                dom_count[p] += 1
        if dom_count[p] == 0:
            fronts[0].append(p)

    i = 0
    while i < len(fronts) and fronts[i]:
        next_front: list[int] = []
        for p in fronts[i]:
            for q in dominates_list[p]:
                dom_count[q] -= 1
                if dom_count[q] == 0:
                    next_front.append(q)
        if next_front:
            fronts.append(next_front)
        i += 1

    # Assign initial rank (crowding_distance updated by assign_crowding_distance)
    for rank_idx, front in enumerate(fronts):
        rank_val = int(rank_idx + 1)
        for idx in front:
            fitnesses[idx]["pareto"] = {
                "rank": rank_val,
                "crowding_distance": 0.0,
            }

    return fronts


def assign_crowding_distance(
    fronts: list[list[int]],
    fitnesses: list[dict[str, Any]],
    sentinel: float = CROWDING_DISTANCE_SENTINEL,
) -> None:
    """Compute finite-clamped NSGA-II crowding distance for each Pareto front."""
    finite_cap = float(sentinel)
    for rank_idx, front in enumerate(fronts):
        rank_val = int(rank_idx + 1)
        if not front:
            continue
        if len(front) <= 2:
            for idx in front:
                fitnesses[idx]["pareto"] = {
                    "rank": rank_val,
                    "crowding_distance": finite_cap,
                }
            continue

        distances: dict[int, float] = {idx: 0.0 for idx in front}
        vectors = {idx: objective_vector(fitnesses[idx]) for idx in front}

        for m in range(4):
            sorted_front = sorted(front, key=lambda idx: vectors[idx][m])
            distances[sorted_front[0]] = finite_cap
            distances[sorted_front[-1]] = finite_cap
            v_min = vectors[sorted_front[0]][m]
            v_max = vectors[sorted_front[-1]][m]
            span = v_max - v_min
            if span <= 1e-12:
                continue
            for pos in range(1, len(sorted_front) - 1):
                prev_v = vectors[sorted_front[pos - 1]][m]
                next_v = vectors[sorted_front[pos + 1]][m]
                if distances[sorted_front[pos]] < finite_cap:
                    distances[sorted_front[pos]] += (next_v - prev_v) / span

        for idx in front:
            cd = min(finite_cap, max(0.0, float(distances[idx])))
            fitnesses[idx]["pareto"] = {
                "rank": rank_val,
                "crowding_distance": round(cd, 6),
            }


def _sample_param_value(spec: ParameterSpec, rng: random.Random) -> Any:
    if spec.kind == "bool":
        return bool(rng.random() < 0.75)
    if spec.kind == "int":
        lo = int(spec.low) if spec.low is not None else 0
        hi = int(spec.high) if spec.high is not None else lo
        return int(rng.randint(lo, hi))
    if spec.kind == "float":
        lo = float(spec.low) if spec.low is not None else 0.0
        hi = float(spec.high) if spec.high is not None else lo
        return round(rng.uniform(lo, hi), 6)
    if spec.kind == "choice":
        return rng.choice(spec.choices) if spec.choices else spec.default
    return spec.default


def _perturb_genome(
    base: dict[str, Any],
    plugin: InventionPlugin,
    rng: random.Random,
    *,
    genome_id: str,
    generation: int,
    seed: int,
    origin: str,
    parent_ids: list[str],
    sigma_frac: float = 0.18,
) -> dict[str, Any]:
    child = copy.deepcopy(base)
    specs = {s.name: s for s in plugin.parameter_specs()}
    catalogs = plugin.material_catalogs()

    for pname, spec in specs.items():
        if rng.random() < 0.45:
            if spec.kind == "float":
                lo = float(spec.low)
                hi = float(spec.high)
                cur = float(child["parameters"][pname])
                child["parameters"][pname] = spec.clamp_value(cur + rng.gauss(0.0, sigma_frac * (hi - lo)))
            elif spec.kind == "int":
                lo = int(spec.low)
                hi = int(spec.high)
                cur = int(child["parameters"][pname])
                span = max(1.0, 0.25 * (hi - lo))
                child["parameters"][pname] = int(spec.clamp_value(cur + rng.gauss(0.0, span)))
            elif spec.kind == "bool":
                if rng.random() < 0.2:
                    child["parameters"][pname] = not bool(child["parameters"][pname])
            elif spec.kind == "choice" and spec.choices:
                child["parameters"][pname] = rng.choice(spec.choices)
        else:
            child["parameters"][pname] = spec.clamp_value(child["parameters"][pname])

    for slot, catalog in catalogs.items():
        if rng.random() < 0.30:
            child["materials"][slot] = rng.choice(sorted(catalog.keys()))

    child["genome_id"] = genome_id
    child["metadata"] = {
        "generation": int(generation),
        "seed": int(seed),
        "parent_ids": list(parent_ids),
        "origin": origin,
    }
    return child


def seed_population(
    plugin: InventionPlugin,
    environment: dict[str, Any],
    population_size: int,
    rng: random.Random,
    seed: int,
    *,
    baseline_genomes: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Create a deterministic diverse initial population of size `population_size`."""
    specs = plugin.parameter_specs()
    catalogs = plugin.material_catalogs()
    profile_tag = re.sub(r"[^A-Za-z0-9._-]+", "-", str(environment.get("body_preset") or environment["profile_id"]))

    raw_seeds: list[dict[str, Any]] = []
    if baseline_genomes:
        for idx, g in enumerate(baseline_genomes):
            cloned = copy.deepcopy(g)
            cloned["metadata"]["generation"] = int(0)
            cloned["metadata"]["seed"] = int(seed)
            raw_seeds.append(cloned)

    for g in plugin.seed_genomes(
        profile_id=environment["profile_id"],
        body_preset=environment["body_preset"],
        seed=seed,
    ):
        cloned = copy.deepcopy(g)
        cloned["genome_id"] = f"{cloned['genome_id']}-s{seed}"
        cloned["metadata"]["generation"] = int(0)
        cloned["metadata"]["seed"] = int(seed)
        raw_seeds.append(cloned)

    population: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for g in raw_seeds:
        if len(population) >= population_size:
            break
        if g["genome_id"] in seen_ids:
            continue
        seen_ids.add(g["genome_id"])
        population.append(g)

    idx = 0
    while len(population) < population_size:
        gid = f"{plugin.invention_id}-{profile_tag}-g00-s{seed}-i{idx:03d}"
        idx += 1
        if idx % 2 == 1 and raw_seeds:
            # Feasible-neighborhood exploration around seed configurations
            anchor = raw_seeds[idx % len(raw_seeds)]
            genome = _perturb_genome(
                anchor,
                plugin,
                rng,
                genome_id=gid,
                generation=0,
                seed=seed,
                origin="nsga2",
                parent_ids=[],
                sigma_frac=0.22,
            )
        else:
            # Uniform domain sampling across full parameter & material spaces
            params = {spec.name: _sample_param_value(spec, rng) for spec in specs}
            mats = {slot: rng.choice(sorted(cat.keys())) for slot, cat in catalogs.items()}
            genome = {
                "schema_version": SCHEMA_VERSION,
                "genome_id": gid,
                "invention_id": plugin.invention_id,
                "plugin_version": plugin.plugin_version,
                "parameters": params,
                "materials": mats,
                "metadata": {
                    "generation": int(0),
                    "seed": int(seed),
                    "parent_ids": [],
                    "origin": "nsga2",
                },
            }
        population.append(genome)

    return population


def binary_tournament_select(
    evaluated_pop: list[dict[str, Any]],
    rng: random.Random,
) -> dict[str, Any]:
    """Select one parent genome via crowded binary tournament comparison."""
    if len(evaluated_pop) == 1:
        return evaluated_pop[0]["genome"]
    a, b = rng.sample(evaluated_pop, 2)
    pa = a["fitness"]["pareto"]
    pb = b["fitness"]["pareto"]
    key_a = (int(pa["rank"]), -float(pa["crowding_distance"]))
    key_b = (int(pb["rank"]), -float(pb["crowding_distance"]))
    return a["genome"] if key_a <= key_b else b["genome"]


def crossover_and_mutate(
    parent_a: dict[str, Any],
    parent_b: dict[str, Any],
    plugin: InventionPlugin,
    rng: random.Random,
    *,
    generation: int,
    seed: int,
    index: int,
    profile_tag: str,
) -> dict[str, Any]:
    """Apply blend/SBX + uniform crossover and clamped Gaussian mutation."""
    specs = plugin.parameter_specs()
    catalogs = plugin.material_catalogs()
    do_xover = rng.random() < 0.85

    params: dict[str, Any] = {}
    for spec in specs:
        va = parent_a["parameters"][spec.name]
        vb = parent_b["parameters"][spec.name]

        if do_xover:
            if spec.kind == "float":
                alpha = rng.uniform(-0.15, 1.15)
                val: Any = float(va) + alpha * (float(vb) - float(va))
            elif spec.kind == "int":
                if rng.random() < 0.5:
                    val = int(round(0.5 * (float(va) + float(vb))))
                else:
                    val = int(va if rng.random() < 0.5 else vb)
            else:
                val = va if rng.random() < 0.5 else vb
        else:
            val = va

        # Mutation
        if rng.random() < 0.25:
            if spec.kind == "float":
                lo = float(spec.low)
                hi = float(spec.high)
                val = float(val) + rng.gauss(0.0, 0.14 * (hi - lo))
            elif spec.kind == "int":
                lo = int(spec.low)
                hi = int(spec.high)
                step = max(1.0, 0.20 * (hi - lo))
                val = int(round(float(val) + rng.gauss(0.0, step)))
            elif spec.kind == "bool":
                val = not bool(val)
            elif spec.kind == "choice" and spec.choices:
                val = rng.choice(spec.choices)

        params[spec.name] = spec.clamp_value(val)

    materials: dict[str, str] = {}
    for slot, catalog in catalogs.items():
        mat = parent_a["materials"][slot] if (not do_xover or rng.random() < 0.5) else parent_b["materials"][slot]
        if rng.random() < 0.20:
            mat = rng.choice(sorted(catalog.keys()))
        materials[slot] = mat

    gid = f"{plugin.invention_id}-{profile_tag}-g{generation:02d}-s{seed}-i{index:03d}"
    return {
        "schema_version": SCHEMA_VERSION,
        "genome_id": gid,
        "invention_id": plugin.invention_id,
        "plugin_version": plugin.plugin_version,
        "parameters": params,
        "materials": materials,
        "metadata": {
            "generation": int(generation),
            "seed": int(seed),
            "parent_ids": [parent_a["genome_id"], parent_b["genome_id"]],
            "origin": "nsga2",
        },
    }


def compute_bin_indices(
    descriptors: dict[str, float],
    axes: tuple[MapElitesAxisSpec, ...],
) -> tuple[list[int], str]:
    """Map behavioral descriptors onto discrete MAP-Elites grid bin indices."""
    indices: list[int] = []
    for axis in axes:
        val = float(descriptors.get(axis.name, axis.min_val))
        span = max(1e-12, float(axis.max_val) - float(axis.min_val))
        norm = (val - float(axis.min_val)) / span
        idx = int(min(axis.bins - 1, max(0, math.floor(norm * axis.bins))))
        indices.append(idx)
    cell_id = ":".join(str(b) for b in indices)
    return indices, cell_id


def _elite_better(cand_new: dict[str, Any], cand_old: dict[str, Any]) -> bool:
    """Return True iff `cand_new` should replace `cand_old` in the same MAP-Elites cell."""
    fit_new = cand_new["fitness"]
    fit_old = cand_old["fitness"]
    q_new = bool(fit_new["qualified"])
    q_old = bool(fit_old["qualified"])
    if q_new != q_old:
        return q_new

    if not q_new:
        return constraint_violation(fit_new) < constraint_violation(fit_old)

    r_new = int(fit_new.get("pareto", {}).get("rank", 10**6))
    r_old = int(fit_old.get("pareto", {}).get("rank", 10**6))
    if r_new != r_old:
        return r_new < r_old

    s_new = float(fit_new["objectives"]["functional_output"]["score"])
    s_old = float(fit_old["objectives"]["functional_output"]["score"])
    if abs(s_new - s_old) > 1e-9:
        return s_new > s_old

    return cand_new["genome"]["genome_id"] < cand_old["genome"]["genome_id"]


def build_map_elites_grid(
    candidates: list[dict[str, Any]],
    axes: tuple[MapElitesAxisSpec, ...],
) -> dict[str, Any]:
    """Attach `cell_id` & `bin_indices` to `candidates` and build `MapElitesGrid`."""
    cells: dict[str, dict[str, Any]] = {}
    total_bins = 1
    for axis in axes:
        total_bins *= int(axis.bins)

    for cand in candidates:
        descriptors = cand["fitness"].get("descriptors", {})
        bidx, cell_id = compute_bin_indices(descriptors, axes)
        cand["bin_indices"] = bidx
        cand["cell_id"] = cell_id

        existing = cells.get(cell_id)
        if existing is None or _elite_better(cand, existing):
            cells[cell_id] = copy.deepcopy(cand)

    coverage = min(1.0, len(cells) / float(max(1, total_bins)))
    qd_score = sum(
        float(c["fitness"]["objectives"]["functional_output"]["score"])
        for c in cells.values()
        if c["fitness"]["qualified"]
    )
    return {
        "axes": [axis.to_contract_dict() for axis in axes],
        "cells": cells,
        "coverage": round(coverage, 6),
        "qd_score": round(qd_score, 4),
    }


def _evaluate_batch(
    genomes: list[dict[str, Any]],
    environment: dict[str, Any],
    plugin: InventionPlugin,
    evaluator: PhysicsEvaluator,
) -> list[dict[str, Any]]:
    evaluated: list[dict[str, Any]] = []
    for g in genomes:
        fit = evaluator.evaluate(g, environment, plugin)
        evaluated.append({"genome": g, "fitness": fit})
    return evaluated


def evolve_profile(
    environment: dict[str, Any],
    plugin: InventionPlugin,
    evaluator: PhysicsEvaluator | None = None,
    *,
    population_size: int = 24,
    generations: int = 8,
    seed: int = 42,
    baseline_genomes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run constrained NSGA-II + MAP-Elites optimization for a single environment profile."""
    if population_size < 1:
        raise ValueError(f"population_size must be >= 1, got {population_size}")
    if generations < 0:
        raise ValueError(f"generations must be >= 0, got {generations}")

    validate_environment(environment)
    phys = evaluator or AnalyticalPhysicsEvaluator()
    rng = random.Random(int(seed))
    axes = plugin.descriptor_axes()
    profile_tag = re.sub(
        r"[^A-Za-z0-9._-]+", "-", str(environment.get("body_preset") or environment["profile_id"])
    )

    pop_genomes = seed_population(
        plugin,
        environment,
        population_size=population_size,
        rng=rng,
        seed=int(seed),
        baseline_genomes=baseline_genomes,
    )
    pop = _evaluate_batch(pop_genomes, environment, plugin, phys)
    total_evaluated = len(pop)

    # Track best MAP-Elites cell elites across all generations so diverse niches persist
    elite_pool: dict[str, dict[str, Any]] = {}

    def _update_elites(items: list[dict[str, Any]]) -> None:
        for item in items:
            bidx, cid = compute_bin_indices(item["fitness"].get("descriptors", {}), axes)
            item["bin_indices"] = bidx
            item["cell_id"] = cid
            cur = elite_pool.get(cid)
            if cur is None or _elite_better(item, cur):
                elite_pool[cid] = copy.deepcopy(item)

    fronts = fast_nondominated_sort([c["fitness"] for c in pop])
    assign_crowding_distance(fronts, [c["fitness"] for c in pop])
    _update_elites(pop)

    for gen in range(1, generations + 1):
        offspring_genomes: list[dict[str, Any]] = []
        for idx in range(population_size):
            pa = binary_tournament_select(pop, rng)
            pb = binary_tournament_select(pop, rng)
            child = crossover_and_mutate(
                pa,
                pb,
                plugin,
                rng,
                generation=gen,
                seed=int(seed),
                index=idx,
                profile_tag=profile_tag,
            )
            offspring_genomes.append(child)

        offspring = _evaluate_batch(offspring_genomes, environment, plugin, phys)
        total_evaluated += len(offspring)

        combined = pop + offspring
        combined_fits = [c["fitness"] for c in combined]
        fronts = fast_nondominated_sort(combined_fits)
        assign_crowding_distance(fronts, combined_fits)
        _update_elites(offspring)

        # Select next population of size `population_size`
        next_pop: list[dict[str, Any]] = []
        for front in fronts:
            if len(next_pop) + len(front) <= population_size:
                for idx in front:
                    next_pop.append(combined[idx])
            else:
                needed = population_size - len(next_pop)
                sorted_front = sorted(
                    front,
                    key=lambda idx: -float(combined[idx]["fitness"]["pareto"]["crowding_distance"]),
                )
                for idx in sorted_front[:needed]:
                    next_pop.append(combined[idx])
                break
        pop = next_pop

    # Combine final NSGA-II population with discovered MAP-Elites cell elites (deduplicated)
    merged_by_id: dict[str, dict[str, Any]] = {}
    for item in pop:
        merged_by_id[item["genome"]["genome_id"]] = copy.deepcopy(item)
    for elite in elite_pool.values():
        gid = elite["genome"]["genome_id"]
        if gid not in merged_by_id:
            merged_by_id[gid] = copy.deepcopy(elite)

    final_candidates = list(merged_by_id.values())
    final_fits = [c["fitness"] for c in final_candidates]
    final_fronts = fast_nondominated_sort(final_fits)
    assign_crowding_distance(final_fronts, final_fits)

    # Sort candidates cleanly: rank ascending, then crowding_distance descending, then genome_id
    final_candidates.sort(
        key=lambda c: (
            int(c["fitness"]["pareto"]["rank"]),
            -float(c["fitness"]["pareto"]["crowding_distance"]),
            c["genome"]["genome_id"],
        )
    )

    map_elites = build_map_elites_grid(final_candidates, axes)

    qualified_candidates = [c for c in final_candidates if c["fitness"]["qualified"]]
    pareto_front = [
        copy.deepcopy(c)
        for c in qualified_candidates
        if int(c["fitness"]["pareto"]["rank"]) == 1
    ]

    stats = {
        "total_evaluated": int(total_evaluated),
        "qualified_count": int(len(qualified_candidates)),
        "pareto_count": int(len(pareto_front)),
        "map_elites_coverage": round(float(map_elites["coverage"]), 6),
    }

    return {
        "environment": copy.deepcopy(environment),
        "candidates": final_candidates,
        "pareto_front": pareto_front,
        "map_elites": map_elites,
        "stats": stats,
    }


def build_archive(
    plugin: InventionPlugin,
    profile_targets: list[tuple[str, dict[str, Any]]],
    evaluator: PhysicsEvaluator | None = None,
    *,
    population_size: int = 24,
    generations: int = 8,
    seed: int = 42,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Run evolution across multiple environment targets and return a validated `archive.json`."""
    if not profile_targets:
        raise ValueError("profile_targets must be non-empty")

    phys = evaluator or AnalyticalPhysicsEvaluator()
    timestamp = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    profiles: dict[str, dict[str, Any]] = {}
    all_candidates: list[dict[str, Any]] = []
    all_pareto: list[dict[str, Any]] = []

    for idx, (prof_key, env) in enumerate(profile_targets):
        prof_seed = int(seed) + idx * 17
        prof_archive = evolve_profile(
            env,
            plugin,
            phys,
            population_size=population_size,
            generations=generations,
            seed=prof_seed,
        )
        profiles[prof_key] = prof_archive
        all_candidates.extend(copy.deepcopy(prof_archive["candidates"]))
        all_pareto.extend(copy.deepcopy(prof_archive["pareto_front"]))

    # Aggregate top-level convenience views across all profiles
    top_map_elites = build_map_elites_grid(all_candidates, plugin.descriptor_axes())

    archive = {
        "schema_version": SCHEMA_VERSION,
        "invention_id": plugin.invention_id,
        "plugin_version": plugin.plugin_version,
        "evaluator_backend": phys.backend_id,
        "generated_at": timestamp,
        "profiles": profiles,
        "candidates": all_candidates,
        "pareto_front": all_pareto,
        "map_elites": top_map_elites,
        "metadata": {
            "seed": int(seed),
            "population_size": int(population_size),
            "generations": int(generations),
            "profile_keys": [k for k, _ in profile_targets],
        },
    }
    return validate_archive(archive)


__all__ = [
    "CROWDING_DISTANCE_SENTINEL",
    "assign_crowding_distance",
    "binary_tournament_select",
    "build_archive",
    "build_map_elites_grid",
    "compute_bin_indices",
    "constraint_violation",
    "crossover_and_mutate",
    "deb_dominates",
    "evolve_profile",
    "fast_nondominated_sort",
    "objective_vector",
    "seed_population",
]

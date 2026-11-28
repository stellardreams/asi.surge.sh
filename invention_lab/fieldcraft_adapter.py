"""FieldCraft FEA adapter and Phase 2 evaluator for the General Invention Lab.

Translates plugin-neutral specifications (`plugin.build_fieldcraft_spec(...)`)
into declarative `fieldcraft-cli` JSON command pipelines (`mm-t-s-N-MPa`) and
provides `FieldCraftFEAEvaluator` implementing `PhysicsEvaluator`.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from invention_lab.contracts import validate_environment, validate_fitness
from invention_lab.physics import PhysicsEvaluator
from invention_lab.plugins.base import InventionPlugin


class FieldCraftUnavailableError(RuntimeError):
    """Raised when `fieldcraft-cli` is required to execute FEA but is not installed."""


def _find_fieldcraft_binary(explicit_path: str | None = None) -> str | None:
    if explicit_path:
        return explicit_path if Path(explicit_path).is_file() else None
    on_path = shutil.which("fieldcraft-cli")
    if on_path:
        return on_path
    # Check standard portable installation path from SOLID_AND_FIELD_CRAFT_EVALUATION.md
    home_base = Path.home() / ".local" / "opt" / "tangency-labs" / "fieldcraft"
    if home_base.is_dir():
        for match in sorted(home_base.glob("*/bin/fieldcraft-cli"), reverse=True):
            if match.is_file() and os.access(match, os.X_OK):
                return str(match)
    return None


class FieldCraftAdapter:
    """Converts `(genome, environment, plugin)` into declarative `fieldcraft-cli` JSON scripts."""

    def build_fieldcraft_job(
        self,
        genome: dict[str, Any],
        environment: dict[str, Any],
        plugin: InventionPlugin,
    ) -> list[dict[str, Any]]:
        """Build a declarative `fieldcraft-cli` command array in `mm-t-s-N-MPa` units."""
        plugin.validate_genome(genome)
        validate_environment(environment)
        spec = plugin.build_fieldcraft_spec(genome, environment)

        step_name = str(spec.get("step_name", "CoupledThermalStructuralStep"))
        units_system = str(spec.get("units", "mm-t-s-N-MPa"))

        commands: list[dict[str, Any]] = [
            {"command": "model.units", "params": {"system": units_system}},
            {"command": "mesh.block", "params": copy.deepcopy(spec["mesh_block"])},
        ]

        for set_def in spec.get("sets", []):
            commands.append({"command": "model.set.create", "params": copy.deepcopy(set_def)})

        commands.append(
            {"command": "model.material.create", "params": copy.deepcopy(spec["material"])}
        )
        commands.append(
            {"command": "model.section.create", "params": copy.deepcopy(spec["section"])}
        )

        bc_names: list[str] = []
        for bc in spec.get("boundary_conditions", []):
            commands.append({"command": "model.boundary_condition.create", "params": copy.deepcopy(bc)})
            bc_names.append(str(bc["name"]))

        load_names: list[str] = []
        for load in spec.get("loads", []):
            commands.append({"command": "model.load.create", "params": copy.deepcopy(load)})
            load_names.append(str(load["name"]))

        commands.append(
            {
                "command": "model.step.create",
                "params": {
                    "name": step_name,
                    "procedure": {"type": "coupled_temperature_displacement"},
                    "boundary_conditions": bc_names,
                    "loads": load_names,
                },
            }
        )
        commands.append({"command": "solve.static", "params": {"step": step_name}})

        probes = spec.get("probes", [])
        if probes:
            commands.append(
                {
                    "command": "solve.probe",
                    "params": {"step": step_name, "at": copy.deepcopy(probes)},
                }
            )

        commands.append(
            {
                "command": "results.deformed",
                "params": {"step": step_name, "show": True, "scale": "auto"},
            }
        )
        commands.append(
            {
                "command": "results.contour",
                "params": {"step": step_name, "field": "temperature", "bands": 12},
            }
        )
        return commands


class FieldCraftFEAEvaluator(PhysicsEvaluator):
    """Phase 2 FieldCraft coupled FEA evaluator implementing `PhysicsEvaluator`.

    Uses `FieldCraftAdapter` to build the declarative `fieldcraft-cli` job and
    runs `fieldcraft-cli` (or an injected `runner` callable for unit tests),
    merging FEA probe results into the exact `fitness.json` contract.
    """

    backend_id: str = "fieldcraft-fea"

    def __init__(
        self,
        *,
        adapter: FieldCraftAdapter | None = None,
        binary_path: str | None = None,
        runner: Callable[[list[dict[str, Any]], dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.adapter = adapter or FieldCraftAdapter()
        self.binary_path = binary_path
        self.runner = runner

    def is_available(self) -> bool:
        """Return True if a custom runner or `fieldcraft-cli` executable is available."""
        return self.runner is not None or _find_fieldcraft_binary(self.binary_path) is not None

    def _run_subprocess(self, job: list[dict[str, Any]]) -> dict[str, Any]:
        binary = _find_fieldcraft_binary(self.binary_path)
        if binary is None:
            raise FieldCraftUnavailableError(
                "fieldcraft-cli binary was not found on PATH or ~/.local/opt/tangency-labs/fieldcraft. "
                "Use AnalyticalPhysicsEvaluator for Phase 1 or provide a runner/fieldcraft-cli binary."
            )
        with tempfile.TemporaryDirectory(prefix="fieldcraft_job_") as tmpdir:
            job_path = Path(tmpdir) / "job.json"
            job_path.write_text(json.dumps(job, indent=2), encoding="utf-8")
            proc = subprocess.run(
                [binary, "run", str(job_path)],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if proc.returncode != 0:
                raise RuntimeError(
                    f"fieldcraft-cli failed (exit {proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
                )
            try:
                return json.loads(proc.stdout)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"fieldcraft-cli emitted non-JSON output: {exc}") from exc

    def evaluate(
        self,
        genome: dict[str, Any],
        environment: dict[str, Any],
        plugin: InventionPlugin,
    ) -> dict[str, Any]:
        plugin.validate_genome(genome)
        validate_environment(environment)

        spec = plugin.build_fieldcraft_spec(genome, environment)
        job = self.adapter.build_fieldcraft_job(genome, environment, plugin)

        if self.runner is not None:
            fea_result = self.runner(job, spec)
        else:
            fea_result = self._run_subprocess(job)

        # Start from plugin's analytical baseline for non-FEA gates/objectives
        # and override structural_stress (+ optional thermal_envelope) from FEA probes.
        fitness = plugin.evaluate_analytical(genome, environment)
        fitness["evaluator_backend"] = self.backend_id
        fitness["body_preset"] = environment["body_preset"]

        sigma_c_eff = float(spec.get("sigma_c_eff_mpa", 18.5))
        min_fos = float(environment["survival_thresholds"]["min_structural_fos"])
        max_vm_mpa = float(fea_result.get("max_von_mises_mpa", 0.0))
        if max_vm_mpa > 0.0:
            fea_fos = round(sigma_c_eff / max_vm_mpa, 4)
        else:
            fea_fos = float(fea_result.get("structural_fos", fitness["gates"]["structural_stress"]["metric"]))
            fea_fos = round(fea_fos, 4)

        struct_passed = fea_fos >= min_fos
        struct_margin = round(fea_fos - min_fos, 4)
        max_disp = fea_result.get("max_displacement_mm")
        disp_note = f", max_disp={float(max_disp):.3f} mm" if max_disp is not None else ""
        fitness["gates"]["structural_stress"] = {
            "passed": struct_passed,
            "metric": fea_fos,
            "limit": round(min_fos, 4),
            "unit": "FoS",
            "margin": struct_margin,
            "detail": (
                f"FieldCraft coupled FEA sigma_vM,max={max_vm_mpa:.3f} MPa, "
                f"FoS={fea_fos:.2f}{disp_note}"
            ),
        }

        if "probe_temp_min_c" in fea_result and "probe_temp_max_c" in fea_result:
            t_lo = float(environment["survival_thresholds"]["min_internal_temp_c"])
            t_hi = float(environment["survival_thresholds"]["max_internal_temp_c"])
            p_min = float(fea_result["probe_temp_min_c"])
            p_max = float(fea_result["probe_temp_max_c"])
            cold_m = p_min - t_lo
            hot_m = t_hi - p_max
            margin = round(min(cold_m, hot_m), 4)
            metric = round(p_min if cold_m <= hot_m else p_max, 4)
            fitness["gates"]["thermal_envelope"] = {
                "passed": margin >= 0.0,
                "metric": metric,
                "limit": [round(t_lo, 4), round(t_hi, 4)],
                "unit": "C",
                "margin": margin,
                "detail": f"FieldCraft thermal probe range [{p_min:.2f}, {p_max:.2f}] C",
            }

        reasons = [
            f"{gname}: {fitness['gates'][gname]['detail']}"
            for gname in (
                "structural_stress",
                "thermal_envelope",
                "radiation_shielding",
                "dust_grime_abrasion",
            )
            if not fitness["gates"][gname]["passed"]
        ]
        fitness["disqualification_reasons"] = reasons
        fitness["qualified"] = len(reasons) == 0
        return validate_fitness(fitness)


__all__ = [
    "FieldCraftAdapter",
    "FieldCraftFEAEvaluator",
    "FieldCraftUnavailableError",
]

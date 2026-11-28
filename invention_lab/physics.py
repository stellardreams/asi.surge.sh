"""Physics evaluator interfaces for the General Invention Lab.

Separates fast Phase 1 analytical evaluation (`AnalyticalPhysicsEvaluator`)
from Phase 2 FieldCraft / FreeCAD FEA (`FieldCraftFEAEvaluator`) via a single
`PhysicsEvaluator` interface returning schema-validated `fitness.json` payloads.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from invention_lab.contracts import validate_environment, validate_fitness
from invention_lab.plugins.base import InventionPlugin


class PhysicsEvaluator(ABC):
    """Abstract physics evaluation interface returning contract-validated fitness dicts."""

    backend_id: str

    @abstractmethod
    def evaluate(
        self,
        genome: dict[str, Any],
        environment: dict[str, Any],
        plugin: InventionPlugin,
    ) -> dict[str, Any]:
        """Evaluate `genome` under `environment` using `plugin` and return `fitness.json`."""


class AnalyticalPhysicsEvaluator(PhysicsEvaluator):
    """Phase 1 fast closed-form analytical physics evaluator (1:1 parity with lab/engine.js)."""

    backend_id: str = "analytical-phase1"

    def evaluate(
        self,
        genome: dict[str, Any],
        environment: dict[str, Any],
        plugin: InventionPlugin,
    ) -> dict[str, Any]:
        plugin.validate_genome(genome)
        validate_environment(environment)
        fitness = plugin.evaluate_analytical(genome, environment)
        fitness["evaluator_backend"] = self.backend_id
        if "body_preset" not in fitness:
            fitness["body_preset"] = environment["body_preset"]
        return validate_fitness(fitness)


__all__ = [
    "AnalyticalPhysicsEvaluator",
    "PhysicsEvaluator",
]

"""Invention plugin interface and parameter/descriptor specifications.

This module defines the invention-agnostic plugin contract used by the
General Invention Lab (`manna-vault-119`, and future plugins such as
`strider-m-100` and `amu-5`).
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

ParamKind = Literal["float", "int", "bool", "choice"]


@dataclass(frozen=True)
class ParameterSpec:
    """Typed parameter definition with domain bounds for genome validation & evolution."""

    name: str
    kind: ParamKind
    low: float | int | None = None
    high: float | int | None = None
    default: float | int | bool | str = 0
    choices: tuple[Any, ...] = ()
    unit: str = ""
    description: str = ""

    def validate_value(self, value: Any, prefix: str = "parameters") -> list[str]:
        """Return a list of validation error strings for `value`."""
        field = f"{prefix}.{self.name}"
        errors: list[str] = []

        if self.kind == "bool":
            if not isinstance(value, bool):
                errors.append(f"{field}: expected bool, got {type(value).__name__}")
            return errors

        if self.kind == "int":
            if not (isinstance(value, int) and not isinstance(value, bool)):
                errors.append(f"{field}: expected integer, got {type(value).__name__}")
                return errors
            if self.low is not None and value < self.low:
                errors.append(f"{field}: value {value} < minimum {self.low}")
            if self.high is not None and value > self.high:
                errors.append(f"{field}: value {value} > maximum {self.high}")
            return errors

        if self.kind == "float":
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(float(value))
            ):
                errors.append(f"{field}: expected finite number, got {value!r}")
                return errors
            fval = float(value)
            if self.low is not None and fval < float(self.low):
                errors.append(f"{field}: value {fval} < minimum {self.low}")
            if self.high is not None and fval > float(self.high):
                errors.append(f"{field}: value {fval} > maximum {self.high}")
            return errors

        if self.kind == "choice":
            if value not in self.choices:
                errors.append(f"{field}: expected one of {self.choices}, got {value!r}")
            return errors

        errors.append(f"{field}: unsupported parameter kind {self.kind!r}")
        return errors

    def clamp_value(self, value: Any) -> Any:
        """Clamp/cast `value` into the declared parameter domain."""
        if self.kind == "bool":
            return bool(value)
        if self.kind == "int":
            lo = int(self.low) if self.low is not None else 0
            hi = int(self.high) if self.high is not None else lo
            return int(max(lo, min(hi, int(round(float(value))))))
        if self.kind == "float":
            lo = float(self.low) if self.low is not None else -1e12
            hi = float(self.high) if self.high is not None else 1e12
            return round(max(lo, min(hi, float(value))), 6)
        if self.kind == "choice":
            return value if value in self.choices else (self.choices[0] if self.choices else self.default)
        return value


@dataclass(frozen=True)
class MapElitesAxisSpec:
    """Behavioral descriptor axis definition for MAP-Elites grid binning."""

    name: str
    min_val: float
    max_val: float
    bins: int
    unit: str = ""
    description: str = ""

    def to_contract_dict(self) -> dict[str, Any]:
        """Serialize into `archive.schema.json` `MapElitesAxis` object."""
        return {
            "name": self.name,
            "min": float(self.min_val),
            "max": float(self.max_val),
            "bins": int(self.bins),
        }


class InventionPlugin(ABC):
    """Abstract base class for invention-specific genome, physics, and FieldCraft adapters."""

    invention_id: str
    plugin_version: str
    display_name: str

    @abstractmethod
    def parameter_specs(self) -> tuple[ParameterSpec, ...]:
        """Return ordered parameter specifications for this invention."""

    @abstractmethod
    def material_catalogs(self) -> dict[str, dict[str, dict[str, Any]]]:
        """Return nested dict mapping material_slot -> catalog_id -> properties."""

    @abstractmethod
    def descriptor_axes(self) -> tuple[MapElitesAxisSpec, ...]:
        """Return MAP-Elites descriptor axes (at least 1 axis, typically 2)."""

    def map_elites_axes(self) -> tuple[MapElitesAxisSpec, ...]:
        """Alias for `descriptor_axes()`."""
        return self.descriptor_axes()

    @abstractmethod
    def baseline_genome(
        self,
        profile_id: str | None = None,
        body_preset: str | None = None,
        seed: int = 42,
    ) -> dict[str, Any]:
        """Return a schema-valid baseline genome tuned for the optional profile/preset."""

    @abstractmethod
    def seed_genomes(
        self,
        profile_id: str | None = None,
        body_preset: str | None = None,
        seed: int = 42,
    ) -> list[dict[str, Any]]:
        """Return diverse schema-valid initial seed genomes for evolution."""

    @abstractmethod
    def validate_genome(self, genome: dict[str, Any]) -> dict[str, Any]:
        """Validate `genome` against global contract and plugin-specific invariants."""

    @abstractmethod
    def evaluate_analytical(
        self,
        genome: dict[str, Any],
        environment: dict[str, Any],
    ) -> dict[str, Any]:
        """Evaluate `genome` under `environment` using deterministic closed-form physics."""

    @abstractmethod
    def build_fieldcraft_spec(
        self,
        genome: dict[str, Any],
        environment: dict[str, Any],
    ) -> dict[str, Any]:
        """Build a plugin-neutral FieldCraft geometry/material/load spec from `genome` + `environment`."""


__all__ = [
    "InventionPlugin",
    "MapElitesAxisSpec",
    "ParamKind",
    "ParameterSpec",
]

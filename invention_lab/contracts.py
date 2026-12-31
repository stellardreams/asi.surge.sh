"""Pure-Python 3 stdlib contracts and validators for the General Invention Lab.

Shared data flow:
    genome.json -> environment.json -> fitness.json (+ static archive.json)
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0.0"

REPOS_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = REPOS_ROOT / "schemas"

VALID_PROFILE_IDS = ("arctic_permafrost", "equatorial_arid", "lunar_martian")
VALID_BODY_PRESETS = (
    "earth_arctic",
    "earth_arid",
    "lunar_0.16g",
    "martian_0.38g",
    "microgravity_0.001g",
    "earth_1.0g",
    "high_gravity_2.0g",
)
PROFILE_BODY_PRESETS: dict[str, tuple[str, ...]] = {
    "arctic_permafrost": ("earth_arctic",),
    "equatorial_arid": ("earth_arid",),
    "lunar_martian": (
        "lunar_0.16g",
        "martian_0.38g",
        "microgravity_0.001g",
        "earth_1.0g",
        "high_gravity_2.0g",
    ),
}
VALID_ORIGINS = ("nsga2", "map_elites", "manual", "playground", "seed")
GATE_NAMES = (
    "structural_stress",
    "thermal_envelope",
    "radiation_shielding",
    "dust_grime_abrasion",
)

_GENOME_ID_RE = re.compile(r"^[A-Za-z0-9._-]+\Z", re.ASCII)
_INVENTION_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*\Z", re.ASCII)
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+\Z", re.ASCII)
_MATERIAL_ID_RE = re.compile(r"^[a-z0-9_]+\Z", re.ASCII)

_SCHEMA_FILENAMES = {
    "genome": "genome.schema.json",
    "genome.schema.json": "genome.schema.json",
    "environment": "environment.schema.json",
    "environment.schema.json": "environment.schema.json",
    "fitness": "fitness.schema.json",
    "fitness.schema.json": "fitness.schema.json",
    "archive": "archive.schema.json",
    "archive.schema.json": "archive.schema.json",
}


class ContractValidationError(ValueError):
    """Raised when a contract payload violates schema or semantic invariants."""

    def __init__(self, schema_name: str, errors: list[str] | tuple[str, ...] | str) -> None:
        self.schema_name = schema_name
        if isinstance(errors, str):
            self.errors = [errors]
        else:
            self.errors = list(errors)
        preview = "; ".join(self.errors[:5])
        if len(self.errors) > 5:
            preview += f" (+{len(self.errors) - 5} more)"
        super().__init__(f"{schema_name} validation failed ({len(self.errors)} error(s)): {preview}")


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _is_int(value: Any) -> bool:
    # Intentionally strict on Python int (excluding bool and whole-number floats like 1.0)
    # so Python callers preserve exact integer types even though JSON Schema "integer" allows 1.0.
    return isinstance(value, int) and not isinstance(value, bool)


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and len(value) >= 1 and len(value.strip()) >= 1


def _reject_nonfinite(constant: str) -> Any:
    raise ValueError(f"Non-finite JSON constant is not allowed: {constant}")


def parse_json_strict(text: str, schema_name: str = "json") -> Any:
    """Parse JSON text strictly rejecting NaN, Infinity, and -Infinity."""
    if not isinstance(text, str):
        raise ContractValidationError(schema_name, ["JSON input must be a string"])
    try:
        return json.loads(text, parse_constant=_reject_nonfinite)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ContractValidationError(schema_name, [f"Invalid JSON: {exc}"]) from exc


def load_json_strict(path: str | Path, schema_name: str = "json") -> Any:
    """Read a UTF-8 JSON file and parse it strictly."""
    file_path = Path(path)
    try:
        text = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ContractValidationError(schema_name, [f"Unable to read '{file_path}': {exc}"]) from exc
    return parse_json_strict(text, schema_name=schema_name)


def load_schema(name: str) -> dict[str, Any]:
    """Load one of the four contract JSON Schemas from schemas/."""
    filename = _SCHEMA_FILENAMES.get(name)
    if filename is None:
        raise ValueError(f"Unknown schema name '{name}'. Expected one of: genome, environment, fitness, archive.")
    schema_path = SCHEMAS_DIR / filename
    return load_json_strict(schema_path, schema_name=filename)


def _key_sort_key(key: Any) -> tuple[str, str]:
    return (str(type(key).__name__), str(key))


def _check_keys(
    obj: dict[str, Any],
    required: set[str],
    optional: set[str],
    prefix: str,
    errors: list[str],
) -> None:
    raw_keys = list(obj.keys())
    non_str_keys = sorted((k for k in raw_keys if not isinstance(k, str)), key=_key_sort_key)
    for key in non_str_keys:
        errors.append(f"{prefix}: object key must be a string, got {type(key).__name__} ({key!r})")
    keys = {k for k in raw_keys if isinstance(k, str)}
    missing = sorted(required - keys)
    extra = sorted(keys - (required | optional), key=_key_sort_key)
    for key in missing:
        errors.append(f"{prefix}: missing required key '{key}'")
    for key in extra:
        errors.append(f"{prefix}: unexpected extra key '{key}'")


def _check_num_range(
    value: Any,
    field_path: str,
    errors: list[str],
    *,
    minimum: float | None = None,
    exclusive_min: float | None = None,
    maximum: float | None = None,
    integer_only: bool = False,
) -> bool:
    if integer_only:
        if not _is_int(value):
            errors.append(f"{field_path}: expected integer, got {type(value).__name__}")
            return False
    else:
        if not _is_num(value):
            errors.append(f"{field_path}: expected finite number, got {value!r}")
            return False

    if minimum is not None and value < minimum:
        errors.append(f"{field_path}: value {value} < minimum {minimum}")
        return False
    if exclusive_min is not None and value <= exclusive_min:
        errors.append(f"{field_path}: value {value} <= exclusiveMinimum {exclusive_min}")
        return False
    if maximum is not None and value > maximum:
        errors.append(f"{field_path}: value {value} > maximum {maximum}")
        return False
    return True


def _check_no_nonfinite_nested(value: Any, path: str, errors: list[str]) -> None:
    if isinstance(value, float) and not math.isfinite(value):
        errors.append(f"{path}: non-finite float {value!r} is not allowed")
    elif isinstance(value, dict):
        for k, v in value.items():
            _check_no_nonfinite_nested(v, f"{path}.{k}", errors)
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _check_no_nonfinite_nested(item, f"{path}[{idx}]", errors)


def _validate_genome_into(payload: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(payload, dict):
        errors.append(f"{prefix}: root must be a JSON object")
        return

    required = {
        "schema_version",
        "genome_id",
        "invention_id",
        "plugin_version",
        "parameters",
        "materials",
        "metadata",
    }
    _check_keys(payload, required, set(), prefix, errors)

    if payload.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            f"{prefix}.schema_version: expected '{SCHEMA_VERSION}', got {payload.get('schema_version')!r}"
        )

    gid = payload.get("genome_id")
    if not _is_nonempty_str(gid) or len(gid) > 128 or not _GENOME_ID_RE.match(gid):
        errors.append(f"{prefix}.genome_id: invalid identifier {gid!r}")

    iid = payload.get("invention_id")
    if not _is_nonempty_str(iid) or len(iid) > 64 or not _INVENTION_ID_RE.match(iid):
        errors.append(f"{prefix}.invention_id: invalid identifier {iid!r}")

    pver = payload.get("plugin_version")
    if not isinstance(pver, str) or not _SEMVER_RE.match(pver):
        errors.append(f"{prefix}.plugin_version: expected semver string X.Y.Z, got {pver!r}")

    params = payload.get("parameters")
    if not isinstance(params, dict) or len(params) < 1:
        errors.append(f"{prefix}.parameters: must be a non-empty object")
    else:
        for k, v in params.items():
            if not _is_nonempty_str(k):
                errors.append(f"{prefix}.parameters: parameter key must be a non-empty string, got {k!r}")
            if _is_bool(v) or isinstance(v, str):
                continue
            if isinstance(v, (int, float)):
                if not math.isfinite(v):
                    errors.append(f"{prefix}.parameters.{k}: non-finite number {v!r} is not allowed")
                continue
            errors.append(
                f"{prefix}.parameters.{k}: expected number, integer, string, or boolean, got {type(v).__name__}"
            )

    materials = payload.get("materials")
    if not isinstance(materials, dict) or len(materials) < 1:
        errors.append(f"{prefix}.materials: must be a non-empty object")
    else:
        for k, v in materials.items():
            if not _is_nonempty_str(k):
                errors.append(f"{prefix}.materials: key must be a non-empty string, got {k!r}")
            if not isinstance(v, str) or len(v) < 1 or not _MATERIAL_ID_RE.match(v):
                errors.append(f"{prefix}.materials.{k}: invalid material catalog id {v!r}")

    meta = payload.get("metadata")
    if not isinstance(meta, dict):
        errors.append(f"{prefix}.metadata: must be an object")
    else:
        _check_keys(meta, {"generation", "seed", "parent_ids", "origin"}, {"notes"}, f"{prefix}.metadata", errors)
        if "generation" in meta:
            _check_num_range(meta["generation"], f"{prefix}.metadata.generation", errors, minimum=0, integer_only=True)
        if "seed" in meta:
            _check_num_range(meta["seed"], f"{prefix}.metadata.seed", errors, minimum=0, integer_only=True)
        parent_ids = meta.get("parent_ids")
        if not isinstance(parent_ids, list):
            errors.append(f"{prefix}.metadata.parent_ids: must be a list")
        else:
            for idx, pid in enumerate(parent_ids):
                if not _is_nonempty_str(pid):
                    errors.append(f"{prefix}.metadata.parent_ids[{idx}]: must be a non-empty string")
        if meta.get("origin") not in VALID_ORIGINS:
            errors.append(
                f"{prefix}.metadata.origin: expected one of {VALID_ORIGINS}, got {meta.get('origin')!r}"
            )
        if "notes" in meta and not isinstance(meta["notes"], str):
            errors.append(f"{prefix}.metadata.notes: must be a string")


def validate_genome(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate a genome.json payload against the invention-agnostic genome contract."""
    errors: list[str] = []
    _validate_genome_into(payload, "genome", errors)
    if errors:
        raise ContractValidationError("genome", errors)
    return payload


_REGIME_SPECS: dict[str, dict[str, Any]] = {
    "gravity_m_s2": {"exclusive_min": 0.0, "maximum": 50.0},
    "ambient_temp_min_c": {"minimum": -273.15, "maximum": 200.0},
    "ambient_temp_max_c": {"minimum": -273.15, "maximum": 300.0},
    "internal_target_min_c": {"minimum": -50.0, "maximum": 60.0},
    "internal_target_max_c": {"minimum": -50.0, "maximum": 80.0},
    "freeze_thaw_cycles_yr": {"minimum": 0, "maximum": 2000, "integer_only": True},
    "atmospheric_pressure_kpa": {"minimum": 0.0, "maximum": 10000.0},
    "snow_overburden_kpa": {"minimum": 0.0, "maximum": 500.0},
    "wind_gust_m_s": {"minimum": 0.0, "maximum": 300.0},
    "solar_flux_w_m2": {"minimum": 0.0, "maximum": 5000.0},
    "radiation_unshielded_msv_yr": {"minimum": 0.0, "maximum": 100000.0},
    "dust_abrasion_index": {"minimum": 0.0, "maximum": 1.0},
    "dust_particle_um": {"minimum": 0.0, "maximum": 10000.0},
    "electrostatic_regolith_kv": {"minimum": 0.0, "maximum": 100.0},
    "soil_bearing_limit_kpa": {"exclusive_min": 0.0, "maximum": 10000.0},
}

_THRESHOLD_SPECS: dict[str, dict[str, Any]] = {
    "min_structural_fos": {"minimum": 1.0, "maximum": 100.0},
    "max_bearing_pressure_kpa": {"exclusive_min": 0.0, "maximum": 10000.0},
    "min_internal_temp_c": {"minimum": -50.0, "maximum": 60.0},
    "max_internal_temp_c": {"minimum": -50.0, "maximum": 80.0},
    "max_thermal_cycle_stress_ratio": {"exclusive_min": 0.0, "maximum": 1.0},
    "max_radiation_dose_msv_yr": {"exclusive_min": 0.0, "maximum": 1000.0},
    "min_dust_seal_margin": {"minimum": 0.0, "maximum": 20.0},
}


def _validate_environment_core(
    payload: Any,
    prefix: str,
    errors: list[str],
    *,
    allow_variants: bool = True,
) -> None:
    if not isinstance(payload, dict):
        errors.append(f"{prefix}: root must be a JSON object")
        return

    required = {
        "schema_version",
        "profile_id",
        "name",
        "body_preset",
        "description",
        "regime",
        "survival_thresholds",
    }
    optional = {"variants"} if allow_variants else set()
    _check_keys(payload, required, optional, prefix, errors)

    if payload.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            f"{prefix}.schema_version: expected '{SCHEMA_VERSION}', got {payload.get('schema_version')!r}"
        )

    profile_id = payload.get("profile_id")
    if profile_id not in VALID_PROFILE_IDS:
        errors.append(f"{prefix}.profile_id: expected one of {VALID_PROFILE_IDS}, got {profile_id!r}")

    body_preset = payload.get("body_preset")
    if body_preset not in VALID_BODY_PRESETS:
        errors.append(f"{prefix}.body_preset: expected one of {VALID_BODY_PRESETS}, got {body_preset!r}")

    if profile_id in PROFILE_BODY_PRESETS and body_preset in VALID_BODY_PRESETS:
        if body_preset not in PROFILE_BODY_PRESETS[profile_id]:
            errors.append(
                f"{prefix}: body_preset '{body_preset}' is inconsistent with profile_id '{profile_id}' "
                f"(expected {PROFILE_BODY_PRESETS[profile_id]})"
            )

    if not _is_nonempty_str(payload.get("name")):
        errors.append(f"{prefix}.name: must be a non-empty string")
    if not _is_nonempty_str(payload.get("description")):
        errors.append(f"{prefix}.description: must be a non-empty string")

    regime = payload.get("regime")
    regime_ok = isinstance(regime, dict)
    if not regime_ok:
        errors.append(f"{prefix}.regime: must be an object")
    else:
        _check_keys(regime, set(_REGIME_SPECS.keys()), set(), f"{prefix}.regime", errors)
        for key, spec in _REGIME_SPECS.items():
            if key in regime:
                _check_num_range(regime[key], f"{prefix}.regime.{key}", errors, **spec)

    thresholds = payload.get("survival_thresholds")
    thresholds_ok = isinstance(thresholds, dict)
    if not thresholds_ok:
        errors.append(f"{prefix}.survival_thresholds: must be an object")
    else:
        _check_keys(thresholds, set(_THRESHOLD_SPECS.keys()), set(), f"{prefix}.survival_thresholds", errors)
        for key, spec in _THRESHOLD_SPECS.items():
            if key in thresholds:
                _check_num_range(thresholds[key], f"{prefix}.survival_thresholds.{key}", errors, **spec)

    if regime_ok and thresholds_ok:
        t_min = regime.get("ambient_temp_min_c")
        t_max = regime.get("ambient_temp_max_c")
        if _is_num(t_min) and _is_num(t_max) and t_min >= t_max:
            errors.append(f"{prefix}.regime: ambient_temp_min_c ({t_min}) must be < ambient_temp_max_c ({t_max})")

        it_min = regime.get("internal_target_min_c")
        it_max = regime.get("internal_target_max_c")
        if _is_num(it_min) and _is_num(it_max) and it_min >= it_max:
            errors.append(
                f"{prefix}.regime: internal_target_min_c ({it_min}) must be < internal_target_max_c ({it_max})"
            )

        st_min = thresholds.get("min_internal_temp_c")
        st_max = thresholds.get("max_internal_temp_c")
        if _is_num(st_min) and _is_num(st_max) and st_min >= st_max:
            errors.append(
                f"{prefix}.survival_thresholds: min_internal_temp_c ({st_min}) must be < max_internal_temp_c ({st_max})"
            )

        if _is_num(st_min) and _is_num(it_min) and st_min > it_min:
            errors.append(
                f"{prefix}: survival_thresholds.min_internal_temp_c ({st_min}) must be <= "
                f"regime.internal_target_min_c ({it_min})"
            )
        if _is_num(it_max) and _is_num(st_max) and it_max > st_max:
            errors.append(
                f"{prefix}: regime.internal_target_max_c ({it_max}) must be <= "
                f"survival_thresholds.max_internal_temp_c ({st_max})"
            )

        bear_max = thresholds.get("max_bearing_pressure_kpa")
        soil_lim = regime.get("soil_bearing_limit_kpa")
        if _is_num(bear_max) and _is_num(soil_lim) and bear_max > soil_lim:
            errors.append(
                f"{prefix}: survival_thresholds.max_bearing_pressure_kpa ({bear_max}) must be <= "
                f"regime.soil_bearing_limit_kpa ({soil_lim})"
            )

    if allow_variants and "variants" in payload:
        variants = payload["variants"]
        if not isinstance(variants, dict) or len(variants) < 1:
            errors.append(f"{prefix}.variants: must be a non-empty object")
        else:
            allowed_var_keys = {"name", "body_preset", "description", "regime", "survival_thresholds"}
            for vname, vdata in variants.items():
                vprefix = f"{prefix}.variants.{vname}"
                if not _is_nonempty_str(vname):
                    errors.append(f"{prefix}.variants: variant name must be a non-empty string")
                if not isinstance(vdata, dict):
                    errors.append(f"{vprefix}: must be an object")
                    continue
                _check_keys(vdata, set(), allowed_var_keys, vprefix, errors)
                merged = {
                    "schema_version": payload.get("schema_version"),
                    "profile_id": payload.get("profile_id"),
                    "name": vdata.get("name", payload.get("name")),
                    "body_preset": vdata.get("body_preset", payload.get("body_preset")),
                    "description": vdata.get("description", payload.get("description")),
                    "regime": vdata.get("regime", payload.get("regime")),
                    "survival_thresholds": vdata.get("survival_thresholds", payload.get("survival_thresholds")),
                }
                _validate_environment_core(merged, vprefix, errors, allow_variants=False)


def validate_environment(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate an environment.json payload including bounds and semantic invariants."""
    errors: list[str] = []
    _validate_environment_core(payload, "environment", errors, allow_variants=True)
    if errors:
        raise ContractValidationError("environment", errors)
    return payload


def _validate_fitness_into(payload: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(payload, dict):
        errors.append(f"{prefix}: root must be a JSON object")
        return

    required = {
        "schema_version",
        "genome_id",
        "invention_id",
        "profile_id",
        "evaluator_backend",
        "qualified",
        "disqualification_reasons",
        "gates",
        "objectives",
    }
    optional = {"body_preset", "pareto", "descriptors"}
    _check_keys(payload, required, optional, prefix, errors)

    if payload.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            f"{prefix}.schema_version: expected '{SCHEMA_VERSION}', got {payload.get('schema_version')!r}"
        )

    for key in ("genome_id", "invention_id", "evaluator_backend"):
        if not _is_nonempty_str(payload.get(key)):
            errors.append(f"{prefix}.{key}: must be a non-empty string")

    profile_id = payload.get("profile_id")
    if profile_id not in VALID_PROFILE_IDS:
        errors.append(f"{prefix}.profile_id: expected one of {VALID_PROFILE_IDS}, got {profile_id!r}")

    if "body_preset" in payload:
        bp = payload["body_preset"]
        if bp not in VALID_BODY_PRESETS:
            errors.append(f"{prefix}.body_preset: expected one of {VALID_BODY_PRESETS}, got {bp!r}")
        elif profile_id in PROFILE_BODY_PRESETS and bp not in PROFILE_BODY_PRESETS[profile_id]:
            errors.append(
                f"{prefix}: body_preset '{bp}' is inconsistent with profile_id '{profile_id}'"
            )

    qualified = payload.get("qualified")
    if not _is_bool(qualified):
        errors.append(f"{prefix}.qualified: must be a boolean")

    reasons = payload.get("disqualification_reasons")
    if not isinstance(reasons, list):
        errors.append(f"{prefix}.disqualification_reasons: must be an array")
    else:
        for idx, reason in enumerate(reasons):
            if not _is_nonempty_str(reason):
                errors.append(f"{prefix}.disqualification_reasons[{idx}]: must be a non-empty string")

    gates = payload.get("gates")
    gate_pass_values: list[bool] = []
    if not isinstance(gates, dict):
        errors.append(f"{prefix}.gates: must be an object")
    else:
        _check_keys(gates, set(GATE_NAMES), set(), f"{prefix}.gates", errors)
        for gate_name in GATE_NAMES:
            if gate_name not in gates:
                continue
            gprefix = f"{prefix}.gates.{gate_name}"
            gval = gates[gate_name]
            if not isinstance(gval, dict):
                errors.append(f"{gprefix}: must be an object")
                continue
            _check_keys(gval, {"passed", "metric", "limit", "unit", "margin", "detail"}, set(), gprefix, errors)
            passed = gval.get("passed")
            if not _is_bool(passed):
                errors.append(f"{gprefix}.passed: must be a boolean")
            else:
                gate_pass_values.append(passed)
            if "metric" in gval:
                _check_num_range(gval["metric"], f"{gprefix}.metric", errors)
            if "margin" in gval:
                _check_num_range(gval["margin"], f"{gprefix}.margin", errors)
            if "unit" in gval and not _is_nonempty_str(gval["unit"]):
                errors.append(f"{gprefix}.unit: must be a non-empty string")
            if "detail" in gval and not _is_nonempty_str(gval["detail"]):
                errors.append(f"{gprefix}.detail: must be a non-empty string")
            if "limit" in gval:
                lim = gval["limit"]
                if _is_num(lim):
                    pass
                elif isinstance(lim, list) and len(lim) == 2 and all(_is_num(x) for x in lim):
                    if gate_name == "thermal_envelope" and lim[0] >= lim[1]:
                        errors.append(f"{gprefix}.limit: lower bound {lim[0]} must be < upper bound {lim[1]}")
                else:
                    errors.append(f"{gprefix}.limit: must be a finite number or 2-element [min, max] number list")

    if _is_bool(qualified) and len(gate_pass_values) == len(GATE_NAMES):
        expected_qualified = all(gate_pass_values)
        if qualified != expected_qualified:
            errors.append(
                f"{prefix}.qualified: {qualified} contradicts gate pass statuses ({expected_qualified})"
            )
    if _is_bool(qualified) and isinstance(reasons, list):
        if qualified and len(reasons) != 0:
            errors.append(f"{prefix}.disqualification_reasons: must be empty when qualified is true")
        if not qualified and len(reasons) == 0:
            errors.append(f"{prefix}.disqualification_reasons: must be non-empty when qualified is false")

    objectives = payload.get("objectives")
    if not isinstance(objectives, dict):
        errors.append(f"{prefix}.objectives: must be an object")
    else:
        req_obj = {
            "mass_embodied_energy",
            "fabrication_time_hr",
            "durability_mtbf_hr",
            "functional_output",
        }
        _check_keys(objectives, req_obj, set(), f"{prefix}.objectives", errors)

        mee = objectives.get("mass_embodied_energy")
        mprefix = f"{prefix}.objectives.mass_embodied_energy"
        if not isinstance(mee, dict):
            if "mass_embodied_energy" in objectives:
                errors.append(f"{mprefix}: must be an object")
        else:
            _check_keys(mee, {"mass_kg", "embodied_energy_mj", "score", "direction"}, set(), mprefix, errors)
            for k in ("mass_kg", "embodied_energy_mj", "score"):
                if k in mee:
                    _check_num_range(mee[k], f"{mprefix}.{k}", errors, minimum=0.0)
            if mee.get("direction") != "minimize":
                errors.append(f"{mprefix}.direction: expected 'minimize', got {mee.get('direction')!r}")

        fab = objectives.get("fabrication_time_hr")
        fprefix = f"{prefix}.objectives.fabrication_time_hr"
        if not isinstance(fab, dict):
            if "fabrication_time_hr" in objectives:
                errors.append(f"{fprefix}: must be an object")
        else:
            _check_keys(fab, {"value", "unit", "direction"}, set(), fprefix, errors)
            if "value" in fab:
                _check_num_range(fab["value"], f"{fprefix}.value", errors, minimum=0.0)
            if fab.get("unit") != "hr":
                errors.append(f"{fprefix}.unit: expected 'hr', got {fab.get('unit')!r}")
            if fab.get("direction") != "minimize":
                errors.append(f"{fprefix}.direction: expected 'minimize', got {fab.get('direction')!r}")

        dur = objectives.get("durability_mtbf_hr")
        dprefix = f"{prefix}.objectives.durability_mtbf_hr"
        if not isinstance(dur, dict):
            if "durability_mtbf_hr" in objectives:
                errors.append(f"{dprefix}: must be an object")
        else:
            _check_keys(dur, {"value", "unit", "direction"}, set(), dprefix, errors)
            if "value" in dur:
                _check_num_range(dur["value"], f"{dprefix}.value", errors, minimum=0.0)
            if dur.get("unit") != "hr":
                errors.append(f"{dprefix}.unit: expected 'hr', got {dur.get('unit')!r}")
            if dur.get("direction") != "maximize":
                errors.append(f"{dprefix}.direction: expected 'maximize', got {dur.get('direction')!r}")

        fout = objectives.get("functional_output")
        oprefix = f"{prefix}.objectives.functional_output"
        if not isinstance(fout, dict):
            if "functional_output" in objectives:
                errors.append(f"{oprefix}: must be an object")
        else:
            for rk in ("score", "unit", "direction"):
                if rk not in fout:
                    errors.append(f"{oprefix}: missing required key '{rk}'")
            if "score" in fout:
                _check_num_range(fout["score"], f"{oprefix}.score", errors, minimum=0.0)
            if "unit" in fout and not _is_nonempty_str(fout["unit"]):
                errors.append(f"{oprefix}.unit: must be a non-empty string")
            if fout.get("direction") != "maximize":
                errors.append(f"{oprefix}.direction: expected 'maximize', got {fout.get('direction')!r}")
            for opt_num in ("habitable_volume_m3", "crop_yield_kg_yr"):
                if opt_num in fout:
                    _check_num_range(fout[opt_num], f"{oprefix}.{opt_num}", errors, minimum=0.0)
            known_fout = {"habitable_volume_m3", "crop_yield_kg_yr", "score", "unit", "direction"}
            for k, v in fout.items():
                if k in known_fout:
                    continue
                if not _is_nonempty_str(k):
                    errors.append(f"{oprefix}: key must be a non-empty string, got {k!r}")
                if not (_is_num(v) or isinstance(v, str)):
                    errors.append(f"{oprefix}.{k}: expected finite number or string, got {v!r}")

    if "pareto" in payload:
        pareto = payload["pareto"]
        pprefix = f"{prefix}.pareto"
        if not isinstance(pareto, dict):
            errors.append(f"{pprefix}: must be an object")
        else:
            _check_keys(pareto, {"rank", "crowding_distance"}, set(), pprefix, errors)
            if "rank" in pareto:
                _check_num_range(pareto["rank"], f"{pprefix}.rank", errors, minimum=1, integer_only=True)
            if "crowding_distance" in pareto:
                _check_num_range(
                    pareto["crowding_distance"], f"{pprefix}.crowding_distance", errors, minimum=0.0
                )

    if "descriptors" in payload:
        desc = payload["descriptors"]
        if not isinstance(desc, dict):
            errors.append(f"{prefix}.descriptors: must be an object")
        else:
            for k, v in desc.items():
                if not _is_nonempty_str(k):
                    errors.append(f"{prefix}.descriptors: key must be a non-empty string")
                if not _is_num(v):
                    errors.append(f"{prefix}.descriptors.{k}: expected finite number, got {v!r}")


def validate_fitness(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate a fitness.json payload against the fitness evaluation contract."""
    errors: list[str] = []
    _validate_fitness_into(payload, "fitness", errors)
    if errors:
        raise ContractValidationError("fitness", errors)
    return payload


def _extract_axes_bins(grid: Any) -> list[int | None] | None:
    if not isinstance(grid, dict):
        return None
    axes = grid.get("axes")
    if not isinstance(axes, list) or len(axes) < 1:
        return None
    bins_list: list[int | None] = []
    for axis in axes:
        if isinstance(axis, dict) and _is_int(axis.get("bins")) and axis["bins"] >= 1:
            bins_list.append(axis["bins"])
        else:
            bins_list.append(None)
    return bins_list


def _validate_archive_candidate(
    candidate: Any,
    prefix: str,
    errors: list[str],
    *,
    expected_invention_id: str | None = None,
    expected_profile_id: str | None = None,
    expected_body_preset: str | None = None,
    axes_bins: list[int | None] | None = None,
) -> None:
    if not isinstance(candidate, dict):
        errors.append(f"{prefix}: candidate must be an object")
        return
    _check_keys(candidate, {"genome", "fitness"}, {"cell_id", "bin_indices"}, prefix, errors)

    if "cell_id" in candidate and not _is_nonempty_str(candidate["cell_id"]):
        errors.append(f"{prefix}.cell_id: must be a non-empty string")

    if "bin_indices" in candidate:
        bidx = candidate["bin_indices"]
        if not isinstance(bidx, list) or len(bidx) < 1:
            errors.append(f"{prefix}.bin_indices: must be a non-empty list")
        else:
            for i, val in enumerate(bidx):
                _check_num_range(val, f"{prefix}.bin_indices[{i}]", errors, minimum=0, integer_only=True)
            if axes_bins is not None:
                if len(bidx) != len(axes_bins):
                    errors.append(
                        f"{prefix}.bin_indices: length {len(bidx)} != map_elites.axes length {len(axes_bins)}"
                    )
                else:
                    for i, (val, nbins) in enumerate(zip(bidx, axes_bins)):
                        if _is_int(val) and nbins is not None and not (0 <= val < nbins):
                            errors.append(
                                f"{prefix}.bin_indices[{i}]: index {val} out of bounds [0, {nbins})"
                            )

    genome = candidate.get("genome")
    fitness = candidate.get("fitness")
    if "genome" in candidate:
        _validate_genome_into(genome, f"{prefix}.genome", errors)
    if "fitness" in candidate:
        _validate_fitness_into(fitness, f"{prefix}.fitness", errors)

    if isinstance(genome, dict) and isinstance(fitness, dict):
        if genome.get("genome_id") != fitness.get("genome_id"):
            errors.append(
                f"{prefix}: genome.genome_id ({genome.get('genome_id')!r}) != "
                f"fitness.genome_id ({fitness.get('genome_id')!r})"
            )
        if genome.get("invention_id") != fitness.get("invention_id"):
            errors.append(
                f"{prefix}: genome.invention_id ({genome.get('invention_id')!r}) != "
                f"fitness.invention_id ({fitness.get('invention_id')!r})"
            )
        if expected_invention_id is not None and genome.get("invention_id") != expected_invention_id:
            errors.append(
                f"{prefix}: genome.invention_id ({genome.get('invention_id')!r}) != "
                f"archive invention_id ({expected_invention_id!r})"
            )
        if expected_profile_id is not None and fitness.get("profile_id") != expected_profile_id:
            errors.append(
                f"{prefix}: fitness.profile_id ({fitness.get('profile_id')!r}) != "
                f"environment profile_id ({expected_profile_id!r})"
            )
        if (
            expected_body_preset is not None
            and "body_preset" in fitness
            and fitness.get("body_preset") != expected_body_preset
        ):
            errors.append(
                f"{prefix}: fitness.body_preset ({fitness.get('body_preset')!r}) != "
                f"environment body_preset ({expected_body_preset!r})"
            )


def _validate_map_elites(
    grid: Any,
    prefix: str,
    errors: list[str],
    *,
    expected_invention_id: str | None = None,
    expected_profile_id: str | None = None,
    expected_body_preset: str | None = None,
) -> None:
    if not isinstance(grid, dict):
        errors.append(f"{prefix}: must be an object")
        return
    _check_keys(grid, {"axes", "cells"}, {"coverage", "qd_score"}, prefix, errors)

    axes = grid.get("axes")
    if not isinstance(axes, list) or len(axes) < 1:
        errors.append(f"{prefix}.axes: must be a non-empty array")
    else:
        for idx, axis in enumerate(axes):
            aprefix = f"{prefix}.axes[{idx}]"
            if not isinstance(axis, dict):
                errors.append(f"{aprefix}: must be an object")
                continue
            _check_keys(axis, {"name", "min", "max", "bins"}, set(), aprefix, errors)
            if "name" in axis and not _is_nonempty_str(axis["name"]):
                errors.append(f"{aprefix}.name: must be a non-empty string")
            min_ok = "min" in axis and _check_num_range(axis["min"], f"{aprefix}.min", errors)
            max_ok = "max" in axis and _check_num_range(axis["max"], f"{aprefix}.max", errors)
            if min_ok and max_ok and axis["min"] >= axis["max"]:
                errors.append(f"{aprefix}: min ({axis['min']}) must be < max ({axis['max']})")
            if "bins" in axis:
                _check_num_range(axis["bins"], f"{aprefix}.bins", errors, minimum=1, integer_only=True)

    axes_bins = _extract_axes_bins(grid)
    cells = grid.get("cells")
    if not isinstance(cells, dict):
        errors.append(f"{prefix}.cells: must be an object")
    else:
        for cell_key, cand in cells.items():
            if not _is_nonempty_str(cell_key):
                errors.append(f"{prefix}.cells: cell key must be a non-empty string")
            _validate_archive_candidate(
                cand,
                f"{prefix}.cells[{cell_key!r}]",
                errors,
                expected_invention_id=expected_invention_id,
                expected_profile_id=expected_profile_id,
                expected_body_preset=expected_body_preset,
                axes_bins=axes_bins,
            )
            if isinstance(cand, dict) and "cell_id" in cand and cand["cell_id"] != cell_key:
                errors.append(
                    f"{prefix}.cells[{cell_key!r}].cell_id: {cand['cell_id']!r} != cell key {cell_key!r}"
                )

    if "coverage" in grid:
        _check_num_range(grid["coverage"], f"{prefix}.coverage", errors, minimum=0.0, maximum=1.0)
    if "qd_score" in grid:
        _check_num_range(grid["qd_score"], f"{prefix}.qd_score", errors, minimum=0.0)


def validate_archive(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate a pre-computed static archive.json payload."""
    errors: list[str] = []
    prefix = "archive"
    if not isinstance(payload, dict):
        raise ContractValidationError("archive", [f"{prefix}: root must be a JSON object"])

    required = {
        "schema_version",
        "invention_id",
        "plugin_version",
        "evaluator_backend",
        "generated_at",
        "profiles",
    }
    optional = {"candidates", "pareto_front", "map_elites", "metadata"}
    _check_keys(payload, required, optional, prefix, errors)

    if payload.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            f"{prefix}.schema_version: expected '{SCHEMA_VERSION}', got {payload.get('schema_version')!r}"
        )

    iid = payload.get("invention_id")
    if not _is_nonempty_str(iid) or len(iid) > 64 or not _INVENTION_ID_RE.match(iid):
        errors.append(f"{prefix}.invention_id: invalid identifier {iid!r}")
        expected_iid = None
    else:
        expected_iid = iid

    pver = payload.get("plugin_version")
    if not isinstance(pver, str) or not _SEMVER_RE.match(pver):
        errors.append(f"{prefix}.plugin_version: expected semver string X.Y.Z, got {pver!r}")

    for key in ("evaluator_backend", "generated_at"):
        if not _is_nonempty_str(payload.get(key)):
            errors.append(f"{prefix}.{key}: must be a non-empty string")

    profiles = payload.get("profiles")
    if not isinstance(profiles, dict) or len(profiles) < 1:
        errors.append(f"{prefix}.profiles: must be a non-empty object")
    else:
        for prof_key, pdata in profiles.items():
            pprefix = f"{prefix}.profiles.{prof_key}"
            if not _is_nonempty_str(prof_key):
                errors.append(f"{prefix}.profiles: profile key must be a non-empty string")
            if not isinstance(pdata, dict):
                errors.append(f"{pprefix}: must be an object")
                continue
            _check_keys(
                pdata,
                {"environment", "candidates", "pareto_front", "map_elites"},
                {"stats"},
                pprefix,
                errors,
            )
            env = pdata.get("environment")
            if "environment" in pdata:
                _validate_environment_core(env, f"{pprefix}.environment", errors, allow_variants=True)
            if isinstance(env, dict):
                if prof_key in VALID_PROFILE_IDS:
                    if env.get("profile_id") != prof_key:
                        errors.append(
                            f"{pprefix}.environment.profile_id: expected {prof_key!r} to match profile key, "
                            f"got {env.get('profile_id')!r}"
                        )
                elif prof_key in ("lunar_0.16g", "martian_0.38g"):
                    if env.get("profile_id") != "lunar_martian":
                        errors.append(
                            f"{pprefix}.environment.profile_id: expected 'lunar_martian' for profile key "
                            f"{prof_key!r}, got {env.get('profile_id')!r}"
                        )
                    if env.get("body_preset") != prof_key:
                        errors.append(
                            f"{pprefix}.environment.body_preset: expected {prof_key!r} to match profile key, "
                            f"got {env.get('body_preset')!r}"
                        )
            exp_pid = env.get("profile_id") if isinstance(env, dict) else None
            exp_bp = env.get("body_preset") if isinstance(env, dict) else None
            profile_axes_bins = _extract_axes_bins(pdata.get("map_elites"))

            for list_key in ("candidates", "pareto_front"):
                items = pdata.get(list_key)
                if not isinstance(items, list):
                    if list_key in pdata:
                        errors.append(f"{pprefix}.{list_key}: must be an array")
                else:
                    for idx, cand in enumerate(items):
                        _validate_archive_candidate(
                            cand,
                            f"{pprefix}.{list_key}[{idx}]",
                            errors,
                            expected_invention_id=expected_iid,
                            expected_profile_id=exp_pid,
                            expected_body_preset=exp_bp,
                            axes_bins=profile_axes_bins,
                        )

            if "map_elites" in pdata:
                _validate_map_elites(
                    pdata["map_elites"],
                    f"{pprefix}.map_elites",
                    errors,
                    expected_invention_id=expected_iid,
                    expected_profile_id=exp_pid,
                    expected_body_preset=exp_bp,
                )

            if "stats" in pdata:
                stats = pdata["stats"]
                sprefix = f"{pprefix}.stats"
                if not isinstance(stats, dict):
                    errors.append(f"{sprefix}: must be an object")
                else:
                    _check_keys(
                        stats,
                        set(),
                        {"total_evaluated", "qualified_count", "pareto_count", "map_elites_coverage"},
                        sprefix,
                        errors,
                    )
                    for ik in ("total_evaluated", "qualified_count", "pareto_count"):
                        if ik in stats:
                            _check_num_range(stats[ik], f"{sprefix}.{ik}", errors, minimum=0, integer_only=True)
                    if (
                        "qualified_count" in stats
                        and "total_evaluated" in stats
                        and _is_int(stats["qualified_count"])
                        and _is_int(stats["total_evaluated"])
                        and stats["qualified_count"] > stats["total_evaluated"]
                    ):
                        errors.append(
                            f"{sprefix}.qualified_count ({stats['qualified_count']}) > "
                            f"total_evaluated ({stats['total_evaluated']})"
                        )
                    if (
                        "pareto_count" in stats
                        and "qualified_count" in stats
                        and _is_int(stats["pareto_count"])
                        and _is_int(stats["qualified_count"])
                        and stats["pareto_count"] > stats["qualified_count"]
                    ):
                        errors.append(
                            f"{sprefix}.pareto_count ({stats['pareto_count']}) > "
                            f"qualified_count ({stats['qualified_count']})"
                        )
                    if "map_elites_coverage" in stats:
                        _check_num_range(
                            stats["map_elites_coverage"],
                            f"{sprefix}.map_elites_coverage",
                            errors,
                            minimum=0.0,
                            maximum=1.0,
                        )

    top_axes_bins = _extract_axes_bins(payload.get("map_elites"))
    for list_key in ("candidates", "pareto_front"):
        if list_key in payload:
            items = payload[list_key]
            if not isinstance(items, list):
                errors.append(f"{prefix}.{list_key}: must be an array")
            else:
                for idx, cand in enumerate(items):
                    _validate_archive_candidate(
                        cand,
                        f"{prefix}.{list_key}[{idx}]",
                        errors,
                        expected_invention_id=expected_iid,
                        axes_bins=top_axes_bins,
                    )

    if "map_elites" in payload:
        _validate_map_elites(
            payload["map_elites"],
            f"{prefix}.map_elites",
            errors,
            expected_invention_id=expected_iid,
        )

    if "metadata" in payload:
        if not isinstance(payload["metadata"], dict):
            errors.append(f"{prefix}.metadata: must be an object")
        else:
            _check_no_nonfinite_nested(payload["metadata"], f"{prefix}.metadata", errors)

    if errors:
        raise ContractValidationError("archive", errors)
    return payload

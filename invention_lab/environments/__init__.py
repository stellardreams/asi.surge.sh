"""Swappable environment profile loader for the General Invention Lab."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from invention_lab.contracts import load_json_strict, validate_environment

_ENV_DIR = Path(__file__).resolve().parent

_BASE_PROFILE_FILES: dict[str, Path] = {
    "arctic_permafrost": _ENV_DIR / "arctic_permafrost.json",
    "equatorial_arid": _ENV_DIR / "equatorial_arid.json",
    "lunar_martian": _ENV_DIR / "lunar_martian.json",
}

_VARIANT_SHORTHANDS: dict[str, tuple[str, str]] = {
    "lunar_0.16g": ("lunar_martian", "lunar_0.16g"),
    "martian_0.38g": ("lunar_martian", "martian_0.38g"),
}


def list_environments(include_variants: bool = False) -> list[str]:
    """Return available environment profile IDs (and optional variant shorthands)."""
    profiles = list(_BASE_PROFILE_FILES.keys())
    if include_variants:
        profiles.extend(_VARIANT_SHORTHANDS.keys())
    return profiles


def get_environment_path(profile_id: str) -> Path:
    """Resolve the JSON file path for a base environment profile or variant shorthand."""
    if profile_id in _BASE_PROFILE_FILES:
        return _BASE_PROFILE_FILES[profile_id]
    if profile_id in _VARIANT_SHORTHANDS:
        base_id, _ = _VARIANT_SHORTHANDS[profile_id]
        return _BASE_PROFILE_FILES[base_id]
    raise ValueError(
        f"Unknown environment profile '{profile_id}'. "
        f"Expected one of: {', '.join(list_environments(include_variants=True))}"
    )


def load_environment(profile_id: str, variant: str | None = None) -> dict[str, Any]:
    """Load, resolve variants, validate, and return a runtime environment dict."""
    resolved_profile_id = profile_id
    resolved_variant = variant

    if profile_id in _VARIANT_SHORTHANDS:
        base_id, shorthand_variant = _VARIANT_SHORTHANDS[profile_id]
        if variant is not None and variant != shorthand_variant:
            raise ValueError(
                f"Conflicting variant '{variant}' specified for shorthand profile '{profile_id}'"
            )
        resolved_profile_id = base_id
        resolved_variant = shorthand_variant

    env_path = get_environment_path(resolved_profile_id)
    raw = load_json_strict(env_path, schema_name="environment")
    validate_environment(raw)

    runtime = copy.deepcopy(raw)
    variants = runtime.pop("variants", None)

    if resolved_variant is not None:
        if not isinstance(variants, dict) or resolved_variant not in variants:
            available = sorted(variants.keys()) if isinstance(variants, dict) else []
            raise ValueError(
                f"Unknown variant '{resolved_variant}' for profile '{resolved_profile_id}'. "
                f"Available variants: {available}"
            )
        override = copy.deepcopy(variants[resolved_variant])
        for key in ("name", "body_preset", "description", "regime", "survival_thresholds"):
            if key in override:
                runtime[key] = override[key]

    validate_environment(runtime)
    return runtime


__all__ = [
    "get_environment_path",
    "list_environments",
    "load_environment",
]

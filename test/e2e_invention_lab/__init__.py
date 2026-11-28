"""Opaque-box E2E test infrastructure for the General Invention Lab (Phase 1)."""

from .cdp_driver import (
    HeadlessCDPSession,
    LocalStaticServer,
    StdlibWebSocketClient,
    discover_chromium_binary,
)
from .harness import (
    FIELDCRAFT_DEFAULT_BIN,
    INVENTION_LAB_DIR,
    LAB_DIR,
    REPO_ROOT,
    SCHEMAS_DIR,
    InventionLabCLI,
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

__all__ = [
    "FIELDCRAFT_DEFAULT_BIN",
    "HeadlessCDPSession",
    "INVENTION_LAB_DIR",
    "InventionLabCLI",
    "LAB_DIR",
    "LocalStaticServer",
    "REPO_ROOT",
    "SCHEMAS_DIR",
    "StdlibWebSocketClient",
    "assert_all_finite",
    "assert_deb_constraint_domination",
    "assert_fitness_parity",
    "assert_pareto_nondominated",
    "assert_valid_fitness_contract",
    "assert_zero_insect_farming",
    "discover_chromium_binary",
    "load_strict_json",
    "loads_strict_json",
    "validate_with_schema",
]

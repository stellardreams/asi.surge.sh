"""General Invention Lab — Phase 1 contracts and swappable environment profiles."""

from invention_lab.contracts import (
    ContractValidationError,
    SCHEMA_VERSION,
    load_json_strict,
    load_schema,
    parse_json_strict,
    validate_archive,
    validate_environment,
    validate_fitness,
    validate_genome,
)
from invention_lab.environments import (
    get_environment_path,
    list_environments,
    load_environment,
)

__all__ = [
    "ContractValidationError",
    "SCHEMA_VERSION",
    "get_environment_path",
    "list_environments",
    "load_environment",
    "load_json_strict",
    "load_schema",
    "parse_json_strict",
    "validate_archive",
    "validate_environment",
    "validate_fitness",
    "validate_genome",
]

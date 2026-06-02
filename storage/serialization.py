"""JSON serialization / deserialization for Household with schema versioning."""
from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from models import Household, SCHEMA_VERSION


def serialize_household(household: Household) -> str:
    """Serialize a Household to a JSON string."""
    data = json.loads(household.model_dump_json())
    data["schema_version"] = SCHEMA_VERSION
    return json.dumps(data, indent=2)


def deserialize_household(json_str: str) -> tuple[Household, list[str]]:
    """
    Deserialize a JSON string to a Household.

    Returns (Household, warnings) where warnings is a list of migration messages.
    Raises ValueError with a friendly message on failure.
    """
    warnings: list[str] = []
    try:
        data: dict[str, Any] = json.loads(json_str)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON file: {e}") from e

    file_version = data.get("schema_version", "unknown")
    if file_version != SCHEMA_VERSION:
        warnings.append(
            f"This file was saved with schema version {file_version!r}. "
            f"Current version is {SCHEMA_VERSION!r}. "
            "Some fields may have been ignored or defaulted."
        )

    # Future migrations: add elif blocks here as schema_version changes
    # e.g.: if file_version == "0.9": data = _migrate_0_9_to_1_0(data)

    try:
        household = Household.model_validate(data)
    except ValidationError as e:
        friendly = _friendly_validation_error(e)
        raise ValueError(f"Could not load scenario: {friendly}") from e

    return household, warnings


def _friendly_validation_error(e: ValidationError) -> str:
    """Convert Pydantic validation errors to a human-readable message."""
    lines = []
    for err in e.errors():
        loc = " → ".join(str(x) for x in err["loc"])
        msg = err["msg"]
        lines.append(f"  • {loc}: {msg}")
    return "\n".join(lines)

"""Validate extension output before any linked record is loaded."""

from typing import TypeGuard

DIMENSIONS = {"cost_center": "Cost Center", "project": "Project"}


def valid_dimensions(values: object, existing: dict[str, str]) -> TypeGuard[dict[str, str]]:
    """Return True if extension dimensions are non-empty allowed keys matching existing values."""
    return (
        isinstance(values, dict)
        and values.keys() <= DIMENSIONS.keys()
        and all(
            isinstance(name, str) and bool(name) and existing.get(field, name) == name
            for field, name in values.items()
        )
    )

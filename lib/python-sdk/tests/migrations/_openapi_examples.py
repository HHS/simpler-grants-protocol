"""Helpers for reading model examples from the published, versioned OpenAPI specs
in ``website/public/openapi/``."""

from __future__ import annotations

import copy
from functools import cache
from pathlib import Path
from typing import Any

import yaml

OPENAPI_DIR = Path(__file__).resolve().parents[4] / "website" / "public" / "openapi"


@cache
def _spec(version: str) -> dict[str, Any]:
    with (OPENAPI_DIR / f"openapi.{version}.yaml").open(encoding="utf-8") as file:
        return yaml.safe_load(file)


def load_example(version: str, model: str) -> dict[str, Any]:
    """Return a fresh copy of a model's example, e.g. ``("0.5.0", "FormBase")``."""
    schema = _spec(version)["components"]["schemas"].get(f"CommonGrants.Models.{model}")
    example = (schema or {}).get("example")
    if not example:
        raise LookupError(f"No {model} example in openapi.{version}.yaml")
    return copy.deepcopy(example)


def without(record: dict[str, Any], key: str) -> dict[str, Any]:
    """Return a shallow copy of a record without the given key."""
    return {k: v for k, v in record.items() if k != key}

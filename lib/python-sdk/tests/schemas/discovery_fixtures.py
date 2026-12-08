"""Version discovery wire fixtures, shared by the discovery tests and the schema check.

``cases()`` turns them into cases for ``scripts/check-award-fixtures.mjs``, which
checks them against the emitted Core v0.6 ``VersionDiscovery.yaml``: every valid
case is the JSON a Python model actually serialized with the wire recipe, never the
input payload, and the invalid controls are hand-written JSON the oracle must reject.

Uses only the public SDK surface, so it also runs against an installed wheel::

    python -m tests.schemas.discovery_fixtures <out.json>
"""

from __future__ import annotations

import json
import sys
from typing import Any

from pydantic import BaseModel

from common_grants_sdk.schemas import VersionDiscovery


def wire(model: BaseModel) -> dict:
    return model.model_dump(mode="json", by_alias=True, exclude_unset=True)


# The two ``examples`` from Core's ``VersionDiscovery.yaml``
FULL_EXAMPLE: dict[str, Any] = {
    "versions": ["0.3.0", "0.4.0", "0.5.0"],
    "defaultVersion": "0.4.0",
    "upcomingDefault": {"version": "0.5.0", "date": "2027-03-01T00:00:00Z"},
    "deprecated": {
        "0.3.0": {
            "deprecation": "2026-12-01T00:00:00Z",
            "sunset": "2027-06-01T00:00:00Z",
        }
    },
}

OPERATIONS_EXAMPLE: dict[str, Any] = {
    "versions": ["0.4.0"],
    "defaultVersion": "0.4.0",
    "operations": {
        "GET /common-grants/forms": {
            "versions": ["0.5.0"],
            "defaultVersion": "0.5.0",
        },
        "GET /common-grants/forms/{formId}": {
            "versions": ["0.4.0", "0.5.0"],
            "defaultVersion": "0.4.0",
        },
    },
}

MINIMAL: dict[str, Any] = {"versions": ["0.4.0"], "defaultVersion": "0.4.0"}

NO_SUNSET: dict[str, Any] = {
    "versions": ["0.3.0", "0.4.0"],
    "defaultVersion": "0.4.0",
    "deprecated": {"0.3.0": {"deprecation": "2026-12-01T00:00:00Z"}},
}

UNDECLARED_FIELDS: dict[str, Any] = {
    "versions": ["0.3.0", "0.4.0"],
    "defaultVersion": "0.4.0",
    "someNewField": {"a_b": 1},
    "upcomingDefault": {
        "version": "0.4.0",
        "date": "2027-03-01T00:00:00Z",
        "rolloutNote": "gradual",
    },
    "deprecated": {
        "0.3.0": {
            "deprecation": "2026-12-01T00:00:00Z",
            "replacement_hint": "0.4.0",
        }
    },
    "operations": {
        "GET /common-grants/forms": {
            "versions": ["0.5.0"],
            "defaultVersion": "0.5.0",
            "extraInfo": True,
        }
    },
}

DISCOVERIES: dict[str, dict[str, Any]] = {
    "full example": FULL_EXAMPLE,
    "operations example": OPERATIONS_EXAMPLE,
    "minimal": MINIMAL,
    "deprecated without sunset": NO_SUNSET,
    "undeclared fields": UNDECLARED_FIELDS,
}

# Explicit nulls on optional properties, which the models read as omitted.
NULL_OPTIONALS: dict[str, Any] = {
    **MINIMAL,
    "upcomingDefault": None,
    "deprecated": None,
    "operations": {
        "GET /common-grants/forms": {
            "versions": ["0.5.0"],
            "defaultVersion": "0.5.0",
            "deprecated": {
                "0.5.0": {"deprecation": "2026-12-01T00:00:00Z", "sunset": None}
            },
        }
    },
}

INVALID_DISCOVERIES: dict[str, dict[str, Any]] = {
    "deprecated key not a protocol version": {
        **MINIMAL,
        "deprecated": {"v0.3.0": {"deprecation": "2026-12-01T00:00:00Z"}},
    },
    "empty versions": {"versions": [], "defaultVersion": "0.4.0"},
    "missing defaultVersion": {"versions": ["0.4.0"]},
}


def cases() -> list[dict[str, Any]]:
    """Oracle cases built from what the Python models serialize."""
    out: list[dict[str, Any]] = []

    def case(name: str, data: Any, expect: str) -> None:
        out.append(
            {
                "name": name,
                "schemaId": "VersionDiscovery.yaml",
                "data": data,
                "expect": expect,
            }
        )

    for name, payload in DISCOVERIES.items():
        case(name, wire(VersionDiscovery.model_validate(payload)), "valid")
    case(
        "null optionals read as omitted",
        wire(VersionDiscovery.model_validate(NULL_OPTIONALS)),
        "valid",
    )
    for name, payload in INVALID_DISCOVERIES.items():
        case(f"control: {name}", payload, "invalid")
    return out


if __name__ == "__main__":
    with open(sys.argv[1], "w") as fh:
        json.dump(cases(), fh, indent=1)

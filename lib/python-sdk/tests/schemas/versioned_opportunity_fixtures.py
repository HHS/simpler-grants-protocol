"""Per-version opportunity wire fixtures for the experimental versioned schemas.

Shared by ``test_versioned_opportunities.py`` and the per-version OpenAPI check.
``cases()`` turns them into cases for
``scripts/check-versioned-opportunity-fixtures.mjs``, which validates each one
against ``website/public/openapi/openapi.<version>.yaml``: every valid case is the
JSON a versioned Python model actually serialized with the wire recipe, never the
input payload, and the invalid controls are hand-written JSON the oracle must
reject.

Uses only the public SDK surface, so it also runs against an installed wheel::

    python -m tests.schemas.versioned_opportunity_fixtures <out.json>
"""

from __future__ import annotations

import copy
import json
import sys
import warnings
from types import ModuleType
from typing import Any, Optional

from pydantic import BaseModel

from common_grants_sdk.extensions import CustomField, CustomFieldSet

with warnings.catch_warnings():
    # Importing the experimental package warns once by design; the fixtures opt in.
    warnings.simplefilter("ignore")
    from common_grants_sdk.experimental.schemas import v0_3, v0_4, v0_5, v0_6

from .opportunity_v05_fixtures import AWARD_REFS, CUSTOM_FIELDS, FUNDERS, IDENTIFIERS

# Protocol version -> its experimental schema module.
VERSIONS: dict[str, ModuleType] = {
    "0.3.0": v0_3,
    "0.4.0": v0_4,
    "0.5.0": v0_5,
    "0.6.0": v0_6,
}

# The versions that carry the Core v0.5 identifiers, funders and related awards.
V05_LINE = ("0.5.0", "0.6.0")

OPP_BASE = "CommonGrants.Models.OpportunityBase"
OPP_DETAILS = "CommonGrants.Models.OpportunityDetails"
OPP_REF = "CommonGrants.Models.OppRef"


class OpportunityFields(CustomFieldSet):
    """The consumer-declared opportunity custom fields used by the typed fixtures."""

    priority_score: Optional[CustomField[int]] = None


def wire(model: BaseModel) -> Any:
    """The documented wire recipe."""
    return model.model_dump(mode="json", by_alias=True, exclude_unset=True)


OPPORTUNITY_ID = "3b7c1f2e-9a4d-4e8b-b6f1-2d3c4b5a6978"

MINIMAL_OPPORTUNITY: dict[str, Any] = {
    "id": OPPORTUNITY_ID,
    "title": "Rural Broadband Expansion",
    "description": "Funds last-mile broadband infrastructure in rural counties.",
    "status": {"value": "open"},
    "createdAt": "2025-01-15T09:30:00Z",
    "lastModifiedAt": "2025-02-01T12:00:00Z",
}

# Every Core v0.4 opportunity property, with date-only key dates (event times are
# the documented #1319 plain-time discrepancy, exercised separately below).
RICH_OPPORTUNITY: dict[str, Any] = {
    **MINIMAL_OPPORTUNITY,
    "status": {"value": "open", "description": "Accepting applications"},
    "funding": {
        "details": "Up to 20 awards",
        "totalAmountAvailable": {"amount": "5000000.00", "currency": "USD"},
        "minAwardAmount": {"amount": "50000", "currency": "USD"},
        "maxAwardAmount": {"amount": "250000.00", "currency": "USD"},
        "minAwardCount": 5,
        "maxAwardCount": 20,
        "estimatedAwardCount": 12,
    },
    "keyDates": {
        "postDate": {
            "name": "Opportunity posted",
            "eventType": "singleDate",
            "date": "2025-01-15",
        },
        "closeDate": {
            "name": "Application deadline",
            "eventType": "singleDate",
            "date": "2025-04-30",
            "description": "Applications due by end of day",
        },
        "otherDates": {
            "questionPeriod": {
                "name": "Question period",
                "eventType": "dateRange",
                "startDate": "2025-01-20",
                "endDate": "2025-02-20",
            },
            "infoSessions": {
                "name": "Information sessions",
                "eventType": "other",
                "details": "Weekly webinars during the open period",
            },
        },
    },
    "acceptedApplicantTypes": [
        {"value": "government_county"},
        {"value": "custom", "customValue": "Tribal broadband cooperative"},
    ],
    "source": "https://grants.example.gov/opportunities/rural-broadband",
    "customFields": CUSTOM_FIELDS,
}

# A rich opportunity whose close date carries a plain clock time.
TIMED_OPPORTUNITY: dict[str, Any] = copy.deepcopy(RICH_OPPORTUNITY)
TIMED_OPPORTUNITY["keyDates"]["closeDate"]["time"] = "17:00:00"

# The Core v0.5 additions to an opportunity.
V05_ADDITIONS: dict[str, Any] = {"identifiers": IDENTIFIERS, "funders": FUNDERS}

REF: dict[str, Any] = {"id": OPPORTUNITY_ID, "title": MINIMAL_OPPORTUNITY["title"]}
REF_WITH_IDENTIFIERS: dict[str, Any] = {**REF, "identifiers": IDENTIFIERS}


def opportunities(version: str) -> dict[str, dict[str, Any]]:
    """Base payloads that parse and round-trip unchanged through ``version``."""
    out = {
        "minimal opportunity": MINIMAL_OPPORTUNITY,
        "rich opportunity": RICH_OPPORTUNITY,
    }
    if version in V05_LINE:
        out["rich opportunity with identifiers and funders"] = {
            **RICH_OPPORTUNITY,
            **V05_ADDITIONS,
        }
    return out


def details(version: str) -> dict[str, dict[str, Any]]:
    """Detail payloads that parse and round-trip unchanged through ``version``."""
    out = {
        "minimal details": MINIMAL_OPPORTUNITY,
        "rich details": RICH_OPPORTUNITY,
    }
    if version in V05_LINE:
        out["rich details with awards"] = {
            **RICH_OPPORTUNITY,
            **V05_ADDITIONS,
            "awards": AWARD_REFS,
        }
        out["empty awards"] = {**MINIMAL_OPPORTUNITY, "awards": []}
    return out


def refs(version: str) -> dict[str, dict[str, Any]]:
    """Reference payloads that parse and round-trip unchanged through ``version``."""
    out = {"reference": REF}
    if version in V05_LINE:
        out["reference with identifiers"] = REF_WITH_IDENTIFIERS
    return out


def with_value(
    payload: dict[str, Any], path: tuple[str | int, ...], value: Any
) -> dict[str, Any]:
    """A deep copy of ``payload`` with ``value`` set at ``path``."""
    out = copy.deepcopy(payload)
    target = out
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return out


def without(payload: dict[str, Any], key: str) -> dict[str, Any]:
    """A copy of ``payload`` with top-level ``key`` removed."""
    return {k: v for k, v in payload.items() if k != key}


# Hand-written wire JSON every version's published schema must reject.
INVALID_OPPORTUNITIES: dict[str, dict[str, Any]] = {
    "missing title": without(MINIMAL_OPPORTUNITY, "title"),
    "missing createdAt": without(MINIMAL_OPPORTUNITY, "createdAt"),
    "malformed id": with_value(MINIMAL_OPPORTUNITY, ("id",), "not-a-uuid"),
    "unknown status": with_value(MINIMAL_OPPORTUNITY, ("status", "value"), "paused"),
    "offset-less createdAt": with_value(
        MINIMAL_OPPORTUNITY, ("createdAt",), "2025-01-15T09:30:00"
    ),
    "malformed post date": with_value(
        RICH_OPPORTUNITY, ("keyDates", "postDate", "date"), "2025-13-01"
    ),
    "malformed source URL": with_value(RICH_OPPORTUNITY, ("source",), "not a url"),
}
INVALID_REFS: dict[str, dict[str, Any]] = {
    "reference missing title": without(REF, "title"),
    "reference malformed id": with_value(REF, ("id",), "not-a-uuid"),
}
# Only meaningful where the published schema declares the property.
INVALID_V05_OPPORTUNITIES: dict[str, dict[str, Any]] = {
    "funders missing primary": {
        **MINIMAL_OPPORTUNITY,
        "funders": {"otherOrgs": FUNDERS["otherOrgs"]},
    },
    "identifiers as a list": {**MINIMAL_OPPORTUNITY, "identifiers": []},
}
INVALID_V05_DETAILS: dict[str, dict[str, Any]] = {
    "award missing title": {
        **MINIMAL_OPPORTUNITY,
        "awards": [{"id": AWARD_REFS[0]["id"]}],
    },
    "awards as an object": {**MINIMAL_OPPORTUNITY, "awards": AWARD_REFS[0]},
}
INVALID_V05_REFS: dict[str, dict[str, Any]] = {
    "reference identifiers as a list": {**REF, "identifiers": []},
}


def cases() -> list[dict[str, Any]]:
    """Oracle cases built from what the versioned Python models serialize."""
    out: list[dict[str, Any]] = []

    def case(version: str, name: str, schema_name: str, data: Any, expect: str) -> None:
        out.append(
            {
                "name": f"v{version} {name}",
                "version": version,
                "schemaName": schema_name,
                "data": data,
                "expect": expect,
            }
        )

    for version, module in VERSIONS.items():
        base = module.OpportunityBase
        typed_base = base[OpportunityFields]
        detail = module.OpportunityDetails
        ref = module.OppRef

        for name, payload in opportunities(version).items():
            case(version, name, OPP_BASE, wire(base.model_validate(payload)), "valid")
            case(
                version,
                f"typed: {name}",
                OPP_BASE,
                wire(typed_base.model_validate(payload)),
                "valid",
            )
        for name, payload in details(version).items():
            case(
                version,
                f"details: {name}",
                OPP_DETAILS,
                wire(detail.model_validate(payload)),
                "valid",
            )
        if version != "0.3.0":
            for name, payload in refs(version).items():
                case(version, name, OPP_REF, wire(ref.model_validate(payload)), "valid")

        # A newer (v0.5-shaped) record read through this version's models.
        newer = {**RICH_OPPORTUNITY, **V05_ADDITIONS, "awards": AWARD_REFS}
        case(
            version,
            "newer record read as base",
            OPP_BASE,
            wire(base.model_validate(newer)),
            "valid",
        )
        case(
            version,
            "newer record read as details",
            OPP_DETAILS,
            wire(detail.model_validate(newer)),
            "valid",
        )

        # The #1319 plain-time discrepancy: valid by Core, rejected by the
        # emitted RFC 3339 full-time format.
        case(
            version,
            "close date with plain time",
            OPP_BASE,
            wire(base.model_validate(TIMED_OPPORTUNITY)),
            "plain-time",
        )

        for name, payload in INVALID_OPPORTUNITIES.items():
            case(version, f"control: {name}", OPP_BASE, payload, "invalid")
            case(version, f"details control: {name}", OPP_DETAILS, payload, "invalid")
        if version != "0.3.0":
            for name, payload in INVALID_REFS.items():
                case(version, f"control: {name}", OPP_REF, payload, "invalid")
        if version in V05_LINE:
            for name, payload in INVALID_V05_OPPORTUNITIES.items():
                case(version, f"control: {name}", OPP_BASE, payload, "invalid")
            for name, payload in INVALID_V05_DETAILS.items():
                case(version, f"control: {name}", OPP_DETAILS, payload, "invalid")
            for name, payload in INVALID_V05_REFS.items():
                case(version, f"control: {name}", OPP_REF, payload, "invalid")
    return out


if __name__ == "__main__":
    with open(sys.argv[1], "w") as fh:
        json.dump(cases(), fh, indent=1)

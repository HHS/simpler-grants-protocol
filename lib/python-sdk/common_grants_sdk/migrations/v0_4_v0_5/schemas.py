"""Schemas the ``v0.4.0`` to ``v0.5.0`` migration step validates against.

Each model types only the required fields and the fields the step translates,
and keeps every other property on the record (``extra="allow"``), so
out-of-contract data survives the step. Nested models reused from the stable SDK
keep the spec's strictness. Private to the migration steps and temporary:
replaced by the generated per-version schemas once
https://github.com/HHS/simpler-grants-protocol/issues/1449 lands.
"""

import re
from datetime import datetime
from typing import Annotated, Any, Literal, Optional
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BeforeValidator,
    StringConstraints,
    field_validator,
)

from common_grants_sdk.schemas.pydantic._contract import NonNullOptionals
from common_grants_sdk.schemas.pydantic.fields.identifier import OrgIds
from common_grants_sdk.schemas.pydantic.models.references import OppRef

from ..v0_3_v0_4.schemas import STEP_MODEL_CONFIG

# ############################################################################
# OrganizationBase
# ############################################################################


class OrgStatusV05(NonNullOptionals):
    """``OrgStatus`` at ``v0.5.0``."""

    model_config = STEP_MODEL_CONFIG

    value: Literal["active", "inactive", "custom"]
    custom_value: Optional[str] = None
    description: Optional[str] = None


class OrgRelationshipsV05(NonNullOptionals):
    """``OrgRelationships`` at ``v0.5.0``, which the step carries as-is."""

    model_config = STEP_MODEL_CONFIG


class OrganizationV05(NonNullOptionals):
    """``OrganizationBase`` at ``v0.5.0``, which adds ``status``, ``aliases`` and ``relationships``.

    Declared in full rather than subclassing ``OrganizationV04``, so a ``v0.5.0``
    instance is never accepted as-is where a ``v0.4.0`` record is expected.
    """

    model_config = STEP_MODEL_CONFIG

    id: UUID
    name: str
    identifiers: Optional[OrgIds] = None
    status: Optional[OrgStatusV05] = None
    aliases: Optional[list[Annotated[str, StringConstraints(min_length=1)]]] = None
    relationships: Optional[OrgRelationshipsV05] = None

    @field_validator("aliases")
    @classmethod
    def _aliases_unique(cls, aliases: Optional[list[str]]) -> Optional[list[str]]:
        if aliases is not None and len(set(aliases)) != len(aliases):
            raise ValueError("aliases must be unique")
        return aliases


# ############################################################################
# FormBase
# ############################################################################


# The calendar-date prefix of an ISO 8601 date-time; ``AwareDatetime`` validates
# the rest (calendar bounds, time parts and the required offset).
_ISO_DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}")


def _require_iso_str(value: Any) -> Any:
    """Reject input that lax ``AwareDatetime`` would otherwise coerce from a Unix
    epoch, whether a number or a numeric string; ``datetime`` objects still pass."""
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not _ISO_DATE_PREFIX.match(value):
        raise ValueError("must be an ISO 8601 datetime string")
    return value


# An ISO 8601 date-time with an offset, as Core's ``utcDateTime`` is on the wire.
IsoDateTime = Annotated[AwareDatetime, BeforeValidator(_require_iso_str)]


class _Timestamps(NonNullOptionals):
    """``SystemMetadata`` timestamps.

    ``AwareDatetime`` requires an offset but, unlike the stable ``UTCDateTime``,
    keeps the numeric offset the record carried rather than converting to UTC.
    Pydantic still normalizes formatting on dump (``.000Z`` becomes ``Z``), and
    Python's ``datetime`` truncates precision finer than a microsecond.
    """

    model_config = STEP_MODEL_CONFIG

    created_at: IsoDateTime
    last_modified_at: IsoDateTime


class FormV04(_Timestamps):
    """``FormBase`` at ``v0.4.0``, identified by ``name``."""

    id: UUID
    name: str


class FormV05(_Timestamps):
    """``FormBase`` at ``v0.5.0``, which renames ``name`` to ``title``."""

    id: UUID
    title: str


# ############################################################################
# CompetitionBase
# ############################################################################


class CompetitionStatus(NonNullOptionals):
    """``CompetitionStatus``, unchanged across ``v0.4.0`` and ``v0.5.0``."""

    model_config = STEP_MODEL_CONFIG

    value: Literal["open", "closed", "custom"]
    custom_value: Optional[str] = None
    description: Optional[str] = None


class FormsCollectionV04(NonNullOptionals):
    """``CompetitionForms`` at ``v0.4.0``."""

    model_config = STEP_MODEL_CONFIG

    forms: dict[str, FormV04]


class FormsCollectionV05(NonNullOptionals):
    """``CompetitionForms`` at ``v0.5.0``."""

    model_config = STEP_MODEL_CONFIG

    forms: dict[str, FormV05]


class _CompetitionCommon(_Timestamps):
    """The fields ``CompetitionBase`` shares across ``v0.4.0`` and ``v0.5.0``."""

    id: UUID
    title: str
    status: CompetitionStatus


class CompetitionV04(_CompetitionCommon):
    """``CompetitionBase`` at ``v0.4.0``, which points to its opportunity by ``opportunityId``."""

    opportunity_id: UUID
    forms: FormsCollectionV04


class CompetitionV05(_CompetitionCommon):
    """``CompetitionBase`` at ``v0.5.0``, which replaces ``opportunityId`` with an ``opportunity`` reference."""

    opportunity: OppRef
    forms: FormsCollectionV05

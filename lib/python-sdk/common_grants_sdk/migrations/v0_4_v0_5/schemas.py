"""Schemas the ``v0.4.0`` to ``v0.5.0`` migration step validates against.

Each model types only the required fields and the fields the step translates,
and keeps every other property on the record (``extra="allow"``), so
out-of-contract data survives the step. Nested models reused from the stable SDK
keep the spec's strictness. Private to the migration steps and temporary:
replaced by the generated per-version schemas once
https://github.com/HHS/simpler-grants-protocol/issues/1499 lands.
"""

from typing import Annotated, Literal, Optional
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, field_validator

from common_grants_sdk.schemas.pydantic.models.references import OppRef

from ..v0_3_v0_4.schemas import STEP_MODEL_CONFIG, OrganizationV04

# ############################################################################
# OrganizationBase
# ############################################################################


class OrgStatusV05(BaseModel):
    """``OrgStatus`` at ``v0.5.0``."""

    model_config = STEP_MODEL_CONFIG

    value: Literal["active", "inactive", "custom"]
    custom_value: Optional[str] = Field(default=None, alias="customValue")
    description: Optional[str] = None


class OrgRelationshipsV05(BaseModel):
    """``OrgRelationships`` at ``v0.5.0``, which the step carries as-is."""

    model_config = STEP_MODEL_CONFIG


class OrganizationV05(OrganizationV04):
    """``OrganizationBase`` at ``v0.5.0``, which adds ``status``, ``aliases`` and ``relationships``."""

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


class _Timestamps(BaseModel):
    """``SystemMetadata`` timestamps.

    ``AwareDatetime`` requires an offset but, unlike the stable ``UTCDateTime``,
    keeps the offset the record carried rather than converting to UTC.
    """

    model_config = STEP_MODEL_CONFIG

    created_at: AwareDatetime = Field(alias="createdAt")
    last_modified_at: AwareDatetime = Field(alias="lastModifiedAt")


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


class CompetitionStatus(BaseModel):
    """``CompetitionStatus``, unchanged across ``v0.4.0`` and ``v0.5.0``."""

    model_config = STEP_MODEL_CONFIG

    value: Literal["open", "closed", "custom"]
    custom_value: Optional[str] = Field(default=None, alias="customValue")
    description: Optional[str] = None


class FormsCollectionV04(BaseModel):
    """``CompetitionForms`` at ``v0.4.0``."""

    model_config = STEP_MODEL_CONFIG

    forms: dict[str, FormV04]


class FormsCollectionV05(BaseModel):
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

    opportunity_id: UUID = Field(alias="opportunityId")
    forms: FormsCollectionV04


class CompetitionV05(_CompetitionCommon):
    """``CompetitionBase`` at ``v0.5.0``, which replaces ``opportunityId`` with an ``opportunity`` reference."""

    opportunity: OppRef
    forms: FormsCollectionV05

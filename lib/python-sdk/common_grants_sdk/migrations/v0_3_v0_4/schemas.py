"""Schemas the ``v0.3.0`` to ``v0.4.0`` migration step validates against.

Each model types only the required fields and the fields the step translates,
and keeps every other property on the record (``extra="allow"``), so
out-of-contract data survives the step. Nested models reused from the stable SDK
keep the spec's strictness. Private to the migration steps and temporary:
replaced by the generated per-version schemas once
https://github.com/HHS/simpler-grants-protocol/issues/1449 lands.
"""

from typing import Annotated, Optional
from uuid import UUID

from pydantic import ConfigDict, StringConstraints

from common_grants_sdk.schemas.pydantic._contract import NonNullOptionals
from common_grants_sdk.schemas.pydantic.base import CAMEL_ALIASES
from common_grants_sdk.schemas.pydantic.fields.identifier import OrgIds

# Every step-private model keeps unknown properties and accepts both wire keys and
# Python field names. Generated camelCase aliases (not field-level ones) keep
# snake_case construction type-checking, as in the stable SDK models.
STEP_MODEL_CONFIG = ConfigDict(
    extra="allow", populate_by_name=True, alias_generator=CAMEL_ALIASES
)

# The ``v0.3.x`` identifier formats, which ``v0.4.0`` normalized without versioning
# the scalars, so the current SDK types reject these values.
EmployerTaxIdV03 = Annotated[str, StringConstraints(pattern=r"^[0-9]{2}-[0-9]{7}$")]
# Core 0.3.5's literal ``[A-z0-9]{12}`` also matched ``[\]^_` ``, a range typo;
# this intentionally narrows to ASCII alphanumerics.
SamUEIV03 = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9]{12}$")]


# ############################################################################
# OrganizationBase
# ############################################################################


class OrganizationV03(NonNullOptionals):
    """``OrganizationBase`` at ``v0.3.0``, with registry identifiers as top-level fields."""

    model_config = STEP_MODEL_CONFIG

    id: UUID
    name: str
    ein: Optional[EmployerTaxIdV03] = None
    uei: Optional[SamUEIV03] = None
    duns: Optional[str] = None


class OrganizationV04(NonNullOptionals):
    """``OrganizationBase`` at ``v0.4.0``, with registry identifiers under ``identifiers``."""

    model_config = STEP_MODEL_CONFIG

    id: UUID
    name: str
    identifiers: Optional[OrgIds] = None

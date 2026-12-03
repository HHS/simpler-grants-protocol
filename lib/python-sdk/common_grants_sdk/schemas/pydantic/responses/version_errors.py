"""Version error schemas for the CommonGrants API (ADR 0032).

Each detail is one entry in the ``errors`` array of a 400 or 406 error response;
the first entry describes the rejection.
Like the discovery models, they accept fields they don't declare.
"""

from enum import StrEnum
from typing import Annotated, Literal, Optional, Union

from pydantic import ConfigDict, Field

from ..base import CommonGrantsBaseModel
from ..types import ProtocolVersion


class VersionErrorScope(StrEnum):
    """Where a requested version isn't served: the whole API, or only the route called."""

    DEPLOYMENT = "deployment"
    OPERATION = "operation"


class VersionErrorDetailBase(CommonGrantsBaseModel):
    """Fields every version error detail carries."""

    model_config = ConfigDict(extra="allow")

    field: Literal["CG-Version"] = Field(..., description="Always ``CG-Version``")
    message: str = Field(..., description="Human-readable description of the problem")
    supported: list[ProtocolVersion] = Field(
        ...,
        min_length=1,
        description="The versions the route you called serves",
    )
    default_version: ProtocolVersion = Field(
        ...,
        description="The version the route you called serves when a request doesn't name one",
    )
    discovery: Optional[str] = Field(
        default=None,
        description="URL of the API's version discovery route, if it publishes one",
    )


class VersionMalformedDetail(VersionErrorDetailBase):
    """``CG-Version`` wasn't a ``MAJOR.MINOR.PATCH`` version. Sent with status 400."""

    code: Literal["version.malformed"]
    requested: str = Field(..., description="The raw header value received")


class VersionConflictDetail(VersionErrorDetailBase):
    """The request carried more than one ``CG-Version`` value. Sent with status 400."""

    code: Literal["version.conflict"]


class VersionUnsupportedDetail(VersionErrorDetailBase):
    """The requested version isn't served. Sent with status 406."""

    code: Literal["version.unsupported"]
    requested: ProtocolVersion = Field(..., description="The version requested")
    scope: VersionErrorScope = Field(
        ..., description="Whether the API or only this route doesn't serve it"
    )


class VersionRetiredDetail(VersionErrorDetailBase):
    """The requested version has been retired. Sent with status 406."""

    code: Literal["version.retired"]
    requested: ProtocolVersion = Field(..., description="The version requested")
    scope: VersionErrorScope = Field(
        ..., description="Whether the API or only this route retired it"
    )
    # Kept as the raw string so an unusual date format can't hide the version error
    sunset: str = Field(..., description="When the version was retired (RFC 3339)")


VersionErrorDetail = Annotated[
    Union[
        VersionMalformedDetail,
        VersionConflictDetail,
        VersionUnsupportedDetail,
        VersionRetiredDetail,
    ],
    Field(discriminator="code"),
]
"""Any one of the four version error details, discriminated on ``code``."""

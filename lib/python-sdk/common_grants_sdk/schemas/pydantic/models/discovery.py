"""Models for the version discovery response of ``GET /common-grants/versions``.

Unlike other Core models, these accept fields they don't declare, so new discovery
fields don't break older clients. Undeclared fields are kept on the parsed model
and serialized back unchanged. Like the award models, they read an explicit null
on an optional property as omitted.
"""

from typing import Optional

from pydantic import ConfigDict, Field

from .._contract import NonNullOptionals
from ..base import CommonGrantsBaseModel
from ..types import ProtocolVersion, UTCDateTime


class UpcomingDefault(NonNullOptionals, CommonGrantsBaseModel):
    """A scheduled change to the version a server serves by default."""

    model_config = ConfigDict(extra="allow")

    version: ProtocolVersion = Field(
        ...,
        description="The version that will become the default",
    )
    date: UTCDateTime = Field(
        ...,
        description="When the new default takes effect",
    )


class VersionRetirement(NonNullOptionals, CommonGrantsBaseModel):
    """The retirement schedule for a deprecated version."""

    model_config = ConfigDict(extra="allow")

    deprecation: UTCDateTime = Field(
        ...,
        description="When the version was or will be deprecated",
    )
    sunset: Optional[UTCDateTime] = Field(
        default=None,
        description="When the server will stop serving the version, if scheduled",
    )


class OperationVersions(NonNullOptionals, CommonGrantsBaseModel):
    """The versions a single route serves, when they differ from the API-wide values."""

    model_config = ConfigDict(extra="allow")

    versions: list[ProtocolVersion] = Field(
        ...,
        min_length=1,
        description="The versions this route serves",
    )
    default_version: ProtocolVersion = Field(
        ...,
        description=(
            "The version this route serves when a request doesn't name one,"
            " one of `versions`"
        ),
    )
    upcoming_default: Optional[UpcomingDefault] = Field(
        default=None,
        description=(
            "A scheduled change to this route's default version, if any."
            " Its `version` is one of `versions`"
        ),
    )
    deprecated: Optional[dict[ProtocolVersion, VersionRetirement]] = Field(
        default=None,
        description=(
            "Deprecated versions of this route, keyed by version, with their"
            " retirement schedule"
        ),
    )


class VersionDiscovery(NonNullOptionals, CommonGrantsBaseModel):
    """The protocol versions an API serves.

    The top-level fields describe every route that has no entry in ``operations``.
    """

    model_config = ConfigDict(extra="allow")

    versions: list[ProtocolVersion] = Field(
        ...,
        min_length=1,
        description="The versions every route without an `operations` entry serves",
    )
    default_version: ProtocolVersion = Field(
        ...,
        description=(
            "The version every route without an `operations` entry serves when a"
            " request doesn't name one, one of `versions`"
        ),
    )
    upcoming_default: Optional[UpcomingDefault] = Field(
        default=None,
        description=(
            "A scheduled change to the API-wide default version, if any."
            " Its `version` is one of `versions`"
        ),
    )
    deprecated: Optional[dict[ProtocolVersion, VersionRetirement]] = Field(
        default=None,
        description=(
            "Deprecated versions, keyed by version, with their retirement schedule."
            " Each key is written exactly as it appears in `versions`"
        ),
    )
    operations: Optional[dict[str, OperationVersions]] = Field(
        default=None,
        description=(
            "Routes whose versions differ from the API-wide values, keyed by method"
            " and path, such as `GET /common-grants/forms/{formId}`"
        ),
    )

"""Exception classes for the CommonGrants API client.

::

    APIError                         status, headers, parsed error body
    └── VersionError                 supported, default_version, discovery (optional)
        ├── VersionMalformedError    400 version.malformed; adds requested
        ├── VersionConflictError     400 version.conflict
        └── VersionUnsupportedError  406 version.unsupported; adds requested, scope
            └── VersionRetiredError  406 version.retired; adds sunset
    VersionMismatchError             client-side: served major.minor differs, or the
                                     CG-Version-Served value is malformed or folded
    UnconfirmedVersionError          client-side: no CG-Version-Served on a 2xx response
    VersionNegotiationError          client-side: negotiate() found no usable version
"""

from typing import Literal, Optional

import httpx
from pydantic import ValidationError

from ..schemas.pydantic.responses import Error
from ..schemas.pydantic.responses.version_errors import (
    VersionErrorDetail,
    VersionErrorScope,
    VersionMalformedDetail,
    VersionRetiredDetail,
    VersionUnsupportedDetail,
)


class APIError(Exception):
    """Exception raised when an API request fails.

    Attributes:
        error: Instance of pydantic Error class. A body that isn't an error
            envelope, such as a proxy's HTML page, becomes one with the raw text
            as its message.
        status: The HTTP status code, or 0 when no response was received
        headers: The response headers, or None when no response was received
    """

    def __init__(self, error: Error, headers: Optional[httpx.Headers] = None):
        """Initialize class instance.

        Args:
            error: Instance of pydantic Error class
            headers: The response headers, when a response was received
        """
        self.error = error
        self.status: int = error.status
        self.headers = headers
        super().__init__(error.message)

    def __str__(self) -> str:
        return f"{self.error.status}: {self.error.message}"


class VersionError(APIError):
    """Raised when the API rejects the requested protocol version (ADR 0032).

    Branch on the subclass or ``code``; retry with a version from ``supported``.
    ``VersionRetiredError`` subclasses ``VersionUnsupportedError``, so one check
    covers both.

    Attributes:
        error: The full error response
        detail: The version error detail that describes the rejection
        code: ``version.malformed``, ``version.conflict``, ``version.unsupported``,
            or ``version.retired``
        status: The HTTP status code (400 or 406)
        supported: The versions the route serves
        default_version: The version the route serves when none is requested
        requested: The version requested, when the error reports it
        scope: ``deployment`` or ``operation``, for unsupported and retired errors
        sunset: When the version was retired, as the raw RFC 3339 string
        discovery: URL of the API's version discovery route, if it publishes one
    """

    def __init__(
        self,
        error: Error,
        detail: VersionErrorDetail,
        status: int,
        headers: Optional[httpx.Headers] = None,
    ):
        """Initialize class instance.

        Args:
            error: The full error response
            detail: The version error detail that describes the rejection
            status: The HTTP status code of the response
            headers: The response headers
        """
        super().__init__(error, headers)
        self.detail = detail
        self.code: str = detail.code
        self.status = status
        self.supported: list[str] = detail.supported
        self.default_version: str = detail.default_version
        self.discovery: Optional[str] = detail.discovery
        self.requested: Optional[str] = None
        self.scope: Optional[VersionErrorScope] = None
        self.sunset: Optional[str] = None
        # Read only the fields each code defines; undeclared extras stay on detail
        if isinstance(
            detail,
            (VersionMalformedDetail, VersionUnsupportedDetail, VersionRetiredDetail),
        ):
            self.requested = detail.requested
        if isinstance(detail, (VersionUnsupportedDetail, VersionRetiredDetail)):
            self.scope = detail.scope
        if isinstance(detail, VersionRetiredDetail):
            self.sunset = detail.sunset

    def __str__(self) -> str:
        return f"{self.status} {self.code}: {self.detail.message}"


class VersionMalformedError(VersionError):
    """``CG-Version`` wasn't a ``MAJOR.MINOR.PATCH`` version (400 ``version.malformed``).

    Attributes:
        requested: The raw header value the server received
    """

    requested: str


class VersionConflictError(VersionError):
    """The request carried more than one ``CG-Version`` value (400 ``version.conflict``)."""


class VersionUnsupportedError(VersionError):
    """The requested version isn't served (406 ``version.unsupported``).

    Also the base of ``VersionRetiredError``: ADR 0032 handles both the same way.

    Attributes:
        requested: The version requested
        scope: ``deployment`` or ``operation``
    """

    requested: str
    scope: VersionErrorScope


class VersionRetiredError(VersionUnsupportedError):
    """The requested version has been retired (406 ``version.retired``).

    Attributes:
        sunset: When the version was retired, as the raw RFC 3339 string
    """

    sunset: str


_VERSION_ERROR_CLASSES: dict[str, type[VersionError]] = {
    "version.malformed": VersionMalformedError,
    "version.conflict": VersionConflictError,
    "version.unsupported": VersionUnsupportedError,
    "version.retired": VersionRetiredError,
}


def version_error_for(
    error: Error,
    detail: VersionErrorDetail,
    status: int,
    headers: Optional[httpx.Headers] = None,
) -> VersionError:
    """Build the ``VersionError`` subclass matching ``detail.code``."""
    cls = _VERSION_ERROR_CLASSES[detail.code]
    return cls(error, detail, status, headers)


class VersionMismatchError(Exception):
    """Raised when the API serves a different major or minor protocol version.

    A patch difference is allowed. Also raised when ``CG-Version-Served`` is
    malformed (not ``MAJOR.MINOR.PATCH`` with no leading zeros) or folds several
    values into one header.

    Attributes:
        requested: The version the request sent
        served: The version the API reported in ``CG-Version-Served``
    """

    def __init__(self, requested: str, served: str):
        """Initialize class instance.

        Args:
            requested: The version the request sent
            served: The version the API reported in ``CG-Version-Served``
        """
        self.requested = requested
        self.served = served
        super().__init__(
            f"Requested protocol version {requested} but the API served {served}"
        )


class UnconfirmedVersionError(Exception):
    """Raised when a successful response doesn't confirm the requested version.

    Raised for a 2xx response to a ``/common-grants/`` route that has no
    ``CG-Version-Served`` header, when ``unconfirmed_version`` resolves to
    ``"error"`` (the default from ``0.6.0``).

    Attributes:
        requested: The version the request sent
    """

    def __init__(self, requested: str):
        """Initialize class instance.

        Args:
            requested: The version the request sent
        """
        self.requested = requested
        super().__init__(
            f"Requested protocol version {requested} but the response has no "
            "CG-Version-Served header, so the version it was served at is "
            "unconfirmed. Either the server predates version negotiation, or this "
            "is a cross-origin response whose Access-Control-Expose-Headers "
            "doesn't include CG-Version-Served. Request an earlier version, or set "
            'unconfirmed_version to "warn" or "allow" to read it anyway.'
        )


NegotiationFailure = Literal["discovery_not_found", "no_supported_version"]


class VersionNegotiationError(Exception):
    """Raised by ``negotiate()`` when no protocol version can be picked.

    Attributes:
        reason: ``discovery_not_found`` when the API has no discovery document
            (404), ``no_supported_version`` when it lists no version the SDK
            supports
        server_versions: The versions the API lists; empty on 404
        supported_versions: The versions the SDK supports
    """

    def __init__(
        self,
        reason: NegotiationFailure,
        server_versions: tuple[str, ...],
        supported_versions: tuple[str, ...],
    ):
        """Initialize class instance.

        Args:
            reason: Why negotiation failed
            server_versions: The versions the API lists
            supported_versions: The versions the SDK supports
        """
        self.reason: NegotiationFailure = reason
        self.server_versions = tuple(server_versions)
        self.supported_versions = tuple(supported_versions)
        supported = ", ".join(self.supported_versions)
        if reason == "discovery_not_found":
            message = (
                "Cannot negotiate a protocol version: the API has no discovery "
                "document (GET /common-grants/versions returned 404). Pick a version "
                f"with for_version(). Supported versions: {supported}."
            )
        else:
            message = (
                "Cannot negotiate a protocol version: the API serves "
                f"{', '.join(self.server_versions)} and the SDK supports {supported}."
            )
        super().__init__(message)


_MAX_MESSAGE_LENGTH = 1000


def _truncate(text: str) -> str:
    if len(text) <= _MAX_MESSAGE_LENGTH:
        return text
    return text[:_MAX_MESSAGE_LENGTH] + "..."


def raise_api_error(httpx_error: httpx.HTTPError) -> None:
    """Convert httpx error to APIError instance.

    Args:
        httpx_error: An httpx.HTTPError instance

    Raises:
        APIError: Instance of APIError class
    """

    # Handle errors that contain HTTP response (i.e. the server received the request)
    if isinstance(httpx_error, httpx.HTTPStatusError):
        response = httpx_error.response
        try:
            error = Error.model_validate_json(response.text)
        except ValidationError:
            # Not an error envelope (e.g. a gateway's HTML page): use the raw text
            error = Error(
                message=_truncate(response.text) or response.reason_phrase,
                errors=[],
            )
        # The HTTP status is what failed; a body status can be missing or stale
        error.status = response.status_code
        raise APIError(error, response.headers) from httpx_error

    # Handle errors that do not contain HTTP responses (e.g. network errors etc.)
    raise APIError(
        Error(
            status=0,
            message=str(httpx_error),
            errors=[],
        )
    )

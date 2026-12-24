"""Exception classes for the CommonGrants API client.

::

    APIError                         status, message, headers, error (optional)
    └── VersionError                 supported, default_version, discovery (optional)
        ├── VersionMalformedError    400 version.malformed; adds requested
        ├── VersionConflictError     400 version.conflict
        └── VersionUnsupportedError  406 version.unsupported; adds requested, scope
            └── VersionRetiredError  406 version.retired; adds sunset
    VersionMismatchError             client-side: served major.minor differs on a 2xx
                                     response, or the CG-Version-Served value is
                                     malformed or folded
    UnconfirmedVersionError          client-side: no CG-Version-Served on a 2xx response
    VersionNegotiationError          client-side: negotiate() found no overlapping version
"""

import json
from typing import Any, Optional, overload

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
    """Exception raised when an API request fails, or succeeds without a JSON body.

    For a 2xx response whose body isn't valid JSON, ``status`` is that 2xx status,
    ``error`` is None, and ``message`` names the ``Content-Type`` but never quotes
    the body, which could hold grant or applicant data.

    Attributes:
        status: The HTTP status code, or 0 when no response was received
        message: A human-readable description: the error envelope's message, the
            body text or HTTP reason phrase of a non-2xx response that isn't an
            envelope, a note that a 2xx body isn't JSON, or the transport error
            when no response was received
        headers: The response headers, or None when no response was received
        error: The parsed ``Error`` body when the response matched the CommonGrants
            error envelope, otherwise None (such as a proxy's HTML page, an empty
            body, or a network failure)
    """

    @overload
    def __init__(
        self,
        error: Error,
        headers: Optional[httpx.Headers] = None,
        *,
        status: Optional[int] = None,
        message: Optional[str] = None,
    ) -> None: ...

    @overload
    def __init__(
        self,
        error: None = None,
        headers: Optional[httpx.Headers] = None,
        *,
        status: int,
        message: str,
    ) -> None: ...

    def __init__(
        self,
        error: Optional[Error] = None,
        headers: Optional[httpx.Headers] = None,
        *,
        status: Optional[int] = None,
        message: Optional[str] = None,
    ) -> None:
        """Initialize class instance.

        Args:
            error: The parsed ``Error`` body, or None when the response wasn't an
                error envelope or no response was received
            headers: The response headers, when a response was received
            status: The HTTP status code; defaults to ``error.status``. Required
                when ``error`` is None
            message: The error message; defaults to ``error.message``. Required
                when ``error`` is None

        Raises:
            ValueError: If ``error`` is None and ``status`` or ``message`` is missing
        """
        if error is None:
            if status is None or message is None:
                raise ValueError("status and message are required when error is None")
            resolved_status = status
            resolved_message = message
        else:
            resolved_status = error.status if status is None else status
            resolved_message = error.message if message is None else message
        self.error: Optional[Error] = error
        self.status: int = resolved_status
        self.message: str = resolved_message
        self.headers: Optional[httpx.Headers] = headers
        super().__init__(resolved_message)

    def __str__(self) -> str:
        return f"{self.status}: {self.message}"


class VersionError(APIError):
    """Raised when the API rejects the requested protocol version (ADR 0032).

    Branch on the subclass or ``code``; retry with a version from ``supported``.
    ``VersionRetiredError`` subclasses ``VersionUnsupportedError``, so one check
    covers both.

    Attributes:
        error: The full error response; never None on a version error
        detail: The version error detail that describes the rejection
        code: ``version.malformed``, ``version.conflict``, ``version.unsupported``,
            or ``version.retired``
        status: The HTTP status code (400 or 406)
        message: The version rejection description (``detail.message``)
        supported: The versions the route serves
        default_version: The version the route serves when none is requested
        requested: The version requested, when the error reports it
        scope: ``deployment`` or ``operation``, for unsupported and retired errors
        sunset: When the version was retired, as the raw RFC 3339 string
        discovery: URL of the API's version discovery route, if it publishes one
    """

    error: Error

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
        super().__init__(error, headers, status=status, message=detail.message)
        self.error = error
        self.detail = detail
        self.code: str = detail.code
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
        return f"{self.status} {self.code}: {self.message}"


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


# Longer CG-Version-Served values are malformed
MAX_SERVED_VERSION_LENGTH = 32


class VersionMismatchError(Exception):
    """Raised when a successful response is served at a different major or minor version.

    A patch difference is allowed. Also raised when ``CG-Version-Served`` is
    malformed (not ``MAJOR.MINOR.PATCH`` with no leading zeros, or longer than 32
    characters) or folds several values into one header.

    Attributes:
        requested: The version the request sent
        served: The version the API reported in ``CG-Version-Served``, in full; the
            message cuts it to 32 characters
    """

    def __init__(self, requested: str, served: str):
        """Initialize class instance.

        Args:
            requested: The version the request sent
            served: The version the API reported in ``CG-Version-Served``
        """
        self.requested = requested
        self.served = served
        shown = served
        if len(served) > MAX_SERVED_VERSION_LENGTH:
            shown = served[:MAX_SERVED_VERSION_LENGTH] + "..."
        super().__init__(
            f"Requested protocol version {requested} but the API served {shown}"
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


class VersionNegotiationError(Exception):
    """Raised by ``negotiate()`` when the API lists no top-level version the SDK supports.

    Attributes:
        server_versions: The top-level versions the API lists
        supported_versions: The versions the SDK supports
    """

    def __init__(
        self,
        server_versions: tuple[str, ...],
        supported_versions: tuple[str, ...],
    ):
        """Initialize class instance.

        Args:
            server_versions: The top-level versions the API lists
            supported_versions: The versions the SDK supports
        """
        self.server_versions = server_versions
        self.supported_versions = supported_versions
        super().__init__(
            "Cannot negotiate a protocol version: the API lists "
            f"{', '.join(self.server_versions)} and the SDK supports "
            f"{', '.join(self.supported_versions)}."
        )


_MAX_MESSAGE_LENGTH = 1000


def _truncate(text: str) -> str:
    if len(text) <= _MAX_MESSAGE_LENGTH:
        return text
    return text[:_MAX_MESSAGE_LENGTH] + "..."


def decode_json(response: httpx.Response) -> Any:
    """Decode a 2xx response body as JSON.

    Raises:
        APIError: If the body can't be decoded. The message never includes body
            text, which could hold grant or applicant data.
    """
    try:
        result = response.json()
        # json() accepts surrogates encoded as UTF-8, which is invalid
        response.content.decode(json.detect_encoding(response.content))
        return result
    # JSONDecodeError and UnicodeDecodeError are both ValueErrors; a deeply nested
    # body raises RecursionError
    except (ValueError, RecursionError) as exc:
        content_type = (response.headers.get("content-type") or "").strip()
        message = "Expected a JSON response body"
        if not response.content.strip():
            message += ", got an empty body"
        if content_type:
            message += f" (Content-Type: {content_type})"
        raise APIError(
            None, response.headers, status=response.status_code, message=message
        ) from exc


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
            message = (
                _truncate(response.text.strip())
                or response.reason_phrase
                or f"HTTP {response.status_code}"
            )
            raise APIError(
                None, response.headers, status=response.status_code, message=message
            ) from httpx_error
        # The HTTP status is what failed; a body status can be missing or stale
        error.status = response.status_code
        raise APIError(error, response.headers) from httpx_error

    # Handle errors that do not contain HTTP responses (e.g. network errors etc.)
    raise APIError(
        None, status=0, message=str(httpx_error) or type(httpx_error).__name__
    )

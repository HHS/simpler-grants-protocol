"""Exception classes for the CommonGrants API client."""

from typing import Optional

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
        error: Instance of pydantic Error class
    """

    def __init__(self, error: Error):
        """Initialize class instance.

        Args:
            error: Instance of pydantic Error class
        """
        self.error = error
        super().__init__(error.message)

    def __str__(self) -> str:
        return f"{self.error.status}: {self.error.message}"


class VersionError(APIError):
    """Raised when the API rejects the requested protocol version (ADR 0032).

    Branch on ``code``; retry with a version from ``supported``. Treat
    ``version.retired`` and ``version.unsupported`` the same way.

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

    def __init__(self, error: Error, detail: VersionErrorDetail, status: int):
        """Initialize class instance.

        Args:
            error: The full error response
            detail: The version error detail that describes the rejection
            status: The HTTP status code of the response
        """
        super().__init__(error)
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


class VersionMismatchError(Exception):
    """Raised when the API serves a different major or minor protocol version.

    A patch difference is allowed.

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
        raise APIError(error) from httpx_error

    # Handle errors that do not contain HTTP responses (e.g. network errors etc.)
    raise APIError(
        Error(
            status=0,
            message=str(httpx_error),
            errors=[],
        )
    )

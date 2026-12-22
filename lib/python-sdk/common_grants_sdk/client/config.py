"""Configuration management for the CommonGrants HTTP client."""

import os
from typing import Literal, Optional, cast, get_args

from .lifecycle import OnVersionLifecycle, is_protocol_version

UnconfirmedVersionPolicy = Literal["error", "warn", "allow"]
"""How the client treats a successful response with no ``CG-Version-Served``."""


class Config:
    """Configuration for CommonGrants client."""

    DEFAULT_PAGE_SIZE = 100
    DEFAULT_TIMEOUT = 10.0
    LIST_ITEMS_LIMIT = 1000

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: Optional[float] = None,
        page_size: Optional[int] = None,
        list_items_limit: Optional[int] = LIST_ITEMS_LIMIT,
        version: Optional[str] = None,
        unconfirmed_version: Optional[UnconfirmedVersionPolicy] = None,
        on_version_lifecycle: OnVersionLifecycle = None,
    ):
        """Initialize configuration.

        Args:
            base_url: Base URL for the API
            api_key: API key for authentication. Optional: without one (and
                without ``CG_API_KEY``) the client sends no credentials, which is
                enough for discovery and public APIs.
            timeout: Request timeout in seconds
            page_size: Response max page size
            list_items_limit: Maximum items to fetch when auto-paginating
            version: Protocol version to request (e.g. ``"0.6.0"``), sent as the
                ``CG-Version`` header on protocol routes. When unset, no header is
                sent and the API serves its default version.
            unconfirmed_version: What to do when a successful protocol response
                doesn't confirm the requested version with ``CG-Version-Served``:
                ``"error"`` raises ``UnconfirmedVersionError``, ``"warn"`` logs one
                warning per base URL and version and reads the response, and
                ``"allow"`` reads it silently. When None, ``"warn"`` for versions
                before ``0.6.0`` (their servers predate the header) and ``"error"``
                from ``0.6.0``.
            on_version_lifecycle: Called with every protocol response that carries
                ``Deprecation``, ``Sunset`` or a lifecycle ``Link`` relation. When
                None, the client logs one warning per base URL, served version and
                actionable signal (``deprecation``, ``sunset`` or
                ``successor-version``) to the ``common_grants_sdk.client`` logger;
                a ``version-history`` link alone reaches only a configured
                callback. Pass ``False`` to turn that off.

        Raises:
            ValueError: If base_url is missing or isn't http(s), version isn't a
                ``MAJOR.MINOR.PATCH`` protocol version, unconfirmed_version isn't
                ``"error"``, ``"warn"`` or ``"allow"``, or on_version_lifecycle
                isn't a callable, None or False.
        """

        # set base_url value from param or env var
        base_url_value = (
            base_url if base_url is not None else os.getenv("CG_API_BASE_URL")
        )
        if not base_url_value:
            raise ValueError("base_url is required")
        if not base_url_value.startswith(("http://", "https://")):
            raise ValueError("base_url must start with http:// or https://")
        # use type narrowing to avoid type validation errors in client
        self.base_url: str = cast(str, base_url_value)

        # set api_key value from param or env var; None means no credentials
        api_key_value = api_key if api_key is not None else os.getenv("CG_API_KEY")
        self.api_key: Optional[str] = api_key_value or None

        # set timeout value from param, env var, or default
        timeout_value = timeout or float(
            os.getenv("CG_API_TIMEOUT", self.DEFAULT_TIMEOUT)
        )
        # use type narrowing to avoid type validation errors in client
        self.timeout: float = cast(float, timeout_value)

        # set page_size value from param, env var, or default
        page_size_value = page_size or int(
            os.getenv("CG_API_PAGE_SIZE", self.DEFAULT_PAGE_SIZE)
        )
        # use type narrowing to avoid type validation errors in client
        self.page_size: int = cast(int, page_size_value)

        # set list_items_limit value from param, env var, or default
        list_items_limit = list_items_limit or int(
            os.getenv("CG_API_LIST_ITEMS_LIMIT", self.LIST_ITEMS_LIMIT)
        )
        # use type narrowing to avoid type validation errors in client
        self.list_items_limit: int = cast(int, list_items_limit)

        # set version value from param or env var; None means no CG-Version header
        version_value = version if version is not None else os.getenv("CG_API_VERSION")
        if version_value is not None and not is_protocol_version(version_value):
            raise ValueError(
                f'Invalid version: "{version_value}". '
                'Must be a protocol version such as "0.6.0".'
            )
        self.version: Optional[str] = version_value

        if unconfirmed_version is not None and unconfirmed_version not in get_args(
            UnconfirmedVersionPolicy
        ):
            raise ValueError(
                f'Invalid unconfirmed_version: "{unconfirmed_version}". '
                'Must be "error", "warn" or "allow".'
            )
        self.unconfirmed_version: Optional[UnconfirmedVersionPolicy] = (
            unconfirmed_version
        )
        if (
            on_version_lifecycle is not None
            and on_version_lifecycle is not False
            and not callable(on_version_lifecycle)
        ):
            raise ValueError(
                f"Invalid on_version_lifecycle: {on_version_lifecycle!r}. "
                "Must be a callable, None or False."
            )
        self.on_version_lifecycle: OnVersionLifecycle = on_version_lifecycle

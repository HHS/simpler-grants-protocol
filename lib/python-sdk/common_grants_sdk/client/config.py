"""Configuration management for the CommonGrants HTTP client."""

import os
from typing import Optional, cast

from pydantic import TypeAdapter, ValidationError

from ..schemas.pydantic.types import ProtocolVersion

_PROTOCOL_VERSION = TypeAdapter(ProtocolVersion)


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

        Raises:
            ValueError: If base_url is missing or isn't http(s), or version isn't
                a ``MAJOR.MINOR.PATCH`` protocol version.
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
        if version_value is not None:
            try:
                _PROTOCOL_VERSION.validate_python(version_value)
            except ValidationError:
                raise ValueError(
                    f'Invalid version: "{version_value}". '
                    'Must be a protocol version such as "0.6.0".'
                ) from None
        self.version: Optional[str] = version_value

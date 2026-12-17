"""Client module for the CommonGrants API."""

from .auth import Auth
from .client import BaseClient, Client
from .config import Config
from .exceptions import (
    APIError,
    VersionConflictError,
    VersionError,
    VersionMalformedError,
    VersionMismatchError,
    VersionRetiredError,
    VersionUnsupportedError,
)
from .results import ListResult, ParseFailure, SearchResult, parse_batch

__all__ = [
    "APIError",
    "Auth",
    "BaseClient",
    "Client",
    "Config",
    "ListResult",
    "ParseFailure",
    "SearchResult",
    "VersionConflictError",
    "VersionError",
    "VersionMalformedError",
    "VersionMismatchError",
    "VersionRetiredError",
    "VersionUnsupportedError",
    "parse_batch",
]

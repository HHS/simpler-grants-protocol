"""Client module for the CommonGrants API."""

from .auth import Auth
from .client import BaseClient, Client
from .config import Config
from .exceptions import APIError, VersionError, VersionMismatchError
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
    "VersionError",
    "VersionMismatchError",
    "parse_batch",
]

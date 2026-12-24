"""Client module for the CommonGrants API."""

from .auth import Auth
from .client import BaseClient, Client
from .config import Config, UnconfirmedVersionPolicy
from .exceptions import (
    APIError,
    UnconfirmedVersionError,
    VersionConflictError,
    VersionError,
    VersionMalformedError,
    VersionMismatchError,
    VersionNegotiationError,
    VersionRetiredError,
    VersionUnsupportedError,
)
from .lifecycle import (
    VersionLifecycleDate,
    VersionLifecycleEvent,
    VersionLifecycleHandler,
    VersionLifecycleSignal,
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
    "UnconfirmedVersionError",
    "UnconfirmedVersionPolicy",
    "VersionConflictError",
    "VersionError",
    "VersionLifecycleDate",
    "VersionLifecycleEvent",
    "VersionLifecycleHandler",
    "VersionLifecycleSignal",
    "VersionMalformedError",
    "VersionMismatchError",
    "VersionNegotiationError",
    "VersionRetiredError",
    "VersionUnsupportedError",
    "parse_batch",
]

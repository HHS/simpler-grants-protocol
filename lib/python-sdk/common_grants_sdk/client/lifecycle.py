"""Version lifecycle signals (ADR 0032): ``Deprecation``, ``Sunset`` and ``Link``.

The client reads these headers from protocol responses into a
``VersionLifecycleEvent`` and passes it to ``on_version_lifecycle``. With no
callback, it logs one warning per base URL, served version and actionable signal
(``deprecation``, ``sunset`` or ``successor-version``) through the
``common_grants_sdk.client`` logger; a ``version-history`` link alone reaches
only a configured callback.
"""

from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable, Literal, Optional, Union, get_args

import httpx
from pydantic import TypeAdapter, ValidationError

from ..schemas.pydantic.types import ProtocolVersion
from .exceptions import MAX_SERVED_VERSION_LENGTH

logger = logging.getLogger("common_grants_sdk.client")

VersionLifecycleSignal = Literal[
    "deprecation", "sunset", "successor-version", "version-history"
]

_PROTOCOL_VERSION: TypeAdapter[str] = TypeAdapter(ProtocolVersion)


def is_protocol_version(value: str) -> bool:
    """Whether ``value`` is a ``MAJOR.MINOR.PATCH`` protocol version with no leading zeros."""
    try:
        _PROTOCOL_VERSION.validate_python(value)
    except ValidationError:
        return False
    return True


def is_served_version(value: str) -> bool:
    """Whether a ``CG-Version-Served`` value is a protocol version of bounded length."""
    return len(value) <= MAX_SERVED_VERSION_LENGTH and is_protocol_version(value)


def reported_base_url(base_url: str) -> str:
    """``base_url`` for logs and events: no userinfo and no trailing slashes."""
    url = httpx.URL(base_url)
    if url.userinfo:
        base_url = str(url.copy_with(username="", password=""))
    return base_url.rstrip("/")


_SIGNALS: tuple[VersionLifecycleSignal, ...] = get_args(VersionLifecycleSignal)


@dataclass(frozen=True)
class VersionLifecycleDate:
    """A lifecycle date header: the raw value and, when it parses, the date."""

    raw: str
    date: Optional[datetime] = None


@dataclass(frozen=True)
class VersionLifecycleEvent:
    """The lifecycle headers of one protocol response.

    Carries routes, versions and dates only, never response bodies.

    Attributes:
        base_url: The client's base URL, without userinfo
        path: The request path, without the query string
        status: The HTTP status of the response
        requested_version: The version sent in ``CG-Version``, if any
        served_version: The version in ``CG-Version-Served``, if any
        signals: The signals present, in a fixed order
        deprecation: ``Deprecation``: ``@<unix-timestamp>`` or an HTTP-date, else kept raw
        sunset: ``Sunset``: an HTTP-date
        links: Targets of the lifecycle ``Link`` relations, as sent
    """

    base_url: str
    path: str
    status: int
    signals: tuple[VersionLifecycleSignal, ...]
    requested_version: Optional[str] = None
    served_version: Optional[str] = None
    deprecation: Optional[VersionLifecycleDate] = None
    sunset: Optional[VersionLifecycleDate] = None
    links: dict[str, str] = field(default_factory=dict)


VersionLifecycleHandler = Callable[[VersionLifecycleEvent], None]
"""A callback that receives lifecycle events."""

OnVersionLifecycle = Union[VersionLifecycleHandler, Literal[False], None]
"""``on_version_lifecycle``: a callback, ``None`` to log by default, or ``False`` to
turn the default logging off."""


# The three RFC 9110 HTTP-date forms, matching the TypeScript SDK; anything else is kept raw
_IMF_OR_RFC850_DATE = re.compile(
    r"[A-Za-z]{3,9}, \d{2}[ -][A-Za-z]{3}[ -]\d{2,4} \d{2}:\d{2}:\d{2} GMT", re.ASCII
)
_ASCTIME_DATE = re.compile(
    r"[A-Za-z]{3} [A-Za-z]{3} [ \d]\d \d{2}:\d{2}:\d{2} \d{4}", re.ASCII
)


def _parse_http_date(raw: str) -> VersionLifecycleDate:
    value = raw.strip()
    if not (_IMF_OR_RFC850_DATE.fullmatch(value) or _ASCTIME_DATE.fullmatch(value)):
        return VersionLifecycleDate(raw=raw)
    try:
        parsed = parsedate_to_datetime(value)
    except (OverflowError, TypeError, ValueError, IndexError):
        return VersionLifecycleDate(raw=raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return VersionLifecycleDate(raw=raw, date=parsed)


def _parse_deprecation(raw: str) -> VersionLifecycleDate:
    """``@<seconds>`` (RFC 9745), else an HTTP-date, else raw only."""
    match = re.fullmatch(r"@(-?\d+)", raw.strip(), re.ASCII)
    if match:
        try:
            date = datetime.fromtimestamp(int(match.group(1)), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return VersionLifecycleDate(raw=raw)
        return VersionLifecycleDate(raw=raw, date=date)
    return _parse_http_date(raw)


# The start of a link-value (its target is unset when unclosed), a rel parameter, or
# any other quoted string. Quoted strings are consumed whole, so their content is
# never read as a link or a parameter; an unclosed one runs to the end.
_LINK_TOKEN = re.compile(
    r',\s*<(?:([^<>]*)>)?|;\s*rel\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^\s;,"]+))'
    r'|"(?:[^"\\]|\\.)*"?',
    re.IGNORECASE | re.DOTALL,
)


def _parse_links(header: str) -> dict[str, str]:
    """The lifecycle relations of a ``Link`` header (RFC 8288)."""
    links: dict[str, str] = {}
    target: Optional[str] = None
    # The leading comma makes the first link-value start like the others
    for match in _LINK_TOKEN.finditer(f",{header}"):
        uri, quoted_rel, bare_rel = match.groups()
        if match.group().startswith(","):
            target = uri
        rel = bare_rel if quoted_rel is None else quoted_rel
        if rel is None or target is None:
            continue
        for relation in rel.lower().split():
            if relation in _SIGNALS and relation not in links:
                links[relation] = target
        # Only a link's first rel parameter counts
        target = None
    return links


def read_lifecycle(
    headers: httpx.Headers,
    *,
    base_url: str,
    path: str,
    status: int,
    requested_version: Optional[str],
) -> Optional[VersionLifecycleEvent]:
    """Build a lifecycle event from response headers, or None when there is none."""
    deprecation_header = (headers.get("Deprecation") or "").strip()
    sunset_header = (headers.get("Sunset") or "").strip()
    # httpx joins repeated Link headers into one comma-separated value
    link_header = headers.get("Link")
    links = _parse_links(link_header) if link_header else {}
    deprecation = _parse_deprecation(deprecation_header) if deprecation_header else None
    sunset = _parse_http_date(sunset_header) if sunset_header else None

    signals: tuple[VersionLifecycleSignal, ...] = tuple(
        signal
        for signal in _SIGNALS
        if signal in links
        or (signal == "deprecation" and deprecation is not None)
        or (signal == "sunset" and sunset is not None)
    )
    if not signals:
        return None
    # Keep only a well-formed version: an unchecked header must not reach events or log keys
    raw_served = (headers.get("CG-Version-Served") or "").strip()
    served = raw_served if is_served_version(raw_served) else None
    return VersionLifecycleEvent(
        base_url=base_url,
        path=path,
        status=status,
        signals=signals,
        requested_version=requested_version,
        served_version=served,
        deprecation=deprecation,
        sunset=sunset,
        links=links,
    )


# Default logging is deduplicated across every client in the process, so
# pagination and for_version() views don't repeat a warning. The cache is
# bounded: past _MAX_LOGGED keys, the oldest is evicted first.
_MAX_LOGGED = 1024
_logged: dict[tuple[str, str, str], None] = {}
_logged_lock = threading.Lock()


def _first_time(key: tuple[str, str, str]) -> bool:
    with _logged_lock:
        if key in _logged:
            return False
        if len(_logged) >= _MAX_LOGGED:
            _logged.pop(next(iter(_logged)))
        _logged[key] = None
        return True


_WARNED_SIGNALS: tuple[VersionLifecycleSignal, ...] = (
    "deprecation",
    "sunset",
    "successor-version",
)


_MAX_LOGGED_VALUE_LENGTH = 200


def _loggable(value: str) -> str:
    """A server-supplied value cut to 200 characters, with only printable ASCII kept.

    Other characters are escaped as in the TypeScript SDK, such as ``\\x1b``.
    """
    if len(value) > _MAX_LOGGED_VALUE_LENGTH:
        value = value[:_MAX_LOGGED_VALUE_LENGTH] + "..."
    return re.sub(
        r"[^\x20-\x7e]",
        lambda m: f"\\x{ord(m[0]):02x}" if m[0] <= "\xff" else ascii(m[0])[1:-1],
        value,
    )


def log_lifecycle(event: VersionLifecycleEvent) -> None:
    """The default handler: one warning per base URL, served version and signal.

    Warns on the actionable signals ``deprecation``, ``sunset`` and
    ``successor-version``; a ``version-history`` link alone is informational and
    reaches only a configured callback.
    """
    version = event.served_version or event.requested_version or "default"
    links = {signal: _loggable(target) for signal, target in event.links.items()}
    for signal in event.signals:
        if signal not in _WARNED_SIGNALS:
            continue
        if not _first_time((event.base_url, version, signal)):
            continue
        # The signal may apply to this route only, so name it
        route = f"{event.base_url}{_loggable(event.path)}"
        parts = [f"Protocol version {version} at {route} "]
        if signal == "successor-version":
            parts[0] += f"has a successor version ({links[signal]})"
            if links.get("version-history"):
                parts.append(f"see {links['version-history']}")
        else:
            when = event.deprecation if signal == "deprecation" else event.sunset
            date = None
            if when:
                date = when.date.isoformat() if when.date else _loggable(when.raw)
            parts[0] += (
                "is deprecated" if signal == "deprecation" else "has a sunset date"
            ) + (f" ({date})" if date else "")
            if links.get(signal):
                parts.append(f"see {links[signal]}")
        logger.warning(
            "%s. Pass on_version_lifecycle to handle this, or False to silence it.",
            "; ".join(parts),
        )


def warn_unconfirmed(base_url: str, requested: str) -> None:
    """Log one warning per base URL and version for an unconfirmed response."""
    if not _first_time((base_url, requested, "unconfirmed")):
        return
    logger.warning(
        "%s didn't confirm protocol version %s with CG-Version-Served; reading the "
        "response as %s. The server may predate version negotiation, or a "
        "cross-origin response's Access-Control-Expose-Headers may hide "
        'CG-Version-Served. Set unconfirmed_version to "allow" to silence this or '
        '"error" to reject it.',
        base_url,
        requested,
        requested,
    )

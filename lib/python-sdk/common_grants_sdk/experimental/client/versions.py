"""Protocol version to opportunity model lookup for the experimental client."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Generic

from pydantic import BaseModel
from typing_extensions import TypeVar

from ..schemas import v0_3, v0_4, v0_5, v0_6

BaseT = TypeVar("BaseT", bound=BaseModel, default=Any)
DetailsT = TypeVar("DetailsT", bound=BaseModel, default=Any)


@dataclass(frozen=True)
class VersionModels(Generic[BaseT, DetailsT]):
    """The opportunity models one protocol version parses into."""

    opportunity_base: type[BaseT]
    opportunity_details: type[DetailsT]


VERSIONS: dict[str, VersionModels[Any, Any]] = {
    "0.3.0": VersionModels(v0_3.OpportunityBase, v0_3.OpportunityDetails),
    "0.4.0": VersionModels(v0_4.OpportunityBase, v0_4.OpportunityDetails),
    "0.5.0": VersionModels(v0_5.OpportunityBase, v0_5.OpportunityDetails),
    "0.6.0": VersionModels(v0_6.OpportunityBase, v0_6.OpportunityDetails),
}

SUPPORTED_VERSIONS: tuple[str, ...] = tuple(VERSIONS)
LATEST_VERSION = SUPPORTED_VERSIONS[-1]

# Major.minor -> canonical version, so "0.5" and "0.5.0" resolve alike
_BY_MAJOR_MINOR = {".".join(v.split(".")[:2]): v for v in VERSIONS}
_VERSION_FORMAT = re.compile(r"(\d+\.\d+)(\.\d+)?")


def resolve_version(version: str | None) -> str:
    """The canonical supported version for ``version`` (latest when None).

    Matches on major.minor, so ``"0.5"`` and ``"0.5.0"`` both give ``"0.5.0"``.

    Raises:
        ValueError: If ``version`` isn't a supported protocol version.
    """
    if version is None:
        return LATEST_VERSION
    match = _VERSION_FORMAT.fullmatch(version.strip())
    resolved = _BY_MAJOR_MINOR.get(match.group(1)) if match else None
    if resolved is None:
        raise ValueError(
            f'Unsupported protocol version: "{version}". '
            f"Supported versions: {', '.join(SUPPORTED_VERSIONS)}."
        )
    return resolved

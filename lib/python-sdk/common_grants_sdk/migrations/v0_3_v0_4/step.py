"""The ``v0.3.0`` to ``v0.4.0`` migration step (ADR 0034).

``0.4.0`` moved an organization's top-level ``ein``, ``uei`` and ``duns`` into a
keyed ``identifiers`` collection (``org:us:ein``, ``org:us:uei``, ``org:xi:duns``).
The upgrade sets only each identifier's ``id``; the downgrade restores the three
fields and reports any identifier data ``0.3.0`` can't carry.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from pydantic import BaseModel

from ...extensions.types import TransformError, TransformResult
from .._api import define_migration
from .._paths import format_path
from .._types import MigrationContext, MigrationObjectInput
from .schemas import OrganizationV03, OrganizationV04


def _identity(value: Any) -> Any:
    return value


def _format_ein_v04(value: Any) -> Any:
    """``12-3456789`` becomes ``123456789``; any other value is left for output
    validation to report."""
    if (
        isinstance(value, str)
        and len(value) == 10
        and value[2] == "-"
        and (value[:2] + value[3:]).isascii()
        and (value[:2] + value[3:]).isdigit()
    ):
        return value[:2] + value[3:]
    return value


def _format_ein_v03(value: Any) -> Any:
    """``123456789`` becomes ``12-3456789``; any other value is left for output
    validation to report."""
    if (
        isinstance(value, str)
        and len(value) == 9
        and value.isascii()
        and value.isdigit()
    ):
        return f"{value[:2]}-{value[2:]}"
    return value


# (0.4.0 identifier key, 0.3.0 field, 0.3.0 -> 0.4.0 format, 0.4.0 -> 0.3.0 format)
_IDENTIFIERS: tuple[
    tuple[str, str, Callable[[Any], Any], Callable[[Any], Any]], ...
] = (
    ("org:us:ein", "ein", _format_ein_v04, _format_ein_v03),
    ("org:us:uei", "uei", _identity, _identity),
    ("org:xi:duns", "duns", _identity, _identity),
)


def _as_dict(record: Any) -> dict[str, Any] | None:
    """A shallow copy of the record's wire form, or ``None`` if it isn't a mapping."""
    if isinstance(record, BaseModel):
        return record.model_dump(by_alias=True, exclude_unset=True)
    if isinstance(record, Mapping):
        return dict(record)
    return None


def _first_present(mapping: Mapping[str, Any], *keys: str) -> Any:
    """The value of the first key present: the wire name, then the Python name."""
    for key in keys:
        if key in mapping:
            return mapping[key]
    return None


def _is_active(value: Any) -> bool:
    # ``IdentifierStatus`` is a ``StrEnum``, so a parsed status equals its wire value.
    return isinstance(value, Mapping) and value.get("status") == "active"


def _dropped(message: str, path: str, value: Any) -> TransformError:
    return TransformError(
        message, code="migration.dropped", path=path, source_value=value
    )


def upgrade(
    record: OrganizationV03 | dict[str, Any],
    context: MigrationContext | None = None,
) -> TransformResult[Any]:
    """Move ``ein``, ``uei`` and ``duns`` into ``identifiers``."""
    data = _as_dict(record)
    if data is None:
        return TransformResult(result=record, errors=[])
    errors: list[TransformError] = []
    identifiers: dict[str, Any] = {}
    for key, field, to_v04, _to_v03 in _IDENTIFIERS:
        value = data.pop(field, None)
        if value is not None:
            identifiers[key] = {"id": to_v04(value)}
    if identifiers:
        existing = data.get("identifiers")
        if existing is not None:
            # 0.3.0 declares no ``identifiers``; an out-of-contract one is replaced.
            errors.append(
                _dropped(
                    "overwrote out-of-contract 0.3.0 identifiers field",
                    "identifiers",
                    existing,
                )
            )
        data["identifiers"] = identifiers
    return TransformResult(result=data, errors=errors)


def downgrade(
    record: OrganizationV04 | dict[str, Any],
    context: MigrationContext | None = None,
) -> TransformResult[Any]:
    """Restore ``ein``, ``uei`` and ``duns`` from ``identifiers`` and report
    what ``0.3.0`` can't carry."""
    data = _as_dict(record)
    if data is None:
        return TransformResult(result=record, errors=[])
    identifiers = data.pop("identifiers", None)
    errors: list[TransformError] = []
    if not isinstance(identifiers, Mapping):
        # Nothing to restore. A non-mapping value already failed input parsing;
        # keep it on the record rather than drop it silently.
        if identifiers is not None:
            data["identifiers"] = identifiers
        return TransformResult(result=data, errors=errors)

    for wire, python in (("systemId", "system_id"), ("otherIds", "other_ids")):
        value = _first_present(identifiers, wire, python)
        if value is not None:
            errors.append(
                _dropped(
                    f"0.3.0 organizations have no identifiers.{wire}",
                    format_path(("identifiers", wire)),
                    value,
                )
            )

    def _set_legacy(field: str, value: Any) -> None:
        existing = data.get(field)
        if existing is not None:
            # 0.4.0 declares no top-level ``ein``/``uei``/``duns``; an
            # out-of-contract one is replaced.
            errors.append(
                _dropped(
                    f"overwrote out-of-contract 0.4.0 {field} field",
                    field,
                    existing,
                )
            )
        data[field] = value

    for key, field, _to_v04, to_v03 in _IDENTIFIERS:
        # Wire key first, then the Python name a partial (unparsed) dict may use.
        entry = _first_present(identifiers, key, key.replace(":", "_"))
        if not isinstance(entry, Mapping):
            continue
        all_ids_path = format_path(("identifiers", key, "allIds"))
        primary = entry.get("id")
        all_ids = _first_present(entry, "allIds", "all_ids")
        has_all_ids = isinstance(all_ids, (list, tuple)) and len(all_ids) > 0
        if primary is not None:
            _set_legacy(field, to_v03(primary))
            if has_all_ids and any(
                not isinstance(v, Mapping) or v.get("id") != primary for v in all_ids
            ):
                errors.append(
                    _dropped(
                        f"0.3.0 keeps only one {field}; the other {key} values "
                        f"were dropped",
                        all_ids_path,
                        all_ids,
                    )
                )
        elif has_all_ids:
            active = next((v for v in all_ids if _is_active(v)), None)
            if active is not None and active.get("id") is not None:
                _set_legacy(field, to_v03(active["id"]))
                errors.append(
                    TransformError(
                        f"{key} has no primary id; 0.3.0 {field} takes the first "
                        f"active allIds value",
                        code="migration.narrowed",
                        path=all_ids_path,
                        source_value=all_ids,
                    )
                )
            else:
                errors.append(
                    _dropped(
                        f"{key} has no primary id and no active allIds value for "
                        f"0.3.0 {field}",
                        all_ids_path,
                        all_ids,
                    )
                )
        registry = entry.get("registry")
        if registry is not None:
            errors.append(
                _dropped(
                    f"0.3.0 organizations have no {key} registry",
                    format_path(("identifiers", key, "registry")),
                    registry,
                )
            )
    return TransformResult(result=data, errors=errors)


v0_3_to_v0_4 = define_migration(
    from_version="0.3.0",
    to_version="0.4.0",
    schemas={
        "Organization": MigrationObjectInput(
            from_schema=OrganizationV03,
            to_schema=OrganizationV04,
            upgrade=upgrade,
            downgrade=downgrade,
        )
    },
)

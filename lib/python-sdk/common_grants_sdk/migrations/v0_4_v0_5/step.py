"""The ``v0.4.0`` to ``v0.5.0`` migration step (ADR 0034).

``0.5.0`` replaced a competition's ``opportunityId`` with an ``opportunity``
reference (``id`` and ``title``, optionally ``identifiers``), renamed each nested
form's ``name`` to ``title``, and added ``status``, ``aliases`` and
``relationships`` to an organization. The ``Competition`` upgrade fills the
reference's ``title`` through the ``opportunity`` resolver and reports
``migration.unresolved`` when it can't; the ``Organization`` downgrade reports
the three added fields it drops.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from ...extensions.types import TransformError, TransformResult
from .._api import define_migration
from .._paths import format_path
from .._types import MigrationContext, MigrationObjectInput
from ..v0_3_v0_4.schemas import OrganizationV04
from .schemas import CompetitionV04, CompetitionV05, OrganizationV05

# The fields 0.5.0 added to an organization, in the order the downgrade reports them.
_ORG_FIELDS_V05 = ("status", "aliases", "relationships")


def _as_dict(record: Any) -> dict[str, Any] | None:
    """A shallow copy of the record's wire form, or ``None`` if it isn't a mapping."""
    if isinstance(record, BaseModel):
        return record.model_dump(by_alias=True, exclude_unset=True)
    if isinstance(record, Mapping):
        return dict(record)
    return None


def _pop_first(
    data: dict[str, Any], errors: list[TransformError], wire: str, python: str
) -> Any:
    """Pop the wire name and the Python name a partial (unparsed) dict may use,
    and return the first non-``None`` value. A differing Python-name value is
    reported rather than dropped silently."""
    found = data.pop(wire, None)
    duplicate = data.pop(python, None)
    if found is None:
        return duplicate
    if duplicate is not None and str(duplicate) != str(found):
        errors.append(
            _dropped(f"dropped conflicting duplicate key {python}", python, duplicate)
        )
    return found


def _as_uuid(value: Any) -> UUID | None:
    """``value`` as a ``UUID``, or ``None`` when it isn't one."""
    if isinstance(value, UUID):
        return value
    if isinstance(value, str):
        try:
            return UUID(value)
        except ValueError:
            return None
    return None


def _dropped(message: str, path: str, value: Any) -> TransformError:
    return TransformError(
        message, code="migration.dropped", path=path, source_value=value
    )


def _attr(value: Any, name: str) -> Any:
    if isinstance(value, Mapping):
        return value.get(name)
    return getattr(value, name, None)


def _rename_forms(
    data: dict[str, Any], old: str, new: str, version: str
) -> list[TransformError]:
    """Rename ``old`` to ``new`` on each form in ``forms.forms``, copying every
    level it touches so the caller's record is never changed."""
    errors: list[TransformError] = []
    forms = data.get("forms")
    if not isinstance(forms, Mapping):
        return errors
    forms = dict(forms)
    data["forms"] = forms
    inner = forms.get("forms")
    if not isinstance(inner, Mapping):
        return errors
    renamed: dict[Any, Any] = {}
    for key, form in inner.items():
        if not isinstance(form, Mapping):
            renamed[key] = form
            continue
        copied = dict(form)
        value = copied.pop(old, None)
        if value is not None:
            existing = copied.get(new)
            if existing is not None:
                # The source version declares no ``new`` on a form; an
                # out-of-contract one is replaced.
                errors.append(
                    _dropped(
                        f"overwrote out-of-contract {version} form {new} field",
                        format_path(("forms", "forms", str(key), new)),
                        existing,
                    )
                )
            copied[new] = value
        renamed[key] = copied
    forms["forms"] = renamed
    return errors


def upgrade_competition(
    record: CompetitionV04 | dict[str, Any],
    context: MigrationContext | None = None,
) -> TransformResult[Any]:
    """Replace ``opportunityId`` with an ``opportunity`` reference and rename each
    form's ``name`` to ``title``."""
    data = _as_dict(record)
    if data is None:
        return TransformResult(result=record, errors=[])
    errors: list[TransformError] = []
    opp_id = _pop_first(data, errors, "opportunityId", "opportunity_id")
    if opp_id is not None:
        existing = data.get("opportunity")
        if existing is not None:
            # 0.4.0 declares no ``opportunity``; an out-of-contract one is replaced.
            errors.append(
                _dropped(
                    "overwrote out-of-contract 0.4.0 opportunity field",
                    "opportunity",
                    existing,
                )
            )
        resolver = (
            context.resolvers.opportunity
            if context is not None and context.resolvers is not None
            else None
        )
        # Resolvers take a ``UUID``; a string from an unparsed dict is coerced, and
        # a value that isn't a UUID is never passed to the consumer's lookup.
        lookup_id = _as_uuid(opp_id)
        # The step wrapper guards resolvers: one that raises returns ``None`` here,
        # and its exception becomes the ``cause`` of the error below.
        resolved = (
            resolver(lookup_id)
            if lookup_id is not None and callable(resolver)
            else None
        )
        ref_id = lookup_id if lookup_id is not None else opp_id
        if resolved is not None:
            opportunity: dict[str, Any] = {
                "id": ref_id,
                "title": _attr(resolved, "title"),
            }
            identifiers = _attr(resolved, "identifiers")
            if identifiers is not None:
                dumped = _as_dict(identifiers)
                opportunity["identifiers"] = (
                    dumped if dumped is not None else identifiers
                )
            data["opportunity"] = opportunity
        else:
            data["opportunity"] = {"id": ref_id}
            errors.append(
                TransformError(
                    f"could not resolve opportunity {opp_id!r}",
                    code="migration.unresolved",
                    path="opportunity.title",
                    source_value=ref_id,
                )
            )
    errors.extend(_rename_forms(data, "name", "title", "0.4.0"))
    return TransformResult(result=data, errors=errors)


def downgrade_competition(
    record: CompetitionV05 | dict[str, Any],
    context: MigrationContext | None = None,
) -> TransformResult[Any]:
    """Restore ``opportunityId`` from the ``opportunity`` reference and rename each
    form's ``title`` back to ``name``.

    The reference's ``title`` and ``identifiers`` preview the opportunity record,
    which still carries them, so dropping them is not a loss (ADR 0034).
    """
    data = _as_dict(record)
    if data is None:
        return TransformResult(result=record, errors=[])
    errors: list[TransformError] = []
    opp = data.pop("opportunity", None)
    if isinstance(opp, Mapping):
        opp_id = opp.get("id")
        if opp_id is not None:
            existing = _pop_first(data, errors, "opportunityId", "opportunity_id")
            if existing is not None:
                # 0.5.0 declares no ``opportunityId``; an out-of-contract one is
                # replaced.
                errors.append(
                    _dropped(
                        "overwrote out-of-contract 0.5.0 opportunityId field",
                        "opportunityId",
                        existing,
                    )
                )
            data["opportunityId"] = opp_id
    elif opp is not None:
        # A non-mapping value already failed input parsing; keep it on the record
        # rather than drop it silently.
        data["opportunity"] = opp
    errors.extend(_rename_forms(data, "title", "name", "0.5.0"))
    return TransformResult(result=data, errors=errors)


def upgrade_organization(
    record: OrganizationV04 | dict[str, Any],
    context: MigrationContext | None = None,
) -> TransformResult[Any]:
    """``0.5.0`` only adds optional fields, so the record carries over as is."""
    data = _as_dict(record)
    if data is None:
        return TransformResult(result=record, errors=[])
    return TransformResult(result=data, errors=[])


def downgrade_organization(
    record: OrganizationV05 | dict[str, Any],
    context: MigrationContext | None = None,
) -> TransformResult[Any]:
    """Drop ``status``, ``aliases`` and ``relationships`` and report each one set."""
    data = _as_dict(record)
    if data is None:
        return TransformResult(result=record, errors=[])
    errors: list[TransformError] = []
    for field_name in _ORG_FIELDS_V05:
        value = data.pop(field_name, None)
        if value is not None:
            errors.append(
                _dropped(
                    f"dropped 0.5.0 organization field {field_name}",
                    field_name,
                    value,
                )
            )
    return TransformResult(result=data, errors=errors)


v0_4_to_v0_5 = define_migration(
    from_version="0.4.0",
    to_version="0.5.0",
    schemas={
        "Competition": MigrationObjectInput(
            from_schema=CompetitionV04,
            to_schema=CompetitionV05,
            upgrade=upgrade_competition,
            downgrade=downgrade_competition,
        ),
        "Organization": MigrationObjectInput(
            from_schema=OrganizationV04,
            to_schema=OrganizationV05,
            upgrade=upgrade_organization,
            downgrade=downgrade_organization,
        ),
    },
)

"""ADR 0034 path format for migration errors.

Migration errors name fields by their wire names, in dot notation, with keys that
aren't identifier-safe in brackets: ``identifiers["org:us:ein"].allIds``. List
indexes are bracketed integers: ``forms[0].title``. ADR 0022 transforms keep their
own dot-joined format; only migration steps use this one.
"""

from __future__ import annotations

import json
import re
import types
import typing
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from typing import Annotated, Any, Literal, Union, get_args, get_origin, get_type_hints

from pydantic import AliasChoices, BaseModel, RootModel
from typing_extensions import TypeAliasType

# The ``type`` statement (3.12+) creates the ``typing`` class, which can differ from
# the ``typing_extensions`` one.
_ALIAS_TYPES = (TypeAliasType, getattr(typing, "TypeAliasType", TypeAliasType))

# ``$`` counts as identifier-safe (``$schema``), matching the TypeScript SDK's paths.
_IDENTIFIER = re.compile(r"\A[A-Za-z_$][A-Za-z0-9_$]*\Z")


def _wire_name(info: Any, name: str) -> str:
    for alias in (info.serialization_alias, info.alias, info.validation_alias):
        if isinstance(alias, str):
            return alias
    return name


def _field_for(model: type[BaseModel], seg: str) -> tuple[str, Any] | None:
    """Find the field ``seg`` names, by any string alias or attribute name.

    Aliases win, as in Pydantic's ``loc``: one field's alias can be another's name.
    """
    fields = model.model_fields
    for name, info in fields.items():
        read = info.validation_alias
        choices = read.choices if isinstance(read, AliasChoices) else [read]
        if seg in (info.alias, info.serialization_alias, *choices):
            return _wire_name(info, name), info.annotation
    if seg in fields:
        return _wire_name(fields[seg], seg), fields[seg].annotation
    return None


def _alias_value(tp: Any) -> Any | None:
    """What a ``type`` alias, plain or subscripted, stands for."""
    for alias in (tp, get_origin(tp)):
        if isinstance(alias, _ALIAS_TYPES):
            return alias.__value__
    return None


def _unwrap(tp: Any) -> Any:
    """Strip the wrappers that add no segment, such as ``Annotated``."""
    while True:
        if (alias := _alias_value(tp)) is not None:
            tp = alias
            continue
        if isinstance(tp, type) and issubclass(tp, RootModel):
            tp = tp.model_fields["root"].annotation
            continue
        origin = get_origin(tp)
        if origin is Annotated:
            tp = get_args(tp)[0]
            continue
        if origin in (Union, types.UnionType):
            members = [a for a in get_args(tp) if a is not type(None)]
            if len(members) == 1:
                tp = members[0]
                continue
        return tp


def _is_union(tp: Any) -> bool:
    return get_origin(tp) in (Union, types.UnionType)


def _union_member(tp: Any, label: str | int) -> Any | None:
    """The union member a Pydantic ``loc`` label names, if it can be told.

    The label is the member's type name, a container such as ``list[Form]``, or, in
    a discriminated union, the value of the member's discriminator field.
    """
    members = [_unwrap(member) for member in get_args(tp)]
    for member in members:
        if get_origin(member) is None and label == getattr(member, "__name__", None):
            return member
    containers = [
        member
        for member in members
        if isinstance(origin := get_origin(member), type)
        and str(label).startswith(f"{origin.__name__}[")
    ]
    if containers:
        # Two of the same container can't be told apart by the label.
        return containers[0] if len(containers) == 1 else None
    for member in members:
        if isinstance(member, type) and issubclass(member, BaseModel):
            for info in member.model_fields.values():
                literal = _unwrap(info.annotation)
                if get_origin(literal) is Literal and label in get_args(literal):
                    return member
    return None


def _element_type(tp: Any) -> Any:
    """The value type of a mapping, or the element type of a sequence."""
    origin = get_origin(tp)
    args = get_args(tp)
    if isinstance(origin, type):
        if issubclass(origin, Mapping) and len(args) == 2:
            return args[1]
        if issubclass(origin, (Sequence, Iterable)) and args:
            return args[0]
    return None


def _model_extra_type(model: type[BaseModel]) -> Any:
    """The declared type of a model's extra entries, if it annotates one.

    Annotations may be strings (``from __future__ import annotations``), so each
    class's hints are resolved with ``get_type_hints``; a class whose hints don't
    resolve is skipped.
    """
    for klass in model.__mro__:
        if "__pydantic_extra__" not in getattr(klass, "__annotations__", {}):
            continue
        try:
            hint = get_type_hints(klass).get("__pydantic_extra__")
        except Exception:
            continue
        if hint is not None:
            return _element_type(hint)
    return None


@lru_cache(maxsize=256)
def models_in(model: type[Any]) -> tuple[type[BaseModel], ...]:
    """Every model class ``model``'s fields and extras can hold, at any depth."""
    found: dict[type[BaseModel], None] = {}
    aliases: list[Any] = []  # an alias can refer to itself
    pending: list[Any] = [model]
    while pending:
        tp = pending.pop()
        if (alias := _alias_value(tp)) is not None:
            if not any(alias is seen for seen in aliases):
                aliases.append(alias)
                pending.append(alias)
            pending.extend(get_args(tp))
        elif isinstance(tp, type) and issubclass(tp, BaseModel):
            if tp not in found:
                found[tp] = None
                # Resolve forward references, as the first validation would.
                tp.model_rebuild(raise_errors=False)
                pending.extend(f.annotation for f in tp.model_fields.values())
                pending.append(_model_extra_type(tp))
        elif get_origin(tp) is not Literal:
            pending.extend(get_args(tp))
    return tuple(found)


def _segment(seg: str | int, first: bool) -> str:
    if isinstance(seg, int):
        return f"[{seg}]"
    if _IDENTIFIER.match(seg):
        return seg if first else f".{seg}"
    return f"[{json.dumps(seg, ensure_ascii=False)}]"


def format_validation_path(loc: Sequence[str | int], model: Any) -> str:
    """Format a Pydantic error ``loc`` against ``model`` in the ADR 0034 format.

    Walks ``loc`` through the model's fields so each segment is the field's wire
    name, then joins the segments: ``("identifiers", "org_us_ein", "id")`` on a
    model whose ``identifiers`` holds the ``org:us:ein`` alias gives
    ``identifiers["org:us:ein"].id``. Segments the walk can't place (an unknown
    shape) are kept as they are, except union labels and the ``[key]`` marker for an
    invalid mapping key, which never name a field.
    """
    segments: list[str | int] = []
    current: Any = model
    in_mapping = False
    for raw in loc:
        if in_mapping and raw == "[key]":
            break
        tp = _unwrap(current) if current is not None else None
        origin = get_origin(tp)
        in_mapping = isinstance(origin, type) and issubclass(origin, Mapping)
        if _is_union(tp):
            # Pydantic labels which member failed. That's not a field, so descend
            # into the member without a segment.
            current = _union_member(tp, raw)
            continue
        if isinstance(tp, type) and issubclass(tp, BaseModel) and isinstance(raw, str):
            found = _field_for(tp, raw)
            if found is not None:
                segments.append(found[0])
                current = found[1]
            else:
                segments.append(raw)
                current = _model_extra_type(tp)
            continue
        segments.append(raw)
        current = _element_type(tp) if tp is not None else None
    path = ""
    for seg in segments:
        path += _segment(seg, not path)
    return path


def is_covered_by(path: str, reported_paths: Iterable[str]) -> bool:
    """True when ``path`` is at or below one of ``reported_paths``.

    ``opportunity.title`` is covered by ``opportunity.title`` and by
    ``opportunity``, and so is ``opportunity.title.foo`` or
    ``opportunity["x"]``; ``opportunityId`` is not covered by ``opportunity``.
    """
    for reported in reported_paths:
        if not reported:
            # The root path covers only itself: "" + "[" would otherwise match
            # every bracketed top-level key.
            if path == "":
                return True
            continue
        if (
            path == reported
            or path.startswith(reported + ".")
            or path.startswith(reported + "[")
        ):
            return True
    return False

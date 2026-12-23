"""The migration step wrapper: parse, run, guard resolvers, validate.

ADR 0022's wrapper in ``extensions/transforms.py`` returns the parsed copy and
skips validation once a transform reports errors. A migration step instead
validates every output, appends failures to ``errors`` without replacing the
result, and formats paths in the ADR 0034 format, so it has its own wrapper.
"""

from __future__ import annotations

import dataclasses
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from typing import Any
from uuid import UUID

from pydantic import AliasChoices, AliasPath, BaseModel, RootModel, ValidationError

from ..extensions.types import TransformError, TransformResult
from ._paths import format_validation_path, is_covered_by, models_in
from ._types import MigrationContext, _Stage

_UNRESOLVED = "migration.unresolved"
# These name a field in the source version, not the target.
_SOURCE_CODES = ("migration.dropped", "migration.narrowed")

# Pydantic's messages for these quote an exception the input raised.
_QUOTES_EXCEPTION = (
    "datetime_object_invalid",
    "get_attribute_error",
    "iteration_error",
    "mapping_type",
)

_SEQUENCES = (list, tuple, deque)
_ARRAYS = (*_SEQUENCES, set, frozenset)

# Where an unresolved lookup lands when the step itself didn't report it: the
# target-version field the resolver exists to fill.
_RESOLVER_PATHS: dict[str, str] = {"opportunity": "opportunity.title"}


class MigrationValidationError(TransformError):
    """A schema validation failure, remembering which schema it came from."""

    schema: Any = None

    @classmethod
    def crashed(
        cls, what: str, exc: Exception, value: Any, schema: Any
    ) -> MigrationValidationError:
        """The error for a validator or serializer that raised something else."""
        error = cls(raised_message(what, exc), source_value=value, cause=exc)
        error.schema = schema
        return error


@dataclasses.dataclass
class _ResolverFailure:
    name: str
    key: Any
    exc: BaseException | None


def _guard(
    context: MigrationContext | None,
) -> tuple[MigrationContext | None, list[_ResolverFailure]]:
    """Wrap each resolver so it returns ``None`` instead of raising.

    Returns a copy of ``context`` (``dataclasses.replace``, so a subclass and its
    other fields survive) and the list each wrapped resolver records into.
    """
    failures: list[_ResolverFailure] = []
    if context is None:
        return None, failures

    def wrap(name: str, fn: Callable[[Any], Any]) -> Callable[[Any], Any]:
        def guarded(key: Any) -> Any:
            try:
                value = fn(key)
            except Exception as exc:
                failures.append(_ResolverFailure(name, key, exc))
                return None
            if value is None:
                failures.append(_ResolverFailure(name, key, None))
            return value

        return guarded

    resolvers = context.resolvers
    updates = {
        f.name: wrap(f.name, getattr(resolvers, f.name))
        for f in dataclasses.fields(resolvers)
        if f.init and callable(getattr(resolvers, f.name))
    }
    guarded_context = dataclasses.replace(
        context, resolvers=dataclasses.replace(resolvers, **updates)
    )
    return guarded_context, failures


def _attach_resolver_failures(
    failures: list[_ResolverFailure], errors: list[TransformError]
) -> None:
    """Give each resolver failure its own ``migration.unresolved`` error.

    Repeated failures for one key count once, keeping the first exception. Each
    failure, raising or ``None``-returning, pairs with one unpaired
    ``migration.unresolved`` error the step reported: first one whose
    ``source_value`` is the lookup key, then one at the path the resolver fills
    (``opportunity`` or ``opportunity.title``, nested or not) unless its
    ``source_value`` is another ID. Any other error is about something else and is
    never paired. A paired error is replaced in
    ``errors`` by a copy with the raised exception, if any, as ``cause``, and so is
    every further error reported for the same key. A failure left without a step
    error gets a synthesized one, so a failed lookup is never silent.
    """
    if not failures:
        return
    unpaired = [e for e in errors if getattr(e, "code", None) == _UNRESOLVED]
    distinct: list[_ResolverFailure] = []
    for failure in failures:
        seen = next(
            (
                f
                for f in distinct
                if f.name == failure.name and _same_key(f.key, failure.key)
            ),
            None,
        )
        if seen is None:
            distinct.append(dataclasses.replace(failure))
        elif seen.exc is None:
            seen.exc = failure.exc
    leftover: list[_ResolverFailure] = []
    for failure in distinct:
        match = next(
            (e for e in unpaired if _same_key(e.source_value, failure.key)), None
        )
        if match is None:
            leftover.append(failure)
            continue
        unpaired.remove(match)
        _set_cause(errors, match, failure.exc)
    # A step may report one failed key at several paths.
    for error in list(unpaired):
        same = next((f for f in distinct if _same_key(error.source_value, f.key)), None)
        if same is not None:
            unpaired.remove(error)
            _set_cause(errors, error, same.exc)
    for failure in leftover:
        path = _RESOLVER_PATHS.get(failure.name)
        suffixes = tuple(f".{p}" for p in (path, failure.name) if p)
        match = next(
            (
                e
                for e in unpaired
                if e.path is not None
                and f".{e.path}".endswith(suffixes)
                and not _is_uuid(e.source_value)
            ),
            None,
        )
        if match is not None:
            unpaired.remove(match)
            _set_cause(errors, match, failure.exc)
            continue
        reason = (
            raised_message("resolver", failure.exc)
            if failure.exc is not None
            else "resolver returned no value"
        )
        errors.append(
            TransformError(
                f"could not resolve {failure.name}: {reason}",
                code=_UNRESOLVED,
                path=path,
                source_value=failure.key,
                cause=failure.exc,
            )
        )


def _set_cause(
    errors: list[TransformError], error: TransformError, exc: BaseException | None
) -> None:
    """Swap ``error`` for a copy with ``exc`` as its cause, unless it has one.

    A step may return the same error object for every record, so changing it in
    place would carry one record's exception over to the next.
    """
    if exc is None or error.cause is not None:
        return
    # Not copy.copy: it calls __init__, which a subclass may give required arguments.
    copied = type(error).__new__(type(error), *error.args)
    copied.__dict__.update(error.__dict__)
    copied.cause = exc
    index = next(i for i, e in enumerate(errors) if e is error)
    errors[index] = copied


def _is_uuid(value: Any) -> bool:
    try:
        UUID(str(value))
    except Exception:
        return False
    return True


def _same_key(value: Any, key: Any) -> bool:
    if value is None:
        return False
    try:
        return bool(value == key) or _canonical(value) == _canonical(key)
    except Exception:
        return False


def _canonical(key: Any) -> str:
    """``str(key)``, or the standard form of a UUID however it was written."""
    text = str(key)
    try:
        return str(UUID(text))
    except ValueError:
        return text


def _target_paths(errors: Sequence[TransformError]) -> list[str]:
    """Paths in the target version's namespace that errors already cover.

    ``migration.dropped`` and ``migration.narrowed`` name source paths, so they
    never suppress a target validation failure. Any other error does.
    """
    return [
        e.path
        for e in errors
        if e.path is not None and getattr(e, "code", None) not in _SOURCE_CODES
    ]


def _parse_errors(exc: ValidationError, model: type[Any]) -> list[TransformError]:
    errors: list[TransformError] = []
    for e in exc.errors():
        # Set when a custom validator raised ValueError or AssertionError.
        raised = e.get("ctx", {}).get("error")
        cause: Exception | None = raised if isinstance(raised, Exception) else None
        if cause is not None:
            message = raised_message("validator", cause)
        elif "url" not in e or e["type"] in _QUOTES_EXCEPTION:
            # Only Pydantic's own errors have a url. A PydanticCustomError's text
            # is the validator author's, and can quote the input.
            message = f"validator reported {e['type']}"
            cause = exc
        elif e["type"] == "union_tag_invalid":
            # Pydantic's own message quotes the input.
            expected = e.get("ctx", {}).get("expected_tags")
            message = f"Input tag is not one of: {expected}"
        else:
            message = e["msg"]
        error = MigrationValidationError(
            message, path=format_validation_path(e["loc"], model), cause=cause
        )
        error.schema = model
        errors.append(error)
    return errors


def _validate(record: Any, model: type[Any]) -> Any:
    """``record`` validated into ``model``, including any models it holds.

    Pydantic accepts an instance as is, even one that ``model_copy(update=...)``
    made invalid. So the first pass checks the contents of ``model``'s own models,
    and the second keeps the instances that need no conversion: rebuilding them would
    run their validators twice, could pick another union member, and would mark unset
    fields as set.
    """
    own = models_in(model)
    parsed = model.model_validate(_without_models(record, own, for_reading=True))
    if not _holds_model(record):
        return parsed
    return model.model_validate(_without_models(record, own, for_reading=True, kept={}))


def _listed(value: Any) -> Any:
    """``value`` with each generator or other iterator in it read into a list.

    An iterator can be read only once, and validating can take two passes. The value
    itself comes back if it has none. A model's own ``Iterable`` field is left alone:
    Pydantic reads that lazily.
    """
    if isinstance(value, Iterator):
        if type(value).__name__ == "ValidatorIterator":
            return value
        return [_listed(item) for item in value]
    if isinstance(value, BaseModel):
        contents = {**value.__dict__, **(value.model_extra or {})}
        listed = _listed(contents)
        changed = {k: v for k, v in listed.items() if v is not contents[k]}
        return value.model_copy(update=changed) if changed else value
    if isinstance(value, dict):
        new: Any = {key: _listed(item) for key, item in value.items()}
        return new if any(new[key] is not value[key] for key in new) else value
    if type(value) in _SEQUENCES:
        new = _like(value, (_listed(item) for item in value))
        return new if any(a is not b for a, b in zip(new, value)) else value
    return value


def _like(value: Any, items: Iterable[Any]) -> Any:
    """``items`` in the same kind of sequence as ``value``."""
    if isinstance(value, deque):
        return deque(items, value.maxlen)
    return type(value)(items)


def _holds_model(value: Any) -> bool:
    if isinstance(value, BaseModel):
        return True
    if isinstance(value, dict):
        return any(_holds_model(item) for item in value.values())
    return type(value) in _ARRAYS and any(_holds_model(item) for item in value)


def _can_keep(
    value: Any, own: tuple[type[BaseModel], ...], kept: dict[int, bool]
) -> bool:
    """Whether validating ``value``'s models again would leave them as they are.

    False if one isn't exactly an ``own`` class, or holds a value its field would
    convert or normalize, such as a ``dict`` set with ``model_copy(update=...)``. If
    each validation changes the values again (a validator that divides by 100), the
    model is kept, since it can't be told from one that was already validated.
    ``kept`` holds the answer for each model by ``id``, so that a model nested deeply
    isn't checked again for every model above it.
    """
    if isinstance(value, dict):
        return all(_can_keep(item, own, kept) for item in value.values())
    if type(value) in _ARRAYS:
        return all(_can_keep(item, own, kept) for item in value)
    if not isinstance(value, BaseModel):
        return True
    if id(value) not in kept:
        contents = {**value.__dict__, **(value.model_extra or {})}
        kept[id(value)] = (
            type(value) in own
            and _can_keep(contents, own, kept)
            and _is_settled(value, contents)
        )
    return kept[id(value)]


def _is_settled(value: BaseModel, contents: dict[str, Any]) -> bool:
    """Whether validating ``value``'s own fields again would change nothing."""
    try:
        given = _set_values(value)
        checked = type(value).model_validate(given)
        # Validation can unset a field: contract models read ``None`` as omitted.
        if not value.model_fields_set <= checked.model_fields_set or not _same(
            contents, {**checked.__dict__, **(checked.model_extra or {})}, type
        ):
            return False
        once = _set_values(checked)
        if _same(given, once, repr):
            return True
        twice = _set_values(type(value).model_validate(once))
        return not _same(once, twice, repr)
    except Exception:
        return False


def _set_values(value: BaseModel) -> Any:
    # Without the unset fields: Pydantic doesn't convert a default.
    return _field_values(value, for_reading=True, set_only=True)


def _same(left: Any, right: Any, by: Callable[[Any], Any]) -> bool:
    """Whether two values match when everything in them is compared ``by``.

    ``repr`` tells apart values that are equal but written differently, such as one
    time in two time zones.
    """
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            _same(item, right[key], by) for key, item in left.items()
        )
    if type(left) in _SEQUENCES:
        return len(left) == len(right) and all(
            _same(a, b, by) for a, b in zip(left, right)
        )
    if type(left) in (set, frozenset):
        return set(map(by, left)) == set(map(by, right))
    return left is right or by(left) == by(right)


def _without_models(
    value: Any,
    own: tuple[type[BaseModel], ...] | None,
    *,
    for_reading: bool = False,
    kept: dict[int, bool] | None = None,
) -> Any:
    """``value`` with each model, at any depth, replaced by plain data.

    An ``own`` model becomes its field values and any other its wire form. With
    ``own`` ``None``, all become their field values. With ``kept``, a model stays in
    place if ``_can_keep`` allows it. A set of models becomes a list, since plain data
    can't be in a set.
    """

    def plain(item: Any) -> Any:
        return _without_models(item, own, for_reading=for_reading, kept=kept)

    if isinstance(value, BaseModel):
        if own is not None:
            if not isinstance(value, own):
                return _wire_form(value)
            if kept is not None and _can_keep(value, own, kept):
                return value
        return plain(_field_values(value, for_reading=for_reading))
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    if type(value) in _SEQUENCES:
        return _like(value, (plain(item) for item in value))
    if type(value) in _ARRAYS and _holds_model(value):
        return [plain(item) for item in value]
    return value


def _field_values(
    value: BaseModel, *, for_reading: bool = False, set_only: bool = False
) -> Any:
    """A model's own field values, with any models in them left alone.

    They are keyed by wire name, or with ``for_reading`` by the alias the model
    reads, which can differ. Unlike ``model_dump``, they keep excluded fields, leave
    out computed ones and ignore custom serializers, so a valid model stays valid when
    read back. Unset ``None`` values are left out, as in ``_wire_form``, and with
    ``set_only`` so is every other unset field.
    """
    if isinstance(value, RootModel):
        return value.root
    values: dict[Any, Any] = {}
    nested: list[tuple[bool, list[str | int], Any]] = []
    for name, field in type(value).model_fields.items():
        if name not in value.__dict__:
            continue
        item = value.__dict__[name]
        is_set = name in value.model_fields_set
        if not is_set and (set_only or item is None):
            continue
        path: list[str | int] = (
            _read_path(type(value), name)
            if for_reading
            else [field.serialization_alias or name]
        )
        if len(path) == 1:
            values[path[0]] = item
        else:
            nested.append((is_set, path, item))
    for is_set, path, item in nested:
        if is_set or path[0] not in values:
            _add_at(values, path, item)
    return {**values, **(value.model_extra or {})}


def _add_at(target: dict[Any, Any], path: list[str | int], item: Any) -> None:
    """Put ``item`` at ``path`` for an ``AliasPath`` field, unless one is there.

    Another field can read the same parent (``part`` and ``part.title``), so its value
    is copied, never written to. A list there already holds the item.
    """
    *parents, key = path
    for parent in parents:
        inner = target.get(parent, {})
        if isinstance(inner, BaseModel):
            inner = _field_values(inner, for_reading=True)
        if not isinstance(inner, dict):
            return
        target[parent] = target = dict(inner)
    target.setdefault(key, item)


def _wire_form(record: BaseModel) -> Any:
    """A model's wire form.

    Unset fields keep their default, except ``None``: an explicit null could fail
    where another model lets the field be absent but not null. Serializer warnings
    are off because they quote field values.
    """
    return _drop_unset_nones(
        record.model_dump(by_alias=True, warnings=False),
        record.model_dump(by_alias=True, exclude_unset=True, warnings=False),
    )


def _drop_unset_nones(full: Any, set_only: Any) -> Any:
    """``full`` without the ``None`` values that ``set_only`` doesn't have."""
    if isinstance(full, dict):
        given = set_only if isinstance(set_only, dict) else {}
        return {
            key: _drop_unset_nones(value, given.get(key))
            for key, value in full.items()
            if value is not None or key in given
        }
    if type(full) in _SEQUENCES:
        given = set_only if type(set_only) is type(full) else [None] * len(full)
        return _like(
            full, (_drop_unset_nones(v, g) for v, g in zip(full, given, strict=True))
        )
    return full


def _read_path(model: type[BaseModel], name: str) -> list[str | int]:
    """The keys Pydantic follows to read ``model``'s field ``name`` from its input."""
    if model.model_config.get("validate_by_alias") is False:
        return [name]
    alias = model.model_fields[name].validation_alias
    if isinstance(alias, AliasChoices):
        alias = alias.choices[0]
    if isinstance(alias, AliasPath):
        return alias.path
    return [alias or name]


def raised_message(what: str, exc: BaseException) -> str:
    """An error message naming only the exception's type.

    The exception's own text can quote applicant data, so it stays on ``cause``.
    """
    return f"{what} raised {type(exc).__name__}"


def _validate_output(
    raw: Any, model: type[Any], reported: Sequence[str]
) -> tuple[Any, list[TransformError]]:
    """Validate ``raw`` into ``model``.

    On success, returns the validated model. On failure, returns ``raw`` as a
    ``dict`` with no fields stripped (a model's fields go by wire name, extras
    included), and the failures not at or below a ``reported`` path.
    """
    try:
        raw = _listed(raw)
        return _validate(raw, model), []
    except ValidationError as exc:
        errors = _parse_errors(exc, model)
        kept = [
            e for e in errors if e.path is None or not is_covered_by(e.path, reported)
        ]
        return _partial(raw, models_in(model)), kept
    except Exception as exc:  # a serializer, or a validator raising something else
        data = _partial(raw, models_in(model))
        return data, [
            MigrationValidationError.crashed("output validation", exc, data, model)
        ]


def _partial(record: Any, own: tuple[type[BaseModel], ...]) -> Any:
    """``record`` without models, for when it can't be validated. Never raises.

    ``own`` is as in ``_without_models``.
    """
    for models in (own, None):  # None doesn't call custom serializers, which can raise
        try:
            return _without_models(record, models)
        except Exception:
            continue
    return record  # nested too deeply to walk


def _without_repeats(
    new: Sequence[TransformError],
    earlier: Sequence[TransformError],
    reported: Sequence[str],
    schemas: tuple[type[Any], type[Any]],
) -> list[TransformError]:
    """``new`` without validation failures at or below a ``reported`` path, or
    crashes already in ``earlier``.

    A step that wraps a compiled transform validates the record a second time, so
    the same failure comes back as a step error. Only failures of this step's own
    ``schemas`` count: a step may also run another object's transform.
    """
    # A validator that crashed has no path, so match it by message.
    crashes = [
        (e.schema, str(e))
        for e in earlier
        if isinstance(e, MigrationValidationError) and e.path is None
    ]

    def repeats(e: TransformError) -> bool:
        if not isinstance(e, MigrationValidationError) or e.schema not in schemas:
            return False
        if e.path is None:
            return (e.schema, str(e)) in crashes
        return is_covered_by(e.path, reported)

    return [e for e in new if not repeats(e)]


def run_stage(
    stage: _Stage,
    record: Any,
    context: MigrationContext | None,
    *,
    parse_input: bool,
    prior_reported_paths: Sequence[str] = (),
) -> TransformResult[Any]:
    """Run one step's transform for one object. Never raises for data problems.

    ``parse_input`` is true for a standalone call and for the first step in a
    chain that declares the object; later steps take the previous output as is.
    ``prior_reported_paths`` are paths earlier stages already reported, so this
    stage's output validation doesn't report them again.
    """
    errors: list[TransformError] = []
    if parse_input:
        try:
            record = _listed(record)
            record = _validate(record, stage.in_schema)
        except Exception as exc:
            # Continue on the unparsed input; the failures carry no code.
            if not isinstance(record, stage.in_schema):
                record = _partial(record, models_in(stage.in_schema))
            if isinstance(exc, ValidationError):
                errors.extend(_parse_errors(exc, stage.in_schema))
            else:
                errors.append(
                    MigrationValidationError.crashed(
                        "input validation", exc, record, stage.in_schema
                    )
                )

    guarded, failures = _guard(context)
    try:
        out = stage.fn(record, guarded)
        if not isinstance(out, TransformResult):
            raise TypeError(f"returned {type(out).__name__}, not a TransformResult")
        step_errors = list(out.errors)
        for item in step_errors:
            if not isinstance(item, TransformError):
                raise TypeError(f"reported {type(item).__name__}, not a TransformError")
            if not isinstance(item.path, str | None):
                raise TypeError(
                    f"reported an error whose path is {type(item.path).__name__}, "
                    "not a string; format_path builds one"
                )
    except Exception as exc:
        # The step may have raised because a lookup failed, so report that too.
        _attach_resolver_failures(failures, errors)
        errors.append(
            TransformError(
                raised_message(f"migration step {stage.step}", exc),
                handler=stage.step,
                source_value=record,
                cause=exc,
            )
        )
        return TransformResult(
            result=_partial(record, models_in(stage.in_schema)), errors=errors
        )

    schemas = (stage.in_schema, stage.out_schema)
    reported = [
        *prior_reported_paths,
        *(e.path for e in errors if e.path is not None),
    ]
    step_errors = _without_repeats(step_errors, errors, reported, schemas)
    _attach_resolver_failures(failures, step_errors)
    reported += _target_paths(step_errors)
    result, validation_errors = _validate_output(out.result, stage.out_schema, reported)
    # Paths are already filtered; this drops a crash the step reported itself.
    validation_errors = _without_repeats(validation_errors, step_errors, (), schemas)
    return TransformResult(
        result=result, errors=errors + step_errors + validation_errors
    )


def run_stages(
    stages: Sequence[_Stage],
    record: Any,
    context: MigrationContext | None,
) -> TransformResult[Any]:
    """Run an object's stages in order, threading ``context`` and partial results.

    Only the first stage parses its input; each later stage takes the previous
    stage's output, a validated model or a partial ``dict``, as is. Errors are
    concatenated in the order the stages ran.
    """
    errors: list[TransformError] = []
    reported: list[str] = []
    current = record
    for index, stage in enumerate(stages):
        out = run_stage(
            stage,
            current,
            context,
            parse_input=index == 0,
            prior_reported_paths=reported,
        )
        errors.extend(out.errors)
        reported.extend(_target_paths(out.errors))
        current = out.result
    return TransformResult(result=current, errors=errors)

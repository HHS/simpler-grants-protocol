"""The migration step wrapper: parse, run, guard resolvers, validate.

ADR 0022's wrapper in ``extensions/transforms.py`` returns the parsed copy and
skips validation once a transform reports errors. A migration step instead
validates every output, appends failures to ``errors`` without replacing the
result, and formats paths in the ADR 0034 format, so it has its own wrapper.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any
from uuid import UUID

from pydantic import AliasChoices, AliasPath, BaseModel, RootModel, ValidationError
from pydantic.fields import FieldInfo

from ..extensions.types import TransformError, TransformResult
from ._paths import format_validation_path, is_covered_by
from ._types import MigrationContext, Resolvers, _Stage

_UNRESOLVED = "migration.unresolved"

# Where an unresolved lookup lands when the step itself didn't report it: the
# target-version field the resolver exists to fill.
_RESOLVER_PATHS: dict[str, str] = {"opportunity": "opportunity.title"}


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
    if not dataclasses.is_dataclass(context.resolvers):
        # ``MigrationContext(resolvers=None)`` or another non-dataclass value:
        # treat it as no resolvers, so steps reading ``context.resolvers.x`` see
        # ``None`` instead of failing.
        return dataclasses.replace(context, resolvers=Resolvers()), failures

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
        if callable(getattr(resolvers, f.name))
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
    ``migration.unresolved`` error the step reported: first one whose ``source_value`` is the lookup key, then one at
    the path the resolver fills, whatever its ``source_value`` (a step may report
    the raw ID it parsed the key from), then, in order, the next one with no
    ``source_value``. Any other error is about something else and is never paired.
    A paired error takes the raised exception, if any, as ``cause``, and so does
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
        if failure.exc is not None and match.cause is None:
            match.cause = failure.exc
    # A step may report one failed key at several paths.
    for error in list(unpaired):
        same = next((f for f in distinct if _same_key(error.source_value, f.key)), None)
        if same is not None:
            unpaired.remove(error)
            if same.exc is not None and error.cause is None:
                error.cause = same.exc
    for failure in leftover:
        path = _RESOLVER_PATHS.get(failure.name)
        match = next((e for e in unpaired if path and e.path == path), None) or next(
            (e for e in unpaired if e.source_value is None), None
        )
        if match is not None:
            unpaired.remove(match)
            if failure.exc is not None and match.cause is None:
                match.cause = failure.exc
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

    ``migration.unresolved`` and code-less (validation) errors name target paths;
    ``migration.dropped`` and ``migration.narrowed`` name source paths, so they
    never suppress a target validation failure.
    """
    return [
        e.path
        for e in errors
        if e.path is not None and getattr(e, "code", None) in (None, _UNRESOLVED)
    ]


def _parse_errors(exc: ValidationError, model: type[Any]) -> list[TransformError]:
    errors: list[TransformError] = []
    for e in exc.errors():
        # Set when a custom validator raised ValueError or AssertionError.
        cause = e.get("ctx", {}).get("error")
        raised = isinstance(cause, Exception)
        errors.append(
            TransformError(
                raised_message("validator", cause) if raised else e["msg"],
                path=format_validation_path(e["loc"], model),
                cause=cause if raised else None,
            )
        )
    return errors


def _as_input(record: Any) -> Any:
    """The wire form of a model, to validate it against another model.

    Unset fields keep their default, except ``None``: an explicit null could fail
    where the other model lets the field be absent but not null.
    """
    if isinstance(record, BaseModel):
        return _drop_unset_nones(
            record.model_dump(by_alias=True),
            record.model_dump(by_alias=True, exclude_unset=True),
        )
    return record


def _drop_unset_nones(full: Any, set_only: Any) -> Any:
    """``full`` without the ``None`` values that ``set_only`` doesn't have."""
    if isinstance(full, dict):
        given = set_only if isinstance(set_only, dict) else {}
        return {
            key: _drop_unset_nones(value, given.get(key))
            for key, value in full.items()
            if value is not None or key in given
        }
    if isinstance(full, list):
        given = set_only if isinstance(set_only, list) else [None] * len(full)
        return [_drop_unset_nones(v, g) for v, g in zip(full, given, strict=True)]
    return full


def _field_values(value: Any, *, for_reading: bool = False) -> Any:
    """``value`` with each model replaced by its field values, keyed by wire name.

    ``for_reading`` keys them by the alias the model reads instead, which can differ
    from the one it writes.

    Unlike ``model_dump``, it keeps excluded fields, leaves out computed ones and
    ignores custom serializers, so a valid model stays valid when read back. Unset
    ``None`` values are left out, as in ``_as_input``.
    """
    if isinstance(value, RootModel):
        return _field_values(value.root, for_reading=for_reading)
    if isinstance(value, BaseModel):
        values: dict[Any, Any] = {}
        for name, field in type(value).model_fields.items():
            if name not in value.__dict__:
                continue
            item = value.__dict__[name]
            if item is None and name not in value.model_fields_set:
                continue
            *parents, key = (
                _read_path(field, name)
                if for_reading
                else [field.serialization_alias or name]
            )
            target = values
            for parent in parents:
                target = target.setdefault(parent, {})
            target[key] = _field_values(item, for_reading=for_reading)
        extra = _field_values(value.model_extra or {}, for_reading=for_reading)
        return {**values, **extra}
    if isinstance(value, dict):
        return {
            key: _field_values(item, for_reading=for_reading)
            for key, item in value.items()
        }
    if type(value) in (list, tuple):
        return type(value)(
            _field_values(item, for_reading=for_reading) for item in value
        )
    return value


def _read_path(field: FieldInfo, name: str) -> list[str | int]:
    """The keys Pydantic follows to read ``field`` from its input."""
    alias = field.validation_alias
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
    returned_model = isinstance(raw, model)
    data = _field_values(raw) if returned_model else _as_input(raw)
    try:
        candidate = _field_values(raw, for_reading=True) if returned_model else data
        return model.model_validate(candidate), []
    except ValidationError as exc:
        errors = _parse_errors(exc, model)
        kept = [
            e for e in errors if e.path is None or not is_covered_by(e.path, reported)
        ]
        return data, kept
    except Exception as exc:  # a validator that raises something else
        return data, [
            TransformError(
                raised_message("output validation", exc), source_value=data, cause=exc
            )
        ]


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
    if parse_input and not isinstance(record, stage.in_schema):
        # A model of another class (such as a source plugin's output) is read by
        # its wire form, as a dict would be.
        record = _as_input(record)
        try:
            record = stage.in_schema.model_validate(record)
        except ValidationError as exc:
            # Continue on the unparsed input; the failures carry no code.
            errors.extend(_parse_errors(exc, stage.in_schema))
        except Exception as exc:
            errors.append(
                TransformError(
                    raised_message("input validation", exc),
                    source_value=record,
                    cause=exc,
                )
            )

    guarded, failures = _guard(context)
    try:
        out = stage.fn(record, guarded)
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
        return TransformResult(result=_as_input(record), errors=errors)

    step_errors = list(out.errors)
    _attach_resolver_failures(failures, step_errors)
    reported = [
        *prior_reported_paths,
        *(e.path for e in errors if e.path is not None),
        *_target_paths(step_errors),
    ]
    result, validation_errors = _validate_output(out.result, stage.out_schema, reported)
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

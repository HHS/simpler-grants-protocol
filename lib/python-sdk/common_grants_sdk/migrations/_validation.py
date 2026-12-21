"""The migration step wrapper: parse, run, guard resolvers, validate.

ADR 0022's wrapper in ``extensions/transforms.py`` returns the parsed copy and
skips validation once a transform reports errors. A migration step instead
validates every output, appends failures to ``errors`` without replacing the
result, and formats paths in the ADR 0034 format, so it has its own wrapper.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from ..extensions.types import TransformError, TransformResult
from ._paths import format_validation_path, is_covered_by
from ._types import MigrationContext, _Stage

R = TypeVar("R")

_UNRESOLVED = "migration.unresolved"

# Where an unresolved lookup lands when the step itself didn't report it: the
# target-version field the resolver exists to fill.
_RESOLVER_PATHS: dict[str, str] = {"opportunity": "opportunity.title"}


def safe_resolve(
    resolver: Callable[[Any], R | None] | None,
    key: Any,
    *,
    path: str,
    message: str | None = None,
) -> tuple[R | None, TransformError | None]:
    """Call a resolver without letting it raise.

    Returns ``(value, None)`` when the resolver returns a value, and
    ``(None, error)`` when it is missing, returns ``None`` or raises, where
    ``error`` is a ``TransformError`` with ``code="migration.unresolved"`` at
    ``path`` and the raised exception, if any, as ``cause``. A step appends the
    error to its ``errors``::

        ref, err = safe_resolve(
            context.resolvers.opportunity if context else None,
            record.opportunity_id,
            path="opportunity.title",
        )
        if err is not None:
            errors.append(err)

    Inside a step, resolvers on the context are already guarded: one that raises
    returns ``None`` and the wrapper attaches the exception as ``cause`` to the
    ``migration.unresolved`` error the step reports.
    """
    text = message or f"could not resolve {key!r}"
    if resolver is None:
        return None, TransformError(
            f"{text}: no resolver supplied", code=_UNRESOLVED, path=path
        )
    try:
        value = resolver(key)
    except Exception as exc:
        return None, TransformError(
            f"{text}: resolver raised {exc!r}",
            code=_UNRESOLVED,
            path=path,
            source_value=key,
            cause=exc,
        )
    if value is None:
        return None, TransformError(
            f"{text}: resolver returned no value",
            code=_UNRESOLVED,
            path=path,
            source_value=key,
        )
    return value, None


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
        if callable(getattr(resolvers, f.name))
    }
    guarded_context = dataclasses.replace(
        context, resolvers=dataclasses.replace(resolvers, **updates)
    )
    return guarded_context, failures


def _attach_resolver_failures(
    failures: list[_ResolverFailure], errors: list[TransformError]
) -> None:
    """Give each resolver failure a ``migration.unresolved`` error with its cause.

    A raised exception is attached as ``cause`` to the first unresolved error the
    step reported without one. When the step reported no unresolved error at
    all, the wrapper adds one so a failed lookup is never silent.
    """
    if not failures:
        return
    unresolved = [e for e in errors if getattr(e, "code", None) == _UNRESOLVED]
    if not unresolved:
        for failure in failures:
            reason = (
                f"resolver raised {failure.exc!r}"
                if failure.exc is not None
                else "resolver returned no value"
            )
            errors.append(
                TransformError(
                    f"could not resolve {failure.name} {failure.key!r}: {reason}",
                    code=_UNRESOLVED,
                    path=_RESOLVER_PATHS.get(failure.name),
                    source_value=failure.key,
                    cause=failure.exc,
                )
            )
        return
    pending = [e for e in unresolved if e.cause is None]
    for failure in failures:
        if failure.exc is not None and pending:
            pending.pop(0).cause = failure.exc


def _parse_errors(exc: ValidationError, model: type[Any]) -> list[TransformError]:
    return [
        TransformError(e["msg"], path=format_validation_path(e["loc"], model))
        for e in exc.errors()
    ]


def _as_input(record: Any) -> Any:
    """The wire form of a model, to validate it against another model."""
    if isinstance(record, BaseModel):
        return record.model_dump(by_alias=True, exclude_unset=True)
    return record


def _validate_output(
    raw: Any, model: type[Any], reported: Sequence[str]
) -> tuple[Any, list[TransformError]]:
    """Validate ``raw`` into ``model``.

    On success, returns the validated model. On failure, returns ``raw`` as a
    ``dict`` with no fields stripped (a model is dumped by wire name, extras
    included), and the failures not at or below a ``reported`` path.
    """
    data = _as_input(raw)
    try:
        return model.model_validate(data), []
    except ValidationError as exc:
        errors = _parse_errors(exc, model)
        kept = [
            e for e in errors if e.path is None or not is_covered_by(e.path, reported)
        ]
        return data, kept
    except Exception as exc:  # a validator that raises something else
        return data, [TransformError(str(exc), source_value=data, cause=exc)]


def run_stage(
    stage: _Stage,
    record: Any,
    context: MigrationContext | None,
    *,
    parse_input: bool,
) -> TransformResult[Any]:
    """Run one step's transform for one object. Never raises for data problems.

    ``parse_input`` is true for a standalone call and for the first step in a
    chain that declares the object; later steps take the previous output as is.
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
            errors.append(TransformError(str(exc), source_value=record, cause=exc))

    guarded, failures = _guard(context)
    try:
        out = stage.fn(record, guarded)
    except Exception as exc:
        errors.append(
            TransformError(
                f"migration step {stage.step} raised {exc!r}",
                handler=stage.step,
                source_value=record,
                cause=exc,
            )
        )
        return TransformResult(result=_as_input(record), errors=errors)

    step_errors = list(out.errors)
    _attach_resolver_failures(failures, step_errors)
    reported = [e.path for e in step_errors if e.path is not None]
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
    current = record
    for index, stage in enumerate(stages):
        out = run_stage(stage, current, context, parse_input=index == 0)
        errors.extend(out.errors)
        current = out.result
    return TransformResult(result=current, errors=errors)

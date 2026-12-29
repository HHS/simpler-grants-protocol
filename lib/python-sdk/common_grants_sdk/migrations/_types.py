"""Public types for ADR 0034 migration steps."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar, Generic, Literal, Protocol, TypeVar
from uuid import UUID

from pydantic import Field

from ..extensions.types import PluginMeta, TransformResult
from ..schemas.pydantic.models.references import OppRef

# The protocol versions the SDK's migration steps connect (ADR 0033's window).
ProtocolVersion = Literal["0.3.0", "0.4.0", "0.5.0", "0.6.0"]

InT = TypeVar("InT", contravariant=True)
OutT = TypeVar("OutT")
FromT = TypeVar("FromT")
ToT = TypeVar("ToT")
EntryT = TypeVar("EntryT")


@dataclass(frozen=True)
class Resolvers:
    """Lookups a consumer supplies for data an older version doesn't carry.

    Resolvers are synchronous, so fetch what you need first and look it up during
    the migration. A resolver that raises, or returns ``None``, makes the step
    report ``migration.unresolved`` with the exception, if any, as ``cause``.

    A step that reports the error itself should set ``source_value`` to the ID it
    looked up. With several records, that is how the exception reaches the right one.
    """

    opportunity: Callable[[UUID], OppRef | None] | None = None


@dataclass(frozen=True)
class MigrationContext:
    """The optional second argument of every migration transform."""

    resolvers: Resolvers = field(default_factory=Resolvers)

    def __post_init__(self) -> None:
        if self.resolvers is None:
            object.__setattr__(self, "resolvers", Resolvers())
        elif not isinstance(self.resolvers, Resolvers):
            # A mistake in the calling code, not a data problem: ignoring it would
            # make every lookup look like missing data.
            raise TypeError("resolvers must be a Resolvers instance")


class MigrationTransform(Protocol[InT, OutT]):
    """A migration transform. ``context`` is optional at every call site.

    ``record`` can be a ``dict`` when an earlier step's output failed validation,
    and the result is a ``dict`` when this step's output fails validation.
    ``TransformResult`` is invariant, so a step may return any of
    ``TransformResult[OutT]``, ``TransformResult[dict[str, Any]]`` or
    ``TransformResult[OutT | dict[str, Any]]``; the wrapper validates it anyway.
    """

    def __call__(
        self, record: InT | dict[str, Any], context: MigrationContext | None = None
    ) -> (
        TransformResult[OutT | dict[str, Any]]
        | TransformResult[OutT]
        | TransformResult[dict[str, Any]]
    ): ...


@dataclass(frozen=True)
class MigrationObjectInput(Generic[FromT, ToT]):
    """One object a step migrates: its schema on each side and both transforms.

    Models passed to or returned by a step are always rebuilt and re-validated,
    since an instance can be mutated after creation. If a schema has a
    non-idempotent validator (such as dividing a percentage by 100 or decoding
    a string) or a ``TypedDict`` with field aliases, return a ``dict`` of the
    input values the schema expects — not a model or its ``model_dump()``.
    Callers should pass input the same way. Models inside a dataclass or named
    tuple are not re-validated.
    """

    from_schema: type[FromT]
    to_schema: type[ToT]
    upgrade: MigrationTransform[FromT, ToT]
    downgrade: MigrationTransform[ToT, FromT]


class MigrationMeta(PluginMeta):
    """A step's plugin metadata, recording the version it migrates from."""

    migrates_from: ProtocolVersion = Field(
        validation_alias="migratesFrom", serialization_alias="migratesFrom"
    )


class MigrationChainError(ValueError):
    """A programming error building or attaching a chain, raised immediately.

    ``reason`` is ``"not-adjacent"`` when a step's ``to_version`` isn't the next
    step's ``from_version``, ``"empty"`` when no steps are given, and
    ``"version-mismatch"`` when a plugin's ``protocol_version`` is neither end of
    the chain.
    """

    def __init__(
        self,
        message: str,
        *,
        reason: Literal["not-adjacent", "empty", "version-mismatch"],
    ) -> None:
        super().__init__(message)
        self.reason: Literal["not-adjacent", "empty", "version-mismatch"] = reason


@dataclass(frozen=True)
class _Stage:
    """One step's transform for one object in one direction."""

    in_schema: type[Any]
    out_schema: type[Any]
    fn: MigrationTransform[Any, Any]
    step: str


@dataclass(frozen=True)
class MigrationSchemaEntry(Generic[FromT, ToT]):
    """A compiled object on a step or chain, in ADR 0022 plugin terms.

    ``source_schema`` is the older version's model and ``common_schema`` the newer
    one's; ``to_common`` upgrades and ``from_common`` downgrades.
    """

    source_schema: type[FromT]
    common_schema: type[ToT]
    to_common: MigrationTransform[FromT, ToT]
    from_common: MigrationTransform[ToT, FromT]


class _ReadOnlyEntries(Generic[EntryT]):
    """Named entries read by attribute; any other name raises ``AttributeError``."""

    __slots__ = ("_entries",)

    _entries: dict[str, EntryT]
    _unknown_name: ClassVar[str]

    def __init__(self, entries: dict[str, EntryT]) -> None:
        object.__setattr__(self, "_entries", dict(entries))

    def __getattr__(self, name: str) -> EntryT:
        # Private and dunder lookups (copy, pickle, a missing ``_entries``) are
        # never object names; answering them from ``_entries`` would recurse.
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return self._entries[name]
        except KeyError:
            raise AttributeError(
                f"{self._unknown_name} {name!r} (available: {sorted(self._entries)})"
            ) from None

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError(f"{type(self).__name__} is read-only")

    def __contains__(self, name: object) -> bool:
        return name in self._entries

    def keys(self) -> list[str]:
        """The object names available."""
        return list(self._entries)


class MigrationSchemas(_ReadOnlyEntries[MigrationSchemaEntry[Any, Any]]):
    """The objects a step or chain declares, by attribute: ``schemas.Organization``.

    Holds only declared objects. Reading any other name raises ``AttributeError``,
    so a step never exposes the default ``Opportunity`` or
    ``AwdRecipientIndividual`` slots a plugin would.
    """

    __slots__ = ()
    _unknown_name = "this migration doesn't declare"

    def __reduce__(self) -> tuple[Any, ...]:
        # Rebuild through __init__: the read-only __setattr__ would reject the
        # default slot-state restore that copy and pickle use.
        return (MigrationSchemas, (self._entries,))

    def __repr__(self) -> str:
        return f"MigrationSchemas({sorted(self._entries)})"

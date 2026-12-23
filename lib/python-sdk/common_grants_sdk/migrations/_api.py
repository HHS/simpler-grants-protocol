"""``define_migration``, ``chain_migrations`` and ``with_migration`` (ADR 0034)."""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Generic, Optional, get_args

import typing_extensions as te

from ..extensions.plugin import Plugin
from ..extensions.schema import PluginDefinitionError
from ..extensions.types import (
    PluginMeta,
    PluginRoutes,
    TransformError,
    TransformResult,
)
from ._types import (
    MigrationChainError,
    MigrationContext,
    MigrationMeta,
    MigrationObjectInput,
    MigrationSchemaEntry,
    MigrationSchemas,
    MigrationTransform,
    ProtocolVersion,
    _Stage,
)
from ._validation import raised_message, run_stages

if TYPE_CHECKING:
    from ..client.auth import Auth
    from ..client.client import Client
    from ..client.config import Config

SchemasT = te.TypeVar("SchemasT", covariant=True, default=MigrationSchemas)

_VERSIONS: tuple[str, ...] = get_args(ProtocolVersion)


def _major_minor(version: str) -> str:
    major, minor, _patch = version.split(".")
    return f"v{major}.{minor}"


def _default_name(from_version: str, to_version: str) -> str:
    return (
        f"commongrants-migration-{_major_minor(from_version)}-"
        f"{_major_minor(to_version)}"
    )


@dataclass(frozen=True, kw_only=True)
class Migration(Plugin[SchemasT], Generic[SchemasT]):
    """A transforms-only plugin that translates records between two versions.

    ``protocol_version`` is ``to_version``, and ``meta.migrates_from`` is
    ``from_version``. ``schemas`` holds only the objects the step (or chain)
    declares; each has ``source_schema`` (the ``from_version`` model),
    ``common_schema`` (the ``to_version`` model), ``to_common`` (upgrade) and
    ``from_common`` (downgrade), all taking an optional ``MigrationContext``.
    """

    from_version: ProtocolVersion
    to_version: ProtocolVersion
    meta: MigrationMeta
    routes: PluginRoutes[Any, Any] = field(default_factory=PluginRoutes)

    def __post_init__(self) -> None:
        if not isinstance(self.meta, MigrationMeta):
            raise PluginDefinitionError(
                "migration",
                [f"meta must be a MigrationMeta, got {type(self.meta).__name__}"],
            )
        # Default to to_version before Plugin syncs the version onto meta, so a
        # directly constructed step gets it on both.
        if self.protocol_version is None and self.meta.protocol_version is None:
            object.__setattr__(self, "protocol_version", self.to_version)
        super().__post_init__()
        errors: list[str] = []
        if self.protocol_version != self.to_version:
            errors.append(
                f"protocol_version {self.protocol_version!r} must equal "
                f"to_version {self.to_version!r}"
            )
        if self.meta.migrates_from != self.from_version:
            errors.append(
                f"meta.migrates_from {self.meta.migrates_from!r} must equal "
                f"from_version {self.from_version!r}"
            )
        if self.from_version not in _VERSIONS or self.to_version not in _VERSIONS:
            errors.append(
                f"from_version {self.from_version!r} and to_version "
                f"{self.to_version!r} must be in {list(_VERSIONS)}"
            )
        elif _VERSIONS.index(self.from_version) >= _VERSIONS.index(self.to_version):
            # Not exact adjacency: chain_migrations builds multi-version steps.
            errors.append(
                f"from_version {self.from_version!r} must be older than "
                f"to_version {self.to_version!r}"
            )
        if errors:
            raise PluginDefinitionError("migration", errors)

    def get_client(  # type: ignore[override]
        self,
        config: "Optional[Config]" = None,
        auth: "Optional[Auth]" = None,
    ) -> "Client":
        """Return a plain client scoped to ``to_version``. Steps never call it.

        A supplied ``config`` is copied, never changed, when its version differs.
        """
        from ..client.client import Client
        from ..client.config import Config

        if config is None:
            config = Config(version=self.to_version)
        elif config.version != self.to_version:
            config = copy.copy(config)
            config.version = self.to_version
        return Client(config=config, auth=auth)


class _Runner:
    """The ``to_common`` / ``from_common`` of a compiled object: runs its stages."""

    __slots__ = ("_stages",)

    def __init__(self, stages: Sequence[_Stage]) -> None:
        self._stages = tuple(stages)

    def __call__(
        self, record: Any, context: MigrationContext | None = None
    ) -> TransformResult[Any]:
        return run_stages(self._stages, record, context)


def _entry(
    source_schema: type[Any],
    common_schema: type[Any],
    upgrade: Sequence[_Stage],
    downgrade: Sequence[_Stage],
) -> MigrationSchemaEntry[Any, Any]:
    return MigrationSchemaEntry(
        source_schema=source_schema,
        common_schema=common_schema,
        to_common=_Runner(upgrade),
        from_common=_Runner(downgrade),
    )


def _resolve_meta(
    meta: PluginMeta | None, from_version: ProtocolVersion, to_version: ProtocolVersion
) -> MigrationMeta:
    if meta is None:
        return MigrationMeta(
            name=_default_name(from_version, to_version),
            source_system="commongrants",
            capabilities=["transforms"],
            migrates_from=from_version,
            protocol_version=to_version,
        )
    errors: list[str] = []
    if meta.protocol_version not in (None, to_version):
        errors.append(
            f"meta.protocol_version {meta.protocol_version!r} must equal "
            f"to_version {to_version!r}"
        )
    declared_from = getattr(meta, "migrates_from", None)
    if declared_from not in (None, from_version):
        errors.append(
            f"meta.migrates_from {declared_from!r} must equal "
            f"from_version {from_version!r}"
        )
    if meta.capabilities not in (None, ["transforms"]):
        errors.append(
            f"meta.capabilities {meta.capabilities!r} must be ['transforms']: "
            f"a migration step declares no routes, filters or custom fields"
        )
    if errors:
        raise PluginDefinitionError("migration", errors)
    return MigrationMeta(
        name=meta.name,
        source_system=meta.source_system,
        version=meta.version,
        capabilities=["transforms"],
        migrates_from=from_version,
        protocol_version=to_version,
    )


def define_migration(
    *,
    from_version: ProtocolVersion,
    to_version: ProtocolVersion,
    schemas: Mapping[str, MigrationObjectInput[Any, Any]],
    meta: PluginMeta | None = None,
) -> Migration[MigrationSchemas]:
    """Compile a migration step between two adjacent protocol versions.

    Per object, ``from_schema`` becomes ``source_schema``, ``to_schema`` becomes
    ``common_schema``, ``upgrade`` becomes ``to_common`` and ``downgrade`` becomes
    ``from_common``. Each compiled transform parses its input (continuing on the
    unparsed input if that fails), runs the step with a guarded context, and
    validates the output against the other version's model, appending any failure
    not at or below a path the step already reported.

    Raises:
        PluginDefinitionError: If an entry isn't a ``MigrationObjectInput``, the
            versions aren't known protocol versions with ``from_version`` older
            than ``to_version``, or ``meta`` conflicts with the versions.
    """
    errors: list[str] = []
    for label, version in (("from_version", from_version), ("to_version", to_version)):
        if version not in _VERSIONS:
            errors.append(f"{label} {version!r} is not one of {list(_VERSIONS)}")
    if not errors and _VERSIONS.index(to_version) != _VERSIONS.index(from_version) + 1:
        errors.append(
            f"from_version {from_version!r} and to_version {to_version!r} must be "
            f"adjacent versions, oldest first; chain_migrations() composes steps "
            f"across more than one version"
        )
    for name, inp in schemas.items():
        if not isinstance(inp, MigrationObjectInput):
            errors.append(f"schemas[{name!r}]: not a MigrationObjectInput")
    if errors:
        raise PluginDefinitionError("migration", errors)

    resolved_meta = _resolve_meta(meta, from_version, to_version)
    step = resolved_meta.name
    entries = {
        name: _entry(
            inp.from_schema,
            inp.to_schema,
            [_Stage(inp.from_schema, inp.to_schema, inp.upgrade, step)],
            [_Stage(inp.to_schema, inp.from_schema, inp.downgrade, step)],
        )
        for name, inp in schemas.items()
    }
    return Migration(
        schemas=MigrationSchemas(entries),
        meta=resolved_meta,
        from_version=from_version,
        to_version=to_version,
        protocol_version=to_version,
    )


def chain_migrations(*steps: Migration[Any]) -> Migration[MigrationSchemas]:
    """Compose adjacent steps (or chains) into one migration.

    Each object's ``to_common`` runs the steps that declare it from first to last
    and its ``from_common`` from last to first, threading the same context.
    Only the first declaring step parses the input; later steps take the previous
    output as is, including a partial ``dict``. Errors are concatenated in the
    order the steps ran. Only objects some step declares are exposed.

    Raises:
        MigrationChainError: ``reason="empty"`` with no steps, or
            ``reason="not-adjacent"`` when a step's ``to_version`` isn't the next
            step's ``from_version``.
    """
    if not steps:
        raise MigrationChainError("Cannot chain zero migration steps", reason="empty")
    for prev, curr in zip(steps, steps[1:]):
        if prev.to_version != curr.from_version:
            raise MigrationChainError(
                f"Migration steps are not adjacent: {prev.meta.name} ends at "
                f"{prev.to_version} but {curr.meta.name} starts at "
                f"{curr.from_version} ({prev.to_version} != {curr.from_version})",
                reason="not-adjacent",
            )

    declared_by_step = [(step, _declared(step)) for step in steps]
    names = dict.fromkeys(name for _step, names in declared_by_step for name in names)
    entries: dict[str, MigrationSchemaEntry[Any, Any]] = {}
    for name in names:
        declared: list[tuple[Migration[Any], MigrationSchemaEntry[Any, Any]]] = [
            (step, getattr(step.schemas, name))
            for step, declared_names in declared_by_step
            if name in declared_names
        ]
        upgrade = [
            stage
            for step, entry in declared
            for stage in _stages(
                entry.to_common, entry.source_schema, entry.common_schema, step
            )
        ]
        downgrade = [
            stage
            for step, entry in reversed(declared)
            for stage in _stages(
                entry.from_common, entry.common_schema, entry.source_schema, step
            )
        ]
        entries[name] = _entry(
            declared[0][1].source_schema,
            declared[-1][1].common_schema,
            upgrade,
            downgrade,
        )

    from_version = steps[0].from_version
    to_version = steps[-1].to_version
    return Migration(
        schemas=MigrationSchemas(entries),
        meta=_resolve_meta(None, from_version, to_version),
        from_version=from_version,
        to_version=to_version,
        protocol_version=to_version,
    )


def _stages(
    fn: MigrationTransform[Any, Any],
    in_schema: type[Any],
    out_schema: type[Any],
    step: Migration[Any],
) -> tuple[_Stage, ...]:
    """The stages ``fn`` runs: a compiled transform's own (a nested chain's are
    already flattened), or ``fn`` itself as one stage."""
    if isinstance(fn, _Runner):
        return fn._stages
    return (_Stage(in_schema, out_schema, fn, step.meta.name),)


def _declared(migration: Migration[Any]) -> list[str]:
    schemas = migration.schemas
    if isinstance(schemas, MigrationSchemas):
        return schemas.keys()
    raise TypeError(
        f"{migration.meta.name}: schemas must be MigrationSchemas, "
        f"got {type(schemas).__name__}"
    )


@dataclass(frozen=True)
class MigratedEntry:
    """One object's translation from a source plugin to the other end of a chain.

    ``to_common`` goes from the source system to the target version, and
    ``from_common`` back. Both take an optional ``MigrationContext`` and forward
    it to the chain.
    """

    to_common: MigrationTransform[Any, Any]
    from_common: MigrationTransform[Any, Any]


class MigratedTransforms:
    """Per-object transforms ``with_migration`` returns. Not a ``Plugin``.

    Read by attribute (``out.Organization.to_common(record)``). Only objects for
    which both the plugin declares transforms and the chain declares a step are
    present; any other name raises ``AttributeError``.
    """

    __slots__ = ("_entries", "from_version", "to_version")

    from_version: str
    to_version: str

    def __init__(
        self,
        entries: dict[str, MigratedEntry],
        *,
        from_version: str,
        to_version: str,
    ) -> None:
        object.__setattr__(self, "_entries", dict(entries))
        object.__setattr__(self, "from_version", from_version)
        object.__setattr__(self, "to_version", to_version)

    def __getattr__(self, name: str) -> MigratedEntry:
        # Private and dunder lookups (copy, pickle, a missing ``_entries``) are
        # never object names; answering them from ``_entries`` would recurse.
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return self._entries[name]
        except KeyError:
            raise AttributeError(
                f"no migrated transforms for {name!r} "
                f"(available: {sorted(self._entries)})"
            ) from None

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("MigratedTransforms is read-only")

    def __reduce__(self) -> tuple[Any, ...]:
        # Rebuild through __init__: the read-only __setattr__ would reject the
        # default slot-state restore that copy uses.
        return (
            _rebuild_migrated,
            (self._entries, self.from_version, self.to_version),
        )

    def __contains__(self, name: object) -> bool:
        return name in self._entries

    def keys(self) -> list[str]:
        """The object names available."""
        return list(self._entries)


class _PluginCrash(TransformResult[Any]):
    """The result of an ADR 0022 plugin transform that raised."""


def _rebuild_migrated(
    entries: dict[str, MigratedEntry], from_version: str, to_version: str
) -> MigratedTransforms:
    return MigratedTransforms(entries, from_version=from_version, to_version=to_version)


def _call_plugin(
    fn: Callable[[Any], TransformResult[Any]], record: Any, label: str
) -> TransformResult[Any]:
    """Run an ADR 0022 plugin transform, turning an exception into an error.

    A crash returns an empty result (as ``extensions/transforms.py`` does), marked
    so ``_then`` stops instead of handing a foreign record to a migration step.
    ``build_transforms`` catches its own crashes, so an empty result with an error
    that has a ``cause`` counts as one too.
    """
    try:
        out = fn(record)
        errors = list(out.errors)
        if out.result == {} and any(e.cause is not None for e in errors):
            return _PluginCrash(result={}, errors=errors)
        return out
    except Exception as exc:
        return _PluginCrash(
            result={},
            errors=[
                TransformError(
                    raised_message(label, exc),
                    source_value=record,
                    cause=exc,
                )
            ],
        )


def _then(
    first: Callable[[Any, MigrationContext | None], TransformResult[Any]],
    second: Callable[[Any, MigrationContext | None], TransformResult[Any]],
) -> MigrationTransform[Any, Any]:
    def run(
        record: Any, context: MigrationContext | None = None
    ) -> TransformResult[Any]:
        a = first(record, context)
        if isinstance(a, _PluginCrash):
            return TransformResult(result={}, errors=list(a.errors))
        b = second(a.result, context)
        return TransformResult(result=b.result, errors=[*a.errors, *b.errors])

    return run


def _has_transforms(entry: Any) -> bool:
    return callable(getattr(entry, "to_common", None)) and callable(
        getattr(entry, "from_common", None)
    )


def with_migration(
    plugin: Plugin[Any], migration: Migration[Any]
) -> MigratedTransforms:
    """Attach a source plugin at either end of a migration.

    With the plugin at ``migration.from_version``, ``to_common`` runs the plugin's
    ``to_common`` then the migration's ``to_common``, and ``from_common`` the
    migration's ``from_common`` then the plugin's. With the plugin at
    ``migration.to_version``, ``to_common`` runs the plugin then the migration's
    ``from_common``, and ``from_common`` the migration's ``to_common`` then the
    plugin. Errors from both are concatenated in the order they ran.

    Raises:
        MigrationChainError: ``reason="version-mismatch"`` when
            ``plugin.protocol_version`` is unset or is neither end.
    """
    version = plugin.protocol_version
    if version not in (migration.from_version, migration.to_version):
        raise MigrationChainError(
            f"Plugin {plugin.meta.name!r} is at protocol version {version!r}, "
            f"but the migration runs {migration.from_version} -> "
            f"{migration.to_version}",
            reason="version-mismatch",
        )
    at_from = version == migration.from_version
    entries: dict[str, MigratedEntry] = {}
    # A chain of one validates and guards directly constructed entries too.
    schemas = chain_migrations(migration).schemas
    for name in schemas.keys():
        source = getattr(plugin.schemas, name, None)
        if not _has_transforms(source):
            continue
        step = getattr(schemas, name)
        label = f"{plugin.meta.name}.{name}"

        def plugin_to(
            record: Any, _ctx: Any, _src: Any = source, _l: str = label
        ) -> Any:
            return _call_plugin(_src.to_common, record, f"{_l}.to_common")

        def plugin_from(
            record: Any, _ctx: Any, _src: Any = source, _l: str = label
        ) -> Any:
            return _call_plugin(_src.from_common, record, f"{_l}.from_common")

        towards = step.to_common if at_from else step.from_common
        back = step.from_common if at_from else step.to_common
        entries[name] = MigratedEntry(
            to_common=_then(plugin_to, towards),
            from_common=_then(back, plugin_from),
        )
    return MigratedTransforms(
        entries,
        from_version=version,
        to_version=(migration.to_version if at_from else migration.from_version),
    )

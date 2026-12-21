"""Plugin assembly: ``PluginSchemas``, ``Plugin``, and ``define_plugin``.

A plugin maps the schema extensions an author builds with ``schema(...)`` onto the
registered extensible schemas, keyed by registry name, and (optionally) registers
per-route custom filters via ``routes`` (a ``PluginRoutes`` carrier). Schemas a plugin
does not extend fall back to the base schema (a ``SchemaOnly``), never ``None``, so
consumers get fully-typed, non-optional dot access: ``plugin.schemas.Opportunity``.

``plugin.get_client(...)`` returns a client already scoped with the plugin's routes and
schemas: ``client.opportunities.search(filters=...)`` is typed by the registered filter
TypedDict, and responses parse with the plugin's Opportunity schema by default. Award
responses parse into ``AwardBase`` composed with the plugin's ``AwdRecipientIndividual``
schema, where award custom fields live.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import TYPE_CHECKING, Any, Generic, Optional, Protocol, cast

import typing_extensions as te

from ..schemas.pydantic.models import AwardBase, AwdRecipientIndividual, OpportunityBase
from ..schemas.pydantic.models.award import RecipientT
from .filters import validate_routes
from .schema import (
    PluginDefinitionError,
    SchemaOnly,
    SchemaWithTransforms,
    schema,
)
from .types import AwardFiltersT, FiltersT, PluginMeta, PluginRoutes

if TYPE_CHECKING:
    from ..client.auth import Auth
    from ..client.client import Client
    from ..client.config import Config

SchemasT = te.TypeVar("SchemasT")
# Plugin is frozen, so its schemas parameter can be covariant. That lets
# get_client's self-type match PluginSchemas structurally against
# _PluginSchemasView, whichever entry kind fills each slot.
_SchemasT_co = te.TypeVar("_SchemasT_co", covariant=True)
_TCommon_co = te.TypeVar("_TCommon_co", covariant=True)
_OppT_co = te.TypeVar("_OppT_co", covariant=True)
_RecT_co = te.TypeVar("_RecT_co", covariant=True)


class _ParsesInto(Protocol[_TCommon_co]):
    """A schema slot's entry, either kind (``SchemaOnly`` or ``SchemaWithTransforms``),
    read for the common model it parses into."""

    @property
    def common_schema(self) -> type[_TCommon_co]: ...


class _PluginSchemasView(Protocol[_OppT_co, _RecT_co]):
    """Read-only view of ``PluginSchemas``: one property per extensible schema,
    typed by the common model that slot parses into.

    ``Plugin.get_client`` reads the plugin's schemas through this view, so its
    single signature covers every combination of entry kinds. A new extensible
    schema adds one property here.
    """

    @property
    def Opportunity(self) -> _ParsesInto[_OppT_co]: ...
    @property
    def AwdRecipientIndividual(self) -> _ParsesInto[_RecT_co]: ...


# The item model a get_client()-scoped client parses responses into: the common
# model bound to the plugin's Opportunity schema slot (OpportunityBase or a
# custom-fields parametrization), defaulting to the base when unextended.
# Bound is OpportunityBase[Any] (not OpportunityBase) because the custom-fields
# type parameter is invariant — a bare OpportunityBase bound would reject
# OpportunityBase[OppCustomFields].
ItemT = te.TypeVar(
    "ItemT", bound="OpportunityBase[Any]", default="OpportunityBase[Any]"
)

# The fallback for a schema a plugin does not extend: the base schema, no custom
# fields, no transforms. A SchemaOnly type, so unextended slots have no
# to_common either.
DefaultOpportunity = SchemaOnly[OpportunityBase]
DefaultAwdRecipientIndividual = SchemaOnly[AwdRecipientIndividual]

_TOpportunity = te.TypeVar("_TOpportunity", default=DefaultOpportunity)
# Appended after _TOpportunity, with a default, so PluginSchemas[O] keeps its meaning.
_TRecipient = te.TypeVar("_TRecipient", default=DefaultAwdRecipientIndividual)


@dataclass
class PluginSchemas(Generic[_TOpportunity, _TRecipient]):
    """Maps your extensions to the extensible schemas. Construct it directly.

    Pass one extension per schema you extend, keyed by the registered schema name.
    Schemas you omit fall back to the base schema (a ``SchemaOnly``), never
    ``None``. Unknown schema names are a *static* error, and each slot's type is
    inferred concretely, so consumers get non-optional dot access::

        plugin = define_plugin(PluginSchemas(Opportunity=opp_ext), meta=...)
        plugin.schemas.Opportunity   # the extension you passed

    There is one field per registered extensible schema. Award custom fields live
    on the award's individual recipient, so awards are extended through
    ``AwdRecipientIndividual``.
    """

    Opportunity: _TOpportunity = field(
        default_factory=lambda: cast(
            _TOpportunity, schema(common_schema=OpportunityBase)
        )
    )
    AwdRecipientIndividual: _TRecipient = field(
        default_factory=lambda: cast(
            _TRecipient, schema(common_schema=AwdRecipientIndividual)
        )
    )


@dataclass(frozen=True)
class Plugin(Generic[_SchemasT_co, FiltersT, AwardFiltersT]):
    """The plugin singleton consumers import.

    ``schemas`` is a typed dataclass, so ``plugin.schemas.Opportunity`` is
    fully typed (dot access). ``routes`` is the typed custom-filter registration
    (``PluginRoutes``); each resource's filter TypedDict flows through
    ``get_client`` to type ``client.opportunities.search(filters=...)`` and
    ``client.awards.search(filters=...)``.
    """

    schemas: _SchemasT_co
    routes: PluginRoutes[FiltersT, AwardFiltersT]
    meta: PluginMeta
    # The protocol version the plugin binds (ADR 0033), mirrored on
    # ``meta.protocol_version``. ``None`` when the plugin doesn't declare one.
    protocol_version: str | None = None

    def __post_init__(self) -> None:
        """Keep ``protocol_version`` and ``meta.protocol_version`` in step.

        Whichever is set is copied onto the other; both set and different is an
        error, so a directly constructed plugin behaves like ``define_plugin``'s.
        """
        meta_version = self.meta.protocol_version
        if self.protocol_version is None:
            object.__setattr__(self, "protocol_version", meta_version)
        elif meta_version is None:
            object.__setattr__(
                self,
                "meta",
                self.meta.model_copy(
                    update={"protocol_version": self.protocol_version}
                ),
            )
        elif meta_version != self.protocol_version:
            raise PluginDefinitionError(
                "plugin",
                [
                    f"protocol_version {self.protocol_version!r} conflicts with "
                    f"meta.protocol_version {meta_version!r}"
                ],
            )

    # One signature for every entry-kind combination: the self-type reads each
    # slot's common model through _PluginSchemasView, whichever entry kind holds it.
    def get_client(
        self: "Plugin[_PluginSchemasView[ItemT, RecipientT], FiltersT, AwardFiltersT]",
        config: "Optional[Config]" = None,
        auth: "Optional[Auth]" = None,
    ) -> "Client[FiltersT, ItemT, AwardFiltersT, AwardBase[RecipientT]]":
        """Return a client pre-scoped with this plugin's routes and schemas.

        Consumers call ``plugin.get_client(config)`` instead of constructing a
        client and binding the plugin's schemas/routes by hand. The returned
        client types ``opportunities.search(filters=...)`` by the plugin's
        registered filters and parses responses with its Opportunity schema, and
        awards into ``AwardBase`` over its ``AwdRecipientIndividual`` schema.
        """
        # Local import: the client imports from extensions, so importing it at
        # module scope here would create a cycle.
        from ..client.client import Client

        client = Client(config=config, auth=auth)
        client._bind_schemas(cast("Any", self.schemas))
        client._bind_routes(cast("Any", self.routes))
        # Client() infers its defaults here; the signature carries the precise type.
        return cast(
            "Client[FiltersT, ItemT, AwardFiltersT, AwardBase[RecipientT]]", client
        )


def define_plugin(
    schemas: SchemasT,
    *,
    routes: PluginRoutes[FiltersT, AwardFiltersT] | None = None,
    meta: PluginMeta,
    protocol_version: str | None = None,
) -> Plugin[SchemasT, FiltersT, AwardFiltersT]:
    """Assemble the plugin from schema extensions, optional route registrations,
    and metadata.

    Each schema attribute name must equal the entry's ``schema_name``, so
    ``schemas.Opportunity`` really holds the Opportunity extensible schema.

    ``routes`` is the typed custom-filter registration (``PluginRoutes``), threaded
    onto the returned plugin so ``plugin.get_client()`` can classify and type custom
    filters. Omitted, it defaults to a carrier with no registered filters.

    ``protocol_version`` is the protocol version the plugin binds (ADR 0033). It is
    set on both ``plugin.protocol_version`` and ``plugin.meta.protocol_version``.
    Omitted, both take ``meta.protocol_version`` (``None`` unless the meta sets it).

    Raises:
        PluginDefinitionError: If any slot does not hold a schema extension, or holds
            one whose ``schema_name`` does not match its attribute name, or
            ``protocol_version`` conflicts with ``meta.protocol_version``.
        FilterError: If ``routes`` registers a filter whose value type is not a known
            filter value model (validated here so the author catches it at definition,
            not the consumer at ``get_client``).
    """
    errors: list[str] = []
    for fld in fields(cast(Any, schemas)):
        entry = getattr(schemas, fld.name)
        if not isinstance(entry, (SchemaWithTransforms, SchemaOnly)):
            errors.append(f"schemas.{fld.name}: not a schema extension")
        elif entry.schema_name != fld.name:
            errors.append(
                f"schemas.{fld.name}: holds the {entry.schema_name!r} extensible "
                f"schema; the attribute name must match the schema name"
            )
    resolved_meta = meta
    if protocol_version is not None:
        if meta.protocol_version not in (None, protocol_version):
            errors.append(
                f"protocol_version {protocol_version!r} conflicts with "
                f"meta.protocol_version {meta.protocol_version!r}"
            )
        else:
            resolved_meta = meta.model_copy(
                update={"protocol_version": protocol_version}
            )
    if errors:
        raise PluginDefinitionError("plugin", errors)
    resolved_routes: PluginRoutes[Any, Any] = (
        routes if routes is not None else PluginRoutes()
    )
    # Validate the routes here, when the plugin is defined, so that a plugin author
    # sees an invalid filter registration right away instead of a consumer running
    # into it later when they build a client. The client validates the routes again
    # when it binds them, which covers clients built without define_plugin.
    validate_routes(resolved_routes)
    return Plugin(
        schemas=schemas,
        routes=resolved_routes,
        meta=resolved_meta,
        protocol_version=resolved_meta.protocol_version,
    )

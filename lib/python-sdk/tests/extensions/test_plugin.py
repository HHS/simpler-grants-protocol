"""Tests for plugin.py -- PluginSchemas / Plugin / define_plugin assembly."""

from dataclasses import dataclass, replace
from typing import Any, Optional

import pytest
from pydantic import BaseModel, Field

from common_grants_sdk.client.config import Config
from common_grants_sdk.extensions import (
    EXTENSIBLE_SCHEMA_MAP,
    TRANSFORM_SLOT_NAMES,
    CustomField,
    CustomFieldSet,
    PassthroughModel,
    Plugin,
    PluginMeta,
    PluginRoutes,
    PluginSchemas,
    ResourceRoutes,
    SchemaOnly,
    SchemaWithTransforms,
    TransformError,
    TransformOnlySchema,
    TransformResult,
    define_plugin,
    schema,
    transform_schema,
)
from common_grants_sdk.extensions.schema import PluginDefinitionError
from common_grants_sdk.schemas.pydantic.filters import AwardFilters
from common_grants_sdk.schemas.pydantic.filters.opportunity import (
    OpportunityFilters,
    StringArray,
)
from common_grants_sdk.schemas.pydantic.models import (
    AwdRecipientIndividual,
    OpportunityBase,
)
from tests.schemas.award_fixtures import RecipientFields


class OpportunityFields(CustomFieldSet):
    agency_code: Optional[CustomField[str]] = Field(
        default=None, description="Agency code"
    )


def _meta() -> PluginMeta:
    return PluginMeta(name="test", source_system="test-system")


# ---------------------------------------------------------------------------
# define_plugin assembly
# ---------------------------------------------------------------------------


def test_define_plugin_returns_plugin_with_schemas_and_meta():
    ext = schema(common_schema=OpportunityBase[OpportunityFields])
    plugin = define_plugin(PluginSchemas(Opportunity=ext), meta=_meta())
    assert isinstance(plugin, Plugin)
    assert plugin.schemas.Opportunity is ext
    assert plugin.meta.name == "test"
    assert plugin.meta.source_system == "test-system"


def test_omitted_schema_falls_back_to_base_schema_only_extension():
    """An unextended PluginSchemas slot is a SchemaOnly over the base, never None."""
    plugin = define_plugin(PluginSchemas(), meta=_meta())
    entry = plugin.schemas.Opportunity
    assert isinstance(entry, SchemaOnly)
    assert entry.schema_name == "Opportunity"
    assert entry.custom_fields == {}
    # The base schema has no custom fields declared.
    assert entry.common_schema is OpportunityBase


def test_omitted_recipient_falls_back_to_base_recipient():
    """Leaving out the recipient slot falls back to the untyped base recipient."""
    plugin = define_plugin(PluginSchemas(), meta=_meta())
    entry = plugin.schemas.AwdRecipientIndividual
    assert isinstance(entry, SchemaOnly)
    assert entry.schema_name == "AwdRecipientIndividual"
    assert entry.common_schema is AwdRecipientIndividual
    assert entry.custom_fields == {}


def test_recipient_only_plugin_keeps_the_base_opportunity():
    recipient = schema(common_schema=AwdRecipientIndividual[RecipientFields])
    plugin = define_plugin(
        PluginSchemas(AwdRecipientIndividual=recipient), meta=_meta()
    )
    assert plugin.schemas.AwdRecipientIndividual is recipient
    assert plugin.schemas.Opportunity.common_schema is OpportunityBase


def test_plugin_holds_both_opportunity_and_recipient_extensions():
    opportunity = schema(common_schema=OpportunityBase[OpportunityFields])
    recipient = schema(common_schema=AwdRecipientIndividual[RecipientFields])
    plugin = define_plugin(
        PluginSchemas(Opportunity=opportunity, AwdRecipientIndividual=recipient),
        meta=_meta(),
    )
    assert plugin.schemas.Opportunity is opportunity
    assert plugin.schemas.AwdRecipientIndividual is recipient


def test_define_plugin_rejects_entries_in_the_wrong_slot():
    opportunity = schema(common_schema=OpportunityBase[OpportunityFields])
    recipient = schema(common_schema=AwdRecipientIndividual[RecipientFields])
    swapped = PluginSchemas(
        Opportunity=recipient,  # type: ignore[arg-type]
        AwdRecipientIndividual=opportunity,  # type: ignore[arg-type]
    )
    with pytest.raises(PluginDefinitionError) as exc:
        define_plugin(swapped, meta=_meta())
    assert exc.value.errors == [
        "schemas.Opportunity: holds the 'AwdRecipientIndividual' extensible schema; "
        "the attribute name must match the schema name",
        "schemas.AwdRecipientIndividual: holds the 'Opportunity' extensible schema; "
        "the attribute name must match the schema name",
    ]


def test_define_plugin_rejects_non_extension_in_recipient_slot():
    bad = PluginSchemas(AwdRecipientIndividual=RecipientFields)  # type: ignore[arg-type]
    with pytest.raises(PluginDefinitionError, match="schemas.AwdRecipientIndividual"):
        define_plugin(bad, meta=_meta())


def test_mappings_entry_is_a_transform_extension():
    ext = schema(
        source_schema=PassthroughModel,
        common_schema=OpportunityBase,
        mappings={
            "to_common": {"title": {"field": "opportunity_title"}},
            "from_common": {"opportunity_title": {"field": "title"}},
        },
    )
    plugin = define_plugin(PluginSchemas(Opportunity=ext), meta=_meta())
    assert isinstance(plugin.schemas.Opportunity, SchemaWithTransforms)


def test_define_plugin_rejects_non_extension_in_slot():
    bad = PluginSchemas(Opportunity="not an extension")  # type: ignore[arg-type]
    with pytest.raises(PluginDefinitionError, match="not a schema extension"):
        define_plugin(bad, meta=_meta())


def test_define_plugin_rejects_schema_name_mismatch():
    """A slot holding an extension whose schema_name differs from the attribute name raises."""
    # Hand-build an extension tagged with a different schema name than its slot.
    mismatched = SchemaOnly(
        schema_name="Program",
        common_schema=OpportunityBase,
        custom_fields={},
    )
    bad = PluginSchemas(Opportunity=mismatched)  # type: ignore[arg-type]
    with pytest.raises(
        PluginDefinitionError, match="attribute name must match the schema name"
    ):
        define_plugin(bad, meta=_meta())


# ---------------------------------------------------------------------------
# Plugin container
# ---------------------------------------------------------------------------


def test_plugin_is_frozen():
    plugin = define_plugin(PluginSchemas(), meta=_meta())
    with pytest.raises((AttributeError, TypeError)):
        plugin.meta = _meta()  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Route registration (PluginRoutes threaded onto the plugin)
# ---------------------------------------------------------------------------


class OppSearchFilters(OpportunityFilters, total=False):
    """A route filter TypedDict registering one custom filter (agency)."""

    agency: StringArray


def test_define_plugin_threads_routes_onto_plugin():
    """The PluginRoutes carrier passed to define_plugin is threaded onto the plugin.

    Regression: if define_plugin dropped ``routes=``, plugin.routes would default
    to the empty carrier and the registered custom filters would be lost.
    """
    registered: PluginRoutes = PluginRoutes(
        opportunities=ResourceRoutes(search=OppSearchFilters)
    )
    plugin = define_plugin(
        PluginSchemas(Opportunity=schema(common_schema=OpportunityBase)),
        routes=registered,
        meta=_meta(),
    )
    assert plugin.routes is registered
    assert plugin.routes.opportunities.search is OppSearchFilters


def test_define_plugin_defaults_routes_to_empty_carrier():
    """Omitting ``routes`` yields a concrete, non-optional empty carrier (never None)."""
    plugin = define_plugin(PluginSchemas(), meta=_meta())
    assert isinstance(plugin.routes, PluginRoutes)
    # The empty carrier registers no custom filters.
    assert plugin.routes.opportunities.search is None


class AwardSearchFilters(AwardFilters, total=False):
    """An award route filter TypedDict registering one custom filter."""

    program_code: StringArray


def test_define_plugin_threads_awards_only_routes():
    """Awards register on their own slot; opportunities need no dummy entry."""
    plugin = define_plugin(
        PluginSchemas(),
        routes=PluginRoutes(awards=ResourceRoutes(search=AwardSearchFilters)),
        meta=_meta(),
    )
    assert plugin.routes.awards.search is AwardSearchFilters
    assert plugin.routes.opportunities.search is None


def test_define_plugin_default_carrier_has_an_empty_awards_slot():
    plugin = define_plugin(PluginSchemas(), meta=_meta())
    assert plugin.routes.awards.search is None


# ---------------------------------------------------------------------------
# Transform-only slots (Organization, Competition)
# ---------------------------------------------------------------------------


class SourceOrg(BaseModel):
    org_name: str


class CommonOrg(BaseModel):
    name: str


class SourceCompetition(BaseModel):
    comp_title: str


class CommonCompetition(BaseModel):
    title: str


def _org_to_common(org: SourceOrg) -> TransformResult[CommonOrg]:
    return TransformResult(result=CommonOrg(name=org.org_name), errors=[])


def _org_from_common(org: CommonOrg) -> TransformResult[SourceOrg]:
    return TransformResult(result=SourceOrg(org_name=org.name), errors=[])


def _organization(**overrides: Any) -> TransformOnlySchema[SourceOrg, CommonOrg]:
    kwargs: dict[str, Any] = {
        "source_schema": SourceOrg,
        "common_schema": CommonOrg,
        "to_common": _org_to_common,
        "from_common": _org_from_common,
    }
    kwargs.update(overrides)
    return transform_schema(**kwargs)


def _competition() -> TransformOnlySchema[SourceCompetition, CommonCompetition]:
    return transform_schema(
        source_schema=SourceCompetition,
        common_schema=CommonCompetition,
        to_common=lambda c: TransformResult(result={"title": c.comp_title}, errors=[]),
        from_common=lambda c: TransformResult(
            result={"comp_title": c.title}, errors=[]
        ),
    )


def test_transform_slot_names_are_organization_and_competition():
    assert TRANSFORM_SLOT_NAMES == ("Organization", "Competition")


def test_plugin_holds_organization_and_competition_transforms():
    organization = _organization()
    competition = _competition()
    plugin = define_plugin(
        PluginSchemas(Organization=organization, Competition=competition),
        meta=_meta(),
    )
    assert plugin.schemas.Organization is organization
    assert plugin.schemas.Competition is competition
    assert plugin.schemas.Organization.source_schema is SourceOrg
    assert plugin.schemas.Organization.common_schema is CommonOrg

    up = plugin.schemas.Organization.to_common(SourceOrg(org_name="Acme"))
    assert up.errors == []
    assert up.result == CommonOrg(name="Acme")
    down = plugin.schemas.Organization.from_common(up.result)
    assert down.errors == []
    assert down.result == SourceOrg(org_name="Acme")

    # Raw dict output is validated into the target model on success.
    comp = plugin.schemas.Competition.to_common(SourceCompetition(comp_title="Round 1"))
    assert comp.errors == []
    assert comp.result == CommonCompetition(title="Round 1")
    back = plugin.schemas.Competition.from_common(comp.result)
    assert back.result == SourceCompetition(comp_title="Round 1")


def test_omitted_transform_slots_are_none_and_extensible_slots_unchanged():
    plugin = define_plugin(PluginSchemas(), meta=_meta())
    assert plugin.schemas.Organization is None
    assert plugin.schemas.Competition is None
    assert isinstance(plugin.schemas.Opportunity, SchemaOnly)
    assert plugin.schemas.Opportunity.common_schema is OpportunityBase
    assert isinstance(plugin.schemas.AwdRecipientIndividual, SchemaOnly)


def test_transform_slots_sit_beside_extensible_slots():
    opportunity = schema(common_schema=OpportunityBase[OpportunityFields])
    organization = _organization()
    plugin = define_plugin(
        PluginSchemas(Opportunity=opportunity, Organization=organization),
        meta=_meta(),
    )
    assert plugin.schemas.Opportunity is opportunity
    assert plugin.schemas.Organization is organization
    assert plugin.schemas.Competition is None


def test_to_common_output_failing_common_schema_is_reported_not_raised():
    organization = _organization(
        to_common=lambda org: TransformResult(result={"nickname": "x"}, errors=[])
    )
    out = organization.to_common(SourceOrg(org_name="Acme"))
    assert out.result == {"nickname": "x"}  # raw output kept, not stripped
    assert [(e.path, type(e)) for e in out.errors] == [("name", TransformError)]


def test_from_common_output_failing_source_schema_is_reported_not_raised():
    organization = _organization(
        from_common=lambda org: TransformResult(result={"org_name": 7}, errors=[])
    )
    out = organization.from_common(CommonOrg(name="Acme"))
    assert out.result == {"org_name": 7}
    assert [e.path for e in out.errors] == ["org_name"]


def test_nested_validation_errors_use_dot_joined_paths():
    class Inner(BaseModel):
        title: str

    class Outer(BaseModel):
        form: Inner

    entry = transform_schema(
        source_schema=PassthroughModel,
        common_schema=Outer,
        to_common=lambda _src: TransformResult(result={"form": {}}, errors=[]),
        from_common=lambda _c: TransformResult(result={}, errors=[]),
    )
    out = entry.to_common(PassthroughModel())
    assert [e.path for e in out.errors] == ["form.title"]


def test_transform_reported_errors_are_returned_unchanged():
    """Errors the author's transform reports skip validation, matching the TS SDK."""
    reported = TransformError("lost a field", path="aliases")
    organization = _organization(
        to_common=lambda org: TransformResult(
            result={"partial": True}, errors=[reported]
        )
    )
    out = organization.to_common(SourceOrg(org_name="Acme"))
    assert out.errors == [reported]
    assert out.result == {"partial": True}


def test_transform_schema_rejects_malformed_definitions():
    with pytest.raises(PluginDefinitionError) as exc:
        transform_schema(
            source_schema=dict,  # type: ignore[arg-type]
            common_schema="CommonOrg",  # type: ignore[arg-type]
            to_common=None,  # type: ignore[arg-type]
            from_common=42,  # type: ignore[arg-type]
        )
    assert exc.value.errors == [
        "`source_schema` must be a pydantic BaseModel subclass",
        "`common_schema` must be a pydantic BaseModel subclass",
        "`to_common` must be callable",
        "`from_common` must be callable",
    ]


def test_define_plugin_rejects_unknown_slot_name():
    @dataclass
    class WithForm(PluginSchemas):
        Form: Any = None

    with pytest.raises(PluginDefinitionError) as exc:
        define_plugin(WithForm(Form=_organization()), meta=_meta())
    assert exc.value.errors == [
        "schemas.Form: unknown schema slot (expected one of "
        "['AwdRecipientIndividual', 'Competition', 'Opportunity', 'Organization'])"
    ]


@pytest.mark.parametrize(
    "entry",
    [
        schema(common_schema=OpportunityBase),
        schema(
            source_schema=PassthroughModel,
            common_schema=OpportunityBase,
            to_common=lambda s: TransformResult(result=s, errors=[]),
            from_common=lambda c: TransformResult(result=c, errors=[]),
        ),
        CommonOrg,
        "not an entry",
    ],
)
@pytest.mark.parametrize("slot", ["Organization", "Competition"])
def test_define_plugin_rejects_non_transform_entries_in_transform_slots(slot, entry):
    bad = PluginSchemas(**{slot: entry})
    with pytest.raises(PluginDefinitionError) as exc:
        define_plugin(bad, meta=_meta())
    assert exc.value.errors == [
        f"schemas.{slot}: is a transform-only slot; it takes a TransformOnlySchema "
        f"built by transform_schema(...), not {type(entry).__name__}"
    ]


def test_define_plugin_rejects_hand_built_malformed_transform_entry():
    bad_entry = TransformOnlySchema(
        source_schema=SourceOrg,
        common_schema=CommonOrg,
        to_common=None,  # type: ignore[arg-type]
        from_common=_org_from_common,
    )
    with pytest.raises(PluginDefinitionError) as exc:
        define_plugin(PluginSchemas(Organization=bad_entry), meta=_meta())
    assert exc.value.errors == ["schemas.Organization: `to_common` must be callable"]


def test_transform_slots_need_no_custom_fields_and_registry_is_unchanged():
    """Transform-only models are not extensible: schema() still rejects them."""
    assert "Organization" not in EXTENSIBLE_SCHEMA_MAP
    assert "Competition" not in EXTENSIBLE_SCHEMA_MAP
    with pytest.raises(PluginDefinitionError, match="not a registered extensible"):
        schema(common_schema=CommonOrg)  # type: ignore[type-var]


def test_get_client_ignores_transform_slots():
    plugin = define_plugin(
        PluginSchemas(
            Opportunity=schema(common_schema=OpportunityBase[OpportunityFields]),
            Organization=_organization(),
            Competition=_competition(),
        ),
        meta=_meta(),
    )
    config = Config(base_url="https://example.test", api_key="k")
    client = plugin.get_client(config)
    baseline = define_plugin(
        PluginSchemas(
            Opportunity=schema(common_schema=OpportunityBase[OpportunityFields])
        ),
        meta=_meta(),
    ).get_client(config)
    assert client._opportunity_schema is baseline._opportunity_schema
    assert client._award_schema is baseline._award_schema


def test_define_plugin_validates_hand_built_transform_entry_outputs():
    """A hand-built TransformOnlySchema validates both directions, like transform_schema."""
    original = TransformOnlySchema(
        source_schema=SourceOrg,
        common_schema=CommonOrg,
        to_common=lambda _org: TransformResult(result={"nickname": "x"}, errors=[]),
        from_common=lambda _org: TransformResult(result={"org_name": 7}, errors=[]),
    )
    raw_to, raw_from = original.to_common, original.from_common
    schemas = PluginSchemas(Organization=original)
    plugin = define_plugin(schemas, meta=_meta())

    via_factory = transform_schema(
        source_schema=SourceOrg,
        common_schema=CommonOrg,
        to_common=raw_to,
        from_common=raw_from,
    )
    entry = plugin.schemas.Organization
    up = entry.to_common(SourceOrg(org_name="Acme"))
    down = entry.from_common(CommonOrg(name="Acme"))
    factory_up = via_factory.to_common(SourceOrg(org_name="Acme"))
    factory_down = via_factory.from_common(CommonOrg(name="Acme"))
    assert up.result == factory_up.result == {"nickname": "x"}
    assert [e.path for e in up.errors] == [e.path for e in factory_up.errors]
    assert [e.path for e in up.errors] == ["name"]
    assert down.result == factory_down.result == {"org_name": 7}
    assert [e.path for e in down.errors] == [e.path for e in factory_down.errors]
    assert [e.path for e in down.errors] == ["org_name"]

    # The caller's objects are untouched; the plugin holds a wrapped copy.
    assert entry is not original
    assert plugin.schemas is not schemas
    assert schemas.Organization is original
    assert original.to_common is raw_to
    assert original.from_common is raw_from
    assert entry.source_schema is SourceOrg
    assert entry.common_schema is CommonOrg


def test_define_plugin_keeps_transform_schema_entries_as_is():
    """Entries from transform_schema are already wrapped, so no copy is made."""
    organization = _organization()
    schemas = PluginSchemas(Organization=organization)
    plugin = define_plugin(schemas, meta=_meta())
    assert plugin.schemas is schemas
    assert plugin.schemas.Organization is organization


def test_define_plugin_rewraps_replaced_common_schema_on_transform_entry():
    """Replacing common_schema re-wraps to_common against the new model without stacking."""

    class StricterOrg(BaseModel):
        name: str
        code: str

    # Case 1: model-returning transform.
    entry = _organization()
    updated = replace(entry, common_schema=StricterOrg)
    plugin = define_plugin(PluginSchemas(Organization=updated), meta=_meta())
    assert plugin.schemas.Organization.to_common is not entry.to_common
    assert plugin.schemas.Organization.from_common is entry.from_common
    out = plugin.schemas.Organization.to_common(SourceOrg(org_name="Acme"))
    assert out.errors != []
    assert out.result == CommonOrg(name="Acme")
    original_out = entry.to_common(SourceOrg(org_name="Acme"))
    assert original_out.errors == []
    assert original_out.result == CommonOrg(name="Acme")

    # Case 2: dict-returning transform missing the new required field.
    missing_code = _organization(
        to_common=lambda o: TransformResult(result={"name": o.org_name}, errors=[])
    )
    updated_missing = replace(missing_code, common_schema=StricterOrg)
    plugin_missing = define_plugin(
        PluginSchemas(Organization=updated_missing), meta=_meta()
    )
    out_missing = plugin_missing.schemas.Organization.to_common(
        SourceOrg(org_name="Acme")
    )
    assert out_missing.result == {"name": "Acme"}
    assert [e.path for e in out_missing.errors] == ["code"]

    # Case 3: dict-returning transform supplying the new required field.
    with_code = _organization(
        to_common=lambda o: TransformResult(
            result={"name": o.org_name, "code": "A1"}, errors=[]
        )
    )
    updated_with = replace(with_code, common_schema=StricterOrg)
    plugin_with = define_plugin(PluginSchemas(Organization=updated_with), meta=_meta())
    out_with = plugin_with.schemas.Organization.to_common(SourceOrg(org_name="Acme"))
    assert out_with.errors == []
    assert out_with.result == StricterOrg(name="Acme", code="A1")


def test_define_plugin_rewraps_replaced_source_schema_on_transform_entry():
    """Replacing source_schema re-wraps from_common against the new model."""

    class StricterSource(BaseModel):
        org_name: str
        region: str

    entry = _organization(
        from_common=lambda o: TransformResult(result={"org_name": o.name}, errors=[])
    )
    updated = replace(entry, source_schema=StricterSource)
    plugin = define_plugin(PluginSchemas(Organization=updated), meta=_meta())
    assert plugin.schemas.Organization.to_common is entry.to_common
    assert plugin.schemas.Organization.from_common is not entry.from_common
    out = plugin.schemas.Organization.from_common(CommonOrg(name="Acme"))
    assert out.result == {"org_name": "Acme"}
    assert [e.path for e in out.errors] == ["region"]


def test_define_plugin_rewraps_reused_wrapped_transform_in_hand_built_entry():
    """Reusing a wrapped to_common with a different common_schema re-wraps it."""

    class StricterOrg(BaseModel):
        name: str
        code: str

    base = _organization()
    reused = TransformOnlySchema(
        source_schema=SourceOrg,
        common_schema=StricterOrg,
        to_common=base.to_common,
        from_common=base.from_common,
    )
    plugin = define_plugin(PluginSchemas(Organization=reused), meta=_meta())
    out = plugin.schemas.Organization.to_common(SourceOrg(org_name="Acme"))
    assert out.errors != []
    base_out = base.to_common(SourceOrg(org_name="Acme"))
    assert base_out.errors == []
    assert base_out.result == CommonOrg(name="Acme")

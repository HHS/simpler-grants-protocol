"""Tests for the ADR 0034 migration API (``common_grants_sdk.migrations``).

Stub models stand in for real per-version schemas: ``OrgV3`` -> ``OrgV4`` moves a
flat ``ein`` into ``identifiers["org:us:ein"].id``, ``CompV4`` -> ``CompV5``
replaces ``opportunityId`` with an ``opportunity`` reference that needs a resolver,
and ``CompV5`` -> ``CompV6`` adds a ``note``.
"""

from __future__ import annotations

import copy
import pickle
import sys
import typing
import warnings
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone, tzinfo
from decimal import Decimal
from typing import (
    Annotated,
    Any,
    Generic,
    Literal,
    NamedTuple,
    Optional,
    TypeVar,
    Union,
)
from uuid import UUID, uuid4

import pytest
from pydantic import (
    AfterValidator,
    AliasChoices,
    AliasPath,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    RootModel,
    Tag,
    ValidationError,
    computed_field,
    create_model,
    field_serializer,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError
from typing_extensions import NotRequired, TypeAliasType, TypedDict
from typing_extensions import TypeVar as TypeVarWithDefault

from common_grants_sdk.client.client import Client
from common_grants_sdk.client.config import Config
from common_grants_sdk.extensions import (
    MigrationCode as ExtMigrationCode,
)
from common_grants_sdk.extensions import (
    PassthroughModel,
    Plugin,
    PluginMeta,
    PluginRoutes,
    PluginSchemas,
    SchemaOnly,
    TransformError,
    TransformResult,
    build_transforms,
    define_plugin,
)
from common_grants_sdk.extensions.schema import PluginDefinitionError
from common_grants_sdk.migrations import (
    MigratedTransforms,
    Migration,
    MigrationChainError,
    MigrationCode,
    MigrationContext,
    MigrationMeta,
    MigrationObjectInput,
    MigrationSchemaEntry,
    MigrationSchemas,
    Resolvers,
    chain_migrations,
    define_migration,
    format_path,
    with_migration,
)
from common_grants_sdk.migrations._paths import (
    format_validation_path,
    is_covered_by,
    models_in,
)
from common_grants_sdk.schemas.pydantic import CustomField, OpportunityBase
from common_grants_sdk.schemas.pydantic._contract import NonNullOptionals
from common_grants_sdk.schemas.pydantic.models.references import OppRef

# ---------------------------------------------------------------------------
# Stub models
# ---------------------------------------------------------------------------


class _Wire(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class OrgV3(_Wire):
    name: str
    ein: Optional[str] = None


class Ident(_Wire):
    id: str
    all_ids: Optional[list[str]] = Field(
        default=None, validation_alias="allIds", serialization_alias="allIds"
    )


class OrgIdents(_Wire):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    org_us_ein: Optional[Ident] = Field(
        default=None, validation_alias="org:us:ein", serialization_alias="org:us:ein"
    )


class OrgV4(_Wire):
    name: str
    identifiers: Optional[OrgIdents] = None


class OppPreview(_Wire):
    id: UUID
    title: str


class CompV4(_Wire):
    title: str
    opportunity_id: UUID = Field(
        validation_alias="opportunityId", serialization_alias="opportunityId"
    )


class CompV5(_Wire):
    title: str
    opportunity: OppPreview


class CompV6(_Wire):
    title: str
    opportunity: OppPreview
    note: Optional[str] = None


class FormV5(_Wire):
    title: str


class Nested(_Wire):
    forms: dict[str, FormV5]
    rows: list[FormV5] = Field(default_factory=list)


class Person(_Wire):
    kind: Literal["p"] = "p"
    full_name: str = Field(validation_alias="fullName", serialization_alias="fullName")
    nickname: Optional[str] = None


class Company(_Wire):
    kind: Literal["c"] = "c"
    legal: str


class Unions(_Wire):
    who: Union[Person, Company] = Field(discriminator="kind")
    ref: Union[UUID, int]
    code: Union[Literal["x"], int]
    forms: Union[list[FormV5], str]


class Contacts(_Wire):
    status: str = "active"
    people: list[Annotated[Union[Person, Company], Field(discriminator="kind")]]


class ContactsTarget(_Wire):
    status: str
    people: list[Annotated[Union[Person, Company], Field(discriminator="kind")]]
    note: str = ""


# ---------------------------------------------------------------------------
# Stub steps
# ---------------------------------------------------------------------------


def _data(record: Any) -> dict[str, Any]:
    if isinstance(record, BaseModel):
        return record.model_dump(by_alias=True, exclude_unset=True)
    return dict(record)


def org_up(
    record: OrgV3 | dict[str, Any], context: MigrationContext | None = None
) -> TransformResult[OrgV4 | dict[str, Any]]:
    data = _data(record)
    ein = data.pop("ein", None)
    if ein is not None:
        data["identifiers"] = {"org:us:ein": {"id": ein}}
    return TransformResult(result=data, errors=[])


def org_down(
    record: OrgV4 | dict[str, Any], context: MigrationContext | None = None
) -> TransformResult[OrgV3 | dict[str, Any]]:
    data = _data(record)
    errors: list[TransformError] = []
    idents = data.pop("identifiers", None) or {}
    ein = idents.get("org:us:ein")
    if ein:
        data["ein"] = ein["id"]
        if ein.get("allIds"):
            errors.append(
                TransformError(
                    "allIds has no place in 0.3.0",
                    code="migration.dropped",
                    path='identifiers["org:us:ein"].allIds',
                    source_value=ein["allIds"],
                )
            )
    return TransformResult(result=data, errors=errors)


def comp_up(
    record: CompV4 | dict[str, Any], context: MigrationContext | None = None
) -> TransformResult[CompV5 | dict[str, Any]]:
    data = _data(record)
    errors: list[TransformError] = []
    opp_id = data.pop("opportunityId", None)
    opportunity: dict[str, Any] = {"id": opp_id}
    resolver = context.resolvers.opportunity if context else None
    ref = resolver(UUID(str(opp_id))) if resolver and opp_id else None
    if ref is not None:
        opportunity["title"] = ref.title
    else:
        errors.append(
            TransformError(
                "no title for the opportunity",
                code="migration.unresolved",
                path="opportunity.title",
                source_value=opp_id,
            )
        )
    data["opportunity"] = opportunity
    return TransformResult(result=data, errors=errors)


def comp_down(
    record: CompV5 | dict[str, Any], context: MigrationContext | None = None
) -> TransformResult[CompV4 | dict[str, Any]]:
    data = _data(record)
    opportunity = data.pop("opportunity", None) or {}
    data["opportunityId"] = opportunity.get("id")
    return TransformResult(result=data, errors=[])


def identity(
    record: Any, context: MigrationContext | None = None
) -> TransformResult[Any]:
    return TransformResult(result=_data(record), errors=[])


def drop_note(
    record: CompV6 | dict[str, Any], context: MigrationContext | None = None
) -> TransformResult[CompV5 | dict[str, Any]]:
    data = _data(record)
    errors: list[TransformError] = []
    if "note" in data:
        errors.append(
            TransformError(
                "note has no place in 0.5.0",
                code="migration.dropped",
                path="note",
                source_value=data.pop("note"),
            )
        )
    return TransformResult(result=data, errors=errors)


def make_v3_v4() -> Migration[MigrationSchemas]:
    return define_migration(
        from_version="0.3.0",
        to_version="0.4.0",
        schemas={
            "Organization": MigrationObjectInput(
                from_schema=OrgV3, to_schema=OrgV4, upgrade=org_up, downgrade=org_down
            )
        },
    )


def make_v4_v5() -> Migration[MigrationSchemas]:
    return define_migration(
        from_version="0.4.0",
        to_version="0.5.0",
        schemas={
            "Competition": MigrationObjectInput(
                from_schema=CompV4,
                to_schema=CompV5,
                upgrade=comp_up,
                downgrade=comp_down,
            ),
            # Organization doesn't change here, but declaring it shows the chain
            # running it through both steps.
            "Organization": MigrationObjectInput(
                from_schema=OrgV4, to_schema=OrgV4, upgrade=identity, downgrade=identity
            ),
        },
    )


def make_v5_v6() -> Migration[MigrationSchemas]:
    return define_migration(
        from_version="0.5.0",
        to_version="0.6.0",
        schemas={
            "Competition": MigrationObjectInput(
                from_schema=CompV5,
                to_schema=CompV6,
                upgrade=identity,
                downgrade=drop_note,
            )
        },
    )


OPP_ID = UUID("6f1d2a8e-4b1c-4a5d-9e1f-2a3b4c5d6e7f")


def resolver_ok(opp_id: UUID) -> OppRef | None:
    return OppRef(id=opp_id, title="Clean water grants")


# ---------------------------------------------------------------------------
# define_migration
# ---------------------------------------------------------------------------


class TestDefineMigration:
    def test_versions_meta_and_entries(self) -> None:
        step = make_v4_v5()
        assert isinstance(step, Migration)
        assert isinstance(step, Plugin)
        assert step.from_version == "0.4.0"
        assert step.to_version == "0.5.0"
        assert step.protocol_version == "0.5.0"
        assert isinstance(step.meta, MigrationMeta)
        assert step.meta.migrates_from == "0.4.0"
        assert step.meta.protocol_version == "0.5.0"
        assert step.meta.name == "commongrants-migration-v0.4-v0.5"
        assert step.meta.source_system == "commongrants"
        assert step.meta.capabilities == ["transforms"]
        dumped = step.meta.model_dump(by_alias=True)
        assert dumped["migratesFrom"] == "0.4.0"
        assert dumped["protocolVersion"] == "0.5.0"

        entry = step.schemas.Competition
        assert entry.source_schema is CompV4
        assert entry.common_schema is CompV5
        assert callable(entry.to_common)
        assert callable(entry.from_common)

    def test_only_declared_objects(self) -> None:
        step = make_v3_v4()
        assert step.schemas.keys() == ["Organization"]
        assert "Opportunity" not in step.schemas
        with pytest.raises(AttributeError):
            step.schemas.Opportunity  # noqa: B018
        with pytest.raises(AttributeError):
            step.schemas.AwdRecipientIndividual  # noqa: B018

    def test_get_client_scoped_to_to_version(self) -> None:
        step = make_v4_v5()
        client = step.get_client(Config(base_url="http://example.test"))
        assert isinstance(client, Client)
        assert client.config.version == "0.5.0"

    def test_get_client_copies_a_supplied_config(self) -> None:
        step = make_v4_v5()
        config = Config(base_url="http://example.test", version="0.4.0")
        client = step.get_client(config)
        assert client.config.version == "0.5.0"
        assert config.version == "0.4.0"

    def test_get_client_without_config(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CG_API_BASE_URL", "http://example.test")
        client = make_v4_v5().get_client()
        assert client.config.version == "0.5.0"

    def test_custom_meta_keeps_identity(self) -> None:
        step = define_migration(
            from_version="0.3.0",
            to_version="0.4.0",
            schemas={},
            meta=PluginMeta(name="acme-step", source_system="acme", version="1.2.0"),
        )
        assert step.meta.name == "acme-step"
        assert step.meta.source_system == "acme"
        assert step.meta.version == "1.2.0"
        assert step.meta.capabilities == ["transforms"]
        assert step.meta.migrates_from == "0.3.0"
        assert step.meta.protocol_version == "0.4.0"

    def test_conflicting_meta_protocol_version(self) -> None:
        with pytest.raises(PluginDefinitionError):
            define_migration(
                from_version="0.3.0",
                to_version="0.4.0",
                schemas={},
                meta=PluginMeta(name="x", source_system="x", protocol_version="0.6.0"),
            )

    def test_rejects_other_capabilities(self) -> None:
        with pytest.raises(PluginDefinitionError):
            define_migration(
                from_version="0.3.0",
                to_version="0.4.0",
                schemas={},
                meta=PluginMeta(
                    name="x", source_system="x", capabilities=["customFields"]
                ),
            )
        step = define_migration(
            from_version="0.3.0",
            to_version="0.4.0",
            schemas={},
            meta=PluginMeta(name="x", source_system="x", capabilities=["transforms"]),
        )
        assert step.meta.capabilities == ["transforms"]

    def test_rejects_non_inputs_and_bad_versions(self) -> None:
        with pytest.raises(PluginDefinitionError):
            define_migration(
                from_version="0.3.0",
                to_version="0.4.0",
                schemas={"Organization": object()},  # type: ignore[dict-item]
            )
        with pytest.raises(PluginDefinitionError):
            define_migration(from_version="0.5.0", to_version="0.4.0", schemas={})
        with pytest.raises(PluginDefinitionError, match="adjacent"):
            define_migration(from_version="0.3.0", to_version="0.5.0", schemas={})

    def test_direct_construction_rejects_mismatched_migrates_from(self) -> None:
        with pytest.raises(PluginDefinitionError, match="migrates_from"):
            Migration(
                schemas=MigrationSchemas({}),
                meta=MigrationMeta(
                    name="direct", source_system="commongrants", migrates_from="0.3.0"
                ),
                from_version="0.4.0",
                to_version="0.5.0",
            )

    @pytest.mark.parametrize(
        ("from_v", "to_v"), [("0.5.0", "0.4.0"), ("0.4.0", "0.4.0")]
    )
    def test_direct_construction_rejects_reversed_or_equal_versions(
        self, from_v: Any, to_v: Any
    ) -> None:
        with pytest.raises(PluginDefinitionError, match="older than"):
            Migration(
                schemas=MigrationSchemas({}),
                meta=MigrationMeta(
                    name="direct", source_system="commongrants", migrates_from=from_v
                ),
                from_version=from_v,
                to_version=to_v,
            )

    def test_copy_and_pickle_do_not_recurse(self) -> None:
        step = make_v3_v4()
        schemas_copy = copy.copy(step.schemas)
        assert schemas_copy.keys() == ["Organization"]
        step_copy = copy.deepcopy(step)
        assert step_copy.schemas.keys() == ["Organization"]
        out = step_copy.schemas.Organization.to_common({"name": "A", "ein": "1"})
        assert out.errors == []
        restored = pickle.loads(pickle.dumps(step.schemas))
        assert restored.keys() == ["Organization"]
        migrated = copy.copy(
            MigratedTransforms({}, from_version="0.3.0", to_version="0.4.0")
        )
        assert migrated.keys() == []
        assert migrated.from_version == "0.3.0"
        with pytest.raises(AttributeError):
            step.schemas._missing  # noqa: B018

    def test_direct_construction_sets_both_versions(self) -> None:
        step = Migration(
            schemas=MigrationSchemas({}),
            meta=MigrationMeta(
                name="direct", source_system="commongrants", migrates_from="0.4.0"
            ),
            from_version="0.4.0",
            to_version="0.5.0",
        )
        assert step.protocol_version == "0.5.0"
        assert step.meta.protocol_version == "0.5.0"

    def test_transform_failure_inside_step_is_reported(self) -> None:
        def boom(record: Any, context: MigrationContext | None = None) -> Any:
            raise RuntimeError("bug")

        step = define_migration(
            from_version="0.3.0",
            to_version="0.4.0",
            schemas={
                "Organization": MigrationObjectInput(
                    from_schema=OrgV3, to_schema=OrgV4, upgrade=boom, downgrade=boom
                )
            },
        )
        out = step.schemas.Organization.to_common({"name": "Acme"})
        assert isinstance(out.errors[0].cause, RuntimeError)


# ---------------------------------------------------------------------------
# context
# ---------------------------------------------------------------------------


class TestContext:
    def test_context_reaches_upgrade_and_downgrade(self) -> None:
        seen: list[Any] = []

        def spy(record: Any, context: MigrationContext | None = None) -> Any:
            seen.append(context)
            return TransformResult(result=_data(record), errors=[])

        step = define_migration(
            from_version="0.3.0",
            to_version="0.4.0",
            schemas={
                "Organization": MigrationObjectInput(
                    from_schema=OrgV3, to_schema=OrgV3, upgrade=spy, downgrade=spy
                )
            },
        )
        ctx = MigrationContext(resolvers=Resolvers(opportunity=resolver_ok))
        step.schemas.Organization.to_common({"name": "A"}, ctx)
        step.schemas.Organization.from_common({"name": "A"}, context=ctx)
        step.schemas.Organization.to_common({"name": "A"})
        assert isinstance(seen[0], MigrationContext)
        assert seen[0].resolvers.opportunity(OPP_ID).title == "Clean water grants"
        assert isinstance(seen[1], MigrationContext)
        assert seen[2] is None

    def test_adr_0022_transforms_keep_one_argument(self) -> None:
        plugin = make_source_plugin("0.3.0")
        out = plugin.schemas.Organization.to_common({"legal_name": "Acme"})
        assert out.errors == []


# ---------------------------------------------------------------------------
# validation, input parsing, path format
# ---------------------------------------------------------------------------


class TestValidation:
    def test_success_returns_validated_model(self) -> None:
        ctx = MigrationContext(resolvers=Resolvers(opportunity=resolver_ok))
        out = make_v4_v5().schemas.Competition.to_common(
            {"title": "Round 1", "opportunityId": str(OPP_ID)}, ctx
        )
        assert out.errors == []
        assert isinstance(out.result, CompV5)
        assert out.result.opportunity.title == "Clean water grants"

    def test_reported_path_gets_exactly_one_error(self) -> None:
        out = make_v4_v5().schemas.Competition.to_common(
            {"title": "Round 1", "opportunityId": str(OPP_ID)}
        )
        assert [(e.code, e.path) for e in out.errors] == [
            ("migration.unresolved", "opportunity.title")
        ]
        assert isinstance(out.result, dict)
        assert out.result["opportunity"]["id"] == OPP_ID

    def test_validates_even_after_reported_losses(self) -> None:
        def lossy(record: Any, context: MigrationContext | None = None) -> Any:
            return TransformResult(
                result={"title": 5, "opportunity": {"id": str(OPP_ID)}, "extra": 1},
                errors=[TransformError("lost", code="migration.dropped", path="extra")],
            )

        step = define_migration(
            from_version="0.4.0",
            to_version="0.5.0",
            schemas={
                "Competition": MigrationObjectInput(
                    from_schema=PassthroughModel,
                    to_schema=CompV5,
                    upgrade=lossy,
                    downgrade=lossy,
                )
            },
        )
        out = step.schemas.Competition.to_common({})
        codes_paths = [(e.code, e.path) for e in out.errors]
        assert codes_paths[0] == ("migration.dropped", "extra")
        assert (None, "title") in codes_paths
        assert (None, "opportunity.title") in codes_paths
        # The failed output comes back unvalidated, with nothing stripped.
        assert out.result == {
            "title": 5,
            "opportunity": {"id": str(OPP_ID)},
            "extra": 1,
        }

    def test_dropped_source_path_does_not_suppress_target_failure(self) -> None:
        class StrictOld(_Wire):
            model_config = ConfigDict(populate_by_name=True, extra="forbid")
            name: str

        def leaky_down(record: Any, context: MigrationContext | None = None) -> Any:
            data = _data(record)
            # Reports the loss but forgets to remove the field.
            return TransformResult(
                result=data,
                errors=[
                    TransformError(
                        "aliases has no place in the older version",
                        code="migration.dropped",
                        path="aliases",
                        source_value=data.get("aliases"),
                    )
                ],
            )

        step = define_migration(
            from_version="0.4.0",
            to_version="0.5.0",
            schemas={
                "Organization": MigrationObjectInput(
                    from_schema=StrictOld,
                    to_schema=PassthroughModel,
                    upgrade=identity,
                    downgrade=leaky_down,
                )
            },
        )
        out = step.schemas.Organization.from_common({"name": "A", "aliases": ["B"]})
        # migration.dropped names a source path, so the target's extra_forbidden
        # failure at the same name is still reported.
        assert [(e.code, e.path) for e in out.errors] == [
            ("migration.dropped", "aliases"),
            (None, "aliases"),
        ]
        assert out.result == {"name": "A", "aliases": ["B"]}

    def test_failed_model_output_dumps_without_stripping_extras(self) -> None:
        class Loose(_Wire):
            model_config = ConfigDict(extra="allow")
            title: str

        def to_loose(record: Any, context: MigrationContext | None = None) -> Any:
            return TransformResult(
                result=Loose.model_validate({"title": "t", "keep": [1]}), errors=[]
            )

        step = define_migration(
            from_version="0.4.0",
            to_version="0.5.0",
            schemas={
                "Competition": MigrationObjectInput(
                    from_schema=PassthroughModel,
                    to_schema=CompV5,
                    upgrade=to_loose,
                    downgrade=to_loose,
                )
            },
        )
        out = step.schemas.Competition.to_common({})
        assert out.result == {"title": "t", "keep": [1]}
        assert [e.path for e in out.errors] == ["opportunity"]

    def test_invalid_input_continues_without_code(self) -> None:
        seen: list[Any] = []

        def spy(record: Any, context: MigrationContext | None = None) -> Any:
            seen.append(record)
            return org_up(record, context)

        step = define_migration(
            from_version="0.3.0",
            to_version="0.4.0",
            schemas={
                "Organization": MigrationObjectInput(
                    from_schema=OrgV3, to_schema=OrgV4, upgrade=spy, downgrade=org_down
                )
            },
        )
        out = step.schemas.Organization.to_common({"ein": "12-3456789"})
        assert seen == [{"ein": "12-3456789"}]
        # Exactly one error: the input parse; output validation doesn't repeat it.
        assert [(e.code, e.path) for e in out.errors] == [(None, "name")]
        assert isinstance(out.result, dict)
        assert out.result["identifiers"] == {"org:us:ein": {"id": "12-3456789"}}

    def test_output_paths_use_adr_0034_format(self) -> None:
        def bad_ident(record: Any, context: MigrationContext | None = None) -> Any:
            return TransformResult(
                result={"name": "A", "identifiers": {"org:us:ein": {"allIds": 3}}},
                errors=[],
            )

        step = define_migration(
            from_version="0.3.0",
            to_version="0.4.0",
            schemas={
                "Organization": MigrationObjectInput(
                    from_schema=OrgV3,
                    to_schema=OrgV4,
                    upgrade=bad_ident,
                    downgrade=org_down,
                )
            },
        )
        out = step.schemas.Organization.to_common({"name": "A"})
        assert sorted(e.path or "" for e in out.errors) == [
            'identifiers["org:us:ein"].allIds',
            'identifiers["org:us:ein"].id',
        ]

    def test_loss_report_and_source_value(self) -> None:
        out = make_v3_v4().schemas.Organization.from_common(
            {"name": "A", "identifiers": {"org:us:ein": {"id": "1", "allIds": ["2"]}}}
        )
        assert isinstance(out.result, OrgV3)
        assert out.result.ein == "1"
        [err] = out.errors
        assert err.code == "migration.dropped"
        assert err.path == 'identifiers["org:us:ein"].allIds'
        assert err.source_value == ["2"]


class TestPathFormat:
    def test_alias_key_with_colons(self) -> None:
        assert (
            format_validation_path(("identifiers", "org_us_ein", "id"), OrgV4)
            == 'identifiers["org:us:ein"].id'
        )
        assert (
            format_validation_path(("identifiers", "org:us:ein", "all_ids"), OrgV4)
            == 'identifiers["org:us:ein"].allIds'
        )

    def test_wire_names_and_indexes(self) -> None:
        assert format_validation_path(("opportunity_id",), CompV4) == "opportunityId"
        assert (
            format_validation_path(("forms", "my.form", "title"), Nested)
            == 'forms["my.form"].title'
        )
        assert format_validation_path(("forms", "sf424", "title"), Nested) == (
            "forms.sf424.title"
        )
        assert format_validation_path(("rows", 0, "title"), Nested) == "rows[0].title"
        assert format_validation_path(('a"b',), Nested) == '["a\\"b"]'

    def test_trailing_newline_key_is_bracketed(self) -> None:
        assert (
            format_validation_path(("forms", "foo\n", "title"), Nested)
            == 'forms["foo\\n"].title'
        )

    def test_dollar_keys_stay_dotted(self) -> None:
        assert format_validation_path(("$schema",), Nested) == "$schema"
        assert format_validation_path(("$ref", "a$b_c"), None) == "$ref.a$b_c"

    def test_non_ascii_keys_are_bracketed_unescaped(self) -> None:
        assert (
            format_validation_path(("forms", "año", "title"), Nested)
            == 'forms["año"].title'
        )

    def test_union_labels_are_not_segments(self) -> None:
        with pytest.raises(ValidationError) as caught:
            Unions.model_validate(
                {
                    "who": {"kind": "p", "fullName": 1},
                    "ref": "x",
                    "code": "y",
                    "forms": [{"title": 1}],
                }
            )
        paths = {
            format_validation_path(e["loc"], Unions) for e in caught.value.errors()
        }
        assert paths == {"who.fullName", "ref", "code", "forms", "forms[0].title"}

    def test_pep_563_extra_annotation_resolves(self) -> None:
        from common_grants_sdk.extensions import CustomFieldSet

        class Fields(CustomFieldSet):
            pass

        # CustomFieldSet's __pydantic_extra__ annotation is a string under
        # ``from __future__ import annotations``; the walk still reaches
        # CustomField and uses its wire name.
        assert (
            format_validation_path(("my_field", "field_type"), Fields)
            == "my_field.fieldType"
        )

    def test_unknown_shapes_do_not_crash(self) -> None:
        assert format_validation_path(("x", 1, "y-z"), None) == 'x[1]["y-z"]'
        assert format_validation_path((), OrgV4) == ""

    def test_root_path_covers_only_itself(self) -> None:
        assert not is_covered_by('["org:us:ein"]', [""])
        assert not is_covered_by("[0]", [""])
        assert is_covered_by("", [""])

    def test_is_covered_by(self) -> None:
        reported = ["opportunity.title", 'identifiers["org:us:ein"]']
        assert is_covered_by("opportunity.title", reported)
        assert is_covered_by("opportunity.title.foo", reported)
        assert is_covered_by('identifiers["org:us:ein"].id', reported)
        assert is_covered_by('identifiers["org:us:ein"][0]', reported)
        assert not is_covered_by("opportunity", reported)
        assert not is_covered_by("opportunity.titles", reported)
        assert is_covered_by("opportunity.id", ["opportunity"])
        assert not is_covered_by("opportunityId", ["opportunity"])


# ---------------------------------------------------------------------------
# chains
# ---------------------------------------------------------------------------


class TestChain:
    def test_versions_and_declared_objects(self) -> None:
        chain = chain_migrations(make_v3_v4(), make_v4_v5())
        assert isinstance(chain, Migration)
        assert chain.from_version == "0.3.0"
        assert chain.to_version == "0.5.0"
        assert chain.protocol_version == "0.5.0"
        assert chain.meta.migrates_from == "0.3.0"
        assert sorted(chain.schemas.keys()) == ["Competition", "Organization"]
        with pytest.raises(AttributeError):
            chain.schemas.Opportunity  # noqa: B018
        assert chain.schemas.Organization.source_schema is OrgV3
        assert chain.schemas.Organization.common_schema is OrgV4
        assert chain.schemas.Competition.source_schema is CompV4

    def test_runs_steps_in_order_both_ways(self) -> None:
        chain = chain_migrations(make_v3_v4(), make_v4_v5())
        up = chain.schemas.Organization.to_common({"name": "A", "ein": "1"})
        assert up.errors == []
        assert isinstance(up.result, OrgV4)
        assert up.result.identifiers is not None
        assert up.result.identifiers.org_us_ein is not None
        assert up.result.identifiers.org_us_ein.id == "1"

        down = chain.schemas.Organization.from_common(up.result)
        assert down.errors == []
        assert isinstance(down.result, OrgV3)
        assert down.result.ein == "1"

    def test_threads_the_same_context(self) -> None:
        seen: list[Any] = []

        def spy(record: Any, context: MigrationContext | None = None) -> Any:
            seen.append(context.resolvers.opportunity if context else None)
            return TransformResult(result=_data(record), errors=[])

        def step(a: str, b: str) -> Migration[MigrationSchemas]:
            return define_migration(
                from_version=a,  # type: ignore[arg-type]
                to_version=b,  # type: ignore[arg-type]
                schemas={
                    "Organization": MigrationObjectInput(
                        from_schema=OrgV3, to_schema=OrgV3, upgrade=spy, downgrade=spy
                    )
                },
            )

        calls: list[UUID] = []

        def resolver(opp_id: UUID) -> OppRef | None:
            calls.append(opp_id)
            return None

        chain = chain_migrations(step("0.3.0", "0.4.0"), step("0.4.0", "0.5.0"))
        ctx = MigrationContext(resolvers=Resolvers(opportunity=resolver))
        chain.schemas.Organization.to_common({"name": "A"}, ctx)
        assert len(seen) == 2
        # Each step sees the consumer's resolver (guarded) behind the same context.
        for guarded in seen:
            assert guarded is not None
            guarded(OPP_ID)
        assert calls == [OPP_ID, OPP_ID]

    def test_partial_result_passes_on_without_reparse(self) -> None:
        seen: list[Any] = []

        def to_v6(record: Any, context: MigrationContext | None = None) -> Any:
            seen.append(record)
            return identity(record, context)

        v5_v6 = define_migration(
            from_version="0.5.0",
            to_version="0.6.0",
            schemas={
                "Competition": MigrationObjectInput(
                    from_schema=CompV5,
                    to_schema=CompV6,
                    upgrade=to_v6,
                    downgrade=drop_note,
                )
            },
        )
        chain = chain_migrations(make_v4_v5(), v5_v6)
        out = chain.schemas.Competition.to_common(
            {"title": "R", "opportunityId": str(OPP_ID)}
        )
        # The second step got the first step's partial dict, not a re-parse.
        assert isinstance(seen[0], dict)
        assert seen[0]["opportunity"] == {"id": OPP_ID}
        # One unresolved error from step 1; step 2's validation failure at the
        # same path is suppressed because an earlier stage already reported it.
        assert [(e.code, e.path) for e in out.errors] == [
            ("migration.unresolved", "opportunity.title"),
        ]
        assert isinstance(out.result, dict)

    def test_errors_concatenate_in_step_order(self) -> None:
        chain = chain_migrations(make_v4_v5(), make_v5_v6())
        v6 = {
            "title": "R",
            "opportunity": {"id": str(OPP_ID), "title": "T"},
            "note": "n",
        }
        down = chain.schemas.Competition.from_common(v6)
        assert [(e.code, e.path) for e in down.errors] == [
            ("migration.dropped", "note")
        ]
        assert isinstance(down.result, CompV4)
        assert down.result.opportunity_id == OPP_ID

        out = chain.schemas.Competition.to_common(
            {"title": "R", "opportunityId": str(OPP_ID)},
            MigrationContext(resolvers=Resolvers(opportunity=resolver_ok)),
        )
        assert out.errors == []
        assert isinstance(out.result, CompV6)

    def test_nested_chain_matches_flat_chain_without_reparsing(self) -> None:
        parsed: list[Any] = []

        class SpyV5(CompV5):
            @classmethod
            def model_validate(cls, obj: Any, *args: Any, **kwargs: Any) -> Any:
                parsed.append(obj)
                return super().model_validate(obj, *args, **kwargs)

        def up(record: Any, context: MigrationContext | None = None) -> Any:
            return identity(record, context)

        v5_v6 = define_migration(
            from_version="0.5.0",
            to_version="0.6.0",
            schemas={
                "Competition": MigrationObjectInput(
                    from_schema=SpyV5, to_schema=CompV6, upgrade=up, downgrade=drop_note
                )
            },
        )
        inner = chain_migrations(make_v3_v4(), make_v4_v5())
        nested = chain_migrations(inner, v5_v6)
        assert nested.from_version == "0.3.0"
        assert nested.to_version == "0.6.0"
        assert sorted(nested.schemas.keys()) == ["Competition", "Organization"]

        ctx = MigrationContext(resolvers=Resolvers(opportunity=resolver_ok))
        out = nested.schemas.Competition.to_common(
            {"title": "R", "opportunityId": str(OPP_ID)}, ctx
        )
        assert out.errors == []
        assert isinstance(out.result, CompV6)
        # SpyV5 is v5_v6's input schema: never used to re-parse inside the chain.
        assert parsed == []

        org = nested.schemas.Organization.to_common({"name": "A", "ein": "9"})
        assert org.errors == []
        assert isinstance(org.result, OrgV4)

    def test_nested_three_step_chain_passes_partial_dict(self) -> None:
        seen: list[Any] = []

        def to_v6(record: Any, context: MigrationContext | None = None) -> Any:
            seen.append(record)
            return identity(record, context)

        v5_v6 = define_migration(
            from_version="0.5.0",
            to_version="0.6.0",
            schemas={
                "Competition": MigrationObjectInput(
                    from_schema=CompV5,
                    to_schema=CompV6,
                    upgrade=to_v6,
                    downgrade=drop_note,
                )
            },
        )
        nested = chain_migrations(chain_migrations(make_v3_v4(), make_v4_v5()), v5_v6)
        out = nested.schemas.Competition.to_common(
            {"title": "R", "opportunityId": str(OPP_ID)}
        )
        assert isinstance(seen[0], dict)
        assert out.errors[0].code == "migration.unresolved"

    def test_hand_built_entries_run_in_a_chain(self) -> None:
        calls: list[str] = []

        def up(record: Any, context: MigrationContext | None = None) -> Any:
            calls.append("up")
            return org_up(record, context)

        def down(record: Any, context: MigrationContext | None = None) -> Any:
            calls.append("down")
            return org_down(record, context)

        hand_built = Migration(
            schemas=MigrationSchemas(
                {
                    "Organization": MigrationSchemaEntry(
                        source_schema=OrgV3,
                        common_schema=OrgV4,
                        to_common=up,
                        from_common=down,
                    )
                }
            ),
            meta=MigrationMeta(
                name="hand-built", source_system="acme", migrates_from="0.3.0"
            ),
            from_version="0.3.0",
            to_version="0.4.0",
        )
        chain = chain_migrations(hand_built, make_v4_v5())
        up_out = chain.schemas.Organization.to_common({"name": "A", "ein": "1"})
        assert isinstance(up_out.result, OrgV4)
        assert up_out.result.identifiers is not None
        down_out = chain.schemas.Organization.from_common(up_out.result)
        assert isinstance(down_out.result, OrgV3)
        assert down_out.result.ein == "1"
        assert calls == ["up", "down"]

    def test_not_adjacent(self) -> None:
        with pytest.raises(MigrationChainError) as info:
            chain_migrations(make_v4_v5(), make_v3_v4())
        assert info.value.reason == "not-adjacent"
        assert "0.5.0" in str(info.value) and "0.3.0" in str(info.value)
        assert isinstance(info.value, ValueError)

    def test_empty(self) -> None:
        with pytest.raises(MigrationChainError) as info:
            chain_migrations()
        assert info.value.reason == "empty"


# ---------------------------------------------------------------------------
# define_plugin(protocol_version=...) and with_migration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _SourceEntry:
    to_common: Any
    from_common: Any


@dataclass
class StubSchemas:
    """A stub schemas container declaring Organization transforms."""

    Organization: Any
    Competition: Any = None


def _src_to_v3(record: Any) -> TransformResult[Any]:
    data = _data(record)
    out = {"name": data["legal_name"]}
    if data.get("tax_id"):
        out["ein"] = data["tax_id"]
    return TransformResult(result=OrgV3.model_validate(out), errors=[])


def _src_from_v3(record: Any) -> TransformResult[Any]:
    data = _data(record)
    out = {"legal_name": data.get("name")}
    if data.get("ein"):
        out["tax_id"] = data["ein"]
    return TransformResult(result=out, errors=[])


def _src_to_v4(record: Any) -> TransformResult[Any]:
    data = _data(record)
    out: dict[str, Any] = {"name": data["legal_name"]}
    if data.get("tax_id"):
        out["identifiers"] = {"org:us:ein": {"id": data["tax_id"]}}
    return TransformResult(result=out, errors=[])


def _src_from_v4(record: Any) -> TransformResult[Any]:
    data = _data(record)
    out = {"legal_name": data.get("name")}
    ein = (data.get("identifiers") or {}).get("org:us:ein")
    if ein:
        out["tax_id"] = ein["id"]
    return TransformResult(result=out, errors=[])


def make_source_plugin(
    version: str | None, *, competition: Any = None
) -> Plugin[StubSchemas]:
    to_fn, from_fn = (
        (_src_to_v3, _src_from_v3) if version != "0.4.0" else (_src_to_v4, _src_from_v4)
    )
    return Plugin(
        schemas=StubSchemas(
            Organization=_SourceEntry(to_common=to_fn, from_common=from_fn),
            Competition=competition,
        ),
        routes=PluginRoutes(),
        meta=PluginMeta(name="acme", source_system="acme", protocol_version=version),
        protocol_version=version,
    )


class TestDefinePluginProtocolVersion:
    def test_sets_both(self) -> None:
        plugin = define_plugin(
            PluginSchemas(),
            meta=PluginMeta(name="p", source_system="s"),
            protocol_version="0.4.0",
        )
        assert plugin.protocol_version == "0.4.0"
        assert plugin.meta.protocol_version == "0.4.0"
        assert plugin.meta.model_dump(by_alias=True)["protocolVersion"] == "0.4.0"

    def test_omitted_leaves_both_none(self) -> None:
        plugin = define_plugin(
            PluginSchemas(), meta=PluginMeta(name="p", source_system="s")
        )
        assert plugin.protocol_version is None
        assert plugin.meta.protocol_version is None
        with pytest.raises(MigrationChainError) as info:
            with_migration(plugin, make_v3_v4())
        assert info.value.reason == "version-mismatch"

    def test_omitted_takes_meta_value(self) -> None:
        plugin = define_plugin(
            PluginSchemas(),
            meta=PluginMeta(name="p", source_system="s", protocolVersion="0.5.0"),
        )
        assert plugin.protocol_version == "0.5.0"

    def test_conflict_with_meta(self) -> None:
        with pytest.raises(PluginDefinitionError):
            define_plugin(
                PluginSchemas(),
                meta=PluginMeta(name="p", source_system="s", protocol_version="0.5.0"),
                protocol_version="0.4.0",
            )

    def test_matching_meta_is_fine(self) -> None:
        meta = PluginMeta(name="p", source_system="s", protocol_version="0.4.0")
        plugin = define_plugin(PluginSchemas(), meta=meta, protocol_version="0.4.0")
        assert plugin.protocol_version == "0.4.0"


class TestPluginVersionParity:
    def _plugin(self, **kwargs: Any) -> Plugin[StubSchemas]:
        meta_version = kwargs.pop("meta_version", None)
        return Plugin(
            schemas=StubSchemas(
                Organization=_SourceEntry(
                    to_common=_src_to_v3, from_common=_src_from_v3
                )
            ),
            routes=PluginRoutes(),
            meta=PluginMeta(
                name="acme", source_system="acme", protocol_version=meta_version
            ),
            **kwargs,
        )

    def test_meta_version_fills_plugin_version(self) -> None:
        plugin = self._plugin(meta_version="0.3.0")
        assert plugin.protocol_version == "0.3.0"
        out = with_migration(plugin, make_v3_v4())
        assert out.keys() == ["Organization"]

    def test_plugin_version_fills_meta_version(self) -> None:
        plugin = self._plugin(protocol_version="0.3.0")
        assert plugin.meta.protocol_version == "0.3.0"

    def test_conflict_raises(self) -> None:
        with pytest.raises(PluginDefinitionError):
            self._plugin(protocol_version="0.3.0", meta_version="0.4.0")


class TestWithMigration:
    def test_plugin_at_from_version(self) -> None:
        chain = chain_migrations(make_v3_v4(), make_v4_v5())
        out = with_migration(make_source_plugin("0.3.0"), chain)
        assert isinstance(out, MigratedTransforms)
        assert not isinstance(out, Plugin)
        assert out.keys() == ["Organization"]

        up = out.Organization.to_common({"legal_name": "Acme", "tax_id": "1"})
        assert up.errors == []
        assert isinstance(up.result, OrgV4)
        assert up.result.identifiers is not None
        assert up.result.identifiers.org_us_ein is not None
        assert up.result.identifiers.org_us_ein.id == "1"

        down = out.Organization.from_common(
            {
                "name": "Acme",
                "identifiers": {"org:us:ein": {"id": "1", "allIds": ["x"]}},
            }
        )
        assert down.result == {"legal_name": "Acme", "tax_id": "1"}
        assert [(e.code, e.path) for e in down.errors] == [
            ("migration.dropped", 'identifiers["org:us:ein"].allIds')
        ]

    def test_plugin_at_to_version(self) -> None:
        step = make_v3_v4()
        out = with_migration(make_source_plugin("0.4.0"), step)
        assert out.from_version == "0.4.0"
        assert out.to_version == "0.3.0"

        down = out.Organization.to_common({"legal_name": "Acme", "tax_id": "7"})
        assert down.errors == []
        assert isinstance(down.result, OrgV3)
        assert down.result.ein == "7"

        up = out.Organization.from_common({"name": "Acme", "ein": "7"})
        assert up.errors == []
        assert up.result == {"legal_name": "Acme", "tax_id": "7"}

    def test_errors_concatenate_in_execution_order(self) -> None:
        def plugin_from(record: Any) -> TransformResult[Any]:
            return TransformResult(
                result={"legal_name": _data(record)["name"]},
                errors=[TransformError("plugin note", path="legal_name")],
            )

        def plugin_to(record: Any) -> TransformResult[Any]:
            return TransformResult(
                result={"name": _data(record)["legal_name"], "ein": "1"},
                errors=[TransformError("plugin note", path="name")],
            )

        plugin = Plugin(
            schemas=StubSchemas(
                Organization=_SourceEntry(to_common=plugin_to, from_common=plugin_from)
            ),
            routes=PluginRoutes(),
            meta=PluginMeta(name="acme", source_system="acme"),
            protocol_version="0.3.0",
        )
        out = with_migration(plugin, make_v3_v4())
        # from_common: migration first, then the plugin.
        down = out.Organization.from_common(
            {"name": "A", "identifiers": {"org:us:ein": {"id": "1", "allIds": ["2"]}}}
        )
        assert [e.path for e in down.errors] == [
            'identifiers["org:us:ein"].allIds',
            "legal_name",
        ]
        # to_common: plugin first, then the step's input parse of the plugin's
        # bad output; the step's output validation doesn't repeat that path.
        up = out.Organization.to_common({"legal_name": 5})
        assert [(e.code, e.path) for e in up.errors] == [
            (None, "name"),
            (None, "name"),
        ]
        assert str(up.errors[0]) == "plugin note"

    def test_plugin_crash_short_circuits(self) -> None:
        boom = ValueError("bad source record")
        ran: list[Any] = []

        def crashing(record: Any) -> TransformResult[Any]:
            raise boom

        def spy(record: Any, context: MigrationContext | None = None) -> Any:
            ran.append(record)
            return org_up(record, context)

        step = define_migration(
            from_version="0.3.0",
            to_version="0.4.0",
            schemas={
                "Organization": MigrationObjectInput(
                    from_schema=OrgV3, to_schema=OrgV4, upgrade=spy, downgrade=org_down
                )
            },
        )
        plugin = Plugin(
            schemas=StubSchemas(
                Organization=_SourceEntry(to_common=crashing, from_common=crashing)
            ),
            routes=PluginRoutes(),
            meta=PluginMeta(name="acme", source_system="acme"),
            protocol_version="0.3.0",
        )
        out = with_migration(plugin, step)
        up = out.Organization.to_common({"legal_name": "Acme"})
        assert ran == []  # the foreign record never reached the step
        assert up.result == {}
        [err] = up.errors
        assert err.cause is boom

        down = out.Organization.from_common({"name": "Acme"})
        assert down.result == {}
        assert [e.cause for e in down.errors] == [boom]

    def test_context_forwarded_both_orientations(self) -> None:
        def comp_to_v4(record: Any) -> TransformResult[Any]:
            return TransformResult(result=_data(record), errors=[])

        competition = _SourceEntry(to_common=comp_to_v4, from_common=comp_to_v4)
        ctx = MigrationContext(resolvers=Resolvers(opportunity=resolver_ok))
        rec4 = {"title": "R", "opportunityId": str(OPP_ID)}

        # Plugin at 0.4.0 (from): to_common upgrades through the step.
        at_from = with_migration(
            make_source_plugin("0.4.0", competition=competition), make_v4_v5()
        )
        up = at_from.Competition.to_common(rec4, ctx)
        assert up.errors == []
        assert isinstance(up.result, CompV5)
        no_ctx = at_from.Competition.to_common(rec4)
        assert [e.code for e in no_ctx.errors] == ["migration.unresolved"]

        # Plugin at 0.5.0 (to): from_common runs the step's to_common first.
        at_to = with_migration(
            make_source_plugin("0.5.0", competition=competition), make_v4_v5()
        )
        up2 = at_to.Competition.from_common(rec4, context=ctx)
        assert up2.errors == []
        assert up2.result["opportunity"]["title"] == "Clean water grants"

    def test_only_objects_both_declare(self) -> None:
        # Plugin declares Competition as schema-only and Organization with
        # transforms; the step declares both: only Organization is exposed.
        schema_only = SchemaOnly(
            schema_name="Competition", common_schema=CompV4, custom_fields={}
        )
        plugin = make_source_plugin("0.4.0", competition=schema_only)
        out = with_migration(plugin, make_v4_v5())
        assert out.keys() == ["Organization"]
        with pytest.raises(AttributeError):
            out.Competition  # noqa: B018

        # A step that doesn't declare Organization exposes nothing for it.
        out2 = with_migration(make_source_plugin("0.5.0"), make_v5_v6())
        assert out2.keys() == []

    def test_real_plugin_default_slots_never_exposed(self) -> None:
        plugin = define_plugin(
            PluginSchemas(),
            meta=PluginMeta(name="p", source_system="s"),
            protocol_version="0.4.0",
        )
        assert with_migration(plugin, make_v4_v5()).keys() == []

    def test_version_mismatch(self) -> None:
        chain = chain_migrations(make_v3_v4(), make_v4_v5())
        with pytest.raises(MigrationChainError) as info:
            with_migration(make_source_plugin("0.4.0"), chain)
        assert info.value.reason == "version-mismatch"
        assert "0.4.0" in str(info.value)
        assert "0.3.0" in str(info.value) and "0.5.0" in str(info.value)
        with pytest.raises(MigrationChainError) as info2:
            with_migration(make_source_plugin(None), chain)
        assert info2.value.reason == "version-mismatch"

    def test_build_transforms_plugin_reads_wire_names(self) -> None:
        class AliasedV3(_Wire):
            legal_name: str = Field(alias="legalName")

        class AliasedV4(_Wire):
            legal_name: str = Field(alias="legalName")

        to_fn, from_fn = build_transforms(
            to_common_mapping={"legalName": {"field": "org_name"}},
            from_common_mapping={"org_name": {"field": "legalName"}},
            common_schema=AliasedV3,
        )
        plugin = Plugin(
            schemas=StubSchemas(
                Organization=_SourceEntry(to_common=to_fn, from_common=from_fn)
            ),
            routes=PluginRoutes(),
            meta=PluginMeta(name="acme", source_system="acme"),
            protocol_version="0.3.0",
        )
        step = define_migration(
            from_version="0.3.0",
            to_version="0.4.0",
            schemas={
                "Organization": MigrationObjectInput(
                    from_schema=AliasedV3,
                    to_schema=AliasedV4,
                    upgrade=identity,
                    downgrade=identity,
                )
            },
        )
        out = with_migration(plugin, step)

        up = out.Organization.to_common({"org_name": "Acme"})
        assert up.errors == []
        assert isinstance(up.result, AliasedV4)
        assert up.result.legal_name == "Acme"

        down = out.Organization.from_common({"legalName": "Acme"})
        assert down.errors == []
        assert down.result == {"org_name": "Acme"}

        down_model = out.Organization.from_common(
            AliasedV4.model_validate({"legalName": "Acme"})
        )
        assert down_model.errors == []
        assert down_model.result == {"org_name": "Acme"}


# ---------------------------------------------------------------------------
# resolvers
# ---------------------------------------------------------------------------


def _report_lookup(
    source_value: Any, paths: list[str], boom: Exception
) -> TransformResult[Any]:
    """Run a step whose one lookup raises ``boom``, reported at ``paths``."""

    def raising(opp_id: UUID) -> OppRef | None:
        raise boom

    def step(record: Any, context: MigrationContext | None = None) -> Any:
        assert context is not None and context.resolvers.opportunity is not None
        context.resolvers.opportunity(OPP_ID)
        errors = [
            TransformError(
                "unresolved",
                code="migration.unresolved",
                path=path,
                source_value=source_value,
            )
            for path in paths
        ]
        return TransformResult(result={"name": "A"}, errors=errors)

    return _org_step(step).schemas.Organization.to_common(
        {"name": "A"}, MigrationContext(resolvers=Resolvers(opportunity=raising))
    )


class TestResolvers:
    def _upgrade(self, resolver: Any) -> TransformResult[Any]:
        return make_v4_v5().schemas.Competition.to_common(
            {"title": "R", "opportunityId": str(OPP_ID)},
            MigrationContext(resolvers=Resolvers(opportunity=resolver)),
        )

    def test_raising_resolver_attaches_cause(self) -> None:
        boom = LookupError("index offline")

        def raising(opp_id: UUID) -> OppRef | None:
            raise boom

        out = self._upgrade(raising)
        [err] = out.errors
        assert err.code == "migration.unresolved"
        assert err.path == "opportunity.title"
        assert err.cause is boom

    @pytest.mark.parametrize("raw_id", [str(OPP_ID).upper(), OPP_ID.hex])
    def test_unparsed_id_is_reported_once_with_cause(self, raw_id: str) -> None:
        boom = LookupError("index offline")

        def raising(opp_id: UUID) -> OppRef | None:
            raise boom

        # The invalid title makes the step run on the raw dict, so its
        # source_value is the raw ID string, not the UUID it looked up.
        out = make_v4_v5().schemas.Competition.to_common(
            {"title": 5, "opportunityId": raw_id},
            MigrationContext(resolvers=Resolvers(opportunity=raising)),
        )
        assert [(e.code, e.path, e.cause) for e in out.errors] == [
            (None, "title", None),
            ("migration.unresolved", "opportunity.title", boom),
        ]

    def test_failed_lookup_is_reported_when_the_step_raises(self) -> None:
        boom = LookupError("index offline")

        def raising(opp_id: UUID) -> OppRef | None:
            raise boom

        def unchecked(record: Any, context: MigrationContext | None = None) -> Any:
            assert context is not None and context.resolvers.opportunity is not None
            ref: Any = context.resolvers.opportunity(OPP_ID)
            return TransformResult(result={"name": ref.title}, errors=[])

        out = _org_step(unchecked).schemas.Organization.to_common(
            {"name": "A"}, MigrationContext(resolvers=Resolvers(opportunity=raising))
        )
        unresolved, crash = out.errors
        assert (unresolved.code, unresolved.path, unresolved.cause) == (
            "migration.unresolved",
            "opportunity.title",
            boom,
        )
        assert crash.code is None
        assert isinstance(crash.cause, AttributeError)

    def test_unreported_failures_for_two_keys_are_both_reported(self) -> None:
        a, b = uuid4(), uuid4()
        causes = {a: LookupError("a"), b: LookupError("b")}

        def raising(opp_id: UUID) -> OppRef | None:
            raise causes[opp_id]

        def silent(record: Any, context: MigrationContext | None = None) -> Any:
            assert context is not None and context.resolvers.opportunity is not None
            context.resolvers.opportunity(a)
            context.resolvers.opportunity(b)
            return TransformResult(result={"name": "A"}, errors=[])

        out = _org_step(silent).schemas.Organization.to_common(
            {"name": "A"}, MigrationContext(resolvers=Resolvers(opportunity=raising))
        )
        assert [(e.source_value, e.cause) for e in out.errors] == [
            (a, causes[a]),
            (b, causes[b]),
        ]

    def test_reported_key_does_not_absorb_another_keys_failure(self) -> None:
        a, b = uuid4(), uuid4()
        boom = LookupError("b")

        def resolver(opp_id: UUID) -> OppRef | None:
            if opp_id == b:
                raise boom
            return None

        def reports_a(record: Any, context: MigrationContext | None = None) -> Any:
            assert context is not None and context.resolvers.opportunity is not None
            context.resolvers.opportunity(a)
            context.resolvers.opportunity(b)
            only_a = TransformError(
                "unresolved",
                code="migration.unresolved",
                path="opportunity.title",
                source_value=a,
            )
            return TransformResult(result={"name": "A"}, errors=[only_a])

        out = _org_step(reports_a).schemas.Organization.to_common(
            {"name": "A"}, MigrationContext(resolvers=Resolvers(opportunity=resolver))
        )
        assert [(e.path, e.source_value, e.cause) for e in out.errors] == [
            ("opportunity.title", a, None),
            ("opportunity.title", b, boom),
        ]

    def test_repeated_lookup_of_one_key_is_reported_once(self) -> None:
        key = uuid4()

        def repeats(record: Any, context: MigrationContext | None = None) -> Any:
            assert context is not None and context.resolvers.opportunity is not None
            context.resolvers.opportunity(key)
            context.resolvers.opportunity(key)
            error = TransformError(
                "unresolved",
                code="migration.unresolved",
                path="competitions[0].opportunity.title",
                source_value=key,
            )
            return TransformResult(result={"name": "A"}, errors=[error])

        out = _org_step(repeats).schemas.Organization.to_common(
            {"name": "A"},
            MigrationContext(resolvers=Resolvers(opportunity=lambda opp_id: None)),
        )
        assert [e.path for e in out.errors] == ["competitions[0].opportunity.title"]

    def test_none_returning_resolver(self) -> None:
        out = self._upgrade(lambda opp_id: None)
        [err] = out.errors
        assert err.code == "migration.unresolved"
        assert err.cause is None

    def test_step_that_ignores_a_failed_lookup_still_reports_it(self) -> None:
        def careless(record: Any, context: MigrationContext | None = None) -> Any:
            data = _data(record)
            assert context is not None and context.resolvers.opportunity is not None
            context.resolvers.opportunity(UUID(str(data.pop("opportunityId"))))
            data["opportunity"] = {"id": str(OPP_ID), "title": "made up"}
            return TransformResult(result=data, errors=[])

        boom = RuntimeError("down")

        def raising(opp_id: UUID) -> OppRef | None:
            raise boom

        step = define_migration(
            from_version="0.4.0",
            to_version="0.5.0",
            schemas={
                "Competition": MigrationObjectInput(
                    from_schema=CompV4,
                    to_schema=CompV5,
                    upgrade=careless,
                    downgrade=comp_down,
                )
            },
        )
        out = step.schemas.Competition.to_common(
            {"title": "R", "opportunityId": str(OPP_ID)},
            MigrationContext(resolvers=Resolvers(opportunity=raising)),
        )
        [err] = out.errors
        assert err.code == "migration.unresolved"
        assert err.path == "opportunity.title"
        assert err.cause is boom

    def test_two_lookups_pair_by_key(self) -> None:
        first, second = uuid4(), uuid4()
        offline = LookupError("offline")

        def resolver(opp_id: UUID) -> OppRef | None:
            if opp_id == second:
                raise offline
            return None

        def two_lookups(record: Any, context: MigrationContext | None = None) -> Any:
            assert context is not None and context.resolvers.opportunity is not None
            errors = []
            for key in (first, second):
                if context.resolvers.opportunity(key) is None:
                    errors.append(
                        TransformError(
                            "unresolved",
                            code="migration.unresolved",
                            path=f"refs.{key.hex}",
                            source_value=key,
                        )
                    )
            return TransformResult(result={"name": "A"}, errors=errors)

        out = _org_step(two_lookups).schemas.Organization.to_common(
            {"name": "A"}, MigrationContext(resolvers=Resolvers(opportunity=resolver))
        )
        by_key = {e.source_value: e for e in out.errors}
        assert len(out.errors) == 2
        assert by_key[first].cause is None
        assert by_key[second].cause is offline

    def test_two_lookups_pair_by_position(self) -> None:
        offline = LookupError("offline")
        calls: list[UUID] = []

        def resolver(opp_id: UUID) -> OppRef | None:
            calls.append(opp_id)
            if len(calls) == 2:
                raise offline
            return None

        def two_lookups(record: Any, context: MigrationContext | None = None) -> Any:
            assert context is not None and context.resolvers.opportunity is not None
            context.resolvers.opportunity(uuid4())
            context.resolvers.opportunity(uuid4())
            # The step reports both without recording which key it looked up.
            errors = [
                TransformError("x", code="migration.unresolved", path=path)
                for path in ("a.opportunity", "b.opportunity.title")
            ]
            return TransformResult(result={"name": "A"}, errors=errors)

        out = _org_step(two_lookups).schemas.Organization.to_common(
            {"name": "A"}, MigrationContext(resolvers=Resolvers(opportunity=resolver))
        )
        assert [(e.path, e.cause) for e in out.errors] == [
            ("a.opportunity", None),
            ("b.opportunity.title", offline),
        ]

    def test_unrelated_unresolved_does_not_steal_cause(self) -> None:
        boom = RuntimeError("down")
        looked_up = uuid4()

        def raising(opp_id: UUID) -> OppRef | None:
            raise boom

        def step_fn(record: Any, context: MigrationContext | None = None) -> Any:
            assert context is not None and context.resolvers.opportunity is not None
            context.resolvers.opportunity(looked_up)  # result ignored, not reported
            unrelated = TransformError(
                "status has no 0.3.0 value",
                code="migration.unresolved",
                path="status",
                source_value="custom",
            )
            return TransformResult(result={"name": "A"}, errors=[unrelated])

        out = _org_step(step_fn).schemas.Organization.to_common(
            {"name": "A"}, MigrationContext(resolvers=Resolvers(opportunity=raising))
        )
        # The unrelated error keeps no cause; the failed lookup gets its own.
        assert [(e.path, e.source_value, e.cause) for e in out.errors] == [
            ("status", "custom", None),
            ("opportunity.title", looked_up, boom),
        ]

    @pytest.mark.parametrize("raw_id", [str(OPP_ID).upper(), OPP_ID.hex])
    def test_raw_id_at_a_nested_path_is_reported_once(self, raw_id: str) -> None:
        boom = LookupError("index offline")
        path = "competitions[0].opportunity.title"
        out = _report_lookup(raw_id, [path], boom)
        assert [(e.path, e.cause) for e in out.errors] == [(path, boom)]

    def test_every_error_for_a_failed_key_gets_the_cause(self) -> None:
        boom = LookupError("index offline")
        paths = [f"competitions[{i}].opportunity.title" for i in range(2)]
        out = _report_lookup(OPP_ID, paths, boom)
        assert [(e.path, e.cause) for e in out.errors] == [(p, boom) for p in paths]

    def test_exception_on_a_repeated_lookup_is_kept(self) -> None:
        boom = LookupError("index offline")
        calls: list[UUID] = []

        def flaky(opp_id: UUID) -> OppRef | None:
            calls.append(opp_id)
            if len(calls) > 1:
                raise boom
            return None

        def repeats(record: Any, context: MigrationContext | None = None) -> Any:
            assert context is not None and context.resolvers.opportunity is not None
            context.resolvers.opportunity(OPP_ID)
            context.resolvers.opportunity(OPP_ID)
            return TransformResult(result={"name": "A"}, errors=[])

        out = _org_step(repeats).schemas.Organization.to_common(
            {"name": "A"}, MigrationContext(resolvers=Resolvers(opportunity=flaky))
        )
        assert [e.cause for e in out.errors] == [boom]

    def test_resolvers_none_is_no_resolvers(self) -> None:
        out = make_v4_v5().schemas.Competition.to_common(
            {"title": "R", "opportunityId": str(OPP_ID)},
            MigrationContext(resolvers=None),  # type: ignore[arg-type]
        )
        assert [(e.code, e.path) for e in out.errors] == [
            ("migration.unresolved", "opportunity.title")
        ]


def _org_step(upgrade: Any) -> Migration[MigrationSchemas]:
    return define_migration(
        from_version="0.3.0",
        to_version="0.4.0",
        schemas={
            "Organization": MigrationObjectInput(
                from_schema=OrgV3, to_schema=OrgV3, upgrade=upgrade, downgrade=upgrade
            )
        },
    )


# ---------------------------------------------------------------------------
# TransformError.code and MigrationCode
# ---------------------------------------------------------------------------


class TestTransformErrorCode:
    def test_code_is_keyword_only_and_optional(self) -> None:
        assert TransformError("x").code is None
        assert TransformError("x", path="a").path == "a"
        assert TransformError("x", code="migration.dropped").code == "migration.dropped"
        with pytest.raises(TypeError):
            TransformError("x", "migration.dropped")  # type: ignore[misc]

    def test_migration_code_exported(self) -> None:
        from typing import get_args

        assert MigrationCode is ExtMigrationCode
        assert set(get_args(MigrationCode)) == {
            "migration.dropped",
            "migration.unresolved",
            "migration.narrowed",
        }


def test_downgrade_drops_reference_preview_without_reporting() -> None:
    opp = uuid4()
    out = make_v4_v5().schemas.Competition.from_common(
        {"title": "R", "opportunity": {"id": str(opp), "title": "T"}}
    )
    assert isinstance(out.result, CompV4)
    assert out.result.opportunity_id == opp
    assert out.errors == []


def test_defaults_on_a_returned_model_are_kept() -> None:
    step = define_migration(
        from_version="0.4.0",
        to_version="0.5.0",
        schemas={
            "Contacts": MigrationObjectInput(
                from_schema=Contacts,
                to_schema=ContactsTarget,
                upgrade=lambda record, context=None: TransformResult(
                    result=record, errors=[]
                ),
                downgrade=identity,
            )
        },
    )
    out = step.schemas.Contacts.to_common(Contacts(people=[Person(full_name="N")]))
    assert out.errors == []
    assert isinstance(out.result, ContactsTarget)
    assert out.result.status == "active"
    [person] = out.result.people
    assert isinstance(person, Person)
    # An unset optional stays absent rather than becoming an explicit null.
    assert "nickname" not in person.model_fields_set


class Award(_Wire):
    """Serializes to something its own schema rejects."""

    model_config = ConfigDict(extra="forbid")

    note: str = Field(exclude=True)
    amount: int

    @computed_field  # type: ignore[prop-decorator]
    @property
    def label(self) -> str:
        return f"award {self.amount}"

    @field_serializer("amount")
    def _dollars(self, value: int) -> str:
        return f"${value}"


class AwardList(_Wire):
    lead_award: Award = Field(alias="leadAward")
    others: list[Award]


def _award_step(upgrade: Any) -> Migration[MigrationSchemas]:
    return define_migration(
        from_version="0.4.0",
        to_version="0.5.0",
        schemas={
            "Awards": MigrationObjectInput(
                from_schema=OrgV3,
                to_schema=AwardList,
                upgrade=upgrade,
                downgrade=identity,
            )
        },
    )


def test_valid_model_passes_whatever_its_serializers_do() -> None:
    returned = AwardList(
        leadAward=Award(note="a", amount=1), others=[Award(note="b", amount=2)]
    )
    step = _award_step(lambda r, context=None: TransformResult(returned, errors=[]))
    out = step.schemas.Awards.to_common({"name": "A"})
    assert out.errors == []
    assert out.result == returned


def test_invalid_values_in_a_returned_model_are_still_reported() -> None:
    bad = Award.model_construct(note="a", amount="many")  # type: ignore[arg-type]
    returned = AwardList.model_construct(lead_award=bad, others=[])
    step = _award_step(lambda r, context=None: TransformResult(returned, errors=[]))
    out = step.schemas.Awards.to_common({"name": "A"})
    assert [e.path for e in out.errors] == ["leadAward.amount"]
    # The partial result keeps the excluded field and the raw value.
    assert out.result["leadAward"] == {"note": "a", "amount": "many"}


class _Secret(BaseModel):
    tax_id: int


def _quotes_data(*args: Any, **kwargs: Any) -> Any:
    _Secret.model_validate({"tax_id": "123-45-6789"})


class _RaisingValidator(_Wire):
    name: str

    @model_validator(mode="before")
    @classmethod
    def _check(cls, data: Any) -> Any:
        raise KeyError("123-45-6789")


def test_messages_leave_exception_text_on_cause() -> None:
    record = {"name": "A"}
    lookup = MigrationContext(resolvers=Resolvers(opportunity=_quotes_data))

    def looks_up(record: Any, context: MigrationContext | None = None) -> Any:
        assert context is not None and context.resolvers.opportunity is not None
        context.resolvers.opportunity(OPP_ID)
        return TransformResult(result=record, errors=[])

    validates = define_migration(
        from_version="0.3.0",
        to_version="0.4.0",
        schemas={
            "Organization": MigrationObjectInput(
                from_schema=_RaisingValidator,
                to_schema=_RaisingValidator,
                upgrade=identity,
                downgrade=identity,
            )
        },
    )
    plugin = Plugin(
        schemas=StubSchemas(
            Organization=_SourceEntry(to_common=_quotes_data, from_common=_quotes_data)
        ),
        routes=PluginRoutes(),
        meta=PluginMeta(name="acme", source_system="acme"),
        protocol_version="0.3.0",
    )
    attached = with_migration(plugin, _org_step(identity))
    outs = [
        _org_step(_quotes_data).schemas.Organization.to_common(record),
        _org_step(looks_up).schemas.Organization.to_common(record, lookup),
        validates.schemas.Organization.to_common(record),
        attached.Organization.to_common(record),
    ]
    assert [len(out.errors) for out in outs] == [1, 1, 2, 1]
    for error in (e for out in outs for e in out.errors):
        assert error.cause is not None
        assert "123-45-6789" in str(error.cause)
        assert type(error.cause).__name__ in str(error)
        assert "123-45-6789" not in str(error)


class Aliased(BaseModel):
    """Reads and writes its fields under different names."""

    written: Optional[str] = Field(default=None, serialization_alias="writtenOut")
    read: Optional[str] = Field(default=None, validation_alias="readIn")
    chosen: Optional[str] = Field(
        default=None, validation_alias=AliasChoices("chosenIn", "chosen_in")
    )
    nested: Optional[str] = Field(default=None, validation_alias=AliasPath("a", "b"))


def test_returned_model_keeps_values_when_its_aliases_differ() -> None:
    returned = Aliased.model_validate(
        {"written": "w", "readIn": "r", "chosenIn": "c", "a": {"b": "n"}}
    )
    step = define_migration(
        from_version="0.4.0",
        to_version="0.5.0",
        schemas={
            "Aliased": MigrationObjectInput(
                from_schema=OrgV3,
                to_schema=Aliased,
                upgrade=lambda r, context=None: TransformResult(returned, errors=[]),
                downgrade=identity,
            )
        },
    )
    out = step.schemas.Aliased.to_common({"name": "A"})
    assert out.errors == []
    assert out.result == returned
    assert None not in out.result.model_dump().values()


class _QuotingValidator(_Wire):
    name: str

    @field_validator("name")
    @classmethod
    def _check(cls, value: str) -> str:
        raise ValueError(f"bad EIN {value}")


def test_validator_text_stays_on_cause() -> None:
    step = define_migration(
        from_version="0.3.0",
        to_version="0.4.0",
        schemas={
            "Organization": MigrationObjectInput(
                from_schema=OrgV3,
                to_schema=_QuotingValidator,
                upgrade=identity,
                downgrade=identity,
            )
        },
    )
    [error] = step.schemas.Organization.to_common({"name": "123456789"}).errors
    assert (str(error), error.path) == ("validator raised ValueError", "name")
    assert str(error.cause) == "bad EIN 123456789"


def test_chain_runs_a_replaced_transform() -> None:
    step = _org_step(identity)
    entry = step.schemas.Organization
    ran: list[str] = []

    def logged(label: str, fn: Any) -> Any:
        def run(record: Any, context: MigrationContext | None = None) -> Any:
            ran.append(label)
            return fn(record, context)

        return run

    wrapped = replace(
        entry,
        to_common=logged("up", entry.to_common),
        from_common=logged("down", entry.from_common),
    )
    chain = chain_migrations(
        replace(step, schemas=MigrationSchemas({"Organization": wrapped}))
    )
    chain.schemas.Organization.to_common({"name": "A"})
    chain.schemas.Organization.from_common({"name": "A"})
    assert ran == ["up", "down"]


def test_path_prefers_aliases_and_skips_root_model_unions() -> None:
    class Swapped(BaseModel):
        title: int = Field(alias="label")
        name: int = Field(alias="title")

    class Holder(BaseModel):
        value: RootModel[Union[int, UUID]]

    for model, data, expected in (
        (Swapped, {"label": 1, "title": "x"}, {"title"}),
        (Holder, {"value": "x"}, {"value"}),
    ):
        with pytest.raises(ValidationError) as caught:
            model.model_validate(data)
        paths = {format_validation_path(e["loc"], model) for e in caught.value.errors()}
        assert paths == expected


class _OldIdent(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="allow")
    id: str


class _NewIdent(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="allow")
    id: str


class _StrictIdent(BaseModel):
    id: str


class _OldHolder(BaseModel):
    ident: _OldIdent
    others: list[_OldIdent] = []


class _NewHolder(BaseModel):
    ident: _NewIdent
    others: list[_NewIdent] = []


class _StrictHolder(BaseModel):
    ident: _StrictIdent
    others: list[_StrictIdent] = []


def _object_step(from_schema: Any, to_schema: Any, upgrade: Any) -> Any:
    return define_migration(
        from_version="0.3.0",
        to_version="0.4.0",
        schemas={
            "Thing": MigrationObjectInput(
                from_schema=from_schema,
                to_schema=to_schema,
                upgrade=upgrade,
                downgrade=identity,
            )
        },
    ).schemas.Thing


@pytest.mark.parametrize("target", [_NewHolder, _StrictHolder])
def test_older_models_nested_in_a_returned_dict_are_converted(target: Any) -> None:
    def copies(record: Any, context: MigrationContext | None = None) -> Any:
        data = {"ident": record.ident, "others": record.others}
        return TransformResult(result=data, errors=[])

    old = {"id": "1", "custom": "keep"}
    out = _object_step(_OldHolder, target, copies).to_common(
        {"ident": old, "others": [old]}
    )
    assert out.errors == []
    assert isinstance(out.result, target)
    if target is _NewHolder:  # the strict target ignores extras by its own config
        assert out.result.model_dump() == {"ident": old, "others": [old]}


def test_target_models_nested_in_a_returned_dict() -> None:
    award = Award(note="n", amount=1)

    def builds(others: Any) -> Any:
        return lambda record, context=None: TransformResult(
            {"leadAward": award, "others": others}, errors=[]
        )

    good = _object_step(OrgV3, AwardList, builds([])).to_common({"name": "A"})
    assert good.errors == []
    assert good.result.lead_award == award
    # On failure the partial result is a plain dict all the way down.
    bad = _object_step(OrgV3, AwardList, builds("x")).to_common({"name": "A"})
    assert [e.path for e in bad.errors] == ["others"]
    assert bad.result == {"leadAward": {"note": "n", "amount": 1}, "others": "x"}


def test_build_transforms_crash_stops_with_migration() -> None:
    def crash(data: Any, path: Any) -> Any:
        raise RuntimeError("bad source")

    up, down = build_transforms(
        {"name": {"crash": "n"}}, {"n": {"crash": "name"}}, handlers={"crash": crash}
    )
    ran: list[Any] = []

    def spy(record: Any, context: MigrationContext | None = None) -> Any:
        ran.append(record)
        return identity(record, context)

    plugin = Plugin(
        schemas=StubSchemas(Organization=_SourceEntry(to_common=up, from_common=down)),
        routes=PluginRoutes(),
        meta=PluginMeta(name="acme", source_system="acme"),
        protocol_version="0.3.0",
    )
    out = with_migration(plugin, _org_step(spy)).Organization.to_common({"n": "A"})
    assert ran == []
    assert out.result == {}
    [error] = out.errors
    assert isinstance(error.cause, RuntimeError)


def _wrapped(step: Migration[Any]) -> Migration[Any]:
    entry = step.schemas.Organization
    wrapper = replace(
        entry, to_common=lambda record, context=None: entry.to_common(record, context)
    )
    return replace(step, schemas=MigrationSchemas({"Organization": wrapper}))


def test_wrapped_transform_in_a_chain_reports_each_failure_once() -> None:
    crashing = define_migration(
        from_version="0.3.0",
        to_version="0.4.0",
        schemas={
            "Organization": MigrationObjectInput(
                from_schema=_RaisingValidator,
                to_schema=_RaisingValidator,
                upgrade=identity,
                downgrade=identity,
            )
        },
    )
    for step, record in ((_org_step(identity), {}), (crashing, {"name": "A"})):
        direct = step.schemas.Organization.to_common(record)
        chained = chain_migrations(_wrapped(step)).schemas.Organization.to_common(
            record
        )
        assert direct.errors
        assert [(e.path, str(e)) for e in chained.errors] == [
            (e.path, str(e)) for e in direct.errors
        ]


def test_step_running_another_objects_transform_keeps_its_errors() -> None:
    other = _object_step(Ident, Ident, identity)

    def runs_other(record: Any, context: MigrationContext | None = None) -> Any:
        inner = other.to_common({"name": 1})
        return TransformResult(result={"name": "A"}, errors=inner.errors)

    out = _org_step(runs_other).schemas.Organization.to_common({"name": 5})
    inner_errors = other.to_common({"name": 1}).errors
    assert inner_errors
    assert len(out.errors) == 1 + len(inner_errors)


def test_step_returning_none_is_an_error() -> None:
    out = _org_step(lambda record, context=None: None).schemas.Organization.to_common(
        {"name": "A"}
    )
    assert out.result == {"name": "A"}
    [error] = out.errors
    assert isinstance(error.cause, TypeError)


class _BadSerializer(BaseModel):
    name: str

    @field_serializer("name")
    def _fail(self, value: str) -> str:
        raise RuntimeError("123-45-6789")


def test_raising_serializer_is_an_error() -> None:
    bad = _BadSerializer(name="A")

    def raises(record: Any, context: MigrationContext | None = None) -> Any:
        raise ValueError("no")

    outs = [
        # the input, the step's output, and the input of a step that raises
        _org_step(
            lambda record, context=None: TransformResult({"name": "A"}, errors=[])
        ).schemas.Organization.to_common(bad),
        _org_step(
            lambda record, context=None: TransformResult(bad, errors=[])
        ).schemas.Organization.to_common({"name": "A"}),
        _object_step(_BadSerializer, OrgV3, raises).to_common({"name": "A"}),
    ]
    for out in outs:
        [error] = out.errors
        assert error.cause is not None
        assert "123-45-6789" not in str(error)
    assert outs[1].result == outs[2].result == {"name": "A"}


def test_cause_does_not_carry_over_to_the_next_record() -> None:
    shared = TransformError(
        "unresolved", code="migration.unresolved", path="opportunity.title"
    )

    def step(record: Any, context: MigrationContext | None = None) -> Any:
        assert context is not None and context.resolvers.opportunity is not None
        context.resolvers.opportunity(OPP_ID)
        return TransformResult(result={"name": "A"}, errors=[shared])

    upgrade = _org_step(step).schemas.Organization.to_common
    for exc in (LookupError("first"), LookupError("second")):

        def raising(opp_id: UUID, exc: Exception = exc) -> OppRef | None:
            raise exc

        context = MigrationContext(resolvers=Resolvers(opportunity=raising))
        [error] = upgrade({"name": "A"}, context).errors
        assert error.cause is exc
    assert shared.cause is None


def test_direct_migration_rejects_a_plain_plugin_meta() -> None:
    with pytest.raises(PluginDefinitionError, match="MigrationMeta"):
        Migration(
            schemas=_org_step(identity).schemas,
            meta=PluginMeta(name="a", source_system="a"),  # type: ignore[arg-type]
            from_version="0.3.0",
            to_version="0.4.0",
        )


_Key = TypeAliasType("_Key", Union[int, UUID])
_Tree = TypeAliasType("_Tree", "Union[_NewIdent, list[_Tree]]")


class _Labels(BaseModel):
    by_id: dict[UUID, int] = {}
    key: _Key = 0
    tree: _Tree = []


def test_paths_skip_key_markers_and_alias_unions() -> None:
    with pytest.raises(ValidationError) as caught:
        _Labels.model_validate({"by_id": {"bad": 1}, "key": "x"})
    paths = {format_validation_path(e["loc"], _Labels) for e in caught.value.errors()}
    assert paths == {"by_id.bad", "key"}


def test_recursive_alias_in_a_target_schema() -> None:
    ident = _NewIdent(id="1")
    out = _object_step(
        OrgV3,
        _Labels,
        lambda record, context=None: TransformResult({"tree": [ident]}, errors=[]),
    ).to_common({"name": "A"})
    assert out.errors == []
    assert out.result.tree == [ident]


def test_invalid_target_models_nested_in_a_returned_dict_are_reported() -> None:
    bad = Aliased(written="w").model_copy(update={"read": 5})

    class Holder(BaseModel):
        one: Aliased
        many: list[Aliased]

    out = _object_step(
        OrgV3,
        Holder,
        lambda record, context=None: TransformResult(
            {"one": bad, "many": [bad]}, errors=[]
        ),
    ).to_common({"name": "A"})
    assert [e.path for e in out.errors] == ["one.readIn", "many[0].readIn"]
    # The partial result uses the names the model writes, not the ones it reads.
    assert out.result["one"] == {"writtenOut": "w", "read": 5}


def test_newer_subclass_nested_in_a_returned_dict_is_checked() -> None:
    class Old(BaseModel):
        model_config = ConfigDict(extra="forbid")
        id: str

    class New(Old):
        added: str

    class OldHolder(BaseModel):
        item: Old

    out = _object_step(
        OrgV3,
        OldHolder,
        lambda record, context=None: TransformResult(
            {"item": New(id="1", added="x")}, errors=[]
        ),
    ).to_common({"name": "A"})
    assert [e.path for e in out.errors] == ["item.added"]


def test_other_error_codes_suppress_the_failure_at_their_path() -> None:
    reported = TransformError("no name", code="acme.missing", path="name")
    out = _org_step(
        lambda record, context=None: TransformResult({}, errors=[reported])
    ).schemas.Organization.to_common({"name": "A"})
    assert out.errors == [reported]


def test_model_input_is_parsed_like_a_dict() -> None:
    class Narrow(BaseModel):
        model_config = ConfigDict(extra="forbid")
        name: str
        ein: Optional[str] = None

    class Wide(Narrow):
        crm: str

    class Target(BaseModel):
        model_config = ConfigDict(extra="forbid")
        name: str

    def drops_ein(record: Any, context: MigrationContext | None = None) -> Any:
        return TransformResult({"name": record.name}, errors=[])

    entry = _object_step(Narrow, Target, drops_ein)
    invalid = Narrow(name="A").model_copy(update={"ein": 5})
    for record in (invalid, {"name": "A", "ein": 5}):
        bad = _object_step(
            Narrow,
            Target,
            lambda record, context=None: TransformResult({"name": "A"}, errors=[]),
        ).to_common(record)
        assert [(e.code, e.path) for e in bad.errors] == [(None, "ein")]
    assert entry.to_common(Narrow(name="A")).errors == []
    # A subclass's extra field is outside the source version, as in a dict.
    [error] = entry.to_common(Wide(name="A", crm="q")).errors
    assert error.path == "crm"


def test_model_input_drops_fields_the_source_version_ignores() -> None:
    class Plus(Person):
        crm: str

    seen: list[Any] = []

    def step(record: Any, context: MigrationContext | None = None) -> Any:
        seen.append(record)
        return TransformResult(record, errors=[])

    out = _object_step(Person, Person, step).to_common(Plus(full_name="N", crm="q"))
    assert out.errors == []
    assert type(seen[0]) is Person


def test_nested_lookup_error_carrying_the_record_is_reported_once() -> None:
    boom = LookupError("index offline")
    path = "competitions[0].opportunity.title"
    out = _report_lookup({"name": "A"}, [path], boom)
    assert [(e.path, e.cause) for e in out.errors] == [(path, boom)]


def test_no_warning_quotes_a_record_value() -> None:
    old = _OldIdent(id="1").model_copy(update={"id": 123456789})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for returned in (old, {"ident": old}):
            out = _object_step(
                OrgV3,
                _StrictHolder,
                lambda record, context=None, returned=returned: TransformResult(
                    returned, errors=[]
                ),
            ).to_common({"name": "A"})
            assert out.errors
            assert not any(isinstance(e.cause, UserWarning) for e in out.errors)


def test_invalid_model_input_reaches_the_step_unchanged() -> None:
    seen: list[Any] = []

    def step(record: Any, context: MigrationContext | None = None) -> Any:
        seen.append(record)
        return TransformResult({"full_name": "N"}, errors=[])

    invalid = Person(full_name="N").model_copy(update={"nickname": 5})
    out = _object_step(Person, Person, step).to_common(invalid)
    assert "nickname" in [e.path for e in out.errors]
    assert seen == [invalid]


def test_member_model_returned_for_a_root_model_is_checked() -> None:
    class Item(BaseModel):
        title: str

    class Boxed(RootModel[Item]):
        pass

    for title, paths in (("ok", []), (5, ["title"])):
        item = Item(title="ok").model_copy(update={"title": title})
        out = _object_step(
            OrgV3,
            Boxed,
            lambda record, context=None, item=item: TransformResult(item, errors=[]),
        ).to_common({"name": "A"})
        assert [e.path for e in out.errors] == paths


class _Defaults(_Wire):
    name: str
    kind: Literal["d"] = "d"
    status: str = Field("active", alias="statusCode")
    tags: list[str] = Field(default_factory=list)


class _DefaultsHolder(BaseModel):
    one: _Defaults
    many: list[_Defaults]
    keyed: dict[str, _Defaults]


def _set_fields(holder: Any) -> list[set[str]]:
    return [
        m.model_fields_set for m in (holder.one, *holder.many, *holder.keyed.values())
    ]


def test_unset_defaults_stay_unset_when_a_model_is_validated_again() -> None:
    seen: list[Any] = []

    def step(record: Any, context: MigrationContext | None = None) -> Any:
        seen.append(record)
        return TransformResult(record, errors=[])

    plain = _Defaults(name="A")
    given = _Defaults.model_validate({"name": "A", "statusCode": "active"})
    holder = _DefaultsHolder(one=plain, many=[given, plain], keyed={"k": plain})
    out = _object_step(_DefaultsHolder, _DefaultsHolder, step).to_common(holder)
    assert out.errors == []
    expected = [{"name"}, {"name", "status"}, {"name"}, {"name"}]
    assert _set_fields(seen[0]) == expected
    assert _set_fields(out.result) == expected
    assert _set_fields(holder) == expected


def test_unset_defaults_stay_unset_for_models_nested_in_a_returned_dict() -> None:
    model = _Defaults(name="A")
    out = _object_step(
        OrgV3,
        _DefaultsHolder,
        lambda record, context=None: TransformResult(
            {"one": model, "many": [model], "keyed": {"k": model}}, errors=[]
        ),
    ).to_common({"name": "A"})
    assert out.errors == []
    assert _set_fields(out.result) == [{"name"}] * 3


def test_failed_lookup_is_not_paired_with_an_error_for_another_key() -> None:
    boom = LookupError("index offline")
    other = UUID("00000000-0000-4000-8000-000000000009")
    out = _report_lookup(other, ["competitions[0].opportunity.title"], boom)
    assert [(e.path, e.source_value, e.cause) for e in out.errors] == [
        ("competitions[0].opportunity.title", other, None),
        ("opportunity.title", OPP_ID, boom),
    ]


def test_unset_none_is_left_out_of_models_in_a_tuple() -> None:
    class OldItem(BaseModel):
        name: str
        note: Optional[str] = None

    class NewItem(BaseModel):
        name: str
        note: str = "default"

    class OldBox(BaseModel):
        items: tuple[OldItem, ...]

    class NewBox(BaseModel):
        items: tuple[NewItem, ...]

    out = _object_step(
        OldBox, NewBox, lambda record, context=None: TransformResult(record, errors=[])
    ).to_common(OldBox(items=(OldItem(name="A"),)))
    assert out.errors == []
    assert out.result == NewBox(items=(NewItem(name="A"),))


def test_values_the_target_does_not_default_to_survive_a_dump() -> None:
    class Source(_Wire):
        kind: str = "standard"
        currency: str = "USD"
        same: str = "x"
        a: int = 1
        b: Optional[int] = None

    class Target(_Wire):
        kind: str
        currency: str = "EUR"
        same: str = "x"
        a: int = 1
        b: Optional[int] = None

        @model_validator(mode="after")
        def fill(self) -> Any:
            self.b = self.a + 1
            return self

    class Holder(BaseModel):
        item: Target

    def returned(value: Any) -> Any:
        return lambda record, context=None: TransformResult(value, errors=[])

    # Another class's defaults come through as set values, so none can be lost.
    expected = {"kind": "standard", "currency": "USD", "same": "x", "a": 1, "b": 2}
    out = _object_step(OrgV3, Target, returned(Source())).to_common({"name": "A"})
    assert out.errors == []
    assert out.result.model_dump(by_alias=True, exclude_unset=True) == expected
    nested = _object_step(OrgV3, Holder, returned({"item": Source()}))
    out = nested.to_common({"name": "A"})
    assert out.errors == []
    dumped = out.result.model_dump(by_alias=True, exclude_unset=True)
    assert dumped == {"item": expected}


def test_hand_built_migration_never_raises_with_a_source_plugin() -> None:
    def crash(record: Any, context: MigrationContext | None = None) -> Any:
        raise RuntimeError("secret")

    hand_built = Migration(
        schemas=MigrationSchemas(
            {
                "Organization": MigrationSchemaEntry(
                    source_schema=OrgV3,
                    common_schema=OrgV4,
                    to_common=crash,
                    from_common=crash,
                )
            }
        ),
        meta=MigrationMeta(
            name="hand-built", source_system="acme", migrates_from="0.3.0"
        ),
        from_version="0.3.0",
        to_version="0.4.0",
    )
    plugin: Any = Plugin(
        schemas=StubSchemas(_SourceEntry(_src_to_v3, _src_to_v3)),  # type: ignore[arg-type]
        routes=PluginRoutes(),
        meta=PluginMeta(name="acme", source_system="acme"),
        protocol_version="0.3.0",
    )
    out = with_migration(plugin, hand_built).Organization.to_common({"legal_name": "A"})
    assert isinstance(out.errors[-1].cause, RuntimeError)
    assert "secret" not in str(out.errors[-1])


def test_excluded_fields_are_kept_when_the_step_raises() -> None:
    class Hidden(BaseModel):
        name: str
        secret: str = Field(exclude=True)

    def crash(record: Any, context: MigrationContext | None = None) -> Any:
        raise RuntimeError("no")

    out = _object_step(Hidden, OrgV4, crash).to_common({"name": "A", "secret": "s"})
    assert out.result == {"name": "A", "secret": "s"}


def test_unknown_union_tag_is_not_quoted_in_the_message() -> None:
    class A(BaseModel):
        kind: Literal["a"]

    class B(BaseModel):
        kind: Literal["b"]

    class Tagged(BaseModel):
        item: Union[A, B] = Field(discriminator="kind")

    out = _object_step(
        Tagged, OrgV4, lambda record, context=None: TransformResult({"name": "A"}, [])
    ).to_common({"item": {"kind": "SSN 123"}})
    [error] = out.errors
    assert error.path == "item"
    assert "SSN" not in str(error)
    assert "'a', 'b'" in str(error)


def test_model_that_reads_by_field_name_only_stays_valid() -> None:
    class ByName(BaseModel):
        model_config = ConfigDict(validate_by_name=True, validate_by_alias=False)
        a_b: int = Field(alias="aB")

    out = _object_step(
        OrgV3, ByName, lambda record, context=None: TransformResult(ByName(a_b=1), [])
    ).to_common({"name": "A"})
    assert out.errors == []
    assert out.result == ByName(a_b=1)


def test_chain_keeps_a_value_only_the_first_version_defaults() -> None:
    class First(BaseModel):
        status: str = "active"

    class Second(BaseModel):
        status: str

    def step(source: Any, target: Any, versions: tuple[Any, Any]) -> Migration[Any]:
        def dump(record: Any, context: MigrationContext | None = None) -> Any:
            return TransformResult(record.model_dump(exclude_unset=True), errors=[])

        def same(record: Any, context: MigrationContext | None = None) -> Any:
            return TransformResult(record, errors=[])

        up = same if source is First else dump
        return define_migration(
            from_version=versions[0],
            to_version=versions[1],
            schemas={
                "Thing": MigrationObjectInput(
                    from_schema=source,
                    to_schema=target,
                    upgrade=up,
                    downgrade=same,
                )
            },
        )

    chain = chain_migrations(
        step(First, Second, ("0.3.0", "0.4.0")),
        step(Second, Second, ("0.4.0", "0.5.0")),
    )
    out = chain.schemas.Thing.to_common({})
    assert out.errors == []
    assert out.result == Second(status="active")


@pytest.mark.skipif(
    not hasattr(typing, "TypeAliasType"), reason="the type statement needs 3.12"
)
def test_type_statement_alias_adds_no_segment() -> None:
    class Item(BaseModel):
        title: str

    # What ``type Alias = Union[Item, int]`` creates.
    alias: Any = getattr(typing, "TypeAliasType")("Alias", Union[Item, int])

    class Holder(BaseModel):
        item: alias

    assert format_validation_path(("item", "Item", "title"), Holder) == "item.title"
    assert models_in(Holder) == (Holder, Item)


class _Parent(BaseModel):
    child: "_Child"


class _Child(BaseModel):
    name: str
    secret: str = Field(exclude=True)


def test_first_use_of_a_schema_with_a_forward_reference() -> None:
    child = _Child(name="A", secret="s")
    out = _object_step(
        OrgV3,
        _Parent,
        lambda record, context=None: TransformResult({"child": child}, []),
    ).to_common({"name": "A"})
    assert out.errors == []
    assert out.result == _Parent(child=child)


@pytest.mark.parametrize("error_type", ["bad_ssn", "value_error"])
def test_custom_error_text_stays_out_of_the_message(error_type: Any) -> None:
    class Checked(BaseModel):
        ssn: str

        @field_validator("ssn")
        @classmethod
        def check(cls, value: str) -> str:
            raise PydanticCustomError(error_type, "bad ssn {v}", {"v": value})

    out = _object_step(
        Checked, OrgV4, lambda record, context=None: TransformResult({"name": "A"}, [])
    ).to_common({"ssn": "123-45-6789"})
    [error] = out.errors
    assert error.path == "ssn"
    assert "123" not in str(error)
    assert error_type in str(error)
    assert "123-45-6789" in str(error.cause)


class _Share(BaseModel):
    """Test model with a non-idempotent validator that scales its input on every run."""

    share: float

    @field_validator("share")
    @classmethod
    def _from_percent(cls, value: float) -> float:
        return value / 100


def test_non_idempotent_validator_runs_once_on_a_returned_dict() -> None:
    def result(returned: Any) -> Any:
        out = _object_step(
            OrgV3, _Share, lambda record, context=None: TransformResult(returned, [])
        ).to_common({"name": "A"})
        assert out.errors == []
        return out.result.share

    assert result({"share": 50}) == 0.5
    # A returned model is always rebuilt, so its validator runs a second time.
    assert result(_Share(share=50)) == 0.005


def test_non_idempotent_validator_runs_once_on_a_dict_input() -> None:
    seen: list[float] = []

    def step(record: Any, context: MigrationContext | None = None) -> Any:
        seen.append(record.share)
        return TransformResult({"name": "A"}, errors=[])

    entry = _object_step(_Share, OrgV4, step)
    entry.to_common({"share": 50})
    entry.to_common(_Share(share=50))
    assert seen == [0.5, 0.005]


def test_unrelated_error_without_an_id_does_not_take_the_lookup_cause() -> None:
    boom = LookupError("index offline")
    report = _report_lookup
    out = report(None, ["status"], boom)
    assert [(e.path, e.cause) for e in out.errors] == [
        ("status", None),
        ("opportunity.title", boom),
    ]
    out = report(None, ["status", "opportunity"], boom)
    assert [(e.path, e.cause) for e in out.errors] == [
        ("status", None),
        ("opportunity", boom),
    ]


def test_field_read_by_alias_choices_is_named_by_its_wire_name() -> None:
    class Chosen(BaseModel):
        x: str = Field(
            validation_alias=AliasChoices("opp_x", "oppX"), serialization_alias="oppX"
        )

    assert format_validation_path(("opp_x",), Chosen) == "oppX"
    reported = TransformError("no x", code="migration.unresolved", path="oppX")
    out = _object_step(
        OrgV3, Chosen, lambda record, context=None: TransformResult({}, [reported])
    ).to_common({"name": "A"})
    assert out.errors == [reported]


class _OldSub(BaseModel):
    val: str = Field(validation_alias="valIn", serialization_alias="valOut")
    hidden: str = Field("h", exclude=True)


class _NewSub(BaseModel):
    val: str = Field(alias="valOut")


class _OpenTarget(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str
    sub: Optional[_NewSub] = None


@pytest.mark.parametrize("nest", [lambda sub: sub, lambda sub: [{"k": sub}]])
def test_older_model_in_a_returned_models_extras_becomes_its_wire_form(
    nest: Any,
) -> None:
    old = _OldSub.model_validate({"valIn": "hello"})
    data = {"name": "A", "extra": nest(old)}
    for returned in (data, _OpenTarget(**data)):
        out = _object_step(
            OrgV3,
            _OpenTarget,
            lambda record, context=None, r=returned: TransformResult(r, errors=[]),
        ).to_common({"name": "A"})
        assert out.errors == []
        assert out.result.model_extra == {"extra": nest({"valOut": "hello"})}


def test_older_model_in_a_returned_models_field_is_converted() -> None:
    old = _OldSub.model_validate({"valIn": "hello"})
    returned = _OpenTarget(name="A").model_copy(update={"sub": old})
    out = _object_step(
        OrgV3, _OpenTarget, lambda record, context=None: TransformResult(returned, [])
    ).to_common({"name": "A"})
    assert out.errors == []
    assert type(out.result.sub) is _NewSub
    assert out.result.sub.val == "hello"


def test_step_errors_of_the_wrong_type_are_reported() -> None:
    wrong: Any = [ValueError("secret")]
    out = _object_step(
        OrgV3, OrgV4, lambda record, context=None: TransformResult({"name": "A"}, wrong)
    ).to_common({"name": "A"})
    [error] = out.errors
    assert isinstance(error.cause, TypeError)
    assert "secret" not in str(error)


def test_plugin_transform_without_an_error_list_is_reported() -> None:
    missing: Any = None
    plugin: Any = Plugin(
        schemas=StubSchemas(
            _SourceEntry(
                lambda record: TransformResult({"name": "A"}, missing), _src_from_v3
            )
        ),
        routes=PluginRoutes(),
        meta=PluginMeta(name="acme", source_system="acme"),
        protocol_version="0.3.0",
    )
    out = with_migration(plugin, make_v3_v4()).Organization.to_common({})
    assert out.result == {}
    [error] = out.errors
    assert isinstance(error.cause, TypeError)


def test_subclass_inside_a_model_is_read_as_its_contract_model() -> None:
    class Inner(BaseModel):
        id: str

    class InnerPlus(Inner):
        crm: str

    class Outer(BaseModel):
        inner: Inner
        items: list[Inner]

    seen: list[Any] = []

    def step(record: Any, context: MigrationContext | None = None) -> Any:
        seen.append(record)
        return TransformResult(outer, errors=[])

    plus = InnerPlus(id="1", crm="q")
    outer = Outer(inner=plus, items=[plus])
    out = _object_step(Outer, Outer, step).to_common(outer)
    assert out.errors == []
    for record in (seen[0], out.result):
        assert [type(m) for m in (record.inner, *record.items)] == [Inner, Inner]


def test_added_resolver_does_not_take_an_error_without_a_path() -> None:
    @dataclass(frozen=True)
    class MoreResolvers(Resolvers):
        organization: Any = None

    boom = LookupError("index offline")

    def raising(key: str) -> Any:
        raise boom

    unrelated = TransformError("other", code="migration.unresolved")

    def step(record: Any, context: Any = None) -> Any:
        context.resolvers.organization("org-1")
        return TransformResult({"name": "A"}, errors=[unrelated])

    out = _org_step(step).schemas.Organization.to_common(
        {"name": "A"}, MigrationContext(resolvers=MoreResolvers(organization=raising))
    )
    assert [(e.source_value, e.cause) for e in out.errors] == [
        (None, None),
        ("org-1", boom),
    ]


def test_empty_plugin_result_with_a_warning_still_migrates() -> None:
    warning = TransformError("no usable name", path="legal_name")
    plugin: Any = Plugin(
        schemas=StubSchemas(
            _SourceEntry(lambda record: TransformResult({}, [warning]), _src_from_v3)
        ),
        routes=PluginRoutes(),
        meta=PluginMeta(name="acme", source_system="acme"),
        protocol_version="0.3.0",
    )

    class AllOptional(BaseModel):
        name: Optional[str] = None

    step = define_migration(
        from_version="0.3.0",
        to_version="0.4.0",
        schemas={
            "Organization": MigrationObjectInput(
                from_schema=AllOptional,
                to_schema=AllOptional,
                upgrade=identity,
                downgrade=identity,
            )
        },
    )
    out = with_migration(plugin, step).Organization.to_common({})
    assert out.result == AllOptional()
    assert out.errors == [warning]


class _Part(BaseModel):
    title: str


class _Whole(BaseModel):
    count: int = 0
    part: _Part
    parts: list[_Part] = Field(default_factory=list)
    rate: Decimal = 1  # type: ignore[assignment]


def _same(record: Any, context: Optional[MigrationContext] = None) -> Any:
    return TransformResult(record, errors=[])


def _changed_whole(how: str) -> _Whole:
    if how == "copy":
        return _Whole(part=_Part(title="t")).model_copy(
            update={"part": {"title": "t"}, "count": "5"}
        )
    if how == "construct":
        raw: Any = {"title": "t"}
        return _Whole.model_construct(part=raw, count="5")  # type: ignore[arg-type]
    whole = _Whole(part=_Part(title="t"), count=5)
    if how == "assign":
        whole.part = {"title": "t"}  # type: ignore[assignment]
    else:
        whole.parts.append({"title": "t"})  # type: ignore[arg-type]
    return whole


@pytest.mark.parametrize("how", ["copy", "construct", "assign", "append"])
@pytest.mark.parametrize("nested", [False, True])
def test_changed_model_is_converted_on_both_sides(how: str, nested: bool) -> None:
    class Box(BaseModel):
        whole: _Whole

    schema: Any = Box if nested else _Whole
    changed: Any = _changed_whole(how)
    if nested:
        changed = Box.model_construct(whole=changed)
    seen: list[Any] = []

    def step(record: Any, context: MigrationContext | None = None) -> Any:
        seen.append(record)
        return TransformResult(changed, errors=[])

    out = _object_step(schema, schema, step).to_common(changed)
    assert out.errors == []
    for record in (seen[0], out.result):
        whole = record.whole if nested else record
        assert whole.part == _Part(title="t")
        assert whole.count == 5
        # Items appended in place to an unset default list survive the rebuild.
        assert whole.parts == ([_Part(title="t")] if how == "append" else [])


def test_unconverted_default_stays_unset_on_a_rebuilt_model() -> None:
    whole = _Whole(part=_Part(title="t"))
    out = _object_step(_Whole, _Whole, _same).to_common(whole)
    assert out.errors == []
    assert out.result == whole
    assert out.result is not whole
    assert out.result.model_fields_set == {"part"}


def test_unset_defaults_changed_in_place_or_generated_keep_their_value() -> None:
    class Holder(BaseModel):
        id: UUID = Field(default_factory=uuid4)
        plain: list[str] = ["a"]
        cleared: list[str] = ["a"]
        cleared_factory: list[str] = Field(default_factory=lambda: ["a"])
        cleared_from_data: list[str] = Field(
            default_factory=lambda data: list(data["plain"])
        )
        lifted: list[str] = Field(["a"], validation_alias=AliasPath("wire", "lifted"))
        untouched: list[str] = ["a"]

    holder = Holder()
    holder.plain.append("b")
    holder.cleared.clear()
    holder.cleared_factory.clear()
    holder.cleared_from_data.clear()
    holder.lifted.append("b")
    out = _object_step(Holder, Holder, _same).to_common(holder)
    assert out.errors == []
    assert out.result == holder
    assert "untouched" not in out.result.model_fields_set


@pytest.mark.parametrize(
    ("given", "paths"),
    [({"when": "2025-01-01"}, []), ({"when": "never"}, ["when"]), ({}, ["when"])],
    ids=["coercible", "invalid", "omitted"],
)
def test_default_factory_that_raises_on_unvalidated_data(
    given: dict[str, Any], paths: list[str]
) -> None:
    class Dated(BaseModel):
        when: datetime
        years: list[int] = Field(default_factory=lambda data: [data["when"].year])

    record = Dated.model_construct(_fields_set=set(given), years=[], **given)
    seen: list[Any] = []

    def step(value: Any, context: MigrationContext | None = None) -> Any:
        seen.append(value)
        return TransformResult(record, errors=[])

    out = _object_step(Dated, Dated, step).to_common(record)
    assert [e.path for e in out.errors] == paths
    if paths:
        assert out.result == {**given, "years": []}
    else:
        expected = Dated(when=datetime(2025, 1, 1), years=[])
        assert seen == [expected]
        assert out.result == expected


def test_subclass_default_survives_being_read_as_its_contract_model() -> None:
    class Base(BaseModel):
        kind: str = "base"

    class Sub(Base):
        kind: str = "sub"

    out = _object_step(Base, Base, _same).to_common(Sub())
    assert out.errors == []
    assert type(out.result) is Base
    assert out.result.kind == "sub"


def test_rebuilt_model_keeps_its_union_member() -> None:
    class First(BaseModel):
        title: str

    class Second(BaseModel):
        title: str

    class Holder(BaseModel):
        item: Union[First, Second]
        anything: Any = None

    held = Holder(item=Second(title="t"), anything=Second(title="u"))
    out = _object_step(Holder, Holder, _same).to_common(held)
    assert out.errors == []
    assert isinstance(out.result.item, Second)
    assert isinstance(out.result.anything, Second)


def test_models_in_a_set_are_checked_and_converted() -> None:
    class Tag(BaseModel, frozen=True):
        size: int

    class OldTag(BaseModel, frozen=True):
        size: int

    class Tagged(BaseModel):
        tags: set[Tag]

    def result(*tags: Any) -> Any:
        return _object_step(
            Tagged,
            Tagged,
            lambda record, context=None: TransformResult({"tags": set(tags)}, []),
        ).to_common({"tags": []})

    assert result(OldTag(size=1)).result == Tagged(tags={Tag(size=1)})
    bad = Tag(size=1).model_copy(update={"size": "many"})
    [error] = result(bad).errors
    assert error.path is not None and error.path.endswith("size")


@pytest.mark.parametrize("loops", [False, True])
def test_too_deeply_nested_record_is_reported(loops: bool) -> None:
    record: dict[str, Any] = {"name": "A"}
    if loops:
        record["custom"] = record
    else:
        for _ in range(2000):
            record = {"name": "A", "custom": record}
    out = _object_step(OrgV3, OrgV4, _same).to_common(record)
    assert out.result is record
    assert out.errors != []
    assert all(isinstance(e.cause, RecursionError) for e in out.errors)


class _X(BaseModel):
    x: int


class _Y(BaseModel):
    y: int = Field(alias="Y")
    deep: Union[int, _X] = 0


class _KindA(BaseModel):
    kind: Literal["a"]
    value: int


class _KindB(BaseModel):
    kind: Literal["b"]


_Kinds = Annotated[Union[_KindA, _KindB], Field(discriminator="kind")]


class _Dict(TypedDict):
    either: NotRequired[Union[int, _X]]
    named: Annotated[int, Field(alias="wireName")]


@dataclass
class _Data:
    either: Union[int, _X]


class _Tuple(NamedTuple):
    first: _X
    either: Union[int, _Y]


def _checked(value: Any) -> Any:
    return value


class _Shapes(BaseModel):
    pair: tuple[_X, _Y] = Field(default=None)
    pair_union: tuple[_X, Union[_X, _Y]] = Field(default=None)
    many: tuple[Union[_X, _Y], ...] = Field(default=None)
    nested_union: Union[_Kinds, None, str] = None
    tagged: Annotated[
        Union[Annotated[_X, Tag("ex")], Annotated[_Y, Tag("why")]],
        Discriminator(lambda value: "why"),
    ] = Field(default=None)
    wrapped: Union[int, Annotated[_Y, AfterValidator(_checked)]] = 0
    typed_dict: _Dict = Field(default=None)
    data: _Data = Field(default=None)
    named_tuple: _Tuple = Field(default=None)


@pytest.mark.parametrize(
    ("field", "value", "paths"),
    [
        ("pair", [{"x": 1}, {}], {"pair[1].Y"}),
        ("pair_union", [{"x": 1}, {}], {"pair_union[1].x", "pair_union[1].Y"}),
        ("many", [{}], {"many[0].x", "many[0].Y"}),
        ("nested_union", {"kind": "a"}, {"nested_union.value", "nested_union"}),
        ("tagged", {"Y": 1, "deep": {}}, {"tagged.deep", "tagged.deep.x"}),
        ("wrapped", {}, {"wrapped", "wrapped.Y"}),
        (
            "typed_dict",
            {"either": {}},
            {"typed_dict.either", "typed_dict.either.x", "typed_dict.wireName"},
        ),
        ("data", {"either": {}}, {"data.either", "data.either.x"}),
        (
            "named_tuple",
            [{}, {}],
            {"named_tuple[0].x", "named_tuple[1]", "named_tuple[1].Y"},
        ),
    ],
)
def test_paths_name_only_fields_in_every_container(
    field: str, value: Any, paths: set[str]
) -> None:
    out = _object_step(
        _Shapes,
        _Shapes,
        lambda record, context=None: TransformResult({field: value}, []),
    ).to_common({})
    assert {e.path for e in out.errors} == paths


def test_models_in_a_typed_dict_or_dataclass_are_accepted() -> None:
    class Entry(TypedDict):
        item: _X

    class Holder(BaseModel):
        entry: Entry
        data: _Data

    record = Holder(entry={"item": _X(x=1)}, data=_Data(either=_X(x=1)))
    out = _object_step(Holder, Holder, _same).to_common(record)
    assert out.errors == []
    assert out.result == record


@pytest.mark.parametrize(
    "wrong", [Resolvers, {"opportunity": resolver_ok}, resolver_ok], ids=repr
)
def test_resolvers_of_the_wrong_type_raise_at_once(wrong: Any) -> None:
    with pytest.raises(TypeError, match="resolvers must be a Resolvers instance"):
        MigrationContext(resolvers=wrong)


def test_resolvers_subclass_can_compute_a_resolver() -> None:
    @dataclass(frozen=True)
    class Computed(Resolvers):
        extra: Any = field(init=False, default=resolver_ok)

    out = _org_step(_same).schemas.Organization.to_common(
        {"name": "A"}, MigrationContext(resolvers=Computed())
    )
    assert out.errors == []


class _LiftedFromModel(BaseModel):
    early: str = Field(validation_alias=AliasPath("part", "early"))
    part: _Part
    title: str = Field(validation_alias=AliasPath("part", "title"))
    late: str = Field("none", validation_alias=AliasPath("part", "late"))


class _LiftedFromDict(BaseModel):
    part: dict[str, str]
    title: str = Field(validation_alias=AliasPath("part", "title"))
    late: str = Field("none", validation_alias=AliasPath("part", "late"))


class _LiftedFromList(BaseModel):
    names: list[str]
    first: str = Field(validation_alias=AliasPath("names", 0))


@pytest.mark.parametrize(
    ("model", "wire"),
    [
        (_LiftedFromModel, {"part": {"title": "t", "early": "e"}}),
        (_LiftedFromDict, {"part": {"title": "t"}}),
        (_LiftedFromList, {"names": ["a", "b"]}),
    ],
)
def test_field_read_from_inside_another_field(model: Any, wire: Any) -> None:
    class Outer(BaseModel):
        held: Any
        inner: model

    record = model.model_validate(wire)
    for schema, value in (
        (model, record),
        (Outer, Outer.model_construct(held=1, inner=record).model_copy()),
        (Outer, {"held": 1, "inner": record}),
    ):
        out = _object_step(schema, schema, _same).to_common(value)
        assert out.errors == []
        assert (out.result if schema is model else out.result.inner) == record


def test_field_read_from_inside_another_does_not_change_the_input() -> None:
    record = _LiftedFromDict.model_validate({"part": {"title": "t"}})
    record.title = "changed"
    out = _object_step(_LiftedFromDict, _LiftedFromDict, _same).to_common(record)
    assert out.errors == []
    assert record.part == {"title": "t"}
    assert record.title == "changed"
    # title reads from inside part, so part's value takes precedence.
    assert out.result == _LiftedFromDict.model_validate({"part": {"title": "t"}})


@pytest.mark.parametrize("how", ["copy", "assign"])
def test_optional_field_cleared_on_a_model_is_left_off_the_wire(how: str) -> None:
    class Cleared(NonNullOptionals):
        name: str
        source: Optional[str] = None

    record = Cleared(name="A", source="s")
    if how == "copy":
        record = record.model_copy(update={"source": None})
    else:
        record.source = None
    out = _object_step(Cleared, Cleared, _same).to_common(record)
    assert out.errors == []
    assert isinstance(out.result, Cleared)
    assert out.result.model_dump(by_alias=True, exclude_unset=True) == {"name": "A"}


@pytest.mark.parametrize("make", [iter, lambda items: (i for i in items), reversed])
@pytest.mark.parametrize("changed_model", [False, True])
def test_items_from_an_iterator_are_not_lost(make: Any, changed_model: bool) -> None:
    class Forms(BaseModel):
        lead: _Part
        forms: list[_Part]

    part = _Part(title="t")

    def record(last: Any) -> Any:
        if changed_model:
            return Forms(lead=part, forms=[]).model_copy(update={"forms": make([last])})
        return {"lead": part, "forms": make([last])}

    expected = Forms(lead=part, forms=[part])
    seen: list[Any] = []

    def step(given: Any, context: MigrationContext | None = None) -> Any:
        seen.append(given)
        return TransformResult(record(part), errors=[])

    out = _object_step(Forms, Forms, step).to_common(record(part))
    assert out.errors == []
    assert seen == [expected]
    assert out.result == expected

    failed = _object_step(
        Forms, Forms, lambda given, context=None: TransformResult(record({}), [])
    ).to_common(expected)
    assert [e.path for e in failed.errors] == ["forms[0].title"]
    assert failed.result == {"lead": {"title": "t"}, "forms": [{}]}


def _opportunity(**changes: Any) -> OpportunityBase[Any]:
    now = "2025-01-01T00:00:00Z"
    return OpportunityBase.model_validate(
        {
            "id": str(uuid4()),
            "title": "T",
            "description": "D",
            "status": {"value": "open"},
            "createdAt": now,
            "lastModifiedAt": now,
            **changes,
        }
    )


@pytest.mark.parametrize("custom", [False, True])
def test_value_set_on_a_model_is_normalized_like_a_dict(custom: bool) -> None:
    fields = {"a": {"name": "a", "fieldType": "string", "value": "v"}}
    record = _opportunity(**({"customFields": fields} if custom else {}))
    local = datetime(2025, 1, 1, 5, tzinfo=timezone(timedelta(hours=2)))
    changed = record.model_copy(update={"last_modified_at": local})
    out = _object_step(OpportunityBase, OpportunityBase, _same).to_common(changed)
    assert out.errors == []
    assert isinstance(out.result, OpportunityBase)
    assert out.result.last_modified_at.isoformat() == "2025-01-01T03:00:00+00:00"


def test_model_with_a_generic_field_is_rebuilt_equal() -> None:
    fields = {"a": {"name": "a", "fieldType": "string", "value": "v"}}
    record = _opportunity(customFields=fields)
    assert CustomField in models_in(OpportunityBase)
    out = _object_step(OpportunityBase, OpportunityBase, _same).to_common(record)
    assert out.errors == []
    assert out.result == record
    assert isinstance(out.result, OpportunityBase)
    assert out.result.model_fields_set == record.model_fields_set


def test_number_set_on_a_model_is_rounded() -> None:
    class Money(BaseModel):
        amount: Decimal
        note: float = 0

        @field_validator("amount")
        @classmethod
        def _cents(cls, value: Decimal) -> Decimal:
            return value.quantize(Decimal("0.01"))

    changed = Money(amount=Decimal(1)).model_copy(
        update={"amount": Decimal(5), "note": float("nan")}
    )
    out = _object_step(Money, Money, _same).to_common(changed)
    assert out.result is not None
    assert str(out.result.amount) == "5.00"


class _Coded(BaseModel):
    code: str = Field(validation_alias="readCode", serialization_alias="writeCode")


_Bound = TypeVar("_Bound", bound=_Coded)
_ByName = TypeVar("_ByName", bound="_Coded")
_Either = TypeVar("_Either", int, _Coded)
_Default = TypeVarWithDefault("_Default", default=Union[int, _Coded])


class _Generic(BaseModel, Generic[_Bound, _ByName, _Either, _Default]):
    bound: Optional[_Bound] = None
    by_name: Optional[_ByName] = None
    either: Optional[_Either] = None
    default: Optional[_Default] = None


@pytest.mark.parametrize("name", ["bound", "by_name", "either", "default"])
def test_generic_field_without_parameters_is_walked(name: str) -> None:
    schema: Any = _Generic
    record = schema.model_validate({name: {"readCode": "c"}})
    out = _object_step(schema, schema, _same).to_common(record)
    assert out.errors == []
    assert out.result == record

    bad = _object_step(schema, schema, _same).to_common({name: {}})
    assert {e.path for e in bad.errors} <= {name, f"{name}.writeCode"}
    assert f"{name}.writeCode" in {e.path for e in bad.errors}


def test_models_in_a_deque_are_checked_and_converted() -> None:
    class Old(BaseModel):
        title: str

    class Queue(BaseModel):
        parts: deque[_Part]

    schema: Any = Queue
    part = _Part(title="t")

    def returning(*items: Any) -> TransformResult[Any]:
        record = {"parts": deque(items, maxlen=3)}
        return _object_step(
            schema, schema, lambda given, context=None: TransformResult(record, [])
        ).to_common(Queue(parts=deque()))

    invalid = returning(part, part.model_copy(update={"title": 5}))
    assert [e.path for e in invalid.errors] == ["parts[1].title"]

    for valid in (returning(part), returning(Old(title="t"))):
        assert valid.errors == []
        assert valid.result == Queue(parts=deque([part]))
        assert valid.result.parts.maxlen == 3

    items = returning((item for item in [1]), part)
    assert [e.path for e in items.errors] == ["parts[0]"]
    assert items.result == {"parts": deque([[1], {"title": "t"}])}

    whole = Queue(parts=deque([part], maxlen=3))
    rebuilt = _object_step(schema, schema, _same).to_common(whole).result
    assert rebuilt == whole
    assert rebuilt.parts.maxlen == 3


@pytest.mark.parametrize(
    ("segments", "path"),
    [
        (("identifiers", "org:us:ein", "allIds"), 'identifiers["org:us:ein"].allIds'),
        (("forms", 0, "title"), "forms[0].title"),
        (("a:b", "c"), '["a:b"].c'),
        (("$schema",), "$schema"),
        ((), ""),
    ],
)
def test_format_path(segments: tuple[str | int, ...], path: str) -> None:
    assert format_path(segments) == path


@pytest.mark.parametrize("key", ["formA", "SF-424"])
def test_loss_reported_with_format_path_is_listed_once(key: str) -> None:
    class Forms(BaseModel):
        forms: dict[str, _Part]

    reported = TransformError(
        "no title",
        code="migration.unresolved",
        path=format_path(["forms", key, "title"]),
    )
    out = _object_step(
        OrgV3,
        Forms,
        lambda record, context=None: TransformResult({"forms": {key: {}}}, [reported]),
    ).to_common({"name": "A"})
    assert out.errors == [reported]


def test_model_set_on_a_model_is_normalized_by_its_field() -> None:
    class Holder(BaseModel):
        part: _Part
        parts: list[_Part] = []

        @field_validator("part")
        @classmethod
        def _upper(cls, value: _Part) -> _Part:
            return _Part(title=value.title.upper())

        @field_validator("parts")
        @classmethod
        def _all_upper(cls, value: list[_Part]) -> list[_Part]:
            return [_Part(title=part.title.upper()) for part in value]

    step = _object_step(Holder, Holder, _same)
    built = Holder(part=_Part(title="a"), parts=[_Part(title="b")])
    assert step.to_common(built).result == built
    for update in ({"part": _Part(title="a")}, {"parts": [_Part(title="b")]}):
        out = step.to_common(built.model_copy(update=update))
        assert out.errors == []
        assert out.result == built


@pytest.mark.skipif(
    sys.version_info < (3, 14), reason="annotations are evaluated when read on 3.14"
)
def test_ignored_annotation_that_does_not_resolve() -> None:
    # Compiled apart from this file, whose __future__ import turns them into strings.
    source = """
class Registered(BaseModel):
    name: str
    registry: ClassVar[ImportedOnlyForTypeChecking] = None
"""
    names: dict[str, Any] = {"BaseModel": BaseModel, "ClassVar": typing.ClassVar}
    exec(compile(source, "<test>", "exec", dont_inherit=True), names)
    Registered = names["Registered"]

    step = _object_step(Registered, Registered, _same)
    assert step.to_common({"name": "A"}).result == Registered(name="A")
    assert step.to_common(Registered(name="A")).errors == []
    assert [e.path for e in step.to_common({"name": 1}).errors] == ["name"]


def test_each_nested_model_is_checked_a_fixed_number_of_times() -> None:
    checked: list[str] = []

    class Leaf(BaseModel):
        name: str

        @field_validator("name")
        @classmethod
        def _count(cls, value: str) -> str:
            checked.append(value)
            return value

    class Node(BaseModel):
        leaf: Leaf
        when: Optional[datetime] = None
        child: Optional[Node] = None

    Node.model_rebuild(_types_namespace={"Node": Node, "Leaf": Leaf})
    depth = 20
    record = Node(leaf=Leaf(name="deepest")).model_copy(update={"when": "2025-01-01"})
    for level in range(depth):
        record = Node(leaf=Leaf(name=str(level)), child=record)
    checked.clear()
    out = _object_step(Node, Node, _same).to_common(record)
    assert out.errors == []
    # Each nested model validates once on input and once on output, regardless of depth.
    names = ["deepest", *map(str, range(depth))]
    assert sorted(checked) == sorted(names * 2)


@pytest.mark.parametrize("mode", ["after", "wrap", "revalidated"])
def test_top_level_model_validator_runs_once_per_validation(mode: str) -> None:
    checked: list[str] = []

    class After(BaseModel):
        name: str

        @model_validator(mode="after")
        def _count(self) -> Any:
            checked.append(self.name)
            return self

    class Wrap(BaseModel):
        name: str

        @model_validator(mode="wrap")
        @classmethod
        def _count(cls, data: Any, handler: Any) -> Any:
            checked.append("A")
            return handler(data)

    class Revalidated(BaseModel):
        model_config = ConfigDict(revalidate_instances="always")
        name: str

        @field_validator("name")
        @classmethod
        def _count(cls, value: str) -> str:
            checked.append(value)
            return value

    schemas: dict[str, Any] = {
        "after": After,
        "wrap": Wrap,
        "revalidated": Revalidated,
    }
    schema = schemas[mode]
    record = schema(name="A")
    checked.clear()
    out = _object_step(schema, schema, _same).to_common(record)
    assert out.errors == []
    assert out.result == record
    # Once on input and once on output.
    assert checked == ["A", "A"]


def test_failing_dict_without_models_is_validated_once() -> None:
    checked: list[str] = []

    class Checked(BaseModel):
        name: str
        size: int

        @field_validator("name")
        @classmethod
        def _count(cls, value: str) -> str:
            checked.append(value)
            return value

    returned = {"name": "output", "size": "many"}
    out = _object_step(
        Checked, Checked, lambda record, context=None: TransformResult(returned, [])
    ).to_common({"name": "input", "size": "many"})
    # Output validation error at "size" is deduplicated against the input error.
    assert [e.path for e in out.errors] == ["size"]
    assert checked == ["input", "output"]


@pytest.mark.parametrize("path", [["name"], ("name",), b"name", 0])
@pytest.mark.parametrize("result", [{}, {"name": "A"}])
def test_error_path_that_is_not_a_string_is_reported(path: Any, result: Any) -> None:
    reported = TransformError("no name", code="migration.unresolved", path=path)
    out = _org_step(
        lambda record, context=None: TransformResult(result, [reported])
    ).schemas.Organization.to_common({"name": "A"})
    [error] = out.errors
    assert isinstance(error.cause, TypeError)
    assert str(error.cause) == (
        f"reported an error whose path is {type(path).__name__}, not a string; "
        "format_path builds one"
    )
    assert out.result == {"name": "A"}


class _RaisingZone(tzinfo):
    def utcoffset(self, dt: Any) -> Any:
        raise ValueError("ssn 123-45-6789")


class _RaisingIterable:
    def __iter__(self) -> Any:
        yield 1
        raise ValueError("ssn 123-45-6789")


class _RaisingMapping(Mapping[str, Any]):
    def __getitem__(self, key: str) -> Any:
        raise ValueError("ssn 123-45-6789")

    def __iter__(self) -> Any:
        raise ValueError("ssn 123-45-6789")

    def __len__(self) -> int:
        return 1


class _RaisingAttribute:
    @property
    def name(self) -> str:
        raise ValueError("ssn 123-45-6789")


@pytest.mark.parametrize(
    ("tp", "value", "error_type"),
    [
        (
            AwareDatetime,
            datetime(2025, 1, 1, tzinfo=_RaisingZone()),
            "datetime_object_invalid",
        ),
        (list[int], _RaisingIterable(), "iteration_error"),
        (dict[str, int], _RaisingMapping(), "mapping_type"),
        (
            create_model(
                "Named", __config__=ConfigDict(from_attributes=True), name=(str, ...)
            ),
            _RaisingAttribute(),
            "get_attribute_error",
        ),
    ],
)
def test_message_leaves_out_an_exception_pydantic_quotes(
    tp: Any, value: Any, error_type: str
) -> None:
    record_model = create_model(
        "Record", __config__=ConfigDict(from_attributes=True), value=(tp, ...)
    )
    out = _object_step(
        record_model,
        OrgV4,
        lambda record, context=None: TransformResult({"name": "A"}, []),
    ).to_common({"value": value})
    [error] = out.errors
    assert "123" not in str(error)
    assert error_type in str(error)
    assert "123-45-6789" in str(error.cause)

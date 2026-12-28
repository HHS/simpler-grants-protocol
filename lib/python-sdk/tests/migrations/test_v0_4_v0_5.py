"""Tests for the ``0.4.0`` to ``0.5.0`` migration step (``v0_4_to_v0_5``) and the
worked ``0.3.0`` to ``0.5.0`` chain example.

Covers the step's metadata; the ``Competition`` upgrade (opportunity reference
through the resolver, nested form ``name`` to ``title``) and downgrade; the
``Organization`` identity upgrade and the downgrade's reported losses; round
trips; pass-through of custom fields and out-of-contract properties; collision
and non-mutation guarantees; the module's public surface; and
``chain_migrations(v0_3_to_v0_4, v0_4_to_v0_5)``.
"""

import copy
import json
from typing import Any, Optional
from uuid import UUID

import pytest
from pydantic import BaseModel

import common_grants_sdk.migrations.v0_4_v0_5 as v0_4_v0_5_module
from common_grants_sdk.migrations import (
    Migration,
    MigrationContext,
    Resolvers,
    chain_migrations,
)
from common_grants_sdk.migrations.v0_3_v0_4 import v0_3_to_v0_4
from common_grants_sdk.migrations.v0_3_v0_4.schemas import (
    OrganizationV03,
    OrganizationV04,
)
from common_grants_sdk.migrations.v0_4_v0_5 import v0_4_to_v0_5
from common_grants_sdk.migrations.v0_4_v0_5.schemas import (
    CompetitionV04,
    CompetitionV05,
    OrganizationV05,
)
from common_grants_sdk.schemas.pydantic.models.references import OppRef

from ._openapi_examples import load_example, without

# ############################################################################
# Fixtures
# ############################################################################

V04_COMPETITION = load_example("0.4.0", "CompetitionBase")
V05_COMPETITION = load_example("0.5.0", "CompetitionBase")
V04_ORG_EXAMPLE = load_example("0.4.0", "OrganizationBase")
V05_ORG_EXAMPLE = load_example("0.5.0", "OrganizationBase")

OPP_ID = V04_COMPETITION["opportunityId"]
OPP_TITLE = V05_COMPETITION["opportunity"]["title"]
FORM_KEYS = list(V04_COMPETITION["forms"]["forms"])

OPP_IDENTIFIERS = {"opp:us:fon": {"id": "HHS-2025-001"}}

CUSTOM_FIELDS = {
    "legacyId": {
        "name": "legacyId",
        "fieldType": "integer",
        "value": 12345,
        "description": "An ID from a legacy system",
    }
}

# A 0.5.0 organization with none of the fields 0.5.0 added.
V05_ORGANIZATION_BARE = without(
    without(without(V05_ORG_EXAMPLE, "status"), "aliases"), "relationships"
)


def resolver_with(title: str = OPP_TITLE, identifiers: Any = None) -> Any:
    calls: list[Any] = []

    def resolve(opp_id: UUID) -> OppRef:
        calls.append(opp_id)
        ref: dict[str, Any] = {"id": opp_id, "title": title}
        if identifiers is not None:
            ref["identifiers"] = identifiers
        return OppRef.model_validate(ref)

    resolve.calls = calls  # type: ignore[attr-defined]
    return resolve


def context(resolver: Any = None) -> MigrationContext:
    return MigrationContext(resolvers=Resolvers(opportunity=resolver))


CTX = context(resolver_with())


def as_json(value: Any) -> Any:
    """A value's JSON form, so parsed ``UUID`` and datetimes compare as strings."""
    if isinstance(value, BaseModel):
        value = value.model_dump(by_alias=True, exclude_unset=True, mode="json")
    return json.loads(json.dumps(value, default=str))


def codes_and_paths(errors: list[Any]) -> list[tuple[Any, Any]]:
    return [(e.code, e.path) for e in errors]


def comp_up(record: Any, ctx: Optional[MigrationContext] = None) -> Any:
    return v0_4_to_v0_5.schemas.Competition.to_common(record, ctx)


def comp_down(record: Any, ctx: Optional[MigrationContext] = None) -> Any:
    return v0_4_to_v0_5.schemas.Competition.from_common(record, ctx)


def org_up(record: Any) -> Any:
    return v0_4_to_v0_5.schemas.Organization.to_common(record)


def org_down(record: Any) -> Any:
    return v0_4_to_v0_5.schemas.Organization.from_common(record)


# ############################################################################
# Metadata
# ############################################################################


class TestMetadata:
    def test_is_a_migration_between_0_4_and_0_5(self) -> None:
        assert isinstance(v0_4_to_v0_5, Migration)
        assert v0_4_to_v0_5.from_version == "0.4.0"
        assert v0_4_to_v0_5.to_version == "0.5.0"
        assert v0_4_to_v0_5.protocol_version == "0.5.0"
        assert v0_4_to_v0_5.meta.migrates_from == "0.4.0"

    def test_declares_competition_and_organization(self) -> None:
        assert set(v0_4_to_v0_5.schemas.keys()) == {"Competition", "Organization"}
        competition = v0_4_to_v0_5.schemas.Competition
        assert competition.source_schema is CompetitionV04
        assert competition.common_schema is CompetitionV05
        organization = v0_4_to_v0_5.schemas.Organization
        assert organization.source_schema is OrganizationV04
        assert organization.common_schema is OrganizationV05

    @pytest.mark.parametrize("name", ["Opportunity", "Form", "Award"])
    def test_undeclared_slot_raises_attribute_error(self, name: str) -> None:
        with pytest.raises(AttributeError):
            getattr(v0_4_to_v0_5.schemas, name)


# ############################################################################
# Competition upgrade
# ############################################################################


class TestCompetitionUpgrade:
    def test_resolves_the_opportunity_reference(self) -> None:
        resolver = resolver_with()
        out = comp_up(V04_COMPETITION, context(resolver))
        assert out.errors == []
        assert isinstance(out.result, CompetitionV05)
        assert str(out.result.opportunity.id) == OPP_ID
        assert out.result.opportunity.title == OPP_TITLE
        assert out.result.opportunity.identifiers is None
        dumped = as_json(out.result)
        assert "opportunityId" not in dumped
        assert "opportunity_id" not in dumped
        assert [str(c) for c in resolver.calls] == [OPP_ID]

    def test_matches_the_published_0_5_example(self) -> None:
        out = comp_up(V04_COMPETITION, CTX)
        assert out.errors == []
        assert out.result == CompetitionV05.model_validate(V05_COMPETITION)

    def test_carries_resolved_identifiers(self) -> None:
        out = comp_up(
            V04_COMPETITION, context(resolver_with(identifiers=OPP_IDENTIFIERS))
        )
        assert out.errors == []
        assert as_json(out.result)["opportunity"] == {
            "id": OPP_ID,
            "title": OPP_TITLE,
            "identifiers": OPP_IDENTIFIERS,
        }

    def test_accepts_a_mapping_from_the_resolver(self) -> None:
        ctx = context(lambda opp_id: {"title": "From a mapping"})
        out = comp_up(V04_COMPETITION, ctx)
        assert out.errors == []
        assert out.result.opportunity.title == "From a mapping"

    def test_renames_each_form_name_to_title(self) -> None:
        out = comp_up(V04_COMPETITION, CTX)
        forms = as_json(out.result)["forms"]["forms"]
        assert list(forms) == FORM_KEYS
        for key in FORM_KEYS:
            source = V04_COMPETITION["forms"]["forms"][key]
            assert forms[key]["title"] == source["name"]
            assert "name" not in forms[key]
            for kept in ("id", "description", "jsonSchema", "uiSchema"):
                assert forms[key][kept] == source[kept]
        assert (
            as_json(out.result)["forms"]["validation"]
            == V04_COMPETITION["forms"]["validation"]
        )

    def test_accepts_a_parsed_model(self) -> None:
        out = comp_up(CompetitionV04.model_validate(V04_COMPETITION), CTX)
        assert out.errors == []
        assert out.result == CompetitionV05.model_validate(V05_COMPETITION)

    def test_without_a_resolver_reports_unresolved(self) -> None:
        for ctx in (None, MigrationContext(), context(None)):
            out = comp_up(V04_COMPETITION, ctx)
            assert isinstance(out.result, dict)
            assert out.result["opportunity"] == {"id": UUID(OPP_ID)}
            assert codes_and_paths(out.errors) == [
                ("migration.unresolved", "opportunity.title")
            ]
            assert out.errors[0].cause is None
            # The forms still upgrade.
            for key in FORM_KEYS:
                form = out.result["forms"]["forms"][key]
                assert "title" in form and "name" not in form

    def test_resolver_returning_none_reports_unresolved(self) -> None:
        out = comp_up(V04_COMPETITION, context(lambda opp_id: None))
        assert out.result["opportunity"] == {"id": UUID(OPP_ID)}
        assert codes_and_paths(out.errors) == [
            ("migration.unresolved", "opportunity.title")
        ]
        assert out.errors[0].cause is None
        assert str(out.errors[0].source_value) == OPP_ID

    def test_raising_resolver_reports_unresolved_with_cause(self) -> None:
        boom = RuntimeError("lookup failed")

        def resolve(opp_id: UUID) -> OppRef:
            raise boom

        out = comp_up(V04_COMPETITION, context(resolve))
        assert out.result["opportunity"] == {"id": UUID(OPP_ID)}
        assert codes_and_paths(out.errors) == [
            ("migration.unresolved", "opportunity.title")
        ]
        assert out.errors[0].cause is boom

    def test_reports_an_overwritten_out_of_contract_opportunity(self) -> None:
        stray = {"id": "x", "title": "stray"}
        out = comp_up({**V04_COMPETITION, "opportunity": stray}, CTX)
        assert codes_and_paths(out.errors) == [("migration.dropped", "opportunity")]
        assert out.errors[0].source_value == stray
        assert out.result.opportunity.title == OPP_TITLE

    def test_reports_an_overwritten_out_of_contract_form_title(self) -> None:
        record = copy.deepcopy(V04_COMPETITION)
        record["forms"]["forms"]["formA"]["title"] = "stray"
        record["forms"]["forms"]["a:b"] = {
            **V04_COMPETITION["forms"]["forms"]["formB"],
            "title": "stray too",
        }
        out = comp_up(record, CTX)
        assert codes_and_paths(out.errors) == [
            ("migration.dropped", "forms.forms.formA.title"),
            ("migration.dropped", 'forms.forms["a:b"].title'),
        ]
        assert [e.source_value for e in out.errors] == ["stray", "stray too"]
        forms = as_json(out.result)["forms"]["forms"]
        assert forms["formA"]["title"] == "Form A"
        assert forms["a:b"]["title"] == "Form A"

    def test_partial_dict_coerces_the_id_for_a_uuid_keyed_resolver(self) -> None:
        by_id = {UUID(OPP_ID): OppRef.model_validate({"id": OPP_ID, "title": "T"})}
        out = comp_up(without(V04_COMPETITION, "title"), context(by_id.get))
        assert isinstance(out.result, dict)
        assert out.result["opportunity"] == {"id": UUID(OPP_ID), "title": "T"}
        assert "migration.unresolved" not in [e.code for e in out.errors]
        assert [e.path for e in out.errors] == ["title"]

    @pytest.mark.parametrize("bad_id", ["../../admin", {"evil": 1}])
    def test_malformed_id_never_reaches_the_resolver(self, bad_id: Any) -> None:
        calls: list[Any] = []

        def resolve(opp_id: UUID) -> OppRef:
            calls.append(opp_id)
            raise AssertionError("resolver called")

        out = comp_up({**V04_COMPETITION, "opportunityId": bad_id}, context(resolve))
        assert calls == []
        assert out.result["opportunity"] == {"id": bad_id}
        unresolved = [e for e in out.errors if e.code == "migration.unresolved"]
        assert [e.path for e in unresolved] == ["opportunity.title"]
        assert unresolved[0].source_value == bad_id
        assert repr(bad_id) not in str(unresolved[0])

    def test_unresolved_message_keeps_opportunity_id_out_of_message_text(self) -> None:
        out = comp_up(V04_COMPETITION, context(lambda opp_id: None))
        assert codes_and_paths(out.errors) == [
            ("migration.unresolved", "opportunity.title")
        ]
        assert OPP_ID not in str(out.errors[0])
        assert str(out.errors[0].source_value) == OPP_ID

    def test_non_string_form_key_is_reported_not_raised(self) -> None:
        record = copy.deepcopy(V04_COMPETITION)
        record["forms"]["forms"][None] = {
            **V04_COMPETITION["forms"]["forms"]["formA"],
            "title": "stray",
        }
        out = comp_up(record, CTX)
        dropped = [e for e in out.errors if e.code == "migration.dropped"]
        assert [e.path for e in dropped] == ["forms.forms.None.title"]
        assert out.result["opportunity"]["title"] == OPP_TITLE
        assert out.result["forms"]["forms"][None]["title"] == "Form A"

    def test_reports_a_conflicting_python_name_duplicate(self) -> None:
        other = "00000000-0000-0000-0000-000000000001"
        record = {**without(V04_COMPETITION, "title"), "opportunity_id": other}
        out = comp_up(record, CTX)
        assert out.result["opportunity"]["id"] == UUID(OPP_ID)
        assert ("migration.dropped", "opportunity_id") in codes_and_paths(out.errors)
        dropped = [e for e in out.errors if e.path == "opportunity_id"]
        assert dropped[0].source_value == other
        assert "migration.unresolved" not in [e.code for e in out.errors]

    def test_matching_python_name_duplicate_reports_nothing(self) -> None:
        record = {**V04_COMPETITION, "opportunity_id": OPP_ID}
        out = comp_up(record, CTX)
        assert "opportunity_id" not in [e.path for e in out.errors]

    def test_does_not_mutate_the_input(self) -> None:
        record = copy.deepcopy(V04_COMPETITION)
        snapshot = copy.deepcopy(record)
        comp_up(record, CTX)
        comp_up(record)
        assert record == snapshot

    def test_non_mapping_input_is_reported_not_raised(self) -> None:
        out = comp_up("not a competition", CTX)
        assert out.errors
        assert out.result == "not a competition"


# ############################################################################
# Competition downgrade
# ############################################################################


class TestCompetitionDowngrade:
    def test_restores_opportunity_id_and_form_names(self) -> None:
        out = comp_down(V05_COMPETITION)
        assert out.errors == []
        assert isinstance(out.result, CompetitionV04)
        assert str(out.result.opportunity_id) == V05_COMPETITION["opportunity"]["id"]
        dumped = as_json(out.result)
        assert "opportunity" not in dumped
        for key in FORM_KEYS:
            form = dumped["forms"]["forms"][key]
            assert form["name"] == V05_COMPETITION["forms"]["forms"][key]["title"]
            assert "title" not in form

    def test_matches_the_published_0_4_example(self) -> None:
        out = comp_down(V05_COMPETITION)
        assert out.result == CompetitionV04.model_validate(V04_COMPETITION)

    def test_dropping_the_reference_preview_reports_nothing(self) -> None:
        record = copy.deepcopy(V05_COMPETITION)
        record["opportunity"]["identifiers"] = OPP_IDENTIFIERS
        out = comp_down(record)
        assert out.errors == []
        assert "opportunity" not in as_json(out.result)

    def test_accepts_a_parsed_model(self) -> None:
        out = comp_down(CompetitionV05.model_validate(V05_COMPETITION))
        assert out.errors == []
        assert out.result == CompetitionV04.model_validate(V04_COMPETITION)

    def test_reports_an_overwritten_out_of_contract_opportunity_id(self) -> None:
        stray = "00000000-0000-0000-0000-000000000000"
        out = comp_down({**V05_COMPETITION, "opportunityId": stray})
        assert codes_and_paths(out.errors) == [("migration.dropped", "opportunityId")]
        assert out.errors[0].source_value == stray
        assert str(out.result.opportunity_id) == V05_COMPETITION["opportunity"]["id"]

    def test_reports_conflicting_stray_opportunity_id_spellings(self) -> None:
        a = "00000000-0000-0000-0000-00000000000a"
        b = "00000000-0000-0000-0000-00000000000b"
        out = comp_down({**V05_COMPETITION, "opportunityId": a, "opportunity_id": b})
        assert codes_and_paths(out.errors) == [
            ("migration.dropped", "opportunity_id"),
            ("migration.dropped", "opportunityId"),
        ]
        assert [e.source_value for e in out.errors] == [b, a]
        assert str(out.result.opportunity_id) == V05_COMPETITION["opportunity"]["id"]

    def test_reports_an_overwritten_out_of_contract_form_name(self) -> None:
        record = copy.deepcopy(V05_COMPETITION)
        record["forms"]["forms"]["formB"]["name"] = "stray"
        out = comp_down(record)
        assert codes_and_paths(out.errors) == [
            ("migration.dropped", "forms.forms.formB.name")
        ]
        assert out.errors[0].source_value == "stray"
        assert as_json(out.result)["forms"]["forms"]["formB"]["name"] == "Form A"

    def test_does_not_mutate_the_input(self) -> None:
        record = copy.deepcopy(V05_COMPETITION)
        snapshot = copy.deepcopy(record)
        comp_down(record)
        assert record == snapshot

    def test_non_mapping_input_is_reported_not_raised(self) -> None:
        out = comp_down(["not", "a", "competition"])
        assert out.errors
        assert out.result == ["not", "a", "competition"]

    def test_opportunity_mapping_without_id_is_kept_not_discarded(self) -> None:
        malformed = {"title": "Orphan", "identifiers": OPP_IDENTIFIERS}
        out = comp_down({**V05_COMPETITION, "opportunity": malformed})
        assert isinstance(out.result, dict)
        assert out.result["opportunity"] == malformed
        assert "opportunityId" not in out.result
        assert any(e.path == "opportunity.id" for e in out.errors)


# ############################################################################
# Organization
# ############################################################################


class TestOrganizationUpgrade:
    def test_is_identity(self) -> None:
        record = {
            **V04_ORG_EXAMPLE,
            "customFields": CUSTOM_FIELDS,
            "unknownKey": {"kept": True},
        }
        out = org_up(record)
        assert out.errors == []
        assert isinstance(out.result, OrganizationV05)
        assert as_json(out.result) == as_json(record)

    def test_does_not_mutate_the_input(self) -> None:
        record = copy.deepcopy(V04_ORG_EXAMPLE)
        org_up(record)
        assert record == V04_ORG_EXAMPLE

    def test_non_mapping_input_is_reported_not_raised(self) -> None:
        out = org_up(42)
        assert out.errors
        assert out.result == 42


class TestOrganizationDowngrade:
    def test_reports_status_aliases_and_relationships_in_order(self) -> None:
        out = org_down(V05_ORG_EXAMPLE)
        assert isinstance(out.result, OrganizationV04)
        dumped = as_json(out.result)
        for field_name in ("status", "aliases", "relationships"):
            assert field_name not in dumped
        assert codes_and_paths(out.errors) == [
            ("migration.dropped", "status"),
            ("migration.dropped", "aliases"),
            ("migration.dropped", "relationships"),
        ]
        assert out.errors[1].source_value == V05_ORG_EXAMPLE["aliases"]

    def test_without_the_new_fields_reports_nothing(self) -> None:
        out = org_down(V05_ORGANIZATION_BARE)
        assert out.errors == []
        assert as_json(out.result) == as_json(V05_ORGANIZATION_BARE)

    def test_reports_losses_from_a_parsed_model(self) -> None:
        out = org_down(OrganizationV05.model_validate(V05_ORG_EXAMPLE))
        assert [e.path for e in out.errors] == ["status", "aliases", "relationships"]

    def test_does_not_mutate_the_input(self) -> None:
        record = copy.deepcopy(V05_ORG_EXAMPLE)
        org_down(record)
        assert record == V05_ORG_EXAMPLE

    def test_non_mapping_input_is_reported_not_raised(self) -> None:
        out = org_down(None)
        assert out.errors
        assert out.result is None


# ############################################################################
# Round trips
# ############################################################################


class TestRoundTrip:
    def test_competition_0_4_to_0_5_and_back(self) -> None:
        up = comp_up(V04_COMPETITION, CTX)
        assert up.errors == []
        down = comp_down(up.result, CTX)
        assert down.errors == []
        assert down.result == CompetitionV04.model_validate(V04_COMPETITION)

    def test_competition_0_5_to_0_4_and_back(self) -> None:
        down = comp_down(V05_COMPETITION)
        assert down.errors == []
        up = comp_up(down.result, CTX)
        assert up.errors == []
        assert up.result == CompetitionV05.model_validate(V05_COMPETITION)

    def test_organization_0_4_to_0_5_and_back(self) -> None:
        up = org_up(V04_ORG_EXAMPLE)
        down = org_down(up.result)
        assert up.errors == [] and down.errors == []
        assert down.result == OrganizationV04.model_validate(V04_ORG_EXAMPLE)


# ############################################################################
# Pass-through
# ############################################################################


class TestPassThrough:
    def test_competition_custom_fields_survive_both_directions(self) -> None:
        up = comp_up({**V04_COMPETITION, "customFields": CUSTOM_FIELDS}, CTX)
        assert up.errors == []
        assert as_json(up.result)["customFields"] == CUSTOM_FIELDS
        down = comp_down({**V05_COMPETITION, "customFields": CUSTOM_FIELDS})
        assert down.errors == []
        assert as_json(down.result)["customFields"] == CUSTOM_FIELDS

    def test_form_custom_fields_survive_both_directions(self) -> None:
        record = copy.deepcopy(V04_COMPETITION)
        record["forms"]["forms"]["formA"]["customFields"] = CUSTOM_FIELDS
        up = comp_up(record, CTX)
        assert up.errors == []
        form = as_json(up.result)["forms"]["forms"]["formA"]
        assert form["customFields"] == CUSTOM_FIELDS
        down = comp_down(up.result)
        form = as_json(down.result)["forms"]["forms"]["formA"]
        assert form["customFields"] == CUSTOM_FIELDS

    def test_organization_custom_fields_survive_both_directions(self) -> None:
        up = org_up({**V04_ORG_EXAMPLE, "customFields": CUSTOM_FIELDS})
        assert as_json(up.result)["customFields"] == CUSTOM_FIELDS
        down = org_down({**V05_ORGANIZATION_BARE, "customFields": CUSTOM_FIELDS})
        assert down.errors == []
        assert as_json(down.result)["customFields"] == CUSTOM_FIELDS

    def test_out_of_contract_competition_property_survives_upgrade(self) -> None:
        out = comp_up({**V04_COMPETITION, "unknownKey": {"kept": True}}, CTX)
        assert out.errors == []
        assert as_json(out.result)["unknownKey"] == {"kept": True}


# ############################################################################
# Public surface
# ############################################################################


class TestPublicSurface:
    def test_exports_only_the_step(self) -> None:
        assert v0_4_v0_5_module.__all__ == ["v0_4_to_v0_5"]

    @pytest.mark.parametrize(
        "name",
        [
            "OrganizationV05",
            "CompetitionV04",
            "CompetitionV05",
            "FormV04",
            "FormV05",
        ],
    )
    def test_does_not_export_step_schemas(self, name: str) -> None:
        assert not hasattr(v0_4_v0_5_module, name)


# ############################################################################
# Worked example: chain_migrations(v0_3_to_v0_4, v0_4_to_v0_5)
# ############################################################################

CHAIN = chain_migrations(v0_3_to_v0_4, v0_4_to_v0_5)

# Spec-declared keys only, with a 9-digit DUNS, so a round trip reports nothing.
CHAIN_ORG_V03: dict[str, Any] = {
    "id": V04_ORG_EXAMPLE["id"],
    "name": "Example Organization",
    "ein": "12-3456789",
    "uei": "AB1234567890",
    "duns": "123456789",
}

CHAIN_ORG_V05: dict[str, Any] = {
    "id": V04_ORG_EXAMPLE["id"],
    "name": "Example Organization",
    "identifiers": {
        "org:us:ein": {"id": "123456789"},
        "org:us:uei": {"id": "AB1234567890"},
        "org:xi:duns": {"id": "123456789"},
    },
}


class TestChain:
    def test_runs_0_3_to_0_5(self) -> None:
        assert CHAIN.from_version == "0.3.0"
        assert CHAIN.to_version == "0.5.0"
        assert set(CHAIN.schemas.keys()) == {"Organization", "Competition"}

    def test_upgrades_a_0_3_organization_to_0_5(self) -> None:
        out = CHAIN.schemas.Organization.to_common(CHAIN_ORG_V03)
        assert out.errors == []
        assert isinstance(out.result, OrganizationV05)
        assert as_json(out.result) == CHAIN_ORG_V05

    def test_round_trips_a_0_3_organization(self) -> None:
        up = CHAIN.schemas.Organization.to_common(CHAIN_ORG_V03)
        down = CHAIN.schemas.Organization.from_common(up.result)
        assert up.errors == [] and down.errors == []
        assert down.result == OrganizationV03.model_validate(CHAIN_ORG_V03)

    def test_downgrades_a_0_5_organization_with_aliases(self) -> None:
        out = CHAIN.schemas.Organization.from_common(
            {**CHAIN_ORG_V05, "aliases": ["Example Org"]}
        )
        assert isinstance(out.result, OrganizationV03)
        assert out.result.ein == "12-3456789"
        assert as_json(out.result) == CHAIN_ORG_V03
        assert codes_and_paths(out.errors) == [("migration.dropped", "aliases")]

    @pytest.mark.parametrize("ctx", [CTX, None], ids=["resolver", "no-resolver"])
    def test_competition_matches_the_single_step(
        self, ctx: Optional[MigrationContext]
    ) -> None:
        chained = CHAIN.schemas.Competition.to_common(V04_COMPETITION, ctx)
        single = comp_up(V04_COMPETITION, ctx)
        assert as_json(chained.result) == as_json(single.result)
        assert codes_and_paths(chained.errors) == codes_and_paths(single.errors)

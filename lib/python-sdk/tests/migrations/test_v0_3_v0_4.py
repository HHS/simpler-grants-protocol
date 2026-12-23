"""Tests for the ``0.3.0`` to ``0.4.0`` migration step (``v0_3_to_v0_4``).

Covers the step's metadata, the ``Organization`` upgrade and downgrade, the
losses the downgrade reports (ADR 0034 codes and paths), round trips in both
directions, pass-through of custom fields and out-of-contract properties, input
and output validation failures, and the module's public surface.
"""

import copy
import json
from typing import Any

import pytest

import common_grants_sdk.migrations.v0_3_v0_4 as v0_3_v0_4_module
from common_grants_sdk.migrations import Migration
from common_grants_sdk.migrations.v0_3_v0_4 import v0_3_to_v0_4
from common_grants_sdk.migrations.v0_3_v0_4.schemas import (
    OrganizationV03,
    OrganizationV04,
)
from common_grants_sdk.schemas.pydantic.fields.identifier import IdentifierStatus

from ._openapi_examples import load_example, without

# ############################################################################
# Fixtures
# ############################################################################

V04_EXAMPLE = load_example("0.4.0", "OrganizationBase")
ORG_ID = V04_EXAMPLE["id"]

# Spec-declared keys only, with a 9-digit DUNS, so a round trip reports nothing.
V03_ORGANIZATION: dict[str, Any] = {
    **without(V04_EXAMPLE, "identifiers"),
    "ein": "12-3456789",
    "uei": "AB1234567890",
    "duns": "123456789",
}

V04_ORGANIZATION: dict[str, Any] = {
    **without(V04_EXAMPLE, "identifiers"),
    "identifiers": {
        "org:us:ein": {"id": "123456789"},
        "org:us:uei": {"id": "AB1234567890"},
        "org:xi:duns": {"id": "123456789"},
    },
}

CUSTOM_FIELDS = {
    "legacyId": {
        "name": "legacyId",
        "fieldType": "integer",
        "value": 12345,
        "description": "An ID from a legacy system",
    }
}


def org04(**identifiers: Any) -> dict[str, Any]:
    """A bare 0.4.0 organization with the given identifiers collection."""
    return {"id": ORG_ID, "name": "Example Organization", "identifiers": identifiers}


def to_common(record: Any) -> Any:
    return v0_3_to_v0_4.schemas.Organization.to_common(record)


def from_common(record: Any) -> Any:
    return v0_3_to_v0_4.schemas.Organization.from_common(record)


def as_json(value: Any) -> Any:
    """A value's JSON form, so parsed ``UUID`` and ``AnyUrl`` compare as strings."""
    return json.loads(json.dumps(value, default=str))


def codes_and_paths(errors: list[Any]) -> list[tuple[Any, Any]]:
    return [(e.code, e.path) for e in errors]


ALL_IDS_PATH = 'identifiers["org:us:ein"].allIds'


# ############################################################################
# Metadata
# ############################################################################


class TestMetadata:
    def test_is_a_migration_between_0_3_and_0_4(self) -> None:
        assert isinstance(v0_3_to_v0_4, Migration)
        assert v0_3_to_v0_4.from_version == "0.3.0"
        assert v0_3_to_v0_4.to_version == "0.4.0"
        assert v0_3_to_v0_4.protocol_version == "0.4.0"
        assert v0_3_to_v0_4.meta.migrates_from == "0.3.0"

    def test_declares_only_organization(self) -> None:
        assert v0_3_to_v0_4.schemas.keys() == ["Organization"]
        entry = v0_3_to_v0_4.schemas.Organization
        assert entry.source_schema is OrganizationV03
        assert entry.common_schema is OrganizationV04

    @pytest.mark.parametrize("name", ["Opportunity", "Competition", "Form"])
    def test_undeclared_slot_raises_attribute_error(self, name: str) -> None:
        with pytest.raises(AttributeError):
            getattr(v0_3_to_v0_4.schemas, name)


# ############################################################################
# Upgrade
# ############################################################################


class TestUpgrade:
    def test_moves_ein_uei_and_duns_into_identifiers(self) -> None:
        out = to_common(V03_ORGANIZATION)
        assert out.errors == []
        assert isinstance(out.result, OrganizationV04)
        ids = out.result.identifiers
        assert ids is not None
        assert ids.org_us_ein is not None and ids.org_us_ein.id == "123456789"
        assert ids.org_us_uei is not None and ids.org_us_uei.id == "AB1234567890"
        assert ids.org_xi_duns is not None and ids.org_xi_duns.id == "123456789"
        dumped = out.result.model_dump(by_alias=True, exclude_unset=True)
        assert not {"ein", "uei", "duns"} & dumped.keys()

    def test_sets_only_id_on_each_identifier(self) -> None:
        out = to_common(V03_ORGANIZATION)
        dumped = out.result.model_dump(by_alias=True, exclude_unset=True)
        assert dumped["identifiers"] == {
            "org:us:ein": {"id": "123456789"},
            "org:us:uei": {"id": "AB1234567890"},
            "org:xi:duns": {"id": "123456789"},
        }

    def test_accepts_a_parsed_model(self) -> None:
        out = to_common(OrganizationV03.model_validate(V03_ORGANIZATION))
        assert out.errors == []
        assert out.result == OrganizationV04.model_validate(V04_ORGANIZATION)

    def test_sets_only_the_identifiers_present(self) -> None:
        out = to_common({"id": ORG_ID, "name": "Org", "uei": "AB1234567890"})
        assert out.errors == []
        dumped = out.result.model_dump(by_alias=True, exclude_unset=True)
        assert dumped["identifiers"] == {"org:us:uei": {"id": "AB1234567890"}}

    def test_adds_no_identifiers_when_none_are_set(self) -> None:
        out = to_common({"id": ORG_ID, "name": "Org"})
        assert out.errors == []
        dumped = out.result.model_dump(by_alias=True, exclude_unset=True)
        assert "identifiers" not in dumped
        assert out.result.identifiers is None

    def test_reports_an_overwritten_out_of_contract_identifiers(self) -> None:
        out = to_common({**V03_ORGANIZATION, "identifiers": {"legacy": "x"}})
        assert isinstance(out.result, OrganizationV04)
        ids = out.result.identifiers
        assert ids is not None
        assert ids.org_us_ein is not None and ids.org_us_ein.id == "123456789"
        assert codes_and_paths(out.errors) == [("migration.dropped", "identifiers")]
        assert out.errors[0].source_value == {"legacy": "x"}

    def test_does_not_mutate_the_input(self) -> None:
        record = copy.deepcopy(V03_ORGANIZATION)
        to_common(record)
        assert record == V03_ORGANIZATION


# ############################################################################
# Downgrade
# ############################################################################


class TestDowngrade:
    def test_restores_ein_uei_and_duns(self) -> None:
        out = from_common(V04_ORGANIZATION)
        assert out.errors == []
        assert isinstance(out.result, OrganizationV03)
        assert out.result.ein == "12-3456789"
        assert out.result.uei == "AB1234567890"
        assert out.result.duns == "123456789"
        dumped = out.result.model_dump(by_alias=True, exclude_unset=True)
        assert "identifiers" not in dumped

    def test_ein_with_id_and_all_ids_reports_dropped_all_ids(self) -> None:
        all_ids = [
            {"id": "123456789", "status": "active"},
            {"id": "987654321", "status": "archived"},
        ]
        out = from_common(
            org04(**{"org:us:ein": {"id": "123456789", "allIds": all_ids}})
        )
        assert out.result.ein == "12-3456789"
        assert codes_and_paths(out.errors) == [("migration.dropped", ALL_IDS_PATH)]
        assert out.errors[0].source_value == all_ids

    def test_ein_with_all_ids_repeating_only_primary_reports_nothing(self) -> None:
        all_ids = [{"id": "123456789", "status": "active"}]
        out = from_common(
            org04(**{"org:us:ein": {"id": "123456789", "allIds": all_ids}})
        )
        assert out.result.ein == "12-3456789"
        assert out.errors == []

    def test_reports_an_overwritten_out_of_contract_legacy_field(self) -> None:
        out = from_common(
            {
                **org04(**{"org:us:ein": {"id": "123456789"}}),
                "ein": "99-9999999",
            }
        )
        assert out.result.ein == "12-3456789"
        assert codes_and_paths(out.errors) == [("migration.dropped", "ein")]
        assert out.errors[0].source_value == "99-9999999"

        narrowed = from_common(
            {
                **org04(
                    **{
                        "org:us:ein": {
                            "allIds": [{"id": "123456789", "status": "active"}]
                        }
                    }
                ),
                "ein": "99-9999999",
            }
        )
        assert narrowed.result.ein == "12-3456789"
        assert sorted(codes_and_paths(narrowed.errors)) == sorted(
            [
                ("migration.dropped", "ein"),
                ("migration.narrowed", ALL_IDS_PATH),
            ]
        )

    @pytest.mark.parametrize(
        "all_ids",
        [
            pytest.param(
                [
                    {"id": "123456789", "status": "active"},
                    {"id": "987654321", "status": "archived"},
                ],
                id="active-first",
            ),
            pytest.param(
                [
                    {"id": "987654321", "status": "archived"},
                    {"id": "123456789", "status": "active"},
                    {"id": "555555555", "status": "active"},
                ],
                id="archived-first",
            ),
        ],
    )
    def test_ein_with_only_all_ids_narrows_to_first_active(
        self, all_ids: list[dict[str, Any]]
    ) -> None:
        out = from_common(org04(**{"org:us:ein": {"allIds": all_ids}}))
        assert out.result.ein == "12-3456789"
        assert codes_and_paths(out.errors) == [("migration.narrowed", ALL_IDS_PATH)]
        assert out.errors[0].source_value == all_ids

    def test_narrows_a_parsed_model_with_enum_status(self) -> None:
        model = OrganizationV04.model_validate(
            org04(
                **{
                    "org:us:ein": {
                        "allIds": [
                            {"id": "987654321", "status": "archived"},
                            {"id": "123456789", "status": "active"},
                        ]
                    }
                }
            )
        )
        assert model.identifiers is not None and model.identifiers.org_us_ein
        all_ids = model.identifiers.org_us_ein.all_ids
        assert all_ids is not None and all_ids[1].status is IdentifierStatus.ACTIVE
        out = from_common(model)
        assert out.result.ein == "12-3456789"
        assert codes_and_paths(out.errors) == [("migration.narrowed", ALL_IDS_PATH)]

    def test_ein_with_only_archived_all_ids_is_dropped(self) -> None:
        all_ids = [{"id": "987654321", "status": "archived"}]
        out = from_common(org04(**{"org:us:ein": {"allIds": all_ids}}))
        assert isinstance(out.result, OrganizationV03)
        assert out.result.ein is None
        assert "ein" not in out.result.model_dump(by_alias=True, exclude_unset=True)
        assert codes_and_paths(out.errors) == [("migration.dropped", ALL_IDS_PATH)]

    def test_reports_registry_system_id_and_other_ids_as_dropped(self) -> None:
        registry = {"code": "org:us:ein", "url": "https://example.com/ein"}
        system_id = {"id": ORG_ID}
        other_ids = {"org:xx:other": {"id": "X-1"}}
        out = from_common(
            org04(
                **{
                    "org:us:ein": {"id": "123456789", "registry": registry},
                    "systemId": system_id,
                    "otherIds": other_ids,
                }
            )
        )
        assert out.result.ein == "12-3456789"
        assert sorted(codes_and_paths(out.errors)) == sorted(
            [
                ("migration.dropped", 'identifiers["org:us:ein"].registry'),
                ("migration.dropped", "identifiers.systemId"),
                ("migration.dropped", "identifiers.otherIds"),
            ]
        )
        # The step reads the parsed input, so each dropped value keeps its parsed
        # types (``UUID``, ``AnyUrl``); its wire form is the input's.
        by_path = {e.path: as_json(e.source_value) for e in out.errors}
        assert by_path['identifiers["org:us:ein"].registry'] == registry
        assert by_path["identifiers.systemId"] == system_id
        assert by_path["identifiers.otherIds"] == other_ids

    def test_reports_losses_from_a_parsed_model(self) -> None:
        model = OrganizationV04.model_validate(
            org04(
                **{
                    "org:us:uei": {
                        "id": "AB1234567890",
                        "registry": {"code": "org:us:uei"},
                    },
                    "systemId": {"id": ORG_ID},
                }
            )
        )
        out = from_common(model)
        assert out.result.uei == "AB1234567890"
        assert sorted(codes_and_paths(out.errors)) == sorted(
            [
                ("migration.dropped", 'identifiers["org:us:uei"].registry'),
                ("migration.dropped", "identifiers.systemId"),
            ]
        )

    def test_reads_python_keys_on_a_partial_dict(self) -> None:
        record = {
            "id": ORG_ID,
            "identifiers": {
                "org_us_ein": {
                    "id": "123456789",
                    "all_ids": [{"id": "987654321", "status": "archived"}],
                    "registry": {"code": "org:us:ein"},
                },
                "system_id": {"id": ORG_ID},
            },
        }
        out = from_common(record)
        assert isinstance(out.result, dict)
        assert out.result["ein"] == "12-3456789"
        dropped = [
            p for c, p in codes_and_paths(out.errors) if c == "migration.dropped"
        ]
        assert sorted(dropped) == sorted(
            [
                'identifiers["org:us:ein"].allIds',
                'identifiers["org:us:ein"].registry',
                "identifiers.systemId",
            ]
        )
        assert "name" in [e.path for e in out.errors if e.code is None]

    def test_published_example_reports_its_registries(self) -> None:
        out = from_common(V04_EXAMPLE)
        assert out.result.ein == "12-3456789"
        assert out.result.uei == "AB0123456789"
        assert sorted(codes_and_paths(out.errors)) == sorted(
            [
                ("migration.dropped", 'identifiers["org:us:ein"].registry'),
                ("migration.dropped", 'identifiers["org:us:uei"].registry'),
            ]
        )

    def test_without_identifiers_reports_nothing(self) -> None:
        out = from_common({"id": ORG_ID, "name": "Org"})
        assert out.errors == []
        assert out.result == OrganizationV03.model_validate(
            {"id": ORG_ID, "name": "Org"}
        )

    def test_does_not_mutate_the_input(self) -> None:
        record = org04(
            **{
                "org:us:ein": {
                    "allIds": [{"id": "123456789", "status": "active"}],
                    "registry": {"code": "org:us:ein"},
                },
            }
        )
        before = copy.deepcopy(record)
        from_common(record)
        assert record == before


# ############################################################################
# Round trips
# ############################################################################


class TestRoundTrip:
    def test_0_3_to_0_4_and_back(self) -> None:
        up = to_common(V03_ORGANIZATION)
        assert up.errors == []
        down = from_common(up.result)
        assert down.errors == []
        assert down.result == OrganizationV03.model_validate(V03_ORGANIZATION)

    def test_0_4_to_0_3_and_back(self) -> None:
        down = from_common(V04_ORGANIZATION)
        assert down.errors == []
        up = to_common(down.result)
        assert up.errors == []
        assert up.result == OrganizationV04.model_validate(V04_ORGANIZATION)


# ############################################################################
# Pass-through
# ############################################################################


class TestPassThrough:
    def test_custom_fields_survive_upgrade(self) -> None:
        out = to_common({**V03_ORGANIZATION, "customFields": CUSTOM_FIELDS})
        assert out.errors == []
        dumped = out.result.model_dump(by_alias=True, exclude_unset=True)
        assert dumped["customFields"] == CUSTOM_FIELDS

    def test_custom_fields_survive_downgrade(self) -> None:
        out = from_common({**V04_ORGANIZATION, "customFields": CUSTOM_FIELDS})
        assert out.errors == []
        dumped = out.result.model_dump(by_alias=True, exclude_unset=True)
        assert dumped["customFields"] == CUSTOM_FIELDS

    def test_out_of_contract_property_survives_upgrade(self) -> None:
        out = to_common({**V03_ORGANIZATION, "unknownKey": {"kept": True}})
        assert out.errors == []
        dumped = out.result.model_dump(by_alias=True, exclude_unset=True)
        assert dumped["unknownKey"] == {"kept": True}
        assert dumped["orgType"] == V03_ORGANIZATION["orgType"]

    def test_out_of_contract_property_survives_downgrade(self) -> None:
        out = from_common({**V04_ORGANIZATION, "unknownKey": "kept"})
        assert out.errors == []
        dumped = out.result.model_dump(by_alias=True, exclude_unset=True)
        assert dumped["unknownKey"] == "kept"


# ############################################################################
# Validation failures
# ############################################################################


class TestValidationFailures:
    def test_missing_name_is_reported_not_raised(self) -> None:
        out = to_common(without(V03_ORGANIZATION, "name"))
        assert out.errors
        assert all(e.code is None for e in out.errors)
        assert "name" in [e.path for e in out.errors]
        assert isinstance(out.result, dict)

    def test_malformed_ein_is_reported_not_raised(self) -> None:
        out = to_common({**V03_ORGANIZATION, "ein": "123456789"})
        assert out.errors
        assert all(e.code is None for e in out.errors)
        assert "ein" in [e.path for e in out.errors]

    def test_twelve_digit_duns_fails_0_4_output_validation(self) -> None:
        out = to_common({**V03_ORGANIZATION, "duns": "123456789012"})
        assert isinstance(out.result, dict)
        assert out.result["identifiers"]["org:xi:duns"] == {"id": "123456789012"}
        assert [e.path for e in out.errors] == ['identifiers["org:xi:duns"].id']
        assert out.errors[0].code is None

    def test_non_mapping_input_is_reported_not_raised(self) -> None:
        out = to_common("not an organization")
        assert out.errors
        assert out.result == "not an organization"
        out = from_common(["not", "an", "organization"])
        assert out.errors
        assert out.result == ["not", "an", "organization"]


# ############################################################################
# Public surface
# ############################################################################


class TestPublicSurface:
    def test_exports_only_the_step(self) -> None:
        assert v0_3_v0_4_module.__all__ == ["v0_3_to_v0_4"]

    @pytest.mark.parametrize("name", ["OrganizationV03", "OrganizationV04"])
    def test_does_not_export_step_schemas(self, name: str) -> None:
        assert not hasattr(v0_3_v0_4_module, name)

"""Tests for the step-private ``OrganizationBase`` migration models
(``common_grants_sdk.migrations.v0_3_v0_4.schemas`` and ``v0_4_v0_5.schemas``).

Covers the 0.3.0 legacy identifier fields, the 0.4.0 / 0.5.0 declared-field
boundaries, validation of the published OpenAPI ``OrganizationBase`` example for
each version, and pass-through of properties outside the contract.
"""

from typing import Any

import pytest
from pydantic import ValidationError

from common_grants_sdk.migrations.v0_3_v0_4.schemas import (
    OrganizationV03,
    OrganizationV04,
)
from common_grants_sdk.migrations.v0_4_v0_5.schemas import OrganizationV05

from ._openapi_examples import load_example, without

# ############################################################################
# Fixtures
# ############################################################################

V04_EXAMPLE = load_example("0.4.0", "OrganizationBase")
V05_EXAMPLE = load_example("0.5.0", "OrganizationBase")

# openapi.0.3.0.yaml has no OrganizationBase, so the 0.3.0 fixture is hand-written.
# Identifier values come from the ``exampleOrg`` in ``@common-grants/core@0.3.5``.
V03_ORGANIZATION: dict[str, Any] = {
    **without(V04_EXAMPLE, "identifiers"),
    "ein": "12-3456789",
    "uei": "AB1234567890",
    "duns": "123456789012",
}


# ############################################################################
# 0.3.0 model
# ############################################################################


class TestOrganizationV03:
    def test_validates_ein_uei_and_duns(self) -> None:
        org = OrganizationV03.model_validate(V03_ORGANIZATION)
        assert org.ein == "12-3456789"
        assert org.uei == "AB1234567890"
        assert org.duns == "123456789012"

    def test_validates_only_id_and_name(self) -> None:
        org = OrganizationV03.model_validate(
            {"id": V03_ORGANIZATION["id"], "name": "Bare Org"}
        )
        assert org.ein is None and org.uei is None and org.duns is None

    def test_declares_no_identifiers(self) -> None:
        assert "identifiers" not in OrganizationV03.model_fields

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("ein", "12-345"),
            ("ein", "123456789"),  # the 0.4.0 normalized format
            ("uei", "not-a-uei"),
        ],
    )
    def test_rejects_invalid_identifier(self, key: str, value: str) -> None:
        with pytest.raises(ValidationError):
            OrganizationV03.model_validate({**V03_ORGANIZATION, key: value})

    def test_rejects_missing_name(self) -> None:
        with pytest.raises(ValidationError):
            OrganizationV03.model_validate(without(V03_ORGANIZATION, "name"))

    def test_passes_identifiers_through_untouched(self) -> None:
        identifiers = V04_EXAMPLE["identifiers"]
        org = OrganizationV03.model_validate(
            {**V03_ORGANIZATION, "identifiers": identifiers}
        )
        assert org.model_extra is not None
        assert org.model_extra["identifiers"] == identifiers

    def test_keeps_properties_outside_the_contract(self) -> None:
        org = OrganizationV03.model_validate({**V03_ORGANIZATION, "unknownKey": "kept"})
        assert org.model_extra is not None
        assert org.model_extra["unknownKey"] == "kept"
        assert org.model_extra["orgType"] == V03_ORGANIZATION["orgType"]

    @pytest.mark.parametrize("key", ["ein", "uei", "duns"])
    def test_reads_explicit_null_optional_as_omitted(self, key: str) -> None:
        org = OrganizationV03.model_validate({**V03_ORGANIZATION, key: None})
        assert getattr(org, key) is None
        assert key not in org.model_fields_set
        dumped = org.model_dump(mode="json", by_alias=True, exclude_unset=True)
        assert key not in dumped

    def test_keeps_null_for_undeclared_property(self) -> None:
        org = OrganizationV03.model_validate({**V03_ORGANIZATION, "unknownKey": None})
        dumped = org.model_dump(mode="json", by_alias=True, exclude_unset=True)
        assert dumped["unknownKey"] is None

    def test_round_trips_wire_keys(self) -> None:
        org = OrganizationV03.model_validate(V03_ORGANIZATION)
        dumped = org.model_dump(mode="json", by_alias=True, exclude_unset=True)
        assert dumped == V03_ORGANIZATION


# ############################################################################
# 0.4.0 model
# ############################################################################


class TestOrganizationV04:
    def test_validates_openapi_example(self) -> None:
        org = OrganizationV04.model_validate(V04_EXAMPLE)
        assert org.identifiers is not None
        assert org.identifiers.org_us_ein is not None
        assert org.identifiers.org_us_ein.id == "123456789"

    def test_declares_identifiers_and_no_legacy_fields(self) -> None:
        fields = OrganizationV04.model_fields
        assert "identifiers" in fields
        for legacy in ("ein", "uei", "duns"):
            assert legacy not in fields

    def test_rejects_missing_name(self) -> None:
        with pytest.raises(ValidationError):
            OrganizationV04.model_validate(without(V04_EXAMPLE, "name"))

    def test_keeps_properties_outside_the_contract(self) -> None:
        org = OrganizationV04.model_validate({**V04_EXAMPLE, "unknownKey": "kept"})
        assert org.model_extra is not None
        assert org.model_extra["unknownKey"] == "kept"

    def test_rejects_other_version_instances(self) -> None:
        v05 = OrganizationV05.model_validate(V05_EXAMPLE)
        v04 = OrganizationV04.model_validate(V04_EXAMPLE)
        with pytest.raises(ValidationError):
            OrganizationV04.model_validate(v05)
        with pytest.raises(ValidationError):
            OrganizationV03.model_validate(v04)

    def test_rejects_unknown_keys_inside_identifiers(self) -> None:
        identifiers = {**V04_EXAMPLE["identifiers"], "unknownKey": "rejected"}
        with pytest.raises(ValidationError):
            OrganizationV04.model_validate({**V04_EXAMPLE, "identifiers": identifiers})

    def test_reads_explicit_null_identifiers_as_omitted(self) -> None:
        org = OrganizationV04.model_validate({**V04_EXAMPLE, "identifiers": None})
        assert org.identifiers is None
        assert "identifiers" not in org.model_fields_set
        dumped = org.model_dump(mode="json", by_alias=True, exclude_unset=True)
        assert "identifiers" not in dumped

    def test_round_trips_wire_keys(self) -> None:
        org = OrganizationV04.model_validate(V04_EXAMPLE)
        dumped = org.model_dump(mode="json", by_alias=True, exclude_unset=True)
        assert dumped == V04_EXAMPLE


# ############################################################################
# 0.5.0 model
# ############################################################################


class TestOrganizationV05:
    def test_validates_openapi_example(self) -> None:
        org = OrganizationV05.model_validate(V05_EXAMPLE)
        assert org.status is not None and org.status.value == "active"
        assert org.aliases == ["Example Org"]
        assert org.relationships is not None

    def test_declares_identifiers_status_aliases_and_relationships(self) -> None:
        fields = OrganizationV05.model_fields
        for name in ("identifiers", "status", "aliases", "relationships"):
            assert name in fields
        assert "ein" not in fields

    def test_rejects_missing_name(self) -> None:
        with pytest.raises(ValidationError):
            OrganizationV05.model_validate(without(V05_EXAMPLE, "name"))

    def test_keeps_properties_outside_the_contract(self) -> None:
        org = OrganizationV05.model_validate({**V05_EXAMPLE, "unknownKey": "kept"})
        assert org.model_extra is not None
        assert org.model_extra["unknownKey"] == "kept"

    def test_keeps_unknown_keys_inside_status(self) -> None:
        org = OrganizationV05.model_validate(
            {**V05_EXAMPLE, "status": {"value": "active", "unknownKey": "kept"}}
        )
        assert org.status is not None and org.status.model_extra is not None
        assert org.status.model_extra["unknownKey"] == "kept"

    def test_validates_custom_status_by_wire_key_and_field_name(self) -> None:
        by_wire = OrganizationV05.model_validate(
            {**V05_EXAMPLE, "status": {"value": "custom", "customValue": "merged"}}
        )
        by_name = OrganizationV05.model_validate(
            {**V05_EXAMPLE, "status": {"value": "custom", "custom_value": "merged"}}
        )
        assert by_wire.status == by_name.status
        assert by_wire.status is not None
        assert by_wire.status.model_dump(by_alias=True, exclude_unset=True) == {
            "value": "custom",
            "customValue": "merged",
        }

    def test_rejects_status_value_outside_the_options(self) -> None:
        with pytest.raises(ValidationError):
            OrganizationV05.model_validate(
                {**V05_EXAMPLE, "status": {"value": "bogus"}}
            )

    @pytest.mark.parametrize("aliases", [["Acme", "Acme"], [""]])
    def test_rejects_duplicate_or_empty_aliases(self, aliases: list[str]) -> None:
        with pytest.raises(ValidationError):
            OrganizationV05.model_validate({**V05_EXAMPLE, "aliases": aliases})

    def test_keeps_unknown_keys_inside_relationships(self) -> None:
        org = OrganizationV05.model_validate(
            {**V05_EXAMPLE, "relationships": {"parents": [], "unknownKey": "kept"}}
        )
        assert org.relationships is not None
        assert org.relationships.model_extra == {"parents": [], "unknownKey": "kept"}

    @pytest.mark.parametrize(
        "key", ["identifiers", "status", "aliases", "relationships"]
    )
    def test_reads_explicit_null_optional_as_omitted(self, key: str) -> None:
        org = OrganizationV05.model_validate({**V05_EXAMPLE, key: None})
        assert getattr(org, key) is None
        assert key not in org.model_fields_set
        dumped = org.model_dump(mode="json", by_alias=True, exclude_unset=True)
        assert key not in dumped

    def test_reads_explicit_null_status_optionals_as_omitted(self) -> None:
        for status in (
            {"value": "active", "customValue": None, "description": None},
            {"value": "active", "custom_value": None},
        ):
            org = OrganizationV05.model_validate({**V05_EXAMPLE, "status": status})
            assert org.status is not None
            assert "custom_value" not in org.status.model_fields_set
            assert "description" not in org.status.model_fields_set
            dumped = org.model_dump(mode="json", by_alias=True, exclude_unset=True)
            assert dumped["status"] == {"value": "active"}

    def test_round_trips_wire_keys(self) -> None:
        org = OrganizationV05.model_validate(V05_EXAMPLE)
        dumped = org.model_dump(mode="json", by_alias=True, exclude_unset=True)
        assert dumped == V05_EXAMPLE

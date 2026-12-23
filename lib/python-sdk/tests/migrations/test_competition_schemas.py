"""Tests for the step-private ``CompetitionBase`` and ``FormBase`` migration models
(``common_grants_sdk.migrations.v0_4_v0_5.schemas``).

Covers the required-field boundaries of each version, validation of the
published OpenAPI ``CompetitionBase`` and ``FormBase`` examples, and
pass-through of properties outside the contract.
"""

from datetime import datetime, timezone
from typing import Any

import pytest
from pydantic import ValidationError

from common_grants_sdk.migrations.v0_4_v0_5.schemas import (
    CompetitionV04,
    CompetitionV05,
    FormV04,
    FormV05,
)

from ._openapi_examples import load_example, without

# ############################################################################
# Fixtures
# ############################################################################

V04_COMPETITION = load_example("0.4.0", "CompetitionBase")
V05_COMPETITION = load_example("0.5.0", "CompetitionBase")
V04_FORM = load_example("0.4.0", "FormBase")
V05_FORM = load_example("0.5.0", "FormBase")

COMPETITION_COMMON_REQUIRED = [
    "id",
    "title",
    "status",
    "forms",
    "createdAt",
    "lastModifiedAt",
]


def with_forms(competition: dict[str, Any], forms: dict[str, Any]) -> dict[str, Any]:
    return {**competition, "forms": {"forms": forms}}


# ############################################################################
# FormV04
# ############################################################################


class TestFormV04:
    def test_validates_openapi_example(self) -> None:
        form = FormV04.model_validate(V04_FORM)
        assert form.name == "Form A"
        assert form.created_at.isoformat() == "2025-01-01T17:01:01+00:00"

    @pytest.mark.parametrize("key", ["id", "name", "createdAt", "lastModifiedAt"])
    def test_rejects_missing_required(self, key: str) -> None:
        with pytest.raises(ValidationError):
            FormV04.model_validate(without(V04_FORM, key))

    def test_rejects_title_without_name(self) -> None:
        with pytest.raises(ValidationError):
            FormV04.model_validate({**without(V04_FORM, "name"), "title": "Form A"})

    def test_keeps_title_as_unknown_key_when_name_is_present(self) -> None:
        form = FormV04.model_validate({**V04_FORM, "title": "kept"})
        assert form.model_extra is not None
        assert form.model_extra["title"] == "kept"

    def test_keeps_properties_outside_the_contract(self) -> None:
        form = FormV04.model_validate({**V04_FORM, "unknownKey": "kept"})
        assert form.model_extra is not None
        assert form.model_extra["unknownKey"] == "kept"

    @pytest.mark.parametrize("key", ["createdAt", "lastModifiedAt"])
    @pytest.mark.parametrize(
        "value",
        [
            1700000000,
            1700000000.5,
            True,
            "1700000000",
            "0",
            "-1700000000",
            "1700000000.5",
            "2025-01-01 17:01:01Z",
            "2025-01-01T17:01Z",
        ],
    )
    def test_rejects_non_iso_timestamp_value(self, key: str, value: object) -> None:
        """Unix epochs, as numbers or numeric strings, are not ISO 8601 date-times."""
        with pytest.raises(ValidationError):
            FormV04.model_validate({**V04_FORM, key: value})

    def test_accepts_datetime_objects_by_field_name(self) -> None:
        created = datetime(2025, 1, 1, 17, 1, 1, tzinfo=timezone.utc)
        form = FormV04(
            id=V04_FORM["id"],
            name="Form A",
            created_at=created,
            last_modified_at=created,
        )
        assert form.model_dump(by_alias=True)["createdAt"] == created

    def test_rejects_timestamp_without_offset(self) -> None:
        with pytest.raises(ValidationError):
            FormV04.model_validate({**V04_FORM, "createdAt": "2025-01-01T17:01:01"})


# ############################################################################
# FormV05
# ############################################################################


class TestFormV05:
    def test_validates_openapi_example(self) -> None:
        assert FormV05.model_validate(V05_FORM).title == "Form A"

    @pytest.mark.parametrize("key", ["id", "title", "createdAt", "lastModifiedAt"])
    def test_rejects_missing_required(self, key: str) -> None:
        with pytest.raises(ValidationError):
            FormV05.model_validate(without(V05_FORM, key))

    def test_rejects_name_without_title(self) -> None:
        with pytest.raises(ValidationError):
            FormV05.model_validate({**without(V05_FORM, "title"), "name": "Form A"})

    def test_keeps_name_as_unknown_key_when_title_is_present(self) -> None:
        form = FormV05.model_validate({**V05_FORM, "name": "kept"})
        assert form.model_extra is not None
        assert form.model_extra["name"] == "kept"

    def test_keeps_properties_outside_the_contract(self) -> None:
        form = FormV05.model_validate({**V05_FORM, "unknownKey": "kept"})
        assert form.model_extra is not None
        assert form.model_extra["unknownKey"] == "kept"

    def test_keeps_the_record_offset(self) -> None:
        form = FormV05.model_validate(
            {**V05_FORM, "createdAt": "2025-01-01T12:01:01-05:00"}
        )
        dumped = form.model_dump(mode="json", by_alias=True)
        assert dumped["createdAt"] == "2025-01-01T12:01:01-05:00"


# ############################################################################
# CompetitionV04
# ############################################################################


class TestCompetitionV04:
    def test_validates_openapi_example(self) -> None:
        competition = CompetitionV04.model_validate(V04_COMPETITION)
        assert str(competition.opportunity_id) == V04_COMPETITION["opportunityId"]
        assert competition.forms.forms["formA"].name == "Form A"

    @pytest.mark.parametrize("key", [*COMPETITION_COMMON_REQUIRED, "opportunityId"])
    def test_rejects_missing_required(self, key: str) -> None:
        with pytest.raises(ValidationError):
            CompetitionV04.model_validate(without(V04_COMPETITION, key))

    def test_rejects_opportunity_without_opportunity_id(self) -> None:
        with pytest.raises(ValidationError):
            CompetitionV04.model_validate(
                {
                    **without(V04_COMPETITION, "opportunityId"),
                    "opportunity": {
                        "id": V04_COMPETITION["opportunityId"],
                        "title": "Opportunity",
                    },
                }
            )

    def test_validates_opportunity_id_by_field_name(self) -> None:
        data = {
            **without(V04_COMPETITION, "opportunityId"),
            "opportunity_id": V04_COMPETITION["opportunityId"],
        }
        competition = CompetitionV04.model_validate(data)
        assert str(competition.opportunity_id) == V04_COMPETITION["opportunityId"]

    def test_rejects_non_iso_created_at(self) -> None:
        with pytest.raises(ValidationError):
            CompetitionV04.model_validate({**V04_COMPETITION, "createdAt": "yesterday"})

    def test_rejects_status_value_outside_the_options(self) -> None:
        with pytest.raises(ValidationError):
            CompetitionV04.model_validate(
                {**V04_COMPETITION, "status": {"value": "bogus"}}
            )

    def test_rejects_nested_form_missing_name(self) -> None:
        with pytest.raises(ValidationError):
            CompetitionV04.model_validate(
                with_forms(V04_COMPETITION, {"formA": without(V04_FORM, "name")})
            )

    def test_validates_empty_forms_record(self) -> None:
        competition = CompetitionV04.model_validate(with_forms(V04_COMPETITION, {}))
        assert competition.forms.forms == {}

    def test_keeps_properties_outside_the_contract_on_the_competition(self) -> None:
        competition = CompetitionV04.model_validate(
            {**V04_COMPETITION, "unknownKey": "kept"}
        )
        assert competition.model_extra is not None
        assert competition.model_extra["unknownKey"] == "kept"

    def test_keeps_properties_outside_the_contract_on_the_forms_wrapper(self) -> None:
        forms = {**V04_COMPETITION["forms"], "unknownKey": "kept"}
        competition = CompetitionV04.model_validate({**V04_COMPETITION, "forms": forms})
        assert competition.forms.model_extra is not None
        assert competition.forms.model_extra["unknownKey"] == "kept"

    def test_keeps_properties_outside_the_contract_on_a_nested_form(self) -> None:
        competition = CompetitionV04.model_validate(
            with_forms(V04_COMPETITION, {"formA": {**V04_FORM, "unknownKey": "kept"}})
        )
        form_extra = competition.forms.forms["formA"].model_extra
        assert form_extra is not None
        assert form_extra["unknownKey"] == "kept"

    def test_reads_explicit_null_status_optionals_as_omitted(self) -> None:
        for status in (
            {"value": "open", "customValue": None, "description": None},
            {"value": "open", "custom_value": None},
        ):
            competition = CompetitionV04.model_validate(
                {**V04_COMPETITION, "status": status}
            )
            assert "custom_value" not in competition.status.model_fields_set
            assert "description" not in competition.status.model_fields_set
            dumped = competition.model_dump(
                mode="json", by_alias=True, exclude_unset=True
            )
            assert dumped["status"] == {"value": "open"}

    def test_round_trips_wire_keys(self) -> None:
        competition = CompetitionV04.model_validate(V04_COMPETITION)
        dumped = competition.model_dump(mode="json", by_alias=True, exclude_unset=True)
        assert dumped["opportunityId"] == V04_COMPETITION["opportunityId"]
        assert dumped["createdAt"] == V04_COMPETITION["createdAt"]
        assert "opportunity_id" not in dumped and "created_at" not in dumped
        assert dumped.keys() == V04_COMPETITION.keys()


# ############################################################################
# CompetitionV05
# ############################################################################


class TestCompetitionV05:
    def test_validates_openapi_example(self) -> None:
        competition = CompetitionV05.model_validate(V05_COMPETITION)
        assert competition.opportunity.title == "Small business grant program"
        assert competition.forms.forms["formA"].title == "Form A"

    @pytest.mark.parametrize("key", ["id", "title"])
    def test_rejects_opportunity_missing_key(self, key: str) -> None:
        opportunity = without(V05_COMPETITION["opportunity"], key)
        with pytest.raises(ValidationError):
            CompetitionV05.model_validate(
                {**V05_COMPETITION, "opportunity": opportunity}
            )

    @pytest.mark.parametrize("key", [*COMPETITION_COMMON_REQUIRED, "opportunity"])
    def test_rejects_missing_required(self, key: str) -> None:
        with pytest.raises(ValidationError):
            CompetitionV05.model_validate(without(V05_COMPETITION, key))

    def test_rejects_opportunity_id_without_opportunity(self) -> None:
        with pytest.raises(ValidationError):
            CompetitionV05.model_validate(
                {
                    **without(V05_COMPETITION, "opportunity"),
                    "opportunityId": V05_COMPETITION["opportunity"]["id"],
                }
            )

    def test_rejects_nested_form_missing_title(self) -> None:
        with pytest.raises(ValidationError):
            CompetitionV05.model_validate(
                with_forms(V05_COMPETITION, {"formA": without(V05_FORM, "title")})
            )

    def test_validates_empty_forms_record(self) -> None:
        competition = CompetitionV05.model_validate(with_forms(V05_COMPETITION, {}))
        assert competition.forms.forms == {}

    def test_keeps_properties_outside_the_contract_on_the_competition(self) -> None:
        competition = CompetitionV05.model_validate(
            {**V05_COMPETITION, "unknownKey": "kept"}
        )
        assert competition.model_extra is not None
        assert competition.model_extra["unknownKey"] == "kept"

    def test_keeps_properties_outside_the_contract_on_the_forms_wrapper(self) -> None:
        forms = {**V05_COMPETITION["forms"], "unknownKey": "kept"}
        competition = CompetitionV05.model_validate({**V05_COMPETITION, "forms": forms})
        assert competition.forms.model_extra is not None
        assert competition.forms.model_extra["unknownKey"] == "kept"

    def test_keeps_properties_outside_the_contract_on_a_nested_form(self) -> None:
        competition = CompetitionV05.model_validate(
            with_forms(V05_COMPETITION, {"formA": {**V05_FORM, "unknownKey": "kept"}})
        )
        form_extra = competition.forms.forms["formA"].model_extra
        assert form_extra is not None
        assert form_extra["unknownKey"] == "kept"

    def test_rejects_unknown_keys_inside_opportunity(self) -> None:
        opportunity = {**V05_COMPETITION["opportunity"], "unknownKey": "rejected"}
        with pytest.raises(ValidationError):
            CompetitionV05.model_validate(
                {**V05_COMPETITION, "opportunity": opportunity}
            )

    def test_round_trips_wire_keys(self) -> None:
        competition = CompetitionV05.model_validate(V05_COMPETITION)
        dumped = competition.model_dump(mode="json", by_alias=True, exclude_unset=True)
        assert dumped["opportunity"] == V05_COMPETITION["opportunity"]
        assert dumped["lastModifiedAt"] == V05_COMPETITION["lastModifiedAt"]
        assert dumped.keys() == V05_COMPETITION.keys()

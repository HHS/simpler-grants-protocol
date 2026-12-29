"""Tests for the base behavior shared by the TypeSpec-generated models."""

from datetime import date, datetime, time, timedelta, timezone
from typing import Union, get_args, get_origin

import pytest
from pydantic import AwareDatetime, BaseModel, ValidationError

import common_grants_sdk.schemas as stable_schemas
import common_grants_sdk.schemas.pydantic as stable_pydantic
from common_grants_sdk.extensions.specs import CustomFieldSpec
from common_grants_sdk.schemas.generated import v0_5_0, v0_6_0
from common_grants_sdk.schemas.generated.registry import ROUTES, SCHEMAS, Version
from common_grants_sdk.schemas.pydantic import (
    CustomField as HandwrittenCustomField,
    CustomFieldType,
    OppSortBy,
    OppSorting as HandwrittenOppSorting,
    SystemMetadata as HandwrittenSystemMetadata,
)
from common_grants_sdk.schemas.pydantic.base import (
    _UTC_DATETIME_ATTRS,
    _annotation_contains,
    ExtensibleMixin,
    GeneratedCommonGrantsBase,
)

OPPORTUNITY = {
    "id": "ac201443-5480-4e36-9799-a39765225153",
    "title": "Research Grant",
    "description": "Funding for research projects",
    "status": {"value": "open"},
    "createdAt": "2025-01-01T00:00:00Z",
    "lastModifiedAt": "2025-01-01T00:00:00Z",
}


def test_generated_bases_stay_internal():
    for module in (stable_schemas, stable_pydantic):
        assert not hasattr(module, "GeneratedCommonGrantsBase")
        assert not hasattr(module, "ExtensibleMixin")


def test_every_generated_version_builds_on_the_generated_base():
    for version, module in SCHEMAS.items():
        assert issubclass(module.OpportunityBase, GeneratedCommonGrantsBase), version
        assert issubclass(module.OpportunityBase, ExtensibleMixin), version


def test_rejects_an_instance_from_another_version():
    old = v0_5_0.SystemMetadata.model_validate(OPPORTUNITY)
    with pytest.raises(ValidationError, match="go through the wire"):
        v0_6_0.SystemMetadata.model_validate(old)


@pytest.mark.parametrize(
    ("instance", "target"),
    [
        (
            HandwrittenSystemMetadata(
                created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
                last_modified_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
            ),
            v0_6_0.SystemMetadata,
        ),
        # Subclasses pydantic.BaseModel directly, not CommonGrantsBaseModel.
        (HandwrittenOppSorting(sort_by=OppSortBy.TITLE), v0_6_0.OppSorting),
    ],
)
def test_rejects_a_handwritten_instance(instance: BaseModel, target: type[BaseModel]):
    with pytest.raises(ValidationError, match="go through the wire"):
        target.model_validate(instance)


def test_accepts_a_handwritten_custom_field():
    field = HandwrittenCustomField(
        name="legacyId", field_type=CustomFieldType.INTEGER, value=5
    )
    converted = v0_6_0.CustomField.model_validate(field)
    assert converted.value == 5
    assert "description" not in converted.model_fields_set


def test_same_version_promotion_keeps_unset_fields_unset():
    base = v0_6_0.OpportunityBase.model_validate(OPPORTUNITY)
    details = v0_6_0.OpportunityDetails.model_validate(base)
    assert details.model_fields_set == base.model_fields_set
    assert "awards" not in details.model_dump(mode="json", by_alias=True)


@pytest.mark.parametrize("version", SCHEMAS)
def test_null_on_an_optional_property_reads_as_omitted(version: Version):
    opp = SCHEMAS[version].OpportunityBase.model_validate(
        {**OPPORTUNITY, "source": None, "keyDates": None}
    )
    assert not {"source", "key_dates"} & opp.model_fields_set
    assert not {"source", "keyDates"} & opp.model_dump(mode="json").keys()


def test_null_on_an_optional_route_body_property_reads_as_omitted():
    body = ROUTES["0.6.0"]["opportunities"]["search"].body
    assert body is not None
    assert body.model_validate({"search": None}).model_fields_set == set()


def test_null_custom_field_value_is_kept():
    field = v0_6_0.CustomField.model_validate(
        {"name": "legacyId", "fieldType": "integer", "value": None}
    )
    assert field.model_dump(mode="json")["value"] is None


def test_rejects_a_time_with_an_offset():
    event = {"name": "Close", "eventType": "singleDate", "date": "2025-01-01"}
    with pytest.raises(ValidationError):
        v0_6_0.SingleDateEvent.model_validate({**event, "time": "17:00:00+01:00"})
    with pytest.raises(ValidationError, match="plain clock time"):
        v0_6_0.SingleDateEvent.model_validate(
            {**event, "time": time(17, tzinfo=timezone.utc)}
        )


def test_normalizes_utc_timestamps_but_keeps_filter_offsets():
    meta = v0_6_0.SystemMetadata.model_validate(
        {
            "createdAt": "2025-01-01T05:00:00+05:00",
            "lastModifiedAt": "2025-01-01T00:00:00Z",
        }
    )
    assert (
        meta.model_dump(mode="json", by_alias=True)["createdAt"]
        == "2025-01-01T00:00:00Z"
    )

    retirement = v0_6_0.VersionRetirement.model_validate(
        {"deprecation": "2026-12-01T01:00:00+01:00"}
    )
    assert retirement.deprecation.utcoffset() == timedelta(0)

    comparison = v0_6_0.DateComparisonFilter.model_validate(
        {"operator": "gt", "value": "2025-01-01T05:00:00+05:00"}
    )
    assert comparison.value.utcoffset() == timedelta(hours=5)
    assert v0_6_0.DateComparisonFilter.model_validate(
        {"operator": "gt", "value": "2025-01-01"}
    ).value == date(2025, 1, 1)


def _is_timestamp_only(annotation: object) -> bool:
    """A field typed as a timestamp alone, not a date-or-timestamp filter union."""
    if not _annotation_contains(annotation, AwareDatetime):
        return False
    if get_origin(annotation) is Union:
        args = [arg for arg in get_args(annotation) if arg is not type(None)]
        return all(_annotation_contains(arg, AwareDatetime) for arg in args)
    return True


def _generated_models():
    """Every generated model class, from the schema modules and the route tables."""
    for version, module in SCHEMAS.items():
        for model in vars(module).values():
            if isinstance(model, type) and issubclass(model, GeneratedCommonGrantsBase):
                yield version, model
        for operations in ROUTES[version].values():
            for spec in operations.values():
                for model in (spec.path_params, spec.query, spec.body):
                    if model is not None:
                        yield version, model


def test_utc_attribute_list_covers_every_generated_timestamp():
    """`base.py` picks `utcDateTime` fields by name because the emitter maps
    `utcDateTime` and `offsetDateTime` to one type. A new timestamp in Core,
    on a model or a route parameter, fails here until its name is added to
    `_UTC_DATETIME_ATTRS`."""
    found = {
        (version, model.__name__, attr)
        for version, model in _generated_models()
        for attr, info in model.model_fields.items()
        if _is_timestamp_only(info.annotation)
    }
    assert found
    assert {attr for *_, attr in found} <= _UTC_DATETIME_ATTRS, sorted(
        entry for entry in found if entry[2] not in _UTC_DATETIME_ATTRS
    )


def test_extensible_models_carry_the_custom_field_helpers():
    typed = v0_6_0.OpportunityBase.with_custom_fields(
        custom_fields={"legacyId": CustomFieldSpec(field_type=CustomFieldType.INTEGER)},
        model_name="LegacyOpportunity",
    )
    opp = typed.model_validate(
        {
            **OPPORTUNITY,
            "customFields": {
                "legacyId": {"name": "legacyId", "fieldType": "integer", "value": 5}
            },
        }
    )
    assert opp.get_custom_field_value("legacyId", int) == 5

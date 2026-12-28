"""Experimental per-version opportunity schemas (Core 0.3.0, 0.4.0, 0.5.0 and 0.6.0).

Covers the experimental package's warning and lazy loading, each version's model
boundaries, declared-property parity with the published OpenAPI documents, and
the guards that keep stable SDK code free of experimental imports.
"""

from __future__ import annotations

import json
import warnings
from datetime import date, datetime, time, timezone
from types import ModuleType
from typing import Any, Optional

import pytest
import yaml
from pydantic import BaseModel, ValidationError

from common_grants_sdk.extensions import CustomField, CustomFieldSet
from common_grants_sdk.extensions.specs import CustomFieldSpec
from common_grants_sdk.schemas.pydantic import CustomFieldType

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from common_grants_sdk.experimental import ExperimentalWarning
    from common_grants_sdk.experimental.schemas import v0_3, v0_4, v0_5, v0_6

from .experimental_helpers import (
    PACKAGE_ROOT,
    SDK_ROOT,
    experimental_imports,
    module_name,
    run_python,
)
from .opportunity_v05_fixtures import AWARD_REFS, FUNDERS
from .versioned_opportunity_fixtures import (
    MINIMAL_OPPORTUNITY,
    REF,
    REF_WITH_IDENTIFIERS,
    RICH_OPPORTUNITY,
    TIMED_OPPORTUNITY,
    V05_ADDITIONS,
    VERSIONS,
    cases,
    details,
    opportunities,
    refs,
    wire,
)

OPENAPI_DIR = SDK_ROOT.parent.parent / "website" / "public" / "openapi"

V05_LINE = [v0_5, v0_6]
ALL_VERSIONS = list(VERSIONS.items())


# ############################################################
# Experimental package: warning and lazy loading
# ############################################################


class TestExperimentalPackage:
    def test_warning_is_a_user_warning(self):
        assert issubclass(ExperimentalWarning, UserWarning)

    @pytest.mark.parametrize(
        "statement",
        [
            "import common_grants_sdk.experimental",
            "import common_grants_sdk.experimental.schemas",
            "from common_grants_sdk.experimental.schemas import v0_4",
            "import common_grants_sdk.experimental.schemas.v0_6",
        ],
    )
    def test_import_emits_one_experimental_warning(self, statement: str):
        result = run_python(f"""
            import warnings
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                {statement}
            from common_grants_sdk.experimental import ExperimentalWarning
            hits = [w for w in caught if issubclass(w.category, ExperimentalWarning)]
            assert len(hits) == 1, [str(w.message) for w in caught]
            assert "may change in any minor release" in str(hits[0].message)
            """)
        assert result.returncode == 0, result.stderr

    def test_warning_is_visible_by_default(self):
        result = run_python("import common_grants_sdk.experimental")
        assert result.returncode == 0, result.stderr
        assert "ExperimentalWarning" in result.stderr
        assert "may change in any minor release" in result.stderr

    def test_warning_can_be_filtered(self):
        result = run_python("""
            import warnings
            warnings.filterwarnings(
                "ignore", message="common_grants_sdk.experimental"
            )
            from common_grants_sdk.experimental.schemas import v0_5
            """)
        assert result.returncode == 0, result.stderr
        assert "ExperimentalWarning" not in result.stderr

    def test_stable_package_import_does_not_warn_or_load_experimental(self):
        result = run_python("""
            import sys, warnings
            warnings.simplefilter("error")
            import common_grants_sdk
            import common_grants_sdk.schemas
            import common_grants_sdk.client
            import common_grants_sdk.extensions
            loaded = [m for m in sys.modules if m.startswith("common_grants_sdk.experimental")]
            assert loaded == [], loaded
            """)
        assert result.returncode == 0, result.stderr

    def test_schemas_barrel_loads_versions_lazily(self):
        result = run_python("""
            import sys, warnings
            warnings.simplefilter("ignore")
            import common_grants_sdk.experimental.schemas as schemas
            prefix = "common_grants_sdk.experimental.schemas."
            assert not [m for m in sys.modules if m.startswith(prefix)]
            v0_5 = schemas.v0_5
            assert v0_5.__name__ == prefix + "v0_5"
            assert sorted(m for m in sys.modules if m.startswith(prefix)) == [prefix + "v0_5"]
            assert schemas.v0_5 is v0_5
            """)
        assert result.returncode == 0, result.stderr

    def test_schemas_barrel_lists_versions(self):
        import common_grants_sdk.experimental.schemas as schemas

        assert schemas.__all__ == ["v0_3", "v0_4", "v0_5", "v0_6"]
        assert {"v0_3", "v0_4", "v0_5", "v0_6"} <= set(dir(schemas))
        assert schemas.v0_3 is v0_3
        assert schemas.v0_4 is v0_4

    def test_unknown_version_raises_attribute_error(self):
        import common_grants_sdk.experimental.schemas as schemas

        with pytest.raises(AttributeError, match="v0_2"):
            getattr(schemas, "v0_2")
        with pytest.raises(ImportError):
            exec("from common_grants_sdk.experimental.schemas import v0_7")


# ############################################################
# Module surface
# ############################################################

V04_ALL = {
    "OppRef",
    "OpportunityBase",
    "OpportunityDetails",
    "ApplicantType",
    "ApplicantTypeOptions",
    "OppFunding",
    "OppStatus",
    "OppStatusOptions",
    "OppTimeline",
    "CustomField",
    "CustomFieldType",
    "DateRangeEvent",
    "Event",
    "EventBase",
    "EventType",
    "Money",
    "OtherEvent",
    "SingleDateEvent",
    "SystemMetadata",
    "DecimalString",
    "ISODate",
    "ISOTime",
    "UTCDateTime",
}
V05_ADDED = {
    "Identifier",
    "IdentifierCollection",
    "IdentifierRegistry",
    "IdentifierStatus",
    "IdentifierValue",
    "SystemId",
    "OppIdAln",
    "OppIdFon",
    "OppIds",
    "OrgIdDuns",
    "OrgIdEin",
    "OrgIdUei",
    "OrgIds",
    "AwdIdFain",
    "AwdIds",
    "Duns",
    "EmployerTaxId",
    "SamUEI",
    "AwdRef",
    "OrgRef",
    "OrgRefCollection",
}


class TestModuleSurface:
    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_custom_field_type_matches_custom_field_and_spec(
        self, _, module: ModuleType
    ):
        # The same enum CustomField[V] and CustomFieldSpec are typed with.
        assert module.CustomFieldType is CustomFieldType

    def test_v0_3_exports(self):
        assert set(v0_3.__all__) == V04_ALL
        assert len(v0_3.__all__) == len(V04_ALL)

    def test_v0_4_exports(self):
        assert set(v0_4.__all__) == V04_ALL
        assert len(v0_4.__all__) == len(V04_ALL)

    def test_v0_5_exports(self):
        assert set(v0_5.__all__) == V04_ALL | V05_ADDED
        assert len(v0_5.__all__) == len(V04_ALL | V05_ADDED)

    def test_v0_6_exports(self):
        assert v0_6.__all__ == v0_5.__all__

    @pytest.mark.parametrize("module", [v0_3, v0_4, v0_5, v0_6])
    def test_every_export_resolves(self, module: ModuleType):
        for name in module.__all__:
            assert getattr(module, name) is not None, name

    @pytest.mark.parametrize(
        "module, generated_name",
        [
            (v0_3, "v0_3_0"),
            (v0_4, "v0_4_0"),
            (v0_5, "v0_5_0"),
            (v0_6, "v0_6_0"),
        ],
    )
    def test_version_modules_have_distinct_generated_models(
        self, module: ModuleType, generated_name: str
    ):
        from importlib import import_module

        from common_grants_sdk.schemas import pydantic as stable
        from common_grants_sdk.schemas.pydantic.base import GeneratedCommonGrantsBase

        generated = import_module(
            f"common_grants_sdk.schemas.generated.{generated_name}"
        )
        assert not issubclass(stable.OpportunityBase, GeneratedCommonGrantsBase)
        for name in ("OppRef", "OpportunityBase", "OpportunityDetails"):
            model = getattr(module, name)
            assert model is getattr(generated, name), name
            assert model is not getattr(stable, name), name
            assert issubclass(model, GeneratedCommonGrantsBase), name

        others = [m for m in (v0_3, v0_4, v0_5, v0_6) if m is not module]
        for other in others:
            for name in ("OppRef", "OpportunityBase", "OpportunityDetails"):
                assert getattr(module, name) is not getattr(other, name), name


# ############################################################
# Per-version model behavior
# ############################################################


class TestOppRef:
    @pytest.mark.parametrize("module", [v0_3, v0_4])
    def test_pre_v0_5_drops_identifiers(self, module: ModuleType):
        ref = module.OppRef.model_validate(REF_WITH_IDENTIFIERS)
        assert "identifiers" not in module.OppRef.model_fields
        assert wire(ref) == REF

    @pytest.mark.parametrize("module", [v0_3, v0_4])
    def test_pre_v0_5_drops_null_identifiers(self, module: ModuleType):
        ref = module.OppRef.model_validate({**REF, "identifiers": None})
        assert wire(ref) == REF

    @pytest.mark.parametrize("module", V05_LINE)
    def test_v0_5_line_accepts_identifiers(self, module: ModuleType):
        ref = module.OppRef.model_validate(REF_WITH_IDENTIFIERS)
        assert ref.identifiers is not None
        assert wire(ref) == REF_WITH_IDENTIFIERS

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_every_version_drops_unknown_properties(self, _, module: ModuleType):
        ref = module.OppRef.model_validate({**REF, "url": "https://example.org"})
        assert wire(ref) == REF

    @pytest.mark.parametrize("version, module", ALL_VERSIONS)
    def test_round_trip(self, version: str, module: ModuleType):
        for name, payload in refs(version).items():
            assert wire(module.OppRef.model_validate(payload)) == payload, name


class TestOpportunityBase:
    def test_v0_4_has_no_v05_fields(self):
        assert "identifiers" not in v0_4.OpportunityBase.model_fields
        assert "funders" not in v0_4.OpportunityBase.model_fields

    def test_v0_4_ignores_v05_additions(self):
        opp = v0_4.OpportunityBase.model_validate({**RICH_OPPORTUNITY, **V05_ADDITIONS})
        assert not hasattr(opp, "identifiers")
        assert not hasattr(opp, "funders")
        dumped = wire(opp)
        assert "identifiers" not in dumped
        assert "funders" not in dumped
        assert dumped == RICH_OPPORTUNITY

    def test_v0_4_ignores_invalid_v05_additions(self):
        # Not declared in v0.4, so their content is never validated.
        opp = v0_4.OpportunityBase.model_validate(
            {**MINIMAL_OPPORTUNITY, "funders": "not an object", "identifiers": []}
        )
        assert wire(opp) == MINIMAL_OPPORTUNITY

    @pytest.mark.parametrize("module", V05_LINE)
    def test_v0_5_line_validates_and_serializes_additions(self, module: ModuleType):
        payload = {**RICH_OPPORTUNITY, **V05_ADDITIONS}
        opp = module.OpportunityBase.model_validate(payload)
        assert opp.identifiers is not None
        assert opp.funders is not None
        assert opp.funders.primary.name == FUNDERS["primary"]["name"]
        assert wire(opp) == payload

    @pytest.mark.parametrize("module", V05_LINE)
    def test_v0_5_line_rejects_malformed_additions(self, module: ModuleType):
        with pytest.raises(ValidationError):
            module.OpportunityBase.model_validate(
                {**MINIMAL_OPPORTUNITY, "funders": {"otherOrgs": {}}}
            )
        with pytest.raises(ValidationError):
            module.OpportunityBase.model_validate(
                {**MINIMAL_OPPORTUNITY, "identifiers": []}
            )

    @pytest.mark.parametrize("version, module", ALL_VERSIONS)
    def test_round_trip(self, version: str, module: ModuleType):
        for name, payload in opportunities(version).items():
            opp = module.OpportunityBase.model_validate(payload)
            assert wire(opp) == payload, name

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_required_fields(self, _, module: ModuleType):
        for key in ("id", "title", "status", "description", "createdAt"):
            payload = {k: v for k, v in MINIMAL_OPPORTUNITY.items() if k != key}
            with pytest.raises(ValidationError):
                module.OpportunityBase.model_validate(payload)

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_native_date_and_time_types(self, _, module: ModuleType):
        opp = module.OpportunityBase.model_validate(
            {**TIMED_OPPORTUNITY, "lastModifiedAt": "2025-02-01T12:00:00+05:00"}
        )
        assert isinstance(opp.created_at, datetime)
        assert opp.created_at.tzinfo == timezone.utc
        # An offset timestamp is normalized to the UTC instant.
        assert opp.last_modified_at == datetime(2025, 2, 1, 7, 0, tzinfo=timezone.utc)
        assert wire(opp)["lastModifiedAt"] == "2025-02-01T07:00:00Z"
        assert opp.key_dates is not None
        close = opp.key_dates.close_date
        assert type(close.date) is date
        assert type(close.time) is time
        assert close.time.tzinfo is None
        range_event = opp.key_dates.other_dates["questionPeriod"]
        assert type(range_event.start_date) is date

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_rejects_offset_times_and_naive_timestamps(self, _, module: ModuleType):
        offset_time = {
            **RICH_OPPORTUNITY,
            "keyDates": {
                "closeDate": {
                    "name": "Deadline",
                    "eventType": "singleDate",
                    "date": "2025-04-30",
                    "time": "17:00:00Z",
                }
            },
        }
        with pytest.raises(ValidationError):
            module.OpportunityBase.model_validate(offset_time)
        with pytest.raises(ValidationError):
            module.OpportunityBase.model_validate(
                {**MINIMAL_OPPORTUNITY, "createdAt": "2025-01-15T09:30:00"}
            )

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_snake_case_construction(self, _, module: ModuleType):
        opp = module.OpportunityBase(
            id=MINIMAL_OPPORTUNITY["id"],
            title="Built in Python",
            description="Constructed by field name",
            status={"value": "forecasted"},
            created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
            last_modified_at=datetime(2025, 1, 2, tzinfo=timezone.utc),
        )
        assert wire(opp)["lastModifiedAt"] == "2025-01-02T00:00:00Z"


class TestOpportunityDetails:
    def test_v0_4_has_no_awards(self):
        assert "awards" not in v0_4.OpportunityDetails.model_fields
        detail = v0_4.OpportunityDetails.model_validate(
            {**MINIMAL_OPPORTUNITY, "awards": AWARD_REFS, "competitions": [{}]}
        )
        assert not hasattr(detail, "awards")
        assert wire(detail) == MINIMAL_OPPORTUNITY

    def test_v0_4_details_is_a_v0_4_base(self):
        assert issubclass(v0_4.OpportunityDetails, v0_4.OpportunityBase)
        assert set(v0_4.OpportunityDetails.model_fields) == set(
            v0_4.OpportunityBase.model_fields
        )

    @pytest.mark.parametrize("module", V05_LINE)
    def test_v0_5_line_validates_and_serializes_awards(self, module: ModuleType):
        payload = {**MINIMAL_OPPORTUNITY, "awards": AWARD_REFS}
        detail = module.OpportunityDetails.model_validate(payload)
        assert detail.awards is not None
        assert [a.title for a in detail.awards] == [a["title"] for a in AWARD_REFS]
        assert wire(detail) == payload

    @pytest.mark.parametrize("module", V05_LINE)
    def test_v0_5_line_rejects_malformed_awards(self, module: ModuleType):
        with pytest.raises(ValidationError):
            module.OpportunityDetails.model_validate(
                {**MINIMAL_OPPORTUNITY, "awards": [{"id": AWARD_REFS[0]["id"]}]}
            )

    @pytest.mark.parametrize("version, module", ALL_VERSIONS)
    def test_round_trip(self, version: str, module: ModuleType):
        for name, payload in details(version).items():
            detail = module.OpportunityDetails.model_validate(payload)
            assert wire(detail) == payload, name

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_from_base_instance_keeps_unset_fields_unset(self, _, module: ModuleType):
        base = module.OpportunityBase.model_validate(MINIMAL_OPPORTUNITY)
        detail = module.OpportunityDetails.model_validate(base)
        assert isinstance(detail, module.OpportunityDetails)
        assert wire(detail) == MINIMAL_OPPORTUNITY

    def test_v0_4_from_rich_base_instance(self):
        base = v0_4.OpportunityBase.model_validate(RICH_OPPORTUNITY)
        detail = v0_4.OpportunityDetails.model_validate(base)
        assert wire(detail) == RICH_OPPORTUNITY
        same = v0_4.OpportunityDetails.model_validate(detail)
        assert wire(same) == RICH_OPPORTUNITY

    def test_v0_4_details_reads_a_v0_5_record_without_additions(self):
        newer = v0_5.OpportunityBase.model_validate(
            {**MINIMAL_OPPORTUNITY, **V05_ADDITIONS}
        )
        detail = v0_4.OpportunityDetails.model_validate(wire(newer))
        assert wire(detail) == MINIMAL_OPPORTUNITY


class OpportunityFields(CustomFieldSet):
    priority_score: Optional[CustomField[int]] = None


class TestCustomFields:
    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_typed_custom_fields_generic(self, _, module: ModuleType):
        class ModuleScopedFields(CustomFieldSet):
            priority_score: Optional[module.CustomField[int]] = None  # type: ignore[name-defined]

        for fields_cls in (OpportunityFields, ModuleScopedFields):
            typed = module.OpportunityBase[fields_cls]
            opp = typed.model_validate(RICH_OPPORTUNITY)
            assert opp.custom_fields is not None
            assert opp.custom_fields.priority_score is not None
            assert opp.custom_fields.priority_score.value == 7
            assert wire(opp) == RICH_OPPORTUNITY

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_typed_custom_fields_reject_wrong_value_type(self, _, module: ModuleType):
        typed = module.OpportunityBase[OpportunityFields]
        payload = {
            **MINIMAL_OPPORTUNITY,
            "customFields": {
                "priorityScore": {
                    "name": "priorityScore",
                    "fieldType": "integer",
                    "value": "high",
                }
            },
        }
        with pytest.raises(ValidationError):
            typed.model_validate(payload)

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_typed_details_generic(self, _, module: ModuleType):
        typed = module.OpportunityDetails[OpportunityFields]
        detail = typed.model_validate(RICH_OPPORTUNITY)
        assert detail.custom_fields.priority_score.value == 7

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_with_custom_fields(self, _, module: ModuleType):
        model = module.OpportunityBase.with_custom_fields(
            custom_fields={
                "priorityScore": CustomFieldSpec(
                    field_type=CustomFieldType.INTEGER, value=int
                )
            },
            model_name="VersionedOpportunity",
        )
        assert issubclass(model, module.OpportunityBase)
        opp = model.model_validate(RICH_OPPORTUNITY)
        assert opp.custom_fields.priority_score.value == 7
        assert opp.get_custom_field_value("priorityScore", int) == 7
        if module in (v0_3, v0_4):
            assert "funders" not in model.model_fields
        else:
            assert "funders" in model.model_fields

    def test_with_custom_fields_wire_dump_omits_unset_and_null_optionals(self):
        model = v0_5.OpportunityBase.with_custom_fields(
            custom_fields={
                "priorityScore": CustomFieldSpec(
                    field_type=CustomFieldType.INTEGER, value=int
                )
            },
            model_name="VersionedOpportunityWire",
        )
        opp = model.model_validate(
            {
                **MINIMAL_OPPORTUNITY,
                "funding": None,
                "customFields": {
                    "priorityScore": {
                        "name": "priorityScore",
                        "fieldType": "integer",
                        "schema": "https://example.com/score.json",
                        "description": None,
                        "value": None,
                        "unknownProp": "dropped",
                    },
                    "extraNote": {
                        "name": "extraNote",
                        "fieldType": "string",
                        "schema": None,
                        "description": None,
                        "value": None,
                        "unknownProp": "dropped",
                    },
                },
            }
        )
        expected_custom_fields = {
            "priorityScore": {
                "name": "priorityScore",
                "fieldType": "integer",
                "schema": "https://example.com/score.json",
                "value": None,
            },
            "extraNote": {
                "name": "extraNote",
                "fieldType": "string",
                "value": None,
            },
        }
        dumped = wire(opp)
        assert "funding" not in dumped
        assert dumped["customFields"] == expected_custom_fields

        full_dump = opp.model_dump(mode="json", by_alias=True)
        assert full_dump["customFields"] == expected_custom_fields

        default_dump = opp.model_dump(mode="json")
        assert "funding" not in default_dump
        assert default_dump["customFields"] == expected_custom_fields

        assert (
            json.loads(opp.model_dump_json())["customFields"] == expected_custom_fields
        )

        ser_schema = model.model_json_schema(by_alias=True, mode="serialization")
        cf_prop = ser_schema["properties"]["customFields"]
        assert cf_prop.get("type") != "null"
        assert {"type": "null"} not in cf_prop.get("anyOf", [])
        for name, definition in ser_schema["$defs"].items():
            for prop_name, prop in definition.get("properties", {}).items():
                if prop_name != "value":
                    assert {"type": "null"} not in prop.get("anyOf", []), (
                        name,
                        prop_name,
                    )

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    @pytest.mark.parametrize(("entry", "value"), [({"value": 7}, 7), ({}, None)])
    def test_with_custom_fields_sends_required_properties_filled_from_the_spec(
        self, _, module: ModuleType, entry: dict[str, Any], value: Optional[int]
    ):
        model = self._typed_model(module, "VersionedOpportunityTerse")
        opp = model.model_validate(
            {**MINIMAL_OPPORTUNITY, "customFields": {"priorityScore": entry}}
        )
        expected = {
            "priorityScore": {
                "name": "priorityScore",
                "fieldType": "integer",
                "value": value,
            }
        }
        assert wire(opp)["customFields"] == expected
        details = module.OpportunityDetails.model_validate(opp)
        assert wire(details)["customFields"] == expected

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_with_custom_fields_accepts_custom_field_instances(
        self, _, module: ModuleType
    ):
        model = module.OpportunityBase.with_custom_fields(
            custom_fields={
                "priorityScore": CustomFieldSpec(
                    field_type=CustomFieldType.INTEGER, value=int
                )
            },
            model_name="VersionedOpportunityInstances",
        )
        opp = model.model_validate(
            {
                **MINIMAL_OPPORTUNITY,
                "customFields": {
                    "priorityScore": module.CustomField(
                        name="priorityScore",
                        field_type=module.CustomFieldType.INTEGER,
                        value=7,
                    ),
                    "extraNote": module.CustomField(
                        name="extraNote",
                        field_type=module.CustomFieldType.STRING,
                        schema_url="https://example.com/note.json",
                        value="hi",
                    ),
                },
            }
        )
        assert opp.get_custom_field_value("priorityScore", int) == 7
        assert wire(opp)["customFields"] == {
            "priorityScore": {
                "name": "priorityScore",
                "fieldType": "integer",
                "value": 7,
            },
            "extraNote": {
                "name": "extraNote",
                "fieldType": "string",
                "schema": "https://example.com/note.json",
                "value": "hi",
            },
        }

    @staticmethod
    def _typed_model(module: ModuleType, model_name: str) -> Any:
        return module.OpportunityBase.with_custom_fields(
            custom_fields={
                "priorityScore": CustomFieldSpec(
                    field_type=CustomFieldType.INTEGER, value=int
                )
            },
            model_name=model_name,
        )

    def _typed_opportunity(self, module: ModuleType, model_name: str) -> Any:
        return self._typed_model(module, model_name).model_validate(
            {
                **MINIMAL_OPPORTUNITY,
                "customFields": {
                    "priorityScore": {
                        "name": "priorityScore",
                        "fieldType": "integer",
                        "value": 7,
                    },
                    "extraNote": {
                        "name": "extraNote",
                        "fieldType": "string",
                        "value": "x",
                    },
                },
            }
        )

    def test_with_custom_fields_rejects_other_version_instances(self):
        from types import MappingProxyType

        from common_grants_sdk.schemas.generated import v0_4_0

        target = self._typed_model(v0_5, "VersionedOpportunityTarget")
        other = self._typed_opportunity(v0_4, "VersionedOpportunityOther")
        generated_entry = v0_4_0.CustomField.model_validate(
            {"name": "extraNote", "fieldType": "integer", "value": 7}
        )

        class Unrelated(BaseModel):
            # Has every CustomField attribute, so from_attributes would read it.
            name: str
            field_type: str
            value: int
            schema_url: Optional[str] = None
            description: Optional[str] = None

        rejected = {
            "container": other.custom_fields,
            "typed entry": {"priorityScore": other.custom_fields.priority_score},
            "extra entry": {"extraNote": other.custom_fields.model_extra["extraNote"]},
            "generated entry": {"extraNote": generated_entry},
            "generated entry in a mapping": MappingProxyType(
                {"extraNote": generated_entry}
            ),
            "unrelated container": Unrelated(
                name="extraNote", field_type="integer", value=7
            ),
            "unrelated entry": {
                "priorityScore": Unrelated(
                    name="priorityScore", field_type="integer", value=7
                ),
                "extraNote": Unrelated(name="extraNote", field_type="integer", value=7),
            },
        }
        for label, custom_fields in rejected.items():
            try:
                target.model_validate(
                    {**MINIMAL_OPPORTUNITY, "customFields": custom_fields}
                )
            except ValidationError as error:
                assert "go through the wire" in str(error), label
            else:
                pytest.fail(f"{label} was accepted")

        # The untyped generated model holds the same boundary for these entries.
        for label, entry in {
            "typed entry": other.custom_fields.priority_score,
            "extra entry": other.custom_fields.model_extra["extraNote"],
        }.items():
            with pytest.raises(ValidationError, match="go through the wire"):
                v0_5.OpportunityBase.model_validate(
                    {**MINIMAL_OPPORTUNITY, "customFields": {"k": entry}}
                )
            converted = v0_4.OpportunityBase.model_validate(
                {**MINIMAL_OPPORTUNITY, "customFields": {"k": entry}}
            )
            assert converted.custom_fields is not None, label

    def test_with_custom_fields_converts_same_version_instances(self):
        from common_grants_sdk.schemas.generated import v0_5_0

        target = self._typed_model(v0_5, "VersionedOpportunitySameTarget")
        source = self._typed_opportunity(v0_5, "VersionedOpportunitySameSource")
        expected = wire(source)["customFields"]

        from_container = target.model_validate(
            {**MINIMAL_OPPORTUNITY, "customFields": source.custom_fields}
        )
        assert wire(from_container)["customFields"] == expected

        from_entries = target.model_validate(
            {
                **MINIMAL_OPPORTUNITY,
                "customFields": {
                    "priorityScore": source.custom_fields.priority_score,
                    "extraNote": v0_5_0.CustomField.model_validate(
                        expected["extraNote"]
                    ),
                },
            }
        )
        assert wire(from_entries)["customFields"] == expected


class TestCrossVersionRejection:
    @pytest.mark.parametrize("other", V05_LINE)
    @pytest.mark.parametrize("source_attr", ["OpportunityBase", "OpportunityDetails"])
    @pytest.mark.parametrize("target_attr", ["OpportunityBase", "OpportunityDetails"])
    def test_cross_version_opportunity_instances_raise_validation_error(
        self, other: ModuleType, source_attr: str, target_attr: str
    ):
        old = getattr(v0_4, source_attr).model_validate(MINIMAL_OPPORTUNITY)
        newer = getattr(other, source_attr).model_validate(
            {**MINIMAL_OPPORTUNITY, **V05_ADDITIONS}
        )

        with pytest.raises(ValidationError, match="exclude_unset=True"):
            getattr(other, target_attr).model_validate(old)
        with pytest.raises(ValidationError, match="exclude_unset=True"):
            getattr(v0_4, target_attr).model_validate(newer)

    @pytest.mark.parametrize("other", V05_LINE)
    def test_cross_version_typed_and_runtime_custom_field_models_raise_validation_error(
        self, other: ModuleType
    ):
        old = v0_4.OpportunityBase.model_validate(MINIMAL_OPPORTUNITY)
        newer = other.OpportunityBase.model_validate(MINIMAL_OPPORTUNITY)
        spec = {
            "priorityScore": CustomFieldSpec(
                field_type=CustomFieldType.INTEGER, value=int
            )
        }
        v04_runtime = v0_4.OpportunityBase.with_custom_fields(
            custom_fields=spec, model_name="V04RuntimeOpp"
        )
        v05_runtime = other.OpportunityBase.with_custom_fields(
            custom_fields=spec, model_name="V05RuntimeOpp"
        )

        with pytest.raises(ValidationError):
            other.OpportunityBase[OpportunityFields].model_validate(old)
        with pytest.raises(ValidationError):
            other.OpportunityDetails[OpportunityFields].model_validate(old)
        with pytest.raises(ValidationError):
            v0_4.OpportunityBase[OpportunityFields].model_validate(newer)
        with pytest.raises(ValidationError):
            v0_4.OpportunityDetails[OpportunityFields].model_validate(newer)
        with pytest.raises(ValidationError):
            v04_runtime.model_validate(newer)
        with pytest.raises(ValidationError):
            v05_runtime.model_validate(old)

    def test_stable_response_envelope_rejects_v0_4_opportunity_with_field_location(
        self,
    ):
        from common_grants_sdk.schemas import OpportunityResponse

        old = v0_4.OpportunityBase.model_validate(MINIMAL_OPPORTUNITY)
        with pytest.raises(ValidationError, match="exclude_unset=True") as exc_info:
            OpportunityResponse(status=200, message="Success", data=old)  # type: ignore[arg-type]
        assert exc_info.value.errors()[0]["loc"] == ("data",)

    def test_unions_of_versioned_models_resolve_in_either_order(self):
        from typing import Union

        from pydantic import BaseModel

        class V04First(BaseModel):
            opp: Union[v0_4.OpportunityBase, v0_5.OpportunityBase]
            ref: Union[v0_4.OppRef, v0_5.OppRef]

        class V05First(BaseModel):
            opp: Union[v0_5.OpportunityBase, v0_4.OpportunityBase]
            ref: Union[v0_5.OppRef, v0_4.OppRef]

        old_opp = v0_4.OpportunityBase.model_validate(MINIMAL_OPPORTUNITY)
        new_opp = v0_5.OpportunityBase.model_validate(MINIMAL_OPPORTUNITY)
        old_ref = v0_4.OppRef.model_validate(REF)
        new_ref = v0_5.OppRef.model_validate(REF_WITH_IDENTIFIERS)

        for container in (V04First, V05First):
            with_old = container(opp=old_opp, ref=old_ref)
            with_new = container(opp=new_opp, ref=new_ref)
            assert isinstance(with_old.opp, v0_4.OpportunityBase)
            assert isinstance(with_old.ref, v0_4.OppRef)
            assert isinstance(with_new.opp, v0_5.OpportunityBase)
            assert isinstance(with_new.ref, v0_5.OppRef)

    def test_validate_into_records_cross_version_model_as_error(self):
        from common_grants_sdk.extensions.schema import validate_into

        old = v0_4.OpportunityBase.model_validate(MINIMAL_OPPORTUNITY)
        out = validate_into(v0_5.OpportunityBase, old)
        assert out.result is old
        assert len(out.errors) == 1
        assert "exclude_unset=True" in str(out.errors[0])

    @pytest.mark.parametrize("other", V05_LINE)
    def test_cross_version_opp_ref_instances_raise_validation_error(
        self, other: ModuleType
    ):
        old_ref = v0_4.OppRef.model_validate(REF)
        newer_bare = other.OppRef.model_validate(REF)
        newer_with_ids = other.OppRef.model_validate(REF_WITH_IDENTIFIERS)

        with pytest.raises(ValidationError, match="exclude_unset=True"):
            other.OppRef.model_validate(old_ref)
        with pytest.raises(ValidationError, match="exclude_unset=True"):
            v0_4.OppRef.model_validate(newer_bare)
        with pytest.raises(ValidationError, match="exclude_unset=True"):
            v0_4.OppRef.model_validate(newer_with_ids)

    @pytest.mark.parametrize("other", V05_LINE)
    def test_wire_recipe_reads_across_versions_without_nulls(self, other: ModuleType):
        old = v0_4.OpportunityBase.model_validate(MINIMAL_OPPORTUNITY)
        newer = other.OpportunityBase.model_validate(
            {**MINIMAL_OPPORTUNITY, **V05_ADDITIONS}
        )

        assert wire(other.OpportunityBase.model_validate(wire(old))) == (
            MINIMAL_OPPORTUNITY
        )
        assert wire(other.OpportunityDetails.model_validate(wire(old))) == (
            MINIMAL_OPPORTUNITY
        )
        assert wire(v0_4.OpportunityBase.model_validate(wire(newer))) == (
            MINIMAL_OPPORTUNITY
        )
        assert wire(v0_4.OpportunityDetails.model_validate(wire(newer))) == (
            MINIMAL_OPPORTUNITY
        )

        old_ref = v0_4.OppRef.model_validate(REF)
        newer_ref = other.OppRef.model_validate(REF)
        assert wire(other.OppRef.model_validate(wire(old_ref))) == REF
        assert wire(v0_4.OppRef.model_validate(wire(newer_ref))) == REF

    @pytest.mark.parametrize("_, module", ALL_VERSIONS)
    def test_same_version_typed_base_and_plain_attribute_objects_still_validate(
        self, _, module: ModuleType
    ):
        base = module.OpportunityBase.model_validate(MINIMAL_OPPORTUNITY)
        typed = module.OpportunityBase[OpportunityFields].model_validate(base)
        assert wire(typed) == MINIMAL_OPPORTUNITY

        class PlainOpp:
            id = MINIMAL_OPPORTUNITY["id"]
            title = MINIMAL_OPPORTUNITY["title"]
            description = MINIMAL_OPPORTUNITY["description"]
            status = MINIMAL_OPPORTUNITY["status"]
            created_at = MINIMAL_OPPORTUNITY["createdAt"]
            last_modified_at = MINIMAL_OPPORTUNITY["lastModifiedAt"]

        from_plain = module.OpportunityBase.model_validate(PlainOpp())
        assert from_plain.title == MINIMAL_OPPORTUNITY["title"]

    def test_handwritten_opportunity_is_rejected_while_custom_field_converts(self):
        from common_grants_sdk.schemas import OpportunityBase as HandwrittenOpp

        handwritten = HandwrittenOpp.model_validate(MINIMAL_OPPORTUNITY)
        with pytest.raises(ValidationError, match="exclude_unset=True"):
            v0_4.OpportunityBase.model_validate(handwritten)

        opp = v0_4.OpportunityBase.model_validate(
            {
                **MINIMAL_OPPORTUNITY,
                "custom_fields": {
                    "priorityScore": v0_4.CustomField(
                        name="priorityScore",
                        field_type=CustomFieldType.INTEGER,
                        value=7,
                    )
                },
            }
        )
        assert opp.custom_fields is not None
        assert opp.custom_fields["priorityScore"].value == 7


# ############################################################
# Declared-property parity with the published OpenAPI documents
# ############################################################


def _resolve(spec: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    ref = schema.get("$ref")
    if ref is None:
        return schema
    assert ref.startswith("#/components/schemas/"), ref
    return spec["components"]["schemas"][ref.removeprefix("#/components/schemas/")]


def declared(spec: dict[str, Any], name: str) -> tuple[set[str], set[str]]:
    """The declared property names and required names of a component, ``allOf``
    parents included."""
    return _declared(spec, spec["components"]["schemas"][name])


def _declared(
    spec: dict[str, Any], schema: dict[str, Any]
) -> tuple[set[str], set[str]]:
    props = set(schema.get("properties", {}))
    required = set(schema.get("required", []))
    for parent in schema.get("allOf", []):
        parent_props, parent_required = _declared(spec, _resolve(spec, parent))
        props |= parent_props
        required |= parent_required
    return props, required


def wire_fields(model: Any) -> tuple[set[str], set[str]]:
    """The wire names and required wire names a Pydantic model declares, read
    from its own serialization-mode JSON schema."""
    schema = model.model_json_schema(by_alias=True, mode="serialization")
    validation = model.model_json_schema(by_alias=True, mode="validation")
    return set(schema["properties"]), set(validation.get("required", []))


@pytest.fixture(scope="module", params=list(VERSIONS))
def published(request) -> tuple[ModuleType, dict[str, Any]]:
    version = request.param
    path = OPENAPI_DIR / f"openapi.{version}.yaml"
    with path.open() as fh:
        return VERSIONS[version], yaml.safe_load(fh)


# Core declares ``competitions`` on OpportunityDetails; the Python models leave it
# unmodeled and ignore it like other unknown properties (out of scope for #1475).
UNMODELED = {"CommonGrants.Models.OpportunityDetails": {"competitions"}}


class TestPublishedParity:
    @pytest.mark.parametrize(
        "model_name, schema_name",
        [
            ("OppRef", "CommonGrants.Models.OppRef"),
            ("OpportunityBase", "CommonGrants.Models.OpportunityBase"),
            ("OpportunityDetails", "CommonGrants.Models.OpportunityDetails"),
        ],
    )
    def test_declared_properties_match(self, published, model_name, schema_name):
        module, spec = published
        if schema_name not in spec["components"]["schemas"]:
            pytest.skip(f"{schema_name} is not emitted in {module.__name__} OpenAPI")
        spec_props, spec_required = declared(spec, schema_name)
        model_props, model_required = wire_fields(getattr(module, model_name))
        unmodeled = UNMODELED.get(schema_name, set())
        assert unmodeled <= spec_props
        assert model_props == spec_props - unmodeled
        assert model_required == spec_required

    def test_version_boundaries_are_in_the_published_documents(self, published):
        module, spec = published
        base_props, _ = declared(spec, "CommonGrants.Models.OpportunityBase")
        detail_props, _ = declared(spec, "CommonGrants.Models.OpportunityDetails")
        has_v05 = module not in (v0_3, v0_4)
        assert ({"identifiers", "funders"} <= base_props) is has_v05
        assert ("awards" in detail_props) is has_v05
        if "CommonGrants.Models.OppRef" in spec["components"]["schemas"]:
            ref_props, _ = declared(spec, "CommonGrants.Models.OppRef")
            assert ("identifiers" in ref_props) is has_v05

    def test_oracle_cases_cover_every_version_and_schema(self):
        seen = {(c["version"], c["schemaName"], c["expect"]) for c in cases()}
        for version in VERSIONS:
            schemas = (
                ("OpportunityBase", "OpportunityDetails")
                if version == "0.3.0"
                else ("OpportunityBase", "OpportunityDetails", "OppRef")
            )
            for schema in schemas:
                name = f"CommonGrants.Models.{schema}"
                assert (version, name, "valid") in seen
                assert (version, name, "invalid") in seen
            assert (
                version,
                "CommonGrants.Models.OpportunityBase",
                "plain-time",
            ) in seen

    def test_oracle_pre_v05_valid_cases_carry_no_v05_properties(self):
        # Valid cases are serialized model output: a 0.3 or 0.4 case never carries
        # the v0.5 additions, even when the input did ("newer record ..." cases).
        for case in cases():
            if case["version"] in ("0.3.0", "0.4.0") and case["expect"] != "invalid":
                assert not {"identifiers", "funders", "awards"} & set(case["data"])


# ############################################################
# Boundary and backward-compatibility guards
# ############################################################

STABLE_PACKAGES = ("client", "extensions", "schemas", "utils")


class TestBoundaries:
    def test_stable_code_never_imports_experimental(self):
        files = [PACKAGE_ROOT / "__init__.py"] + [
            path
            for package in STABLE_PACKAGES
            for path in (PACKAGE_ROOT / package).rglob("*.py")
        ]
        assert len(files) > 20
        offenders = {
            module_name(path): hits
            for path in files
            if (hits := experimental_imports(path.read_text(), module_name(path)))
        }
        assert offenders == {}

    @pytest.mark.parametrize(
        "source, module, expected",
        [
            (
                "import common_grants_sdk.experimental",
                "common_grants_sdk.schemas.x",
                ["common_grants_sdk.experimental"],
            ),
            (
                "from common_grants_sdk.experimental.schemas import v0_4",
                "common_grants_sdk.client.x",
                [
                    "common_grants_sdk.experimental.schemas",
                    "common_grants_sdk.experimental.schemas.v0_4",
                ],
            ),
            (
                "from ..experimental import schemas",
                "common_grants_sdk.utils.x",
                [
                    "common_grants_sdk.experimental",
                    "common_grants_sdk.experimental.schemas",
                ],
            ),
            (
                "from ... import experimental",
                "common_grants_sdk.schemas.pydantic.x",
                ["common_grants_sdk.experimental"],
            ),
            (
                "from .. import fields",
                "common_grants_sdk.schemas.pydantic.models.x",
                [],
            ),
        ],
    )
    def test_scanner_detects_experimental_imports(self, source, module, expected):
        # Prove the guard bites for absolute and relative forms.
        assert experimental_imports(source, module) == expected

    def test_unversioned_models_are_unchanged(self):
        from common_grants_sdk.schemas import OppRef, OpportunityBase
        from common_grants_sdk.schemas import OpportunityDetails

        assert {"identifiers", "funders"} <= set(OpportunityBase.model_fields)
        assert "awards" in OpportunityDetails.model_fields
        assert "identifiers" in OppRef.model_fields
        opp = OpportunityBase.model_validate(
            {**MINIMAL_OPPORTUNITY, "funders": FUNDERS}
        )
        assert isinstance(opp.created_at, datetime)
        assert opp.funders is not None

    def test_unversioned_barrel_exposes_no_experimental_names(self):
        import common_grants_sdk.schemas.pydantic as stable

        assert "ExperimentalWarning" not in stable.__all__
        assert not [n for n in stable.__all__ if n.startswith(("v0_", "experimental"))]

"""Tests for the step-private ``CompetitionBase`` and ``FormBase`` migration models
(``common_grants_sdk.migrations.v0_4_v0_5.schemas``).

Covers the required-field boundaries of each version, validation of the
published OpenAPI ``CompetitionBase`` and ``FormBase`` examples, pass-through of
properties outside the contract, and that the models stay private to the
migration steps (not reachable from the public schema or experimental packages).
"""

import ast
import importlib
import warnings
from datetime import datetime, timezone
from pathlib import Path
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


# ############################################################################
# Privacy
# ############################################################################

MIGRATION_MODELS = [
    "OrganizationV03",
    "OrganizationV04",
    "OrganizationV05",
    "OrgStatusV05",
    "OrgRelationshipsV05",
    "FormV04",
    "FormV05",
    "FormsCollectionV04",
    "FormsCollectionV05",
    "CompetitionStatus",
    "CompetitionV04",
    "CompetitionV05",
]

PACKAGE_ROOT = Path(__file__).resolve().parents[2] / "common_grants_sdk"
MIGRATIONS_DIR = PACKAGE_ROOT / "migrations"
MIGRATIONS_MODULE = "common_grants_sdk.migrations"


def migrations_imports(source: str, module: str) -> list[str]:
    """Absolute names of every ``common_grants_sdk.migrations`` import in ``source``,
    the code of dotted ``module`` (``pkg.__init__`` for a package), with relative
    imports resolved. Comments and strings are not imports, so they never match."""
    package = module.split(".")[:-1]
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            targets = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            name = node.module or ""
            if node.level:
                base = package[: len(package) - node.level + 1]
                name = ".".join(base + ([name] if name else []))
            targets = [name] + [f"{name}.{alias.name}" for alias in node.names]
        else:
            continue
        found += [
            t
            for t in targets
            if t == MIGRATIONS_MODULE or t.startswith(f"{MIGRATIONS_MODULE}.")
        ]
    return found


def module_name(path: Path) -> str:
    return ".".join(path.relative_to(PACKAGE_ROOT.parent).with_suffix("").parts)


class TestMigrationModelPrivacy:
    @pytest.mark.parametrize(
        "module",
        [
            "common_grants_sdk",
            "common_grants_sdk.schemas",
            "common_grants_sdk.schemas.pydantic",
            "common_grants_sdk.experimental",
            "common_grants_sdk.experimental.schemas",
            "common_grants_sdk.migrations",
        ],
    )
    def test_public_packages_export_no_migration_model(self, module: str) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            imported = importlib.import_module(module)
        exported = set(getattr(imported, "__all__", [])) | set(vars(imported))
        assert exported.isdisjoint(MIGRATION_MODELS)

    def test_nothing_outside_migrations_imports_migrations(self) -> None:
        sources = [
            path
            for path in PACKAGE_ROOT.rglob("*.py")
            if MIGRATIONS_DIR not in path.parents
        ]
        assert sources
        for path in sources:
            source = path.read_text(encoding="utf-8")
            assert not migrations_imports(source, module_name(path)), path

    @pytest.mark.parametrize(
        ("source", "module", "caught"),
        [
            ("from . import migrations", "common_grants_sdk.__init__", True),
            ("from .. import migrations", "common_grants_sdk.schemas.__init__", True),
            ("from .. import migrations", "common_grants_sdk.schemas.base", True),
            ("from . import migrations", "common_grants_sdk.schemas.base", False),
            (
                "from common_grants_sdk.migrations import OrganizationV04",
                "common_grants_sdk.client.client",
                True,
            ),
            (
                "import common_grants_sdk.migrations.v0_4_v0_5",
                "common_grants_sdk.x",
                True,
            ),
            ("# see common_grants_sdk.migrations", "common_grants_sdk.__init__", False),
            (
                '"""Uses common_grants_sdk.migrations later."""',
                "common_grants_sdk.__init__",
                False,
            ),
        ],
    )
    def test_import_scanner(self, source: str, module: str, caught: bool) -> None:
        assert bool(migrations_imports(source, module)) is caught

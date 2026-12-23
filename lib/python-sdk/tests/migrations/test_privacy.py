"""Tests that the step-private migration models stay private to
``common_grants_sdk.migrations`` (neither exported from public packages nor
imported outside ``migrations/``).
"""

import importlib
import warnings

import pytest

from tests.schemas.experimental_helpers import PACKAGE_ROOT, imports_of, module_name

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

MIGRATIONS_DIR = PACKAGE_ROOT / "migrations"
MIGRATIONS_MODULE = "common_grants_sdk.migrations"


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
        # The scanner resolves relative imports, which a text search would miss.
        assert imports_of(
            "from . import migrations\n",
            "common_grants_sdk.__init__",
            MIGRATIONS_MODULE,
        )
        for path in sources:
            source = path.read_text(encoding="utf-8")
            assert not imports_of(source, module_name(path), MIGRATIONS_MODULE), path

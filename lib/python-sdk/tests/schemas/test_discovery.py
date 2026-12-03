"""Version discovery models, checked against the Core v0.6 discovery schemas.

Every case serializes with the documented wire recipe,
``model_dump(mode="json", by_alias=True, exclude_unset=True)``, so omitted optional
properties stay omitted and required ones must still appear.
"""

import importlib

import pytest
from pydantic import ValidationError

from common_grants_sdk.schemas.pydantic.models.discovery import (
    OperationVersions,
    UpcomingDefault,
    VersionDiscovery,
    VersionRetirement,
)

from .discovery_fixtures import (
    DISCOVERIES,
    MINIMAL,
    UNDECLARED_FIELDS,
    wire,
)

# ############################################################
# Public exports
# ############################################################

MODEL_NAMES = [
    "OperationVersions",
    "UpcomingDefault",
    "VersionDiscovery",
    "VersionRetirement",
]


@pytest.mark.parametrize(
    "module",
    [
        "common_grants_sdk.schemas",
        "common_grants_sdk.schemas.pydantic",
        "common_grants_sdk.schemas.pydantic.models",
    ],
)
@pytest.mark.parametrize("name", MODEL_NAMES)
def test_models_are_exported(module, name):
    assert getattr(importlib.import_module(module), name) is not None


@pytest.mark.parametrize(
    "module", ["common_grants_sdk.schemas", "common_grants_sdk.schemas.pydantic"]
)
def test_protocol_version_is_exported(module):
    assert getattr(importlib.import_module(module), "ProtocolVersion") is not None


# ############################################################
# Round trips
# ############################################################


@pytest.mark.parametrize("payload", DISCOVERIES.values(), ids=DISCOVERIES.keys())
def test_fixtures_round_trip(payload):
    assert wire(VersionDiscovery.model_validate(payload)) == payload


def test_snake_case_construction():
    model = VersionDiscovery(versions=["0.4.0"], default_version="0.4.0")

    assert wire(model) == MINIMAL


def test_undeclared_fields_are_kept_at_every_level():
    assert wire(VersionDiscovery.model_validate(UNDECLARED_FIELDS)) == UNDECLARED_FIELDS


def test_exclude_unset_omits_absent_optionals():
    dumped = wire(VersionDiscovery.model_validate(MINIMAL))

    assert set(dumped) == {"versions", "defaultVersion"}


# ############################################################
# Validation
# ############################################################


@pytest.mark.parametrize("key", ["v0.3.0", "0.3", "01.0.0", "0.3.0\n"])
def test_deprecated_key_must_be_a_protocol_version(key):
    payload = {
        **MINIMAL,
        "deprecated": {key: {"deprecation": "2026-12-01T00:00:00Z"}},
    }

    with pytest.raises(ValidationError):
        VersionDiscovery.model_validate(payload)


def test_empty_versions_fails():
    with pytest.raises(ValidationError):
        VersionDiscovery.model_validate({"versions": [], "defaultVersion": "0.4.0"})


@pytest.mark.parametrize(
    "payload",
    [
        {"versions": ["v0.4.0"], "defaultVersion": "0.4.0"},
        {"versions": ["0.4.0"], "defaultVersion": "0.4"},
    ],
)
def test_bad_protocol_version_fails(payload):
    with pytest.raises(ValidationError):
        VersionDiscovery.model_validate(payload)


@pytest.mark.parametrize(
    "payload",
    [{"defaultVersion": "0.4.0"}, {"versions": ["0.4.0"]}],
)
def test_missing_required_fields_fail(payload):
    with pytest.raises(ValidationError):
        VersionDiscovery.model_validate(payload)


def test_upcoming_default_requires_version_and_date():
    with pytest.raises(ValidationError):
        UpcomingDefault.model_validate({"version": "0.5.0"})
    with pytest.raises(ValidationError):
        UpcomingDefault.model_validate({"date": "2027-03-01T00:00:00Z"})


def test_version_retirement_requires_deprecation():
    with pytest.raises(ValidationError):
        VersionRetirement.model_validate({"sunset": "2027-06-01T00:00:00Z"})


def test_operation_versions_requires_default_version():
    with pytest.raises(ValidationError):
        OperationVersions.model_validate({"versions": ["0.4.0"]})


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (VersionDiscovery, {**MINIMAL, "upcomingDefault": None}),
        (VersionDiscovery, {**MINIMAL, "deprecated": None}),
        (VersionDiscovery, {**MINIMAL, "operations": None}),
        (OperationVersions, {**MINIMAL, "upcomingDefault": None, "deprecated": None}),
        (VersionRetirement, {"deprecation": "2026-12-01T00:00:00Z", "sunset": None}),
    ],
)
def test_explicit_null_optional_reads_as_omitted(model, payload):
    expected = {k: v for k, v in payload.items() if v is not None}

    assert wire(model.model_validate(payload)) == expected


def test_nested_null_optional_reads_as_omitted():
    payload = {
        **MINIMAL,
        "deprecated": {
            "0.3.0": {"deprecation": "2026-12-01T00:00:00Z", "sunset": None}
        },
    }

    assert wire(VersionDiscovery.model_validate(payload))["deprecated"] == {
        "0.3.0": {"deprecation": "2026-12-01T00:00:00Z"}
    }


def test_undeclared_null_is_kept():
    payload = {**MINIMAL, "someNewField": None}

    assert wire(VersionDiscovery.model_validate(payload)) == payload


# ############################################################
# Datetimes
# ############################################################


def test_deprecated_entry_without_sunset_omits_it():
    retirement = VersionRetirement.model_validate(
        {"deprecation": "2026-12-01T00:00:00Z"}
    )

    assert retirement.sunset is None
    assert wire(retirement) == {"deprecation": "2026-12-01T00:00:00Z"}


def test_naive_datetime_is_rejected():
    with pytest.raises(ValidationError):
        UpcomingDefault.model_validate(
            {"version": "0.5.0", "date": "2027-03-01T00:00:00"}
        )


def test_offset_datetime_is_normalized_to_utc():
    upcoming = UpcomingDefault.model_validate(
        {"version": "0.5.0", "date": "2027-03-01T05:00:00+05:00"}
    )

    assert wire(upcoming)["date"] == "2027-03-01T00:00:00Z"

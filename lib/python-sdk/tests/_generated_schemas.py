"""Pytest plugin that runs the suite against the generated v0.5.0 schemas.

Used by `make test-generated` (`pytest -p tests._generated_schemas`). Before any
test module is imported, it imports the whole SDK, then replaces each hand-written
schema class in `common_grants_sdk.schemas.pydantic` that has a generated
counterpart, in every SDK module that refers to it. Classes with no counterpart
(SDK-only requests and responses) stay hand-written.

Uses the committed output in `common_grants_sdk/schemas/generated/` (`make sdkgen`).

The run is compared with `tests/generated_expected_failures.json`, which gives each
expected failure a group and a reason. It passes when every failure is listed and
fails on one that isn't. Listed tests that no longer fail are printed, so stale
entries show up, but they don't fail the run.
"""

import enum
import importlib
import inspect
import json
import pkgutil
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import BaseModel

SCHEMAS_PACKAGE = "common_grants_sdk.schemas.pydantic"
EXPECTED_FAILURES = Path(__file__).with_name("generated_expected_failures.json")

# Hand-written names whose generated counterpart is spelled differently.
RENAMES = {
    "ArrayOperator": "ArrayOperators",
    "ComparisonOperator": "ComparisonOperators",
    "EquivalenceOperator": "EquivalenceOperators",
    "RangeOperator": "RangeOperators",
    "StringOperator": "StringOperators",
    "DateRange": "DateRangeFilterValue",
    "MoneyRange": "MoneyRangeFilterValue",
    "NumberRange": "NumberRangeFilterValue",
    "IdentifierRegistry": "IdentifierTRegistry",
    "IdentifierValue": "IdentifierTAllIdsItem",
    "FilterInfo": "FilteredTFilterInfo",
    "_IdentifierT": "IdentifierT",
}


def _is_schema(value: object) -> bool:
    return inspect.isclass(value) and issubclass(value, (BaseModel, enum.Enum))


def _is_generic(cls: type) -> bool:
    return issubclass(cls, BaseModel) and bool(
        cls.__pydantic_generic_metadata__["parameters"]
    )


def _sdk_modules() -> list[ModuleType]:
    import common_grants_sdk

    modules = [common_grants_sdk]
    for info in pkgutil.walk_packages(common_grants_sdk.__path__, "common_grants_sdk."):
        modules.append(importlib.import_module(info.name))
    return modules


def pytest_configure(config) -> None:  # noqa: ARG001
    from common_grants_sdk.schemas.generated import v0_5_0 as generated

    modules = _sdk_modules()

    replacements: dict[type, type] = {}
    kept_generics: list[str] = []
    for module in modules:
        if not module.__name__.startswith(SCHEMAS_PACKAGE):
            continue
        for name, old in vars(module).items():
            if not _is_schema(old) or old.__module__ != module.__name__:
                continue
            target = RENAMES.get(name, name)
            if _is_generic(old):
                # A generic can only be replaced by a generic: the generated class of
                # the same name, or else its `T` template (`Paginated` -> `PaginatedT`).
                same = getattr(generated, target, None)
                if not (_is_schema(same) and _is_generic(same)):
                    target = f"{target}T"
                    if not _is_schema(getattr(generated, target, None)):
                        kept_generics.append(f"{module.__name__}.{name}")
                        continue
            new = getattr(generated, target, None)
            if _is_schema(new):
                replacements[old] = new

    def swap(value: object) -> object:
        if inspect.isclass(value):
            return replacements.get(value, value)
        if isinstance(value, (tuple, list, set, frozenset)):
            return type(value)(swap(item) for item in value)
        if isinstance(value, dict):
            return {swap(key): swap(item) for key, item in value.items()}
        return value

    # Module-level names and containers (e.g. a tuple of valid filter models).
    for module in modules:
        for name, value in list(vars(module).items()):
            if isinstance(value, (type, tuple, list, set, frozenset, dict)):
                swapped = swap(value)
                if swapped != value:
                    setattr(module, name, swapped)

    print(
        f"generated schemas: replaced {len(replacements)} hand-written classes; "
        f"kept these generics, which have no generated generic: {kept_generics}"
    )


# #########################################################
# Expected failures
# #########################################################

_failed: set[str] = set()
_report: dict[str, list[str]] = {}


def pytest_collectreport(report: pytest.CollectReport) -> None:
    if report.failed:
        _failed.add(report.nodeid)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.failed:
        _failed.add(report.nodeid)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    expected = json.loads(EXPECTED_FAILURES.read_text())["failures"]
    counts: dict[str, int] = {}
    for nodeid in _failed:
        group = expected.get(nodeid, {}).get("group", "not listed")
        counts[group] = counts.get(group, 0) + 1
    _report["groups"] = [f"{group}: {count}" for group, count in sorted(counts.items())]
    _report["stale"] = sorted(expected.keys() - _failed)
    _report["unexpected"] = sorted(_failed - expected.keys())
    if exitstatus in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED):
        session.exitstatus = (
            pytest.ExitCode.TESTS_FAILED
            if _report["unexpected"]
            else pytest.ExitCode.OK
        )


def pytest_terminal_summary(terminalreporter) -> None:  # noqa: ANN001
    if not _report:
        return
    write = terminalreporter.write_line
    write("")
    write(f"Failures on the generated path, by group ({len(_failed)} in all):")
    for line in _report["groups"]:
        write(f"  {line}")
    name = EXPECTED_FAILURES.name
    if _report["stale"]:
        write(f"Listed in {name} but not failing (remove them):")
        for nodeid in _report["stale"]:
            write(f"  {nodeid}")
    if _report["unexpected"]:
        write(f"Failures not listed in {name}:")
        for nodeid in _report["unexpected"]:
            write(f"  {nodeid}")
    else:
        write("Every failure is listed.")

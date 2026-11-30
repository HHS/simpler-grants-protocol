"""Pytest plugin that runs the suite against the generated v0.5.0 schemas.

Used by `make test-generated` (`pytest -p tests._generated_schemas`). Before any
test module is imported, it imports the whole SDK, then replaces each hand-written
schema class in `common_grants_sdk.schemas.pydantic` that has a generated
counterpart, in every SDK module that refers to it. Classes with no counterpart
(SDK-only requests and responses) stay hand-written.

Run `make sdkgen` first; it writes `tsp-output/cg_generated/`.
"""

import enum
import importlib
import inspect
import pkgutil
import sys
from pathlib import Path
from types import ModuleType

from pydantic import BaseModel

SDK_ROOT = Path(__file__).resolve().parents[1]
SCHEMAS_PACKAGE = "common_grants_sdk.schemas.pydantic"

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
    sys.path.insert(0, str(SDK_ROOT / "tsp-output"))
    from cg_generated import v0_5_0 as generated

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

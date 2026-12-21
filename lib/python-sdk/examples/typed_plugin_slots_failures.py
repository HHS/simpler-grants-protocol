"""Negative type fixtures for the plugin schema slots: these SHOULD fail pyright.

Excluded from the main type gate (``pyrightconfig.json``); its own config,
``pyrightconfig.slots-fixtures.json``, and::

    cd lib/python-sdk && make check-slot-fixtures

verify that pyright reports exactly one error per marked line, no more. Each
proves a typing guarantee of the slot set: unknown slot names are rejected,
``schema_name`` is limited to the transform-only slots, and the transforms stay
typed by the models passed to ``transform_schema``.

Two guarantees are runtime-only, covered in ``tests/extensions/test_plugin.py``:
``define_plugin`` rejects a non-``TransformOnlySchema`` entry in a transform-only
slot (the slot type parameters are unbounded so an inline ``transform_schema(...)``
keeps its inferred models), and ``schema()`` rejects a model outside the
extensible-schema registry.
"""

from __future__ import annotations

from pydantic import BaseModel

from common_grants_sdk.extensions import (
    PluginSchemas,
    TransformResult,
    transform_schema,
)


class LegacyOrganization(BaseModel):
    org_name: str


class CommonOrganization(BaseModel):
    name: str


def to_common(org: LegacyOrganization) -> TransformResult[CommonOrganization]:
    return TransformResult(result=CommonOrganization(name=org.org_name), errors=[])


def from_common(org: CommonOrganization) -> TransformResult[LegacyOrganization]:
    return TransformResult(result=LegacyOrganization(org_name=org.name), errors=[])


organization = transform_schema(
    source_schema=LegacyOrganization,
    common_schema=CommonOrganization,
    to_common=to_common,
    from_common=from_common,
)

# 1. Form has no slot: it travels nested inside Competition.
PluginSchemas(Form=organization)  # EXPECT-ERROR: no such slot

# 2. schema_name is limited to the transform-only slot names.
transform_schema(
    source_schema=LegacyOrganization,
    common_schema=CommonOrganization,
    to_common=to_common,
    from_common=from_common,
    schema_name="Form",  # EXPECT-ERROR: not a TransformSlotName
)

# 3. to_common takes the source model, not the common one.
organization.to_common(CommonOrganization(name="x"))  # EXPECT-ERROR: wrong input

# 4. from_common returns the source model, not the common one.
_common: TransformResult[CommonOrganization] = organization.from_common(  # EXPECT-ERROR
    CommonOrganization(name="x")
)

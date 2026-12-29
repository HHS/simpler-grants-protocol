"""Negative type fixtures for the migration API: these SHOULD fail pyright.

Excluded from the main type gate (``pyrightconfig.json``); its own config,
``pyrightconfig.migrations-fixtures.json``, and::

    cd lib/python-sdk && make check-migration-fixtures

verify that pyright reports exactly one error per marked line, no more. The
unmarked calls are the positive half: they must type-check.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from common_grants_sdk.extensions import (
    PluginMeta,
    PluginSchemas,
    TransformError,
    TransformResult,
    define_plugin,
)
from common_grants_sdk.migrations import (
    MigrationChainError,
    MigrationContext,
    MigrationObjectInput,
    Resolvers,
    chain_migrations,
    define_migration,
    with_migration,
)


class OldOrg(BaseModel):
    name: str


class NewOrg(BaseModel):
    name: str


def upgrade(
    record: OldOrg | dict[str, Any], context: MigrationContext | None = None
) -> TransformResult[NewOrg | dict[str, Any]]:
    return TransformResult(result={"name": "x"}, errors=[])


def downgrade(
    record: NewOrg | dict[str, Any], context: MigrationContext | None = None
) -> TransformResult[OldOrg | dict[str, Any]]:
    return TransformResult(result={"name": "x"}, errors=[])


def one_arg(record: OldOrg) -> TransformResult[NewOrg]:
    return TransformResult(result=NewOrg(name=record.name), errors=[])


step = define_migration(
    from_version="0.3.0",
    to_version="0.4.0",
    schemas={
        "Organization": MigrationObjectInput(
            from_schema=OldOrg, to_schema=NewOrg, upgrade=upgrade, downgrade=downgrade
        )
    },
)


def upgrade_model(
    record: OldOrg | dict[str, Any], context: MigrationContext | None = None
) -> TransformResult[NewOrg]:
    return TransformResult(result=NewOrg(name="x"), errors=[])


def upgrade_dict(
    record: OldOrg | dict[str, Any], context: MigrationContext | None = None
) -> TransformResult[dict[str, Any]]:
    return TransformResult(result={"name": "x"}, errors=[])


# Positive: a step may return the model, a dict, or either.
MigrationObjectInput(
    from_schema=OldOrg, to_schema=NewOrg, upgrade=upgrade_model, downgrade=downgrade
)
MigrationObjectInput(
    from_schema=OldOrg, to_schema=NewOrg, upgrade=upgrade_dict, downgrade=downgrade
)

# Positive: one-argument and two-argument calls both type-check.
step.schemas.Organization.to_common({"name": "a"})
step.schemas.Organization.to_common({"name": "a"}, MigrationContext())
step.schemas.Organization.from_common({"name": "a"}, context=None)
chain_migrations(step, step)
plugin = define_plugin(
    PluginSchemas(),
    meta=PluginMeta(name="p", source_system="s"),
    protocol_version="0.3.0",
)
with_migration(plugin, step).Organization.to_common({}, MigrationContext())
TransformError("lost", code="migration.dropped", path="aliases")
MigrationChainError("x", reason="empty")

# 1. Versions are the ProtocolVersion literal, not any string.
define_migration(from_version="0.2.0", to_version="0.3.0", schemas={})  # EXPECT-ERROR

# 2. A migration transform must accept the optional context argument.
MigrationObjectInput(
    from_schema=OldOrg,
    to_schema=NewOrg,
    upgrade=one_arg,  # EXPECT-ERROR: no context parameter
    downgrade=downgrade,
)

# 3. MigrationChainError's reason is a closed literal.
MigrationChainError("x", reason="gap")  # EXPECT-ERROR

# 4. code on TransformError is keyword-only.
TransformError("lost", "migration.dropped")  # EXPECT-ERROR


# 5. A resolver takes a UUID.
def takes_str(opp_id: str) -> None:
    return None


Resolvers(opportunity=takes_str)  # EXPECT-ERROR

# 6. define_plugin's protocol_version is a string.
define_plugin(
    PluginSchemas(),
    meta=PluginMeta(name="p", source_system="s"),
    protocol_version=4,  # EXPECT-ERROR
)

# 7. A step's to_common takes a context, not arbitrary positional arguments.
step.schemas.Organization.to_common({}, None, None)  # EXPECT-ERROR

# 8. chain_migrations takes migrations, not plugins.
chain_migrations(plugin)  # EXPECT-ERROR

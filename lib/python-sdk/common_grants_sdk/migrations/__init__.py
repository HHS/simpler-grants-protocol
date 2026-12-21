"""Protocol version migrations (ADR 0034).

A migration step is a transforms-only plugin that translates records between two
adjacent protocol versions. ``define_migration`` compiles one, ``chain_migrations``
composes adjacent steps, and ``with_migration`` attaches a source plugin pinned to
one version to either end of a chain::

    step = define_migration(
        from_version="0.4.0",
        to_version="0.5.0",
        schemas={"Competition": MigrationObjectInput(
            from_schema=CompetitionV04, to_schema=CompetitionV05,
            upgrade=upgrade, downgrade=downgrade,
        )},
    )
    out = step.schemas.Competition.to_common(record, MigrationContext(...))

Steps report lost data as ``TransformError`` entries with a ``MigrationCode`` and
an ADR 0034 path such as ``identifiers["org:us:ein"].allIds``; they never raise
for data problems.
"""

from ..extensions.types import MigrationCode
from ._api import (
    MigratedEntry,
    MigratedTransforms,
    Migration,
    chain_migrations,
    define_migration,
    with_migration,
)
from ._paths import format_validation_path, is_covered_by, join_path
from ._types import (
    MigrationChainError,
    MigrationContext,
    MigrationMeta,
    MigrationObjectInput,
    MigrationSchemaEntry,
    MigrationSchemas,
    MigrationTransform,
    ProtocolVersion,
    Resolvers,
)
from ._validation import safe_resolve

__all__ = [
    "MigratedEntry",
    "MigratedTransforms",
    "Migration",
    "MigrationChainError",
    "MigrationCode",
    "MigrationContext",
    "MigrationMeta",
    "MigrationObjectInput",
    "MigrationSchemaEntry",
    "MigrationSchemas",
    "MigrationTransform",
    "ProtocolVersion",
    "Resolvers",
    "chain_migrations",
    "define_migration",
    "format_validation_path",
    "is_covered_by",
    "join_path",
    "safe_resolve",
    "with_migration",
]

"""Experimental CommonGrants SDK APIs.

Anything under ``common_grants_sdk.experimental`` may change or be removed in any
minor release. Importing this package (or any module beneath it) emits an
``ExperimentalWarning``, a ``UserWarning`` subclass, so the opt-in is visible by
default. Silence it deliberately once you accept the risk::

    import warnings

    warnings.filterwarnings("ignore", message="common_grants_sdk.experimental")

    from common_grants_sdk.experimental.schemas import v0_5  # no warning

Stable SDK modules never import from this package.
"""

import warnings


class ExperimentalWarning(UserWarning):
    """Warning emitted when importing experimental SDK APIs."""


warnings.warn(
    "common_grants_sdk.experimental contains experimental APIs that may change in "
    "any minor release.",
    ExperimentalWarning,
    stacklevel=2,
)

__all__ = ["ExperimentalWarning"]

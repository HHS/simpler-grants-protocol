"""Experimental per-version opportunity schemas.

One submodule per supported CommonGrants protocol version:

- ``v0_3``: Core ``0.3.0``
- ``v0_4``: Core ``0.4.0``
- ``v0_5``: Core ``0.5.0``
- ``v0_6``: Core ``0.6.0``

Each submodule loads on first access (PEP 562), so importing this package does not
import every version::

    from common_grants_sdk.experimental.schemas import v0_4

    opp = v0_4.OpportunityBase.model_validate(payload)

These schemas are experimental and may change in any minor release.
"""

from __future__ import annotations

import importlib
from types import ModuleType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import v0_3, v0_4, v0_5, v0_6

_SUBMODULES = frozenset({"v0_3", "v0_4", "v0_5", "v0_6"})

__all__ = ["v0_3", "v0_4", "v0_5", "v0_6"]


def __getattr__(name: str) -> ModuleType:
    if name in _SUBMODULES:
        module = importlib.import_module(f"{__name__}.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | _SUBMODULES)

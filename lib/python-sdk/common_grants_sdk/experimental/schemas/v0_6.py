"""Opportunity schemas for CommonGrants protocol version ``0.6.0``.

Experimental: these schemas may change in any minor release.

Core ``0.6.0`` made no changes to ``OppRef``, ``OpportunityBase``,
``OpportunityDetails`` or the models they reference (see
https://github.com/HHS/simpler-grants-protocol/issues/1474), so this module
re-exports ``v0_5``'s models unchanged: ``v0_6.OpportunityBase is
v0_5.OpportunityBase``.
"""

from .v0_5 import *  # noqa: F403
from .v0_5 import __all__ as __all__

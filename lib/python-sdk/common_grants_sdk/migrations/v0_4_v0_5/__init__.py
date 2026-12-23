"""The ``v0.4.0`` to ``v0.5.0`` migration step (ADR 0034).

``v0_4_to_v0_5`` declares ``Competition`` and ``Organization``. The step-private
schemas in ``schemas`` are not exported.
"""

from .step import v0_4_to_v0_5

__all__ = ["v0_4_to_v0_5"]

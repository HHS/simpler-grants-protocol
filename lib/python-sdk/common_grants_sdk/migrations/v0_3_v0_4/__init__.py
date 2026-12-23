"""The ``v0.3.0`` to ``v0.4.0`` migration step (ADR 0034).

``v0_3_to_v0_4`` declares only ``Organization``. The step-private schemas in
``schemas`` are not exported.
"""

from .step import v0_3_to_v0_4

__all__ = ["v0_3_to_v0_4"]

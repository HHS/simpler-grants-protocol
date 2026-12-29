"""Experimental versioned client.

``VersionedClient`` reads opportunities with the models of one protocol version
(``experimental.schemas.v0_4``, ``v0_5`` or ``v0_6``). Without a
``protocol_version`` it is unpinned: it sends no ``CG-Version`` and reads
responses with the latest models::

    from common_grants_sdk.experimental.client import VersionedClient

    with VersionedClient(protocol_version="0.4") as client:
        result = client.opportunities.list()  # items are v0_4.OpportunityBase
        scoped = client.negotiate()  # newest version the API and SDK share

This client is experimental and may change in any minor release.
"""

from ...client.exceptions import VersionNegotiationError
from .versioned_client import (
    AnyVersionedClient,
    UnpinnedClient,
    VersionedClient,
    VersionedOpportunities,
)
from .versions import LATEST_VERSION, SUPPORTED_VERSIONS

__all__ = [
    "AnyVersionedClient",
    "LATEST_VERSION",
    "SUPPORTED_VERSIONS",
    "UnpinnedClient",
    "VersionNegotiationError",
    "VersionedClient",
    "VersionedOpportunities",
]

"""Experimental versioned client.

``VersionedClient`` reads opportunities with the models of one protocol version
(``experimental.schemas.v0_3``, ``v0_4``, ``v0_5`` or ``v0_6``), defaulting to the latest::

    from common_grants_sdk.experimental.client import VersionedClient

    with VersionedClient(protocol_version="0.4") as client:
        result = client.opportunities.list()  # items are v0_4.OpportunityBase

This client is experimental and may change in any minor release.
"""

from .versioned_client import VersionedClient, VersionedOpportunities
from .versions import LATEST_VERSION, SUPPORTED_VERSIONS

__all__ = [
    "LATEST_VERSION",
    "SUPPORTED_VERSIONS",
    "VersionedClient",
    "VersionedOpportunities",
]

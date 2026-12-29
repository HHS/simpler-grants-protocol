"""Typing of the experimental ``VersionedClient``: unpinned, pinned and negotiated.

``protocol_version`` tells the versions apart. Comparing it with None or a version
in an ``if`` narrows what ``negotiate()`` returns to that version's opportunity
models. A ``match`` on it narrows on versions, but not on ``case None``, so check
``is None`` first.

Runs as a self-check against an in-process mock transport, no API or key::

    poetry run python -m examples.typed_versioned_client

and pyright checks the ``assert_type`` calls with the rest of ``examples/``.
"""

from __future__ import annotations

from typing import Any, Literal

import httpx
from typing_extensions import assert_type

from common_grants_sdk.client import Config
from common_grants_sdk.experimental.client import UnpinnedClient, VersionedClient
from common_grants_sdk.experimental.schemas import v0_4, v0_6

CONFIG = Config(base_url="https://api.example.org", api_key="example")
OPPORTUNITY: dict[str, Any] = {
    "id": "4c5d6e7f-8091-42a3-9d4e-5f6a7b8c9d0e",
    "title": "Clean Energy Innovation",
    "description": "Supporting research and deployment of clean energy technologies.",
    "status": {"value": "open"},
    "createdAt": "2025-03-01T00:00:00Z",
    "lastModifiedAt": "2025-03-12T00:00:00Z",
}


def mock_api(versions: list[str]) -> httpx.Client:
    """Serve one opportunity, and discovery listing ``versions`` (404 when empty)."""

    def handle(request: httpx.Request) -> httpx.Response:
        body: dict[str, Any] = {"status": 200, "message": "Success"}
        if request.url.path != "/common-grants/versions":
            served = request.headers.get("CG-Version", "0.6.0")
            return httpx.Response(
                200,
                json={**body, "data": OPPORTUNITY},
                headers={"CG-Version-Served": served},
            )
        if not versions:
            return httpx.Response(404)
        data = {"versions": versions, "defaultVersion": versions[-1]}
        return httpx.Response(200, json={**body, "data": data})

    return httpx.Client(transport=httpx.MockTransport(handle))


def constructed() -> None:
    """A literal version, or none, sets the type; ``with`` keeps it."""
    with VersionedClient(CONFIG) as unpinned:
        assert_type(unpinned, UnpinnedClient)
        assert_type(unpinned.protocol_version, None)
        assert unpinned.protocol_version is None

        view = unpinned.for_version("0.5")
        assert_type(view.protocol_version, Literal["0.5.0"])
        assert view.protocol_version == "0.5.0"

    with VersionedClient(CONFIG, protocol_version="0.4") as pinned:
        assert_type(pinned.protocol_version, Literal["0.4.0"])
        assert pinned.protocol_version == "0.4.0"


def negotiated(versions: list[str]) -> str | None:
    """Narrow the negotiated client with ``if``, then read with its models."""
    with VersionedClient(CONFIG) as client:
        client._client.http = mock_api(versions)
        scoped = client.negotiate()
        if scoped.protocol_version is None:
            assert_type(scoped, UnpinnedClient)
            latest = scoped.opportunities.get(OPPORTUNITY["id"])
            assert_type(latest, v0_6.OpportunityDetails[Any])
            assert isinstance(latest, v0_6.OpportunityDetails)
        elif scoped.protocol_version == "0.4.0":
            assert_type(scoped.protocol_version, Literal["0.4.0"])
            old = scoped.opportunities.get(OPPORTUNITY["id"])
            assert_type(old, v0_4.OpportunityDetails[Any])
            assert isinstance(old, v0_4.OpportunityDetails)
        else:
            assert_type(scoped.protocol_version, Literal["0.5.0", "0.6.0"])
            newer = scoped.opportunities.get(OPPORTUNITY["id"])
            assert_type(newer, v0_6.OpportunityDetails[Any])
            assert isinstance(newer, v0_6.OpportunityDetails)
        return scoped.protocol_version


def matched(versions: list[str]) -> str | None:
    """``match`` narrows on versions once None is ruled out."""
    with VersionedClient(CONFIG) as client:
        client._client.http = mock_api(versions)
        scoped = client.negotiate()
        if scoped.protocol_version is None:
            return None
        match scoped.protocol_version:
            case "0.4.0":
                old = scoped.opportunities.get(OPPORTUNITY["id"])
                assert_type(old, v0_4.OpportunityDetails[Any])
            case _:
                newer = scoped.opportunities.get(OPPORTUNITY["id"])
                assert_type(newer, v0_6.OpportunityDetails[Any])
        return scoped.protocol_version


def main() -> None:
    constructed()
    for read in (negotiated, matched):
        assert read([]) is None
        assert read(["0.4.0"]) == "0.4.0"
        assert read(["0.4.0", "0.6.0"]) == "0.6.0"
    print("typed versioned client: OK")


if __name__ == "__main__":
    main()

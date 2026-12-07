"""A client that reads opportunities with one protocol version's models.

Experimental: this client may change in any minor release.
"""

from __future__ import annotations

import copy
from typing import Any, Generic, Literal, Optional, cast, overload
from uuid import UUID

from ...client.auth import Auth
from ...client.client import BaseClient
from ...client.config import Config
from ...client.results import ListResult, SearchResult, parse_batch
from ...extensions.filters import classify_filters
from ...extensions.types import OpportunityFilters, PluginRoutes
from ...schemas.pydantic.requests.opportunity import OpportunitySearchRequest
from ...schemas.pydantic.responses.success import FilterInfo
from ..schemas import v0_4, v0_6
from .versions import VERSIONS, BaseT, DetailsT, VersionModels, resolve_version

OPPORTUNITIES_PATH = "/common-grants/opportunities"


class VersionedOpportunities(Generic[BaseT, DetailsT]):
    """Opportunity reads parsed with one protocol version's models."""

    def __init__(self, client: BaseClient, models: VersionModels[BaseT, DetailsT]):
        """Initialize the resource.

        Args:
            client: The base client, pinned to the version via ``CG-Version``
            models: The version's opportunity models
        """
        self._client = client
        self._models = models

    def get(self, opp_id: str | UUID) -> DetailsT:
        """Get an opportunity by ID, parsed into the version's ``OpportunityDetails``.

        Raises:
            APIError: If the API request fails
            VersionError: If the API rejects the protocol version
            VersionMismatchError: If the API serves a different version
            ValidationError: If the response doesn't match the version's model
        """
        response = self._client.get_item(OPPORTUNITIES_PATH, opp_id)
        return self._models.opportunity_details.model_validate(response.data)

    def list(
        self, page: int | None = None, page_size: int | None = None
    ) -> ListResult[BaseT]:
        """List opportunities, parsed into the version's ``OpportunityBase``.

        Args:
            page: Page number (1-indexed). If None, fetches all pages.
            page_size: Number of items per page. If None, uses the client default.

        Returns:
            ``ListResult`` with the rows that parsed and per-row parse ``errors``.

        Raises:
            APIError: If the API request fails
            VersionError: If the API rejects the protocol version
            VersionMismatchError: If the API serves a different version
        """
        paginated = self._client.list(
            OPPORTUNITIES_PATH, page=page, page_size=page_size
        )
        items, errors = parse_batch(
            cast("list[dict[str, Any]]", list(paginated.items)),
            self._models.opportunity_base,
        )
        return ListResult(
            items=items, errors=errors, pagination_info=paginated.pagination_info
        )

    def search(
        self,
        search: str = "",
        filters: Optional[OpportunityFilters] = None,
        page: int | None = None,
        page_size: int | None = None,
    ) -> SearchResult[BaseT]:
        """Search opportunities, parsed into the version's ``OpportunityBase``.

        Args:
            search: The query string.
            filters: Standard opportunity filters, validated before the request.
            page: Page number (1-indexed). If None, fetches all pages.
            page_size: Number of items per page. If None, uses the client default.

        Returns:
            ``SearchResult`` with the rows that parsed, per-row parse ``errors``
            and the server's filter feedback.

        Raises:
            APIError: If the API request fails
            FilterError: If a filter value is invalid
            VersionError: If the API rejects the protocol version
            VersionMismatchError: If the API serves a different version
        """
        filters_body: dict[str, Any] = {}
        if filters:
            filters_body = classify_filters(
                PluginRoutes(), "opportunities", "search", filters
            ).model_dump(by_alias=True, exclude_none=True, mode="json")

        # Mirrors the body and defaults of client/opportunities.py Opportunities.search
        request: dict[str, Any] = {
            "pagination": {"page": 1, "pageSize": 10},
            "search": search,
            "sorting": {"sortBy": "lastModifiedAt", "sortOrder": "desc"},
        }
        if filters_body:
            request["filters"] = filters_body
        request_data = OpportunitySearchRequest.model_validate(request)

        paginated = self._client.search(
            f"{OPPORTUNITIES_PATH}/search",
            request_data.model_dump(by_alias=True, exclude_unset=True, mode="json"),
            page=page,
            page_size=page_size,
        )
        items, errors = parse_batch(
            cast("list[dict[str, Any]]", list(paginated.items)),
            self._models.opportunity_base,
        )
        # The empty-result path returns a plain Paginated without these envelopes
        server_filter_info = getattr(paginated, "filter_info", None)
        return SearchResult(
            items=items,
            errors=errors,
            pagination_info=paginated.pagination_info,
            filter_info=FilterInfo(
                filters=filters_body,
                errors=list(getattr(server_filter_info, "errors", None) or []),
            ),
            sort_info=getattr(paginated, "sort_info", None),
        )


class VersionedClient(Generic[BaseT, DetailsT]):
    """Read opportunities with the models of one CommonGrants protocol version.

    Wraps a ``BaseClient`` pinned to the version: requests carry ``CG-Version``,
    and a response served at a different major or minor raises
    ``VersionMismatchError``. Experimental: may change in any minor release.

    Example::

        with VersionedClient(protocol_version="0.4", config=config) as client:
            opp = client.opportunities.get(opp_id)  # a v0_4.OpportunityDetails
            latest = client.for_version("0.6").opportunities.get(opp_id)
    """

    @overload
    def __init__(
        self: VersionedClient[v0_4.OpportunityBase[Any], v0_4.OpportunityDetails[Any]],
        protocol_version: Literal["0.4", "0.4.0"],
        config: Optional[Config] = None,
        auth: Optional[Auth] = None,
    ) -> None: ...

    @overload
    def __init__(
        self: VersionedClient[v0_6.OpportunityBase[Any], v0_6.OpportunityDetails[Any]],
        protocol_version: Literal["0.5", "0.5.0", "0.6", "0.6.0"] | None = None,
        config: Optional[Config] = None,
        auth: Optional[Auth] = None,
    ) -> None: ...

    @overload
    def __init__(
        self: VersionedClient[Any, Any],
        protocol_version: str | None = None,
        config: Optional[Config] = None,
        auth: Optional[Auth] = None,
    ) -> None: ...

    def __init__(
        self,
        protocol_version: str | None = None,
        config: Optional[Config] = None,
        auth: Optional[Auth] = None,
    ):
        """Initialize the client.

        Args:
            protocol_version: The protocol version to read, as ``"0.5"`` or
                ``"0.5.0"``. Defaults to the latest supported version. Overrides
                any ``version`` set on ``config``; ``CG_API_VERSION`` is not read.
            config: Optional Config instance; copied, never modified.
            auth: Optional Auth instance. If None, API key authentication is used.

        Raises:
            ValueError: If ``protocol_version`` isn't supported, or ``config`` is
                None and the environment doesn't supply a valid base URL and API
                key.
        """
        resolved = resolve_version(protocol_version)
        if config is None:
            pinned = Config(version=resolved)
        else:
            pinned = copy.copy(config)
            pinned.version = resolved
        self._bind(resolved, BaseClient(config=pinned, auth=auth), owns_http=True)

    def _bind(self, version: str, client: BaseClient, owns_http: bool) -> None:
        """Attach a base client already pinned to ``version``."""
        self._protocol_version = version
        self._client = client
        self._owns_http = owns_http
        self.opportunities: VersionedOpportunities[BaseT, DetailsT] = (
            VersionedOpportunities(
                client, cast("VersionModels[BaseT, DetailsT]", VERSIONS[version])
            )
        )

    @property
    def protocol_version(self) -> str:
        """The canonical protocol version this client reads, e.g. ``"0.6.0"``."""
        return self._protocol_version

    @overload
    def for_version(
        self, version: Literal["0.4", "0.4.0"]
    ) -> VersionedClient[v0_4.OpportunityBase[Any], v0_4.OpportunityDetails[Any]]: ...

    @overload
    def for_version(
        self, version: Literal["0.5", "0.5.0", "0.6", "0.6.0"]
    ) -> VersionedClient[v0_6.OpportunityBase[Any], v0_6.OpportunityDetails[Any]]: ...

    @overload
    def for_version(self, version: str) -> VersionedClient[Any, Any]: ...

    def for_version(self, version: str) -> VersionedClient[Any, Any]:
        """A view of this client pinned to another protocol version.

        The view shares this client's config, auth and HTTP connection pool, and
        leaves this client unchanged. Closing the view does not close the pool;
        close the client it came from instead. A view stops working once that
        client is closed.

        Raises:
            ValueError: If ``version`` isn't a supported protocol version.
        """
        resolved = resolve_version(version)
        # A shallow copy shares the parent's auth and httpx pool
        client = copy.copy(self._client)
        client.config = copy.copy(self._client.config)
        client.config.version = resolved
        view: VersionedClient[Any, Any] = VersionedClient.__new__(VersionedClient)
        view._bind(resolved, client, owns_http=False)
        return view

    def close(self) -> None:
        """Close the HTTP client and release resources.

        A view from ``for_version`` borrows its parent's connection pool, so
        closing it is a no-op.
        """
        if self._owns_http:
            self._client.close()

    def __enter__(self) -> VersionedClient[BaseT, DetailsT]:
        """Context manager entry; returns the client instance."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit; closes the HTTP client."""
        self.close()

"""A client that reads opportunities with one protocol version's models.

Experimental: this client may change in any minor release.
"""

from __future__ import annotations

import copy
from typing import Any, Generic, Literal, Optional, Union, cast, overload
from uuid import UUID

import httpx

from ...client.auth import Auth
from ...client.client import (
    VERSION_SERVED_HEADER,
    Client,
    _is_versioned_path,
    _major_minor,
)
from ...client.config import Config
from ...client.exceptions import VersionNegotiationError
from ...client.lifecycle import (
    _first_time,
    is_protocol_version,
    logger,
    reported_base_url,
)
from ...client.opportunities import Opportunities
from ...client.results import ListResult, SearchResult
from ...extensions.types import OpportunityFilters
from ...schemas.pydantic.models import OpportunityBase, VersionDiscovery
from ..schemas import v0_4, v0_6
from .versions import (
    LATEST_VERSION,
    SUPPORTED_VERSIONS,
    VERSIONS,
    BaseT,
    DetailsT,
    VersionModels,
    resolve_version,
)


class VersionedOpportunities(Generic[BaseT, DetailsT]):
    """Opportunity reads parsed with one protocol version's models.

    Delegates to the stable ``Opportunities`` resource, passing the version's
    models as the per-call ``schema``.
    """

    def __init__(self, client: Client, models: VersionModels[BaseT, DetailsT]):
        """Initialize the resource.

        Args:
            client: The stable client, pinned to the version via ``CG-Version``
            models: The version's opportunity models
        """
        self._opportunities: Opportunities[Any, Any] = Opportunities(client)
        # The version models don't subclass the stable OpportunityBase that
        # ``schema=`` is typed with; they parse the same way at runtime.
        self._base = cast("type[OpportunityBase[Any]]", models.opportunity_base)
        self._details = cast("type[OpportunityBase[Any]]", models.opportunity_details)

    def get(self, opp_id: str | UUID) -> DetailsT:
        """Get an opportunity by ID, parsed into the version's ``OpportunityDetails``.

        Raises:
            APIError: If the API request fails
            VersionError: If the API rejects the protocol version
            VersionMismatchError: If the API serves a different version
            UnconfirmedVersionError: If the API doesn't confirm the version it served
                and ``unconfirmed_version`` is ``"error"``, the default from 0.6.0
            ValidationError: If the response doesn't match the version's model
        """
        return cast(DetailsT, self._opportunities.get(opp_id, schema=self._details))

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
            UnconfirmedVersionError: If the API doesn't confirm the version it served
                and ``unconfirmed_version`` is ``"error"``, the default from 0.6.0
        """
        return cast(
            "ListResult[BaseT]",
            self._opportunities.list(page=page, page_size=page_size, schema=self._base),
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
            UnconfirmedVersionError: If the API doesn't confirm the version it served
                and ``unconfirmed_version`` is ``"error"``, the default from 0.6.0
        """
        return cast(
            "SearchResult[BaseT]",
            self._opportunities.search(
                search,
                filters=filters,
                page=page,
                page_size=page_size,
                schema=self._base,
            ),
        )


class VersionedClient(Generic[BaseT, DetailsT]):
    """Read opportunities with the models of one CommonGrants protocol version.

    Wraps a stable ``Client`` pinned to the version: requests carry ``CG-Version``,
    and a response served at a different major or minor raises
    ``VersionMismatchError``. A response that doesn't confirm its version follows
    ``unconfirmed_version``, which by default raises ``UnconfirmedVersionError``
    from 0.6.0. Experimental: may change in any minor release.

    Example::

        with VersionedClient(protocol_version="0.4", config=config) as client:
            opp = client.opportunities.get(opp_id)  # a v0_4.OpportunityDetails
            latest = client.for_version("0.6").opportunities.get(opp_id)
    """

    @overload
    def __init__(
        self: VersionedClient[v0_4.OpportunityBase[Any], v0_4.OpportunityDetails[Any]],
        config: Optional[Config] = None,
        auth: Optional[Auth] = None,
        *,
        protocol_version: Literal["0.4", "0.4.0"],
    ) -> None: ...

    @overload
    def __init__(
        self: VersionedClient[v0_6.OpportunityBase[Any], v0_6.OpportunityDetails[Any]],
        config: Optional[Config] = None,
        auth: Optional[Auth] = None,
        *,
        protocol_version: Literal["0.5", "0.5.0", "0.6", "0.6.0"] | None = None,
    ) -> None: ...

    @overload
    def __init__(
        self: VersionedClient[Any, Any],
        config: Optional[Config] = None,
        auth: Optional[Auth] = None,
        *,
        protocol_version: str | None = None,
    ) -> None: ...

    def __init__(
        self,
        config: Optional[Config] = None,
        auth: Optional[Auth] = None,
        *,
        protocol_version: str | None = None,
    ):
        """Initialize the client.

        Args:
            config: Optional Config instance; copied, never modified.
            auth: Optional Auth instance. If None, API key authentication is used
                with the key from config, or no credentials when it has none.
            protocol_version: The protocol version to read, as ``"0.5"`` or
                ``"0.5.0"``. Defaults to the latest supported version. Overrides
                any ``version`` set on ``config``; ``CG_API_VERSION`` is not read.

        Raises:
            ValueError: If ``protocol_version`` isn't supported, or ``config`` is
                None and the environment doesn't supply a valid base URL.
        """
        resolved = resolve_version(protocol_version)
        if config is None:
            pinned = Config(version=resolved)
        else:
            pinned = copy.copy(config)
            pinned.version = resolved
        self._bind(resolved, Client(config=pinned, auth=auth), owns_http=True)

    def _bind(self, version: str, client: Client, owns_http: bool) -> None:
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

    def get_versions(self) -> Optional[VersionDiscovery]:
        """Get the protocol versions the API serves (GET ``/common-grants/versions``).

        No ``CG-Version`` is sent.

        Returns:
            The discovery document, or None if the API doesn't publish one.

        Raises:
            APIError: If the API answers with a status other than 2xx or 404
            ValidationError: If the response doesn't match the discovery model
        """
        return self._client.get_versions()

    def negotiate(self) -> AnyVersionedClient | UnpinnedClient:
        """A view pinned to the newest version both the SDK and the API support.

        Reads the discovery document and matches its versions against
        ``SUPPORTED_VERSIONS`` on major.minor. The view shares this client's
        config, auth and connection pool, like ``for_version``; this client is
        left unchanged.

        If the API has no discovery document (404), returns an ``UnpinnedClient``,
        whose ``protocol_version`` is None, even when this client is pinned.

        In Python the return type narrows with ``isinstance(scoped,
        UnpinnedClient)`` but not on ``protocol_version`` yet; callers who need a
        precise pinned type should re-pin with ``for_version(...)``.

        Raises:
            VersionNegotiationError: If the API lists no version the SDK supports
            APIError: If the discovery request fails with a status other than 404
        """
        discovery = self.get_versions()
        if discovery is None:
            return UnpinnedClient(self)
        served = {_major_minor(v) for v in discovery.versions}
        # SUPPORTED_VERSIONS is oldest first, so the last match is the newest
        matches = [v for v in SUPPORTED_VERSIONS if _major_minor(v) in served]
        if not matches:
            raise VersionNegotiationError(tuple(discovery.versions), SUPPORTED_VERSIONS)
        return cast(AnyVersionedClient, self.for_version(matches[-1]))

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


class _UnpinnedTransport(Client):
    """A ``Client`` that sends no ``CG-Version`` and warns on a non-latest response."""

    @classmethod
    def borrow(cls, client: Client) -> _UnpinnedTransport:
        """Share ``client``'s auth and httpx pool, with no version configured."""
        transport = cls.__new__(cls)
        transport.__dict__.update(client.__dict__)
        transport.config = copy.copy(client.config)
        # Set after construction, so CG_API_VERSION isn't read
        transport.config.version = None
        return transport

    def _check_version(
        self, path: str, response: httpx.Response, headers: httpx.Headers
    ) -> httpx.Response:
        response = super()._check_version(path, response, headers)
        if response.is_success and _is_versioned_path(path):
            self._warn_if_not_latest(response)
        return response

    def _warn_if_not_latest(self, response: httpx.Response) -> None:
        """Warn once per base URL and served version.

        A missing or malformed header names no version, so it is ignored.
        """
        served = (response.headers.get(VERSION_SERVED_HEADER) or "").strip()
        if not is_protocol_version(served):
            return
        if _major_minor(served) == _major_minor(LATEST_VERSION):
            return
        base_url = reported_base_url(self.config.base_url)
        if _first_time((base_url, served, "unpinned")):
            logger.warning(
                "%s served protocol version %s to a client with no pinned version; "
                "reading the response with the %s models. Use for_version() to pin a "
                "version.",
                base_url,
                served,
                LATEST_VERSION,
            )


class UnpinnedClient:
    """A view with no pinned version, returned by ``VersionedClient.negotiate()``.

    ``negotiate()`` returns it when the API has no discovery document. It sends no
    ``CG-Version`` and reads responses with the latest supported version's models.
    A response without ``CG-Version-Served`` is read silently, whatever
    ``unconfirmed_version`` says. One served at another major or minor version is
    still read, with one warning per base URL and served version.

    Like a ``for_version`` view, it borrows its parent's config, auth and
    connection pool, and closing it leaves the pool open. Experimental: may change
    in any minor release.

    Attributes:
        protocol_version: Always None
        opportunities: Opportunities parsed with the latest version's models
        for_version: See ``VersionedClient.for_version``
        get_versions: See ``VersionedClient.get_versions``
        negotiate: See ``VersionedClient.negotiate``
    """

    protocol_version: None

    def __init__(self, parent: VersionedClient[Any, Any]):
        """Initialize the view.

        Args:
            parent: The client whose config, auth and connection pool to borrow
        """
        self.protocol_version = None
        self.opportunities: VersionedOpportunities[
            v0_6.OpportunityBase[Any], v0_6.OpportunityDetails[Any]
        ] = VersionedOpportunities(
            _UnpinnedTransport.borrow(parent._client), VERSIONS[LATEST_VERSION]
        )
        # Bound methods, so the parent's for_version overloads apply here too
        self.for_version = parent.for_version
        self.get_versions = parent.get_versions
        self.negotiate = parent.negotiate

    def close(self) -> None:
        """Do nothing: the connection pool belongs to the parent client."""

    def __enter__(self) -> UnpinnedClient:
        """Context manager entry; returns the view."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit; leaves the parent's connection pool open."""


AnyVersionedClient = Union[
    VersionedClient[v0_4.OpportunityBase[Any], v0_4.OpportunityDetails[Any]],
    VersionedClient[v0_6.OpportunityBase[Any], v0_6.OpportunityDetails[Any]],
]

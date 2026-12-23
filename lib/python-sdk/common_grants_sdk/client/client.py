"""HTTP client for the CommonGrants API.

``BaseClient`` is the transport plumbing (auth headers, paginated GET/POST). The
generic ``Client`` layers the typed resource facade on top. Scope it to a plugin
with ``plugin.get_client(...)``: that binds the plugin's route filters
(``FiltersT``), Opportunity schema (``ItemT``) and award model (``AwardT``) so
``client.opportunities.search(filters=...)`` is typed and responses parse with the
plugin's custom fields by default. Constructing ``Client`` directly gives an
unscoped client (standard filters only, base ``OpportunityBase`` and ``AwardBase``
rows).
"""

from __future__ import annotations

import inspect
import re

import httpx
from typing import Any, Generic, Optional, cast
from uuid import UUID

import typing_extensions as te
from pydantic import TypeAdapter, ValidationError

from .auth import Auth
from .awards import Awards
from .config import Config
from .response import SuccessResponse
from .exceptions import (
    UnconfirmedVersionError,
    VersionMismatchError,
    _decode_json,
    raise_api_error,
    version_error_for,
)
from .lifecycle import (
    is_protocol_version,
    log_lifecycle,
    logger,
    read_lifecycle,
    reported_base_url,
    warn_unconfirmed,
)
from .opportunities import Opportunities
from .pagination import pagination
from .types import ItemsT
from ..extensions.filters import validate_routes
from ..extensions.plugin import PluginSchemas
from ..extensions.types import AwardFiltersT, FiltersT, PluginRoutes
from ..schemas.pydantic.models import (
    AwardBase,
    AwdRecipientIndividual,
    OpportunityBase,
    VersionDiscovery,
)
from ..schemas.pydantic.responses import (
    Error,
    Filtered,
    Paginated,
    VersionErrorDetail,
)
from ..schemas.pydantic.responses.award import AwardT

# Bound is OpportunityBase[Any] (the custom-fields parameter is invariant, so a
# bare OpportunityBase bound would reject OpportunityBase[OppCustomFields]).
ItemT = te.TypeVar(
    "ItemT", bound="OpportunityBase[Any]", default="OpportunityBase[Any]"
)

VERSION_HEADER = "CG-Version"
VERSION_SERVED_HEADER = "CG-Version-Served"
PROTOCOL_PREFIX = "/common-grants/"
DISCOVERY_PATH = "/common-grants/versions"

_VERSION_ERROR_DETAIL: TypeAdapter[VersionErrorDetail] = TypeAdapter(VersionErrorDetail)


def _pathname(path: str) -> str:
    return "/" + path.split("?")[0].strip("/")


def _is_versioned_path(path: str) -> bool:
    """Whether ``CG-Version`` applies: protocol routes except discovery."""
    pathname = _pathname(path)
    return pathname.startswith(PROTOCOL_PREFIX) and pathname != DISCOVERY_PATH


def _major_minor(version: str) -> str:
    return ".".join(version.strip().split(".")[:2])


def _predates_served_header(version: str) -> bool:
    """Whether ``version`` is before ``0.6.0``, the first to require ``CG-Version-Served``."""
    match = re.match(r"\s*(\d+)\.(\d+)", version)
    # An unparseable version can't be compared; treat it as legacy and warn
    if not match:
        return True
    return int(match.group(1)) == 0 and int(match.group(2)) < 6


def _raise_for_version_error(response: httpx.Response) -> None:
    """Raise a ``VersionError`` subclass when a 400 or 406 body is a version error.

    Any other body is left for the caller.
    """
    if response.status_code not in (400, 406):
        return
    try:
        error = Error.model_validate_json(response.content)
        # Only the first entry must be a version error; others are left as is
        detail = _VERSION_ERROR_DETAIL.validate_python(error.errors[0])
    except (ValidationError, IndexError):
        return
    # Match raise_api_error: the HTTP status wins over a missing or wrong body status
    error.status = response.status_code
    raise version_error_for(error, detail, response.status_code, response.headers)


def _check_served_version(response: httpx.Response, requested: str) -> None:
    """Raise when ``CG-Version-Served`` isn't a single ``MAJOR.MINOR.PATCH`` or differs in major/minor."""
    raw = response.headers.get(VERSION_SERVED_HEADER)
    served = raw.strip() if raw is not None else ""
    # A missing or blank header is left to _check_confirmed_version
    if not served:
        return
    if not is_protocol_version(served) or _major_minor(served) != _major_minor(
        requested
    ):
        raise VersionMismatchError(requested, served)


def _resolve_opportunity_schema(
    schemas: Optional[PluginSchemas[Any, Any, Any, Any]],
) -> type[OpportunityBase]:
    """The Opportunity model a client parses into by default.

    Reads the common model bound to the plugin's Opportunity schema slot; falls
    back to the base ``OpportunityBase`` when no schemas are bound.
    """
    if schemas is None:
        return OpportunityBase
    common = getattr(getattr(schemas, "Opportunity", None), "common_schema", None)
    return common if isinstance(common, type) else OpportunityBase


def _resolve_award_schema(
    schemas: Optional[PluginSchemas[Any, Any, Any, Any]],
) -> type[AwardBase[Any]]:
    """The award model a client parses into by default.

    Composes the common model bound to the plugin's ``AwdRecipientIndividual``
    slot into ``AwardBase``; the base recipient (or no bound schemas) keeps the
    plain ``AwardBase``.
    """
    recipient = getattr(
        getattr(schemas, "AwdRecipientIndividual", None), "common_schema", None
    )
    if not isinstance(recipient, type) or recipient is AwdRecipientIndividual:
        return AwardBase
    return cast(Any, AwardBase)[recipient]


class BaseClient:
    """Transport plumbing for the CommonGrants API (auth + paginated GET/POST)."""

    def __init__(
        self,
        config: Optional[Config] = None,
        auth: Optional[Auth] = None,
    ):
        """Initialize the transport layer.

        Args:
            config: Optional Config instance. If None, a default Config is created.
            auth: Optional Auth instance. If None, API key authentication is used
                with the key from config, or no credentials when it has none.
        """
        self.config = config or Config()
        self.auth = auth or (
            Auth.api_key(self.config.api_key) if self.config.api_key else Auth.none()
        )
        self.http = httpx.Client(timeout=self.config.timeout)

    def post(self, path: str, **kwargs) -> httpx.Response:
        """Wrapper around ``self.http.post`` that adds auth and version headers.

        Raises:
            VersionError: If the API rejects the requested protocol version
            VersionMismatchError: If a successful response is served at a different
                major or minor version than the one sent
            UnconfirmedVersionError: If a successful protocol response omits
                ``CG-Version-Served`` and ``unconfirmed_version`` resolves to
                ``"error"``
        """
        headers = self._headers(path, kwargs.pop("headers", None))
        response = self.http.post(self.url(path), headers=headers, **kwargs)
        return self._check_version(path, response, headers)

    def get(self, path: str, **kwargs) -> httpx.Response:
        """Wrapper around ``self.http.get`` that adds auth and version headers.

        Raises:
            VersionError: If the API rejects the requested protocol version
            VersionMismatchError: If a successful response is served at a different
                major or minor version than the one sent
            UnconfirmedVersionError: If a successful protocol response omits
                ``CG-Version-Served`` and ``unconfirmed_version`` resolves to
                ``"error"``
        """
        headers = self._headers(path, kwargs.pop("headers", None))
        response = self.http.get(self.url(path), headers=headers, **kwargs)
        return self._check_version(path, response, headers)

    def _headers(self, path: str, extra: Any = None) -> httpx.Headers:
        """Auth headers, plus ``CG-Version`` on protocol routes when a version is set.

        Headers passed by the caller replace these, in any letter case.
        """
        headers = httpx.Headers(self.auth.get_headers())
        if self.config.version and _is_versioned_path(path):
            headers[VERSION_HEADER] = self.config.version
        headers.update(extra or {})
        return headers

    def _check_version(
        self, path: str, response: httpx.Response, headers: httpx.Headers
    ) -> httpx.Response:
        """Apply version checks when the request carried ``CG-Version``.

        ``CG-Version-Served`` is checked only on successful responses. An error
        response that isn't a version error is returned unchanged. Then reports
        lifecycle headers on protocol routes, unless a check raised.
        """
        sent_version = headers.get(VERSION_HEADER)
        versioned = _is_versioned_path(path)
        # Only a request that named a version can be rejected for it
        if sent_version is not None:
            _raise_for_version_error(response)
            if response.is_success:
                _check_served_version(response, sent_version)
                if versioned:
                    self._check_confirmed_version(response, sent_version)
        # A response that failed a version check has raised by now and isn't reported
        if versioned:
            self._report_lifecycle(path, response, sent_version)
        return response

    def _check_confirmed_version(
        self, response: httpx.Response, requested: str
    ) -> None:
        """Apply ``unconfirmed_version`` to a 2xx response with no ``CG-Version-Served``."""
        if (response.headers.get(VERSION_SERVED_HEADER) or "").strip():
            return
        policy = self.config.unconfirmed_version or (
            "warn" if _predates_served_header(requested) else "error"
        )
        if policy == "error":
            raise UnconfirmedVersionError(requested)
        if policy == "warn":
            warn_unconfirmed(reported_base_url(self.config.base_url), requested)

    def _report_lifecycle(
        self, path: str, response: httpx.Response, requested: Optional[str]
    ) -> None:
        """Pass lifecycle headers to ``on_version_lifecycle``, or log them by default."""
        handler = self.config.on_version_lifecycle
        if handler is False:
            return
        event = read_lifecycle(
            response.headers,
            base_url=reported_base_url(self.config.base_url),
            path=_pathname(path),
            status=response.status_code,
            requested_version=requested,
        )
        if event is not None:
            try:
                result = (log_lifecycle if handler is None else handler)(event)
            except Exception:
                logger.exception("on_version_lifecycle callback failed")
                return
            if inspect.isawaitable(result):
                # Close an unawaited coroutine so it doesn't warn "never awaited"
                if inspect.iscoroutine(result):
                    result.close()
                logger.warning(
                    "on_version_lifecycle returned an awaitable; "
                    "the sync client does not await callbacks"
                )

    def get_item(
        self,
        path: str,
        item_id: str | UUID,
    ) -> SuccessResponse:
        """Get a specific item by ID (GET ``{path}/{item_id}``).

        Raises:
            APIError: If the API request fails
        """
        try:
            api_response = self.get(f"{path}/{item_id}")
            api_response.raise_for_status()
            result = SuccessResponse.model_validate(_decode_json(api_response))

        except httpx.HTTPError as e:
            raise_api_error(e)

        return result

    def get_versions(self) -> Optional[VersionDiscovery]:
        """Get the protocol versions the API serves (GET ``/common-grants/versions``).

        The discovery route ignores ``CG-Version``, so none is sent.

        Returns:
            The parsed discovery document, or None if the API doesn't publish one
            (a 404 means it serves a single version it doesn't advertise).

        Raises:
            APIError: If the API request fails, or a 2xx body isn't JSON
            ValidationError: If the response doesn't match the discovery model
        """
        try:
            api_response = self.get(DISCOVERY_PATH)
            if api_response.status_code == 404:
                return None
            api_response.raise_for_status()
            result = SuccessResponse.model_validate(_decode_json(api_response))

        except httpx.HTTPError as e:
            raise_api_error(e)

        return VersionDiscovery.model_validate(result.data)

    @pagination
    def list(
        self,
        path: str,
        page: int | None = None,
        page_size: int | None = None,
        params: dict[str, Any] | None = None,
    ) -> Paginated[ItemsT]:
        """Fetch a set of items via GET, with pagination.

        When page is None, aggregates all pages up to ``config.list_items_limit``.

        Raises:
            APIError: If the API request fails
        """
        page_size = page_size or self.config.page_size
        if page_size < 1:
            page_size = self.config.page_size

        try:
            request_params = {"page": page, "pageSize": page_size}
            if params:
                request_params.update(params)
            api_response = self.get(path, params=request_params)
            api_response.raise_for_status()
            result_dict = Paginated[dict].model_validate(_decode_json(api_response))
            result = cast(Paginated[ItemsT], result_dict)

        except httpx.HTTPError as e:
            raise_api_error(e)  # Always raises, never returns

        return result

    @pagination
    def search(
        self,
        path: str,
        request_data: dict[str, Any],
        page: int | None = None,
        page_size: int | None = None,
    ) -> Paginated[ItemsT]:
        """Fetch a set of items via POST, with pagination.

        When page is None, aggregates all pages up to ``config.list_items_limit``.

        Raises:
            APIError: If the API request fails
        """
        page_size = page_size or self.config.page_size
        if page_size < 1:
            page_size = self.config.page_size

        # The protocol reads the page from body.pagination, so each page gets a fresh
        # copy of the caller's body (never mutated) with the effective page set there.
        body = {
            **request_data,
            "pagination": {
                **(request_data.get("pagination") or {}),
                "page": page,
                "pageSize": page_size,
            },
        }

        try:
            # request_data already includes any filters assembled by the resource method.
            api_response = self.post(path, json=body)
            api_response.raise_for_status()
            # Validate into Filtered so the server's sortInfo/filterInfo (incl.
            # filterInfo.errors) survive instead of being dropped.
            # Filtered IS-A Paginated, so the existing cast still holds.
            result_dict = Filtered[dict, dict].model_validate(
                _decode_json(api_response)
            )
            result = cast(Paginated[ItemsT], result_dict)

        except httpx.HTTPError as e:
            raise_api_error(e)  # Always raises, never returns

        return result

    def url(self, path: str) -> str:
        """Construct a full URL from base URL and path (trailing slash stripped)."""
        base = self.config.base_url.rstrip("/")
        return f"{base}{path}"

    def close(self):
        """Close the HTTP client and release resources."""
        self.http.close()

    def __enter__(self):
        """Context manager entry; returns the client instance."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit; closes the HTTP client."""
        self.close()


class Client(BaseClient, Generic[FiltersT, ItemT, AwardFiltersT, AwardT]):
    """Typed resource facade over :class:`BaseClient`.

    Binds a plugin's route filters and schemas, exposing the typed
    ``opportunities`` and ``awards`` resources. Construct one via ``plugin.get_client(...)``: that
    binds the plugin's registered filters (``FiltersT`` for opportunities,
    ``AwardFiltersT`` for awards), Opportunity schema (``ItemT``) and award model
    (``AwardT``, ``AwardBase`` over the plugin's recipient) so each resource's
    ``search`` is typed and responses parse with the plugin's custom fields.
    Constructing ``Client`` directly leaves those generics unbound (standard
    filters only, base ``OpportunityBase`` and ``AwardBase`` rows).
    """

    def __init__(
        self,
        config: Optional[Config] = None,
        auth: Optional[Auth] = None,
    ):
        """Initialize the client.

        Args:
            config: Optional Config instance.
            auth: Optional Auth instance.
        """
        super().__init__(config=config, auth=auth)
        self._routes: PluginRoutes[Any, Any] = PluginRoutes()
        self._schemas: Optional[PluginSchemas[Any, Any, Any, Any]] = None
        self._opportunity_schema: type[OpportunityBase] = _resolve_opportunity_schema(
            None
        )
        self._award_schema: type[AwardBase[Any]] = _resolve_award_schema(None)
        self.opportunities: Opportunities[FiltersT, ItemT] = Opportunities(client=self)
        self.awards: Awards[AwardFiltersT, AwardT] = Awards(client=self)

    def _bind_routes(self, routes: PluginRoutes[Any, Any]) -> None:
        """Scope this client to a plugin's registered custom filters.

        Internal hook called by ``plugin.get_client``: it validates the route
        registration and stores it for ``opportunities.search`` and
        ``awards.search`` to classify registered custom filters. Build scoped clients via ``get_client`` rather
        than calling this directly.

        Raises:
            FilterError: If ``routes`` registers a filter whose value type is not a
                filter value model.
        """
        validate_routes(routes)
        self._routes = routes

    def _bind_schemas(
        self, schemas: Optional[PluginSchemas[Any, Any, Any, Any]]
    ) -> None:
        """Bind a plugin's schema extensions as the default parse schemas.

        Internal hook called by ``plugin.get_client``: the Opportunity common
        model becomes the default schema ``opportunities`` responses parse into,
        and ``AwardBase`` over the AwdRecipientIndividual common model the one
        ``awards`` responses parse into. Build scoped clients via ``get_client``
        rather than calling this directly.
        """
        self._schemas = schemas
        self._opportunity_schema = _resolve_opportunity_schema(schemas)
        self._award_schema = _resolve_award_schema(schemas)

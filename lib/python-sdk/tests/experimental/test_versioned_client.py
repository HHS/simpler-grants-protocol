"""Tests for the experimental VersionedClient (Core 0.4.0, 0.5.0 and 0.6.0)."""

from __future__ import annotations

import copy
import json
import logging
import warnings
from typing import Any, Callable

import httpx
import pytest

from common_grants_sdk.client import (
    APIError,
    Auth,
    Client,
    Config,
    UnconfirmedVersionError,
    VersionError,
    VersionMismatchError,
    VersionUnsupportedError,
)
from common_grants_sdk.client import (
    VersionNegotiationError as RootVersionNegotiationError,
)
from common_grants_sdk.client.results import ListResult, SearchResult
from common_grants_sdk.extensions.types import FilterError

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from common_grants_sdk.experimental.client import (
        LATEST_VERSION,
        SUPPORTED_VERSIONS,
        VersionedClient,
        VersionNegotiationError,
    )
    from common_grants_sdk.experimental.schemas import v0_4, v0_5, v0_6

from tests.schemas.experimental_helpers import (
    PACKAGE_ROOT,
    experimental_imports,
    module_name,
    run_python,
)
from tests.schemas.versioned_opportunity_fixtures import (
    MINIMAL_OPPORTUNITY,
    RICH_OPPORTUNITY,
    V05_ADDITIONS,
)

BASE_URL = "https://api.example.com"
OPP_ID = MINIMAL_OPPORTUNITY["id"]
V05_PAYLOAD = {**RICH_OPPORTUNITY, **V05_ADDITIONS}


def _page(items: list[dict[str, Any]]) -> dict:
    return {
        "status": 200,
        "message": "Success",
        "items": items,
        "paginationInfo": {
            "page": 1,
            "pageSize": 25,
            "totalItems": len(items),
            "totalPages": 1,
        },
        "sortInfo": {"sortBy": "lastModifiedAt", "sortOrder": "desc"},
        "filterInfo": {"filters": {}, "errors": []},
    }


def _version_error_body(code: str, status: int) -> dict:
    return {
        "status": status,
        "message": "Version error",
        "errors": [
            {
                "field": "CG-Version",
                "code": code,
                "message": "Version is not supported",
                "supported": ["0.5.0", "0.6.0"],
                "defaultVersion": "0.6.0",
                "discovery": f"{BASE_URL}/common-grants/versions",
                "requested": "0.4.0",
                "scope": "operation",
            }
        ],
    }


def _respond_ok(request: httpx.Request) -> httpx.Response:
    """Answer get, list and search with the v0.5-shaped payload."""
    if request.url.path.endswith("/search") or request.method == "POST":
        return httpx.Response(200, json=_page([V05_PAYLOAD]))
    if request.url.path.endswith(f"/{OPP_ID}"):
        return httpx.Response(
            200, json={"status": 200, "message": "Success", "data": V05_PAYLOAD}
        )
    return httpx.Response(200, json=_page([V05_PAYLOAD]))


def _use_transport(
    vc: VersionedClient, handler: Callable[[httpx.Request], httpx.Response]
) -> None:
    """Answer ``vc``'s requests with ``handler``.

    Rebinds, because an unpinned client's opportunities hold the pool directly.
    """
    vc._client.http = httpx.Client(transport=httpx.MockTransport(handler))
    vc._bind(vc.protocol_version, vc._client, owns_http=True)


@pytest.fixture(autouse=True)
def _fresh_dedupe(monkeypatch):
    """Reset the process-wide logging dedupe."""
    from common_grants_sdk.client import lifecycle

    monkeypatch.setattr(lifecycle, "_logged", {})


@pytest.fixture
def make_client() -> Callable[..., tuple[VersionedClient, list[httpx.Request]]]:
    """Build a VersionedClient whose transport answers with ``respond``."""

    def build(
        protocol_version: str | None = None,
        respond: Callable[[httpx.Request], httpx.Response] = _respond_ok,
        config: Config | None = None,
    ) -> tuple[VersionedClient, list[httpx.Request]]:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            response = respond(request)
            # Confirm the requested version, like an ADR 0032 server
            requested = request.headers.get("CG-Version")
            if requested and "CG-Version-Served" not in response.headers:
                response.headers["CG-Version-Served"] = requested
            return response

        cfg = config or Config(base_url=BASE_URL, api_key="test-key")
        vc = VersionedClient(config=cfg, protocol_version=protocol_version)
        _use_transport(vc, handler)
        return vc, seen

    return build


class TestConstants:
    """Tests for the module constants."""

    def test_latest_and_supported(self):
        """LATEST_VERSION and SUPPORTED_VERSIONS name the three Core versions."""
        assert LATEST_VERSION == "0.6.0"
        assert SUPPORTED_VERSIONS == ("0.4.0", "0.5.0", "0.6.0")


class TestVersionResolution:
    """Tests for resolving and validating protocol_version."""

    def test_defaults_to_unpinned(self, make_client):
        """No protocol_version means no CG-Version, read with the latest models."""
        vc, seen = make_client()
        assert vc.protocol_version is None
        assert isinstance(vc.opportunities.get(OPP_ID), v0_6.OpportunityDetails)
        assert "CG-Version" not in seen[0].headers

    def test_config_version_does_not_pin(self, make_client):
        """Config(version=...) is ignored without protocol_version, and untouched."""
        config = Config(base_url=BASE_URL, version="0.4.0")
        vc, seen = make_client(config=config)
        assert vc.protocol_version is None
        assert isinstance(vc.opportunities.get(OPP_ID), v0_6.OpportunityDetails)
        assert "CG-Version" not in seen[0].headers
        assert config.version == "0.4.0"

    @pytest.mark.parametrize(
        "given, canonical",
        [("0.4", "0.4.0"), ("0.5", "0.5.0"), ("0.5.0", "0.5.0"), ("0.6", "0.6.0")],
    )
    def test_short_and_full_forms_resolve(self, make_client, given, canonical):
        """Short and full forms resolve to the canonical version and header."""
        vc, seen = make_client(given)
        assert vc.protocol_version == canonical
        vc.opportunities.list(page=1)
        assert seen[0].headers["CG-Version"] == canonical

    @pytest.mark.parametrize(
        "bad", ["0.3.0", "1.0", "abc", "", "0.5.x", "0.5.0-rc1", "0.6.0.1"]
    )
    def test_rejects_unsupported_version(self, bad):
        """Unsupported or malformed versions raise ValueError listing support."""
        with pytest.raises(ValueError) as exc_info:
            VersionedClient(
                config=Config(base_url=BASE_URL, api_key="k"), protocol_version=bad
            )
        for supported in SUPPORTED_VERSIONS:
            assert supported in str(exc_info.value)

    def test_does_not_mutate_config_and_argument_wins(self, make_client):
        """protocol_version beats config.version, and config is left untouched."""
        config = Config(base_url=BASE_URL, api_key="test-key", version="0.4.0")
        vc, seen = make_client("0.5", config=config)
        vc.opportunities.list(page=1)
        assert config.version == "0.4.0"
        assert seen[0].headers["CG-Version"] == "0.5.0"


class TestVersionedParsing:
    """Tests for parsing responses into the selected version's models."""

    @pytest.mark.parametrize("given", ["0.5", "0.5.0"])
    def test_v0_5_returns_v0_5_models(self, make_client, given):
        """get, list and search parse into v0.5 models."""
        vc, seen = make_client(given)
        detail = vc.opportunities.get(OPP_ID)
        listed = vc.opportunities.list(page=1)
        searched = vc.opportunities.search(page=1)
        assert seen[0].method == "GET"
        assert seen[0].url.path == f"/common-grants/opportunities/{OPP_ID}"
        assert seen[2].method == "POST"
        assert seen[2].url.path == "/common-grants/opportunities/search"
        assert isinstance(detail, v0_5.OpportunityDetails)
        assert isinstance(listed, ListResult)
        assert isinstance(searched, SearchResult)
        for result in (listed, searched):
            assert len(result.items) == 1
            assert isinstance(result.items[0], v0_5.OpportunityBase)
            assert result.items[0].identifiers is not None

    @pytest.mark.parametrize(
        "version, module", [("0.4", v0_4), ("0.6", v0_6)], ids=["v0_4", "v0_6"]
    )
    def test_same_payload_parses_per_version(self, make_client, version, module):
        """Two clients given the same payload each return their version's model."""
        vc, _ = make_client(version)
        detail = vc.opportunities.get(OPP_ID)
        listed = vc.opportunities.list(page=1)
        searched = vc.opportunities.search(page=1)
        assert type(detail) is module.OpportunityDetails
        for result in (listed, searched):
            assert type(result.items[0]) is module.OpportunityBase
        has_identifiers = hasattr(detail, "identifiers")
        assert has_identifiers is (module is not v0_4)

    def test_v0_4_drops_v0_5_additions(self, make_client):
        """A v0.5-shaped payload read at v0.4 yields a model without identifiers."""
        vc, _ = make_client("0.4")
        item = vc.opportunities.list(page=1).items[0]
        assert isinstance(item, v0_4.OpportunityBase)
        assert not isinstance(item, v0_5.OpportunityBase)
        assert "identifiers" not in item.model_dump(by_alias=True, exclude_unset=True)

    def test_unparseable_rows_land_in_errors(self, make_client):
        """A bad row is reported as a ParseFailure instead of raising."""
        bad = {**MINIMAL_OPPORTUNITY, "title": None}
        respond = lambda r: httpx.Response(  # noqa: E731
            200, json=_page([MINIMAL_OPPORTUNITY, bad])
        )
        vc, _ = make_client("0.6", respond=respond)
        result = vc.opportunities.list(page=1)
        assert len(result.items) == 1
        assert len(result.errors) == 1
        assert result.errors[0].index == 1


class TestSearch:
    """Tests for the search request body and the filter feedback returned."""

    def test_sends_query_filters_and_sorting(self, make_client):
        """The POST body carries the query, filters, sorting and page."""
        vc, seen = make_client("0.4")
        result = vc.opportunities.search(
            "water",
            filters={"status": {"operator": "in", "value": ["open"]}},
            page=2,
            page_size=5,
        )
        body = json.loads(seen[0].content)
        assert body["search"] == "water"
        assert body["filters"] == {"status": {"operator": "in", "value": ["open"]}}
        assert body["sorting"] == {"sortBy": "lastModifiedAt", "sortOrder": "desc"}
        assert body["pagination"] == {"page": 2, "pageSize": 5}
        assert result.filter_info.filters == body["filters"]
        assert result.sort_info is not None

    def test_invalid_filter_raises_before_request(self, make_client):
        """A bad filter value raises FilterError and sends nothing."""
        vc, seen = make_client()
        with pytest.raises(FilterError):
            vc.opportunities.search(
                filters={"status": {"operator": "in", "value": "open"}}  # type: ignore[typeddict-item]
            )
        assert seen == []


class TestVersionErrors:
    """Tests that version errors from BaseClient propagate."""

    def test_served_mismatch_raises(self, make_client):
        """A served version that differs from the requested one raises."""
        respond = lambda r: httpx.Response(  # noqa: E731
            200, json=_page([]), headers={"CG-Version-Served": "0.5.0"}
        )
        vc, _ = make_client("0.6", respond=respond)
        with pytest.raises(VersionMismatchError):
            vc.opportunities.list(page=1)

    def test_version_error_body_raises(self, make_client):
        """A 400 version error body raises VersionError."""
        body = _version_error_body("version.malformed", 400)
        vc, _ = make_client("0.6", respond=lambda r: httpx.Response(400, json=body))
        with pytest.raises(VersionError):
            vc.opportunities.get(OPP_ID)


class TestLifecycle:
    """Tests for close() and the context manager."""

    def test_close_closes_http_client(self, make_client):
        """close() closes the underlying httpx client."""
        vc, _ = make_client()
        assert not vc._client.http.is_closed
        vc.close()
        assert vc._client.http.is_closed

    def test_config_is_first_positional(self):
        """``config`` comes first positionally, as on the stable ``Client``."""
        vc = VersionedClient(Config(base_url=BASE_URL, api_key="k"))
        assert vc._client.config.base_url == BASE_URL
        assert vc.protocol_version is None
        vc.close()

    def test_context_manager(self):
        """``with`` returns the client and closes it on exit."""
        with VersionedClient(config=Config(base_url=BASE_URL, api_key="k")) as vc:
            assert isinstance(vc, VersionedClient)
            http = vc._client.http
            assert not http.is_closed
        assert http.is_closed

    def test_unpinned_requests_stop_after_close(self, make_client):
        """An unpinned client's opportunities use the pool that close() closes."""
        vc, _ = make_client()
        with vc as entered:
            assert entered is vc
            entered.opportunities.get(OPP_ID)
        with pytest.raises(RuntimeError):
            vc.opportunities.get(OPP_ID)

    @pytest.mark.parametrize("version", ["0.4", None])
    def test_copy(self, make_client, version):
        """copy.copy keeps the version, the transport and the models."""
        vc, seen = make_client(version)
        copied = copy.copy(vc)
        assert type(copied) is VersionedClient
        assert copied.protocol_version == vc.protocol_version
        assert type(copied.opportunities.get(OPP_ID)) is type(
            vc.opportunities.get(OPP_ID)
        )
        assert [r.headers.get("CG-Version") for r in seen] == [vc.protocol_version] * 2


class TestForVersion:
    """Tests for reading several versions through one client."""

    def test_reads_two_versions_through_one_client(self, make_client):
        """One client reads v0.6 and, through a view, v0.4."""
        vc, seen = make_client()
        latest = vc.opportunities.get(OPP_ID)
        old = vc.for_version("0.4").opportunities.get(OPP_ID)

        assert [r.headers.get("CG-Version") for r in seen] == [None, "0.4.0"]
        assert isinstance(latest, v0_6.OpportunityDetails)
        assert isinstance(old, v0_4.OpportunityDetails)
        assert not hasattr(old, "funders")
        assert vc.protocol_version is None

    def test_view_of_an_unpinned_client_does_not_warn(self, make_client, caplog):
        """A pinned view doesn't inherit the unpinned served-version warning."""
        vc, seen = make_client()
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            vc.for_version("0.4").opportunities.get(OPP_ID)  # served at 0.4.0
        assert seen[0].headers["CG-Version"] == "0.4.0"
        assert caplog.records == []

    def test_view_shares_config_auth_and_pool(self, make_client):
        """A view borrows the parent's pool, and closing it leaves the pool open."""
        vc, seen = make_client("0.6")
        view = vc.for_version("0.5.0")

        assert view._client.http is vc._client.http
        view.opportunities.list(page=1)
        assert seen[0].headers["X-API-Key"] == "test-key"
        assert seen[0].url.host == "api.example.com"

        view.close()
        assert not vc._client.http.is_closed
        vc.close()
        assert vc._client.http.is_closed
        # A view can't outlive the client it came from
        with pytest.raises(RuntimeError):
            view.opportunities.list(page=1)
        assert vc._client.config.version == "0.6.0"

    def test_rejects_unsupported_version(self, make_client):
        """An unsupported version raises and lists the supported ones."""
        vc, _ = make_client()
        with pytest.raises(ValueError, match="0.4.0, 0.5.0, 0.6.0"):
            vc.for_version("0.3")


class TestEnvironment:
    """Tests for environment variable handling."""

    def test_ignores_cg_api_version(self, monkeypatch):
        """Without a config, CG_API_VERSION is not read or validated."""
        monkeypatch.setenv("CG_API_BASE_URL", BASE_URL)
        monkeypatch.setenv("CG_API_KEY", "k")
        monkeypatch.setenv("CG_API_VERSION", "not-a-version")
        with VersionedClient() as vc:
            assert vc.protocol_version is None
            assert vc._client.config.version is None
        with VersionedClient(protocol_version="0.5") as vc:
            assert vc._client.config.version == "0.5.0"


class TestExperimentalWarning:
    """Tests for the import-time warning."""

    def test_import_emits_one_experimental_warning(self):
        """Importing the client in a fresh interpreter warns exactly once."""
        result = run_python("""
            import warnings
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                import common_grants_sdk.experimental.client
            from common_grants_sdk.experimental import ExperimentalWarning
            hits = [w for w in caught if issubclass(w.category, ExperimentalWarning)]
            assert len(hits) == 1, [str(w.message) for w in caught]
            """)
        assert result.returncode == 0, result.stderr


class TestBoundaries:
    """Tests for the import boundary around the experimental client."""

    def test_nothing_outside_experimental_imports_the_client(self):
        """No module outside experimental/ imports experimental.client."""
        target = "common_grants_sdk.experimental.client"
        files = [
            path
            for path in PACKAGE_ROOT.rglob("*.py")
            if "experimental" not in path.relative_to(PACKAGE_ROOT).parts
        ]
        assert len(files) > 20
        offenders = {
            module_name(path): hits
            for path in files
            if (
                hits := [
                    h
                    for h in experimental_imports(path.read_text(), module_name(path))
                    if h == target or h.startswith(target + ".")
                ]
            )
        }
        assert offenders == {}


def _discovery(versions: list[str]) -> Callable[[httpx.Request], httpx.Response]:
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/common-grants/versions":
            return httpx.Response(
                200,
                json={
                    "status": 200,
                    "message": "Success",
                    "data": {"versions": versions, "defaultVersion": versions[-1]},
                },
            )
        return _respond_ok(request)

    return respond


def _no_discovery(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/common-grants/versions":
        return httpx.Response(404, json={"message": "Not found", "errors": []})
    return _respond_ok(request)


class TestNegotiate:
    """Tests for get_versions() and negotiate()."""

    def test_get_versions_forwards(self, make_client):
        """get_versions() reads discovery without CG-Version."""
        vc, seen = make_client(respond=_discovery(["0.5.0"]))
        discovery = vc.get_versions()
        assert discovery is not None
        assert discovery.versions == ["0.5.0"]
        assert "CG-Version" not in seen[0].headers

    def test_get_versions_returns_none_on_404(self, make_client):
        """A 404 means no discovery document."""
        vc, _ = make_client(respond=_no_discovery)
        assert vc.get_versions() is None

    def test_picks_newest_shared_version(self, make_client):
        """negotiate() returns a view at the newest version both sides list."""
        vc, _ = make_client(respond=_discovery(["0.3.0", "0.4.0", "0.5.0"]))
        scoped = vc.negotiate()
        assert scoped.protocol_version == "0.5.0"
        assert vc.protocol_version is None

    def test_checks_only_top_level_versions(self, make_client):
        """A route's operations entry doesn't affect the choice, but its 406 raises."""
        route = "/common-grants/opportunities/search"

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/common-grants/versions":
                data = {
                    "versions": ["0.4.0", "0.6.0"],
                    "defaultVersion": "0.6.0",
                    "operations": {
                        f"POST {route}": {
                            "versions": ["0.4.0"],
                            "defaultVersion": "0.4.0",
                        }
                    },
                }
                body = {"status": 200, "message": "Success", "data": data}
                return httpx.Response(200, json=body)
            assert request.url.path == route
            requested = request.headers["CG-Version"]
            if requested != "0.4.0":
                body = _version_error_body("version.unsupported", 406)
                body["errors"][0].update(
                    requested=requested, supported=["0.4.0"], defaultVersion="0.4.0"
                )
                return httpx.Response(406, json=body)
            return _respond_ok(request)

        vc, seen = make_client(respond=respond)
        scoped = vc.negotiate()
        assert scoped.protocol_version == "0.6.0"

        with pytest.raises(VersionUnsupportedError) as exc_info:
            scoped.opportunities.search()
        assert exc_info.value.supported == ["0.4.0"]
        assert exc_info.value.scope == "operation"

        found = scoped.for_version("0.4.0").opportunities.search()
        assert isinstance(found.items[0], v0_4.OpportunityBase)
        assert seen[-1].headers["CG-Version"] == "0.4.0"

    def test_discovery_that_is_not_json_raises_api_error(self, make_client):
        """An HTML page with status 200 raises APIError without quoting it."""
        vc, _ = make_client(
            respond=lambda r: httpx.Response(200, html="<html>Sign in</html>")
        )
        with pytest.raises(APIError) as exc_info:
            vc.negotiate()
        assert exc_info.value.status == 200
        assert exc_info.value.error is None
        assert "text/html" in exc_info.value.message
        assert "Sign in" not in exc_info.value.message

    def test_matches_on_major_minor(self, make_client):
        """Patch differences don't matter; unknown versions are skipped."""
        vc, _ = make_client(respond=_discovery(["0.4.2", "0.6.3", "9.0.0"]))
        assert vc.negotiate().protocol_version == "0.6.0"

    def test_view_sends_the_negotiated_version_and_auth(self, make_client):
        """The view shares the transport and auth and sends its version."""
        vc, seen = make_client(
            respond=_discovery(["0.4.0"]),
            config=Config(base_url=BASE_URL, api_key="secret"),
        )
        scoped = vc.negotiate()
        scoped.opportunities.get(OPP_ID)
        assert seen[-1].headers["CG-Version"] == "0.4.0"
        assert seen[-1].headers["X-API-Key"] == "secret"

    def test_other_discovery_failures_raise_api_error(self, make_client):
        """Only a 404 means "no discovery document"."""
        vc, _ = make_client(respond=lambda r: httpx.Response(500, json={}))
        with pytest.raises(APIError) as exc_info:
            vc.negotiate()
        assert exc_info.value.status == 500

    def test_no_supported_version(self, make_client):
        """No overlap raises VersionNegotiationError."""
        vc, _ = make_client(respond=_discovery(["0.2.0", "1.0.0"]))
        with pytest.raises(VersionNegotiationError) as exc_info:
            vc.negotiate()
        err = exc_info.value
        assert isinstance(err, RootVersionNegotiationError)
        assert not hasattr(err, "reason")
        assert err.server_versions == ("0.2.0", "1.0.0")
        assert err.supported_versions == SUPPORTED_VERSIONS
        assert "the API lists 0.2.0, 1.0.0" in str(err)

    def test_works_without_an_api_key(self, monkeypatch):
        """Discovery and negotiation work with Auth.none()."""
        monkeypatch.delenv("CG_API_KEY", raising=False)
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return _discovery(["0.5.0"])(request)

        vc = VersionedClient(config=Config(base_url=BASE_URL), auth=Auth.none())
        _use_transport(vc, handler)
        assert vc.negotiate().protocol_version == "0.5.0"
        assert "X-API-Key" not in seen[0].headers


def _legacy(served: str | None = None) -> Callable[[httpx.Request], httpx.Response]:
    """No discovery document; other routes answer 200, naming ``served`` if given."""

    def respond(request: httpx.Request) -> httpx.Response:
        response = _no_discovery(request)
        if served is not None and response.is_success:
            response.headers["CG-Version-Served"] = served
        return response

    return respond


class TestNegotiateWithoutDiscovery:
    """negotiate() returns an unpinned view when discovery answers 404."""

    @pytest.mark.parametrize("env", [None, "0.5.0", "not-a-version"])
    @pytest.mark.parametrize("pinned", ["0.4", None])
    def test_sends_no_version_and_parses_with_latest(
        self, make_client, monkeypatch, env, pinned
    ):
        """No route gets CG-Version, whatever CG_API_VERSION or the parent says."""
        config = Config(base_url=BASE_URL, api_key="test-key")
        if env is not None:
            monkeypatch.setenv("CG_API_VERSION", env)
        vc, seen = make_client(pinned, respond=_legacy(), config=config)
        view = vc.negotiate()
        assert isinstance(view, VersionedClient)
        assert view.protocol_version is None

        assert isinstance(view.opportunities.get(OPP_ID), v0_6.OpportunityDetails)
        for result in (view.opportunities.list(), view.opportunities.search()):
            assert isinstance(result.items[0], v0_6.OpportunityBase)
        view.get_versions()
        assert len(seen) == 5
        assert all("CG-Version" not in request.headers for request in seen)

        # The parent is unchanged
        expected = "0.4.0" if pinned else None
        assert vc.protocol_version == expected
        vc.opportunities.get(OPP_ID)
        assert seen[-1].headers.get("CG-Version") == expected

    def test_ignores_env_version_without_a_config(self, monkeypatch):
        """A client built from the environment negotiates past a bad CG_API_VERSION."""
        monkeypatch.setenv("CG_API_BASE_URL", BASE_URL)
        monkeypatch.setenv("CG_API_VERSION", "not-a-version")
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return _legacy()(request)

        with VersionedClient() as vc:
            _use_transport(vc, handler)
            vc.opportunities.get(OPP_ID)
            vc.negotiate().opportunities.get(OPP_ID)
        assert len(seen) == 3
        assert all("CG-Version" not in request.headers for request in seen)

    def test_keeps_config_auth_and_borrowed_pool(self, make_client):
        """The view uses the parent's settings, and closing it leaves the pool open."""
        config = Config(base_url=BASE_URL, api_key="secret", page_size=7)
        vc, seen = make_client(respond=_legacy(), config=config)
        with vc.negotiate() as view:
            view.opportunities.list()
        assert seen[-1].headers["X-API-Key"] == "secret"
        assert seen[-1].url.params["pageSize"] == "7"

        view.close()
        assert not vc._client.http.is_closed
        vc.opportunities.list()
        vc.close()
        with pytest.raises(RuntimeError):
            view.opportunities.list()

    def test_view_methods_work(self, make_client, caplog):
        """for_version, get_versions and negotiate work on the view."""
        vc, seen = make_client(respond=_legacy("0.5.0"))
        view = vc.negotiate()
        assert view.get_versions() is None
        assert view.negotiate().protocol_version is None

        pinned = view.for_version("0.5")
        assert isinstance(pinned, VersionedClient)
        assert pinned.protocol_version == "0.5.0"
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            pinned.opportunities.get(OPP_ID)
        assert seen[-1].headers["CG-Version"] == "0.5.0"
        assert caplog.records == []
        with pytest.raises(VersionMismatchError):
            view.for_version("0.6").opportunities.get(OPP_ID)

    @pytest.mark.parametrize("policy", ["error", "warn", "allow", None])
    def test_missing_served_header_is_silent(self, make_client, caplog, policy):
        """An unconfirmed response is neither an error nor a warning."""
        config = Config(base_url=BASE_URL, unconfirmed_version=policy)
        vc, _ = make_client(respond=_legacy(), config=config)
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            assert vc.opportunities.get(OPP_ID) is not None
            assert vc.negotiate().opportunities.get(OPP_ID) is not None
        assert caplog.records == []

    def test_unpinned_by_default_warns_once(self, make_client, caplog):
        """A client built without a version warns like the negotiated view."""
        vc, _ = make_client(respond=_legacy("0.5.0"))
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            vc.opportunities.get(OPP_ID)
            vc.opportunities.get(OPP_ID)
        assert len(caplog.records) == 1
        assert "0.5.0" in caplog.records[0].getMessage()

    def test_warns_once_per_base_url_and_served_version(self, make_client, caplog):
        """A version other than the latest warns once and still parses."""
        served = ["0.5.0"]
        respond = lambda r: _legacy(served[0])(r)  # noqa: E731
        vc, _ = make_client(respond=respond)
        view = vc.negotiate()
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            detail = view.opportunities.get(OPP_ID)
            view.opportunities.list()
            assert isinstance(detail, v0_6.OpportunityDetails)
            assert len(caplog.records) == 1
            assert "0.5.0" in caplog.records[0].getMessage()
            assert "0.6.0" in caplog.records[0].getMessage()

            served[0] = "0.4.0"
            view.opportunities.get(OPP_ID)
            assert len(caplog.records) == 2

            other, _ = make_client(
                respond=respond, config=Config(base_url="https://other.example.com")
            )
            other.negotiate().opportunities.get(OPP_ID)
            assert len(caplog.records) == 3

    def test_warning_omits_base_url_userinfo(self, make_client, caplog):
        """The password in a base URL authenticates but isn't logged."""
        config = Config(base_url="https://user:secret@api.example.com/")
        vc, seen = make_client(respond=_legacy("0.5.0"), config=config)
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            vc.negotiate().opportunities.get(OPP_ID)
        assert len(caplog.records) == 1
        message = caplog.records[0].getMessage()
        assert message.startswith("https://api.example.com served")
        assert "secret" not in message
        assert seen[-1].headers["Authorization"].startswith("Basic ")

    @pytest.mark.parametrize(
        "served", ["0.6.0", "0.6.3", "0.6", "0.6.0, 0.5.0", "0.5." + "1" * 29]
    )
    def test_no_warning_without_another_version(self, make_client, caplog, served):
        """The latest major.minor, or a value naming no single version, is silent."""
        vc, _ = make_client(respond=_legacy(served))
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            assert vc.negotiate().opportunities.get(OPP_ID) is not None
        assert caplog.records == []

    def test_no_warning_on_an_error_response(self, make_client, caplog):
        """An error response raises APIError without a version warning."""
        vc, _ = make_client(
            respond=lambda r: httpx.Response(
                404, json={}, headers={"CG-Version-Served": "0.5.0"}
            )
        )
        view = vc.negotiate()
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            with pytest.raises(APIError) as exc_info:
                view.opportunities.get(OPP_ID)
        assert exc_info.value.status == 404
        assert caplog.records == []

    def test_stable_client_without_a_version_stays_silent(self, caplog):
        """The warning belongs to the experimental client only."""
        client = Client(config=Config(base_url=BASE_URL))
        client.http = httpx.Client(transport=httpx.MockTransport(_legacy("0.5.0")))
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            client.opportunities.list(page=1)
        assert caplog.records == []


class TestPolicyPassthrough:
    """unconfirmed_version and on_version_lifecycle reach the base client and views."""

    def test_unconfirmed_version_reaches_views(self):
        """A copied config keeps unconfirmed_version in for_version views."""

        def handler(request: httpx.Request) -> httpx.Response:
            return _respond_ok(request)  # never confirms the version

        strict = VersionedClient(
            config=Config(base_url=BASE_URL, unconfirmed_version="error"),
            protocol_version="0.4",
        )
        _use_transport(strict, handler)
        with pytest.raises(UnconfirmedVersionError):
            strict.for_version("0.5").opportunities.get(OPP_ID)

        relaxed = VersionedClient(
            config=Config(base_url=BASE_URL, unconfirmed_version="allow"),
            protocol_version="0.6",
        )
        _use_transport(relaxed, handler)
        assert relaxed.opportunities.get(OPP_ID) is not None

    def test_on_version_lifecycle_reaches_views(self, make_client):
        """The callback fires for the client and its views."""
        events: list[str | None] = []

        def respond(request: httpx.Request) -> httpx.Response:
            response = _respond_ok(request)
            response.headers["Deprecation"] = "@1767225600"
            return response

        vc, _ = make_client(
            respond=respond,
            config=Config(
                base_url=BASE_URL,
                on_version_lifecycle=lambda e: events.append(e.requested_version),
            ),
        )
        vc.opportunities.get(OPP_ID)
        vc.for_version("0.4").opportunities.get(OPP_ID)
        assert events == [None, "0.4.0"]


def test_typed_versioned_client_example_runs():
    """The typing example, whose assert_type calls pyright checks, also runs."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from examples.typed_versioned_client import main

    main()

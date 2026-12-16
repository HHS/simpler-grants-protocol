"""Tests for the experimental VersionedClient (Core 0.3.0 through 0.6.0)."""

from __future__ import annotations

import json
import warnings
from typing import Any, Callable

import httpx
import pytest

from common_grants_sdk.client import Config, VersionError, VersionMismatchError
from common_grants_sdk.client.results import ListResult, SearchResult
from common_grants_sdk.extensions.types import FilterError

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from common_grants_sdk.experimental.client import (
        LATEST_VERSION,
        SUPPORTED_VERSIONS,
        VersionedClient,
    )
    from common_grants_sdk.experimental.schemas import v0_3, v0_4, v0_5, v0_6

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
            return respond(request)

        cfg = config or Config(base_url=BASE_URL, api_key="test-key")
        vc = VersionedClient(config=cfg, protocol_version=protocol_version)
        vc._client.http = httpx.Client(transport=httpx.MockTransport(handler))
        return vc, seen

    return build


class TestConstants:
    """Tests for the module constants."""

    def test_latest_and_supported(self):
        """LATEST_VERSION and SUPPORTED_VERSIONS name the four Core versions."""
        assert LATEST_VERSION == "0.6.0"
        assert SUPPORTED_VERSIONS == ("0.3.0", "0.4.0", "0.5.0", "0.6.0")


class TestVersionResolution:
    """Tests for resolving and validating protocol_version."""

    def test_defaults_to_latest(self, make_client):
        """No protocol_version means the latest, sent as CG-Version."""
        vc, seen = make_client()
        assert vc.protocol_version == "0.6.0"
        vc.opportunities.get(OPP_ID)
        assert seen[0].headers["CG-Version"] == "0.6.0"

    @pytest.mark.parametrize(
        "given, canonical",
        [
            ("0.3", "0.3.0"),
            ("0.4", "0.4.0"),
            ("0.5", "0.5.0"),
            ("0.5.0", "0.5.0"),
            ("0.6", "0.6.0"),
        ],
    )
    def test_short_and_full_forms_resolve(self, make_client, given, canonical):
        """Short and full forms resolve to the canonical version and header."""
        vc, seen = make_client(given)
        assert vc.protocol_version == canonical
        vc.opportunities.list(page=1)
        assert seen[0].headers["CG-Version"] == canonical

    @pytest.mark.parametrize(
        "bad", ["0.2.0", "1.0", "abc", "", "0.5.x", "0.5.0-rc1", "0.6.0.1"]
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
        "version, module",
        [("0.3", v0_3), ("0.4", v0_4), ("0.5", v0_5), ("0.6", v0_6)],
        ids=["v0_3", "v0_4", "v0_5", "v0_6"],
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
        assert has_identifiers is (module not in (v0_3, v0_4))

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
        vc, _ = make_client(respond=respond)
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
        assert vc.protocol_version == "0.6.0"
        vc.close()

    def test_context_manager(self):
        """``with`` returns the client and closes it on exit."""
        with VersionedClient(config=Config(base_url=BASE_URL, api_key="k")) as vc:
            assert isinstance(vc, VersionedClient)
            http = vc._client.http
            assert not http.is_closed
        assert http.is_closed


class TestForVersion:
    """Tests for reading several versions through one client."""

    def test_reads_two_versions_through_one_client(self, make_client):
        """One client reads v0.6 and, through a view, v0.4."""
        vc, seen = make_client()
        latest = vc.opportunities.get(OPP_ID)
        old = vc.for_version("0.4").opportunities.get(OPP_ID)

        assert [r.headers["CG-Version"] for r in seen] == ["0.6.0", "0.4.0"]
        assert isinstance(latest, v0_6.OpportunityDetails)
        assert isinstance(old, v0_4.OpportunityDetails)
        assert not hasattr(old, "funders")
        assert vc.protocol_version == "0.6.0"

    def test_view_shares_config_auth_and_pool(self, make_client):
        """A view borrows the parent's pool, and closing it leaves the pool open."""
        vc, seen = make_client()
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
        with pytest.raises(ValueError, match="0.3.0, 0.4.0, 0.5.0, 0.6.0"):
            vc.for_version("0.2")


class TestEnvironment:
    """Tests for environment variable handling."""

    def test_ignores_cg_api_version(self, monkeypatch):
        """Without a config, CG_API_VERSION is not read or validated."""
        monkeypatch.setenv("CG_API_BASE_URL", BASE_URL)
        monkeypatch.setenv("CG_API_KEY", "k")
        monkeypatch.setenv("CG_API_VERSION", "not-a-version")
        with VersionedClient() as vc:
            assert vc.protocol_version == "0.6.0"
            assert vc._client.config.version == "0.6.0"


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

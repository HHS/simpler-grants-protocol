"""Tests for CG-Version request pinning and version error handling."""

from typing import Any, Callable

import httpx
import pytest
from pydantic import ValidationError

from common_grants_sdk.client import (
    APIError,
    Client,
    Config,
    VersionConflictError,
    VersionError,
    VersionMalformedError,
    VersionMismatchError,
    VersionRetiredError,
    VersionUnsupportedError,
)

from common_grants_sdk.schemas import VersionDiscovery
from common_grants_sdk.schemas.pydantic.responses import Error

from tests.schemas.discovery_fixtures import FULL_EXAMPLE, OPERATIONS_EXAMPLE

BASE_URL = "https://api.example.com"


def _empty_page() -> dict:
    return {
        "status": 200,
        "message": "Success",
        "items": [],
        "paginationInfo": {
            "page": 1,
            "pageSize": 25,
            "totalItems": 0,
            "totalPages": 0,
        },
        "sortInfo": {"sortBy": "lastModifiedAt", "sortOrder": "desc"},
        "filterInfo": {"filters": {}, "errors": []},
    }


def _version_error_body(code: str, status: int, **extra: Any) -> dict:
    return {
        "status": status,
        "message": "Version error",
        "errors": [
            {
                "field": "CG-Version",
                "code": code,
                "message": "Version 0.4.0 is not supported",
                "supported": ["0.5.0", "0.6.0"],
                "defaultVersion": "0.6.0",
                "discovery": f"{BASE_URL}/common-grants/versions",
                **extra,
            }
        ],
    }


@pytest.fixture
def make_client() -> Callable[..., tuple[Client, list[httpx.Request]]]:
    """Build a Client whose transport answers every request with ``respond``."""

    def build(
        respond: Callable[[httpx.Request], httpx.Response] | None = None,
        version: str | None = None,
    ) -> tuple[Client, list[httpx.Request]]:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            if respond is not None:
                return respond(request)
            return httpx.Response(200, json=_empty_page())

        kwargs: dict[str, Any] = {}
        if version is not None:
            kwargs["version"] = version
        client = Client(config=Config(base_url=BASE_URL, api_key="test-key", **kwargs))
        client.http = httpx.Client(transport=httpx.MockTransport(handler))
        return client, seen

    return build


def _served(value: str, status: int = 200) -> Callable[[httpx.Request], httpx.Response]:
    return lambda request: httpx.Response(
        status, json=_empty_page(), headers={"CG-Version-Served": value}
    )


class TestVersionHeader:
    """Tests for the CG-Version request header."""

    def test_get_carries_version_header(self, make_client):
        """GET to a /common-grants/ route sends CG-Version."""
        client, seen = make_client(version="0.6.0")
        client.get("/common-grants/opportunities")
        assert seen[0].headers["CG-Version"] == "0.6.0"

    def test_post_carries_version_header(self, make_client):
        """POST to a /common-grants/ route sends CG-Version."""
        client, seen = make_client(version="0.6.0")
        client.post("/common-grants/opportunities/search", json={})
        assert seen[0].headers["CG-Version"] == "0.6.0"

    def test_resource_call_carries_version_header(self, make_client):
        """Resource methods send CG-Version."""
        client, seen = make_client(version="0.6.0")
        client.opportunities.list(page=1)
        assert seen[0].headers["CG-Version"] == "0.6.0"

    def test_no_header_when_version_unset(self, make_client):
        """No CG-Version is sent when no version is configured."""
        client, seen = make_client()
        client.get("/common-grants/opportunities")
        assert "CG-Version" not in seen[0].headers

    def test_no_header_on_discovery_route(self, make_client):
        """The discovery route never carries CG-Version."""
        client, seen = make_client(version="0.6.0")
        client.get("/common-grants/versions")
        assert "CG-Version" not in seen[0].headers

    def test_no_header_outside_common_grants(self, make_client):
        """Routes outside /common-grants/ never carry CG-Version."""
        client, seen = make_client(version="0.6.0")
        client.get("/custom/thing")
        assert "CG-Version" not in seen[0].headers

    def test_version_from_env(self, make_client, monkeypatch):
        """CG_API_VERSION supplies the version when config omits it."""
        monkeypatch.setenv("CG_API_VERSION", "0.6.0")
        client, seen = make_client()
        client.get("/common-grants/opportunities")
        assert seen[0].headers["CG-Version"] == "0.6.0"

    @pytest.mark.parametrize("name", ["cg-version", "CG-Version", "Cg-VERSION"])
    def test_caller_header_wins_in_any_case(self, make_client, name):
        """A caller-supplied CG-Version overrides config, in any letter case."""
        client, seen = make_client(version="0.6.0")
        client.get("/common-grants/opportunities", headers={name: "0.5.0"})
        assert seen[0].headers.get_list("CG-Version") == ["0.5.0"]
        assert seen[0].headers["X-API-Key"] == "test-key"


class TestServedVersionCheck:
    """Tests for the CG-Version-Served mismatch check."""

    def test_minor_mismatch_raises(self, make_client):
        """A different served minor raises VersionMismatchError."""
        client, _ = make_client(_served("0.5.0"), version="0.6.0")
        with pytest.raises(VersionMismatchError) as exc_info:
            client.get("/common-grants/opportunities")
        assert exc_info.value.requested == "0.6.0"
        assert exc_info.value.served == "0.5.0"
        assert "0.6.0" in str(exc_info.value)
        assert "0.5.0" in str(exc_info.value)

    def test_major_mismatch_raises(self, make_client):
        """A different served major raises VersionMismatchError."""
        client, _ = make_client(_served("1.6.0"), version="0.6.0")
        with pytest.raises(VersionMismatchError):
            client.get("/common-grants/opportunities")

    def test_patch_difference_passes(self, make_client):
        """A patch-only difference does not raise."""
        client, _ = make_client(_served("0.6.3"), version="0.6.0")
        assert client.get("/common-grants/opportunities").status_code == 200

    def test_missing_header_passes(self, make_client):
        """A response without CG-Version-Served does not raise."""
        client, _ = make_client(version="0.6.0")
        assert client.get("/common-grants/opportunities").status_code == 200

    @pytest.mark.parametrize("value", ["", "   "])
    def test_blank_header_passes(self, make_client, value):
        """A blank CG-Version-Served is treated as missing."""
        client, _ = make_client(_served(value), version="0.6.0")
        assert client.get("/common-grants/opportunities").status_code == 200

    def test_no_version_configured_passes(self, make_client):
        """Nothing is checked when no version was requested."""
        client, _ = make_client(_served("0.5.0"))
        assert client.get("/common-grants/opportunities").status_code == 200

    def test_error_response_with_mismatch_raises(self, make_client):
        """A 404 carrying a mismatched served version raises."""
        client, _ = make_client(_served("0.5.0", status=404), version="0.6.0")
        with pytest.raises(VersionMismatchError):
            client.get("/common-grants/opportunities")

    def test_lowercase_served_header_is_read(self, make_client):
        """The served header is matched case-insensitively."""
        respond = lambda r: httpx.Response(  # noqa: E731
            200, json=_empty_page(), headers={"cg-version-served": "0.5.0"}
        )
        client, _ = make_client(respond, version="0.6.0")
        with pytest.raises(VersionMismatchError):
            client.get("/common-grants/opportunities")

    def test_checks_against_version_actually_sent(self, make_client):
        """A caller-supplied header is the requested version for the check."""
        client, _ = make_client(_served("0.5.0"), version="0.6.0")
        response = client.get(
            "/common-grants/opportunities", headers={"CG-Version": "0.5.0"}
        )
        assert response.status_code == 200

    def test_custom_route_is_not_checked(self, make_client):
        """No header is sent on custom routes, so nothing is compared."""
        client, _ = make_client(_served("0.5.0"), version="0.6.0")
        assert client.get("/custom/thing").status_code == 200

    def test_surfaces_through_resource_call(self, make_client):
        """Resource methods raise VersionMismatchError too."""
        client, _ = make_client(_served("0.5.0"), version="0.6.0")
        with pytest.raises(VersionMismatchError):
            client.opportunities.list(page=1)


class TestVersionErrors:
    """Tests for version.* error responses."""

    @pytest.mark.parametrize(
        "code,status,extra",
        [
            ("version.malformed", 400, {"requested": "0.4.0"}),
            ("version.conflict", 400, {}),
            ("version.unsupported", 406, {"requested": "0.4.0", "scope": "operation"}),
            (
                "version.retired",
                406,
                {
                    "requested": "0.4.0",
                    "scope": "operation",
                    "sunset": "2026-06-30T00:00:00Z",
                },
            ),
        ],
    )
    def test_version_error_fields(self, make_client, code, status, extra):
        """Each version.* code raises a VersionError exposing its fields."""
        body = _version_error_body(code, status, **extra)
        client, _ = make_client(
            lambda r: httpx.Response(status, json=body), version="0.4.0"
        )
        with pytest.raises(VersionError) as exc_info:
            client.get("/common-grants/opportunities")
        err = exc_info.value
        assert isinstance(err, APIError)
        assert err.code == code
        assert err.status == status
        assert err.supported == ["0.5.0", "0.6.0"]
        assert err.default_version == "0.6.0"
        assert err.discovery == f"{BASE_URL}/common-grants/versions"
        assert err.requested == extra.get("requested")
        assert err.scope == extra.get("scope")
        assert err.sunset == extra.get("sunset")
        assert "Version 0.4.0 is not supported" in str(err)

    def test_only_the_first_error_entry_must_be_a_version_error(self, make_client):
        """Entries after the version error detail don't stop it being raised."""
        body = _version_error_body("version.conflict", 400)
        body["errors"].append({"field": "title"})
        client, _ = make_client(
            lambda r: httpx.Response(400, json=body), version="0.4.0"
        )
        with pytest.raises(VersionError) as exc_info:
            client.get("/common-grants/opportunities")
        assert exc_info.value.code == "version.conflict"

    def test_fields_a_code_does_not_define_are_none(self, make_client):
        """Undeclared fields on a detail aren't exposed as typed attributes."""
        body = _version_error_body(
            "version.conflict", 400, requested="zz", scope="weird"
        )
        client, _ = make_client(
            lambda r: httpx.Response(400, json=body), version="0.4.0"
        )
        with pytest.raises(VersionError) as exc_info:
            client.get("/common-grants/opportunities")
        assert exc_info.value.requested is None
        assert exc_info.value.scope is None

    def test_status_comes_from_the_http_response(self, make_client):
        """The HTTP status wins when the body omits or misstates it."""
        body = _version_error_body(
            "version.unsupported", 406, requested="0.4.0", scope="deployment"
        )
        del body["status"]
        client, _ = make_client(
            lambda r: httpx.Response(406, json=body), version="0.4.0"
        )
        with pytest.raises(VersionError) as exc_info:
            client.get("/common-grants/opportunities")
        assert exc_info.value.status == 406
        assert "406" in str(exc_info.value)

    def test_error_status_is_synced_from_the_http_response(self, make_client):
        """A body without status still reports the HTTP status on error.status."""
        body = _version_error_body(
            "version.unsupported", 406, requested="0.4.0", scope="deployment"
        )
        del body["status"]
        client, _ = make_client(
            lambda r: httpx.Response(406, json=body), version="0.4.0"
        )
        with pytest.raises(VersionUnsupportedError) as exc_info:
            client.get("/common-grants/opportunities")
        assert exc_info.value.status == 406
        assert exc_info.value.error.status == 406

    def test_unrecognized_400_returns_response(self, make_client):
        """A non-version 400 body is returned, not raised."""
        body = {"status": 400, "message": "Bad", "errors": [{"field": "title"}]}
        client, _ = make_client(
            lambda r: httpx.Response(400, json=body), version="0.6.0"
        )
        assert client.get("/common-grants/opportunities").status_code == 400

    def test_non_json_406_returns_response(self, make_client):
        """A non-JSON 406 body is returned, not raised."""
        client, _ = make_client(
            lambda r: httpx.Response(406, text="Not Acceptable"), version="0.6.0"
        )
        assert client.get("/common-grants/opportunities").status_code == 406

    def test_surfaces_through_resource_call(self, make_client):
        """Resource methods raise VersionError for version.unsupported."""
        body = _version_error_body(
            "version.unsupported", 406, requested="0.4.0", scope="operation"
        )
        client, _ = make_client(
            lambda r: httpx.Response(406, json=body), version="0.4.0"
        )
        with pytest.raises(VersionUnsupportedError) as exc_info:
            client.opportunities.list(page=1)
        assert exc_info.value.code == "version.unsupported"

    def test_not_raised_when_no_version_sent(self, make_client):
        """Without a CG-Version header, a version.conflict body is returned."""
        body = _version_error_body("version.conflict", 400)
        client, _ = make_client(lambda r: httpx.Response(400, json=body))
        assert client.get("/common-grants/opportunities").status_code == 400

    def test_caller_supplied_header_raises(self, make_client):
        """A caller-supplied CG-Version makes version.malformed raise."""
        body = _version_error_body("version.malformed", 400, requested="0.4.0")
        client, _ = make_client(lambda r: httpx.Response(400, json=body))
        with pytest.raises(VersionError):
            client.get("/common-grants/opportunities", headers={"CG-Version": "bad"})

    def test_api_error_catches_version_error(self, make_client):
        """Existing ``except APIError`` blocks still catch VersionError."""
        body = _version_error_body(
            "version.retired",
            406,
            requested="0.4.0",
            scope="operation",
            sunset="2026-06-30T00:00:00Z",
        )
        client, _ = make_client(
            lambda r: httpx.Response(406, json=body), version="0.4.0"
        )
        with pytest.raises(APIError):
            client.get("/common-grants/opportunities")


def _discovery_response(data: dict):
    body = {"status": 200, "message": "Success", "data": data}
    return lambda request: httpx.Response(200, json=body)


class TestGetVersions:
    """Tests for BaseClient.get_versions discovery."""

    def test_full_payload_parses(self, make_client):
        """The full discovery payload parses into a VersionDiscovery."""
        client, _ = make_client(_discovery_response(FULL_EXAMPLE))
        result = client.get_versions()
        assert isinstance(result, VersionDiscovery)
        assert result.versions == ["0.3.0", "0.4.0", "0.5.0"]
        assert result.default_version == "0.4.0"

    def test_operations_payload_parses(self, make_client):
        """Per-operation discovery entries are kept."""
        client, _ = make_client(_discovery_response(OPERATIONS_EXAMPLE))
        result = client.get_versions()
        assert isinstance(result, VersionDiscovery)
        assert result.operations is not None
        assert set(result.operations) == set(OPERATIONS_EXAMPLE["operations"])

    def test_minimal_payload_parses(self, make_client):
        """A payload with only versions and defaultVersion parses."""
        data = {"versions": ["0.6.0"], "defaultVersion": "0.6.0"}
        client, _ = make_client(_discovery_response(data))
        result = client.get_versions()
        assert isinstance(result, VersionDiscovery)
        assert result.versions == ["0.6.0"]
        assert result.default_version == "0.6.0"

    def test_newer_version_than_sdk_knows_is_accepted(self, make_client):
        """A version newer than the SDK knows is accepted."""
        data = {"versions": ["9.1.0"], "defaultVersion": "9.1.0"}
        client, _ = make_client(_discovery_response(data))
        result = client.get_versions()
        assert result is not None
        assert result.versions == ["9.1.0"]

    def test_unknown_top_level_field_survives(self, make_client):
        """Unknown top-level fields are kept."""
        data = {
            "versions": ["0.6.0"],
            "defaultVersion": "0.6.0",
            "someNewField": {"a_b": 1},
        }
        client, _ = make_client(_discovery_response(data))
        result = client.get_versions()
        assert result is not None
        assert result.model_extra == {"someNewField": {"a_b": 1}}

    def test_sends_get_without_version_header(self, make_client):
        """Discovery is a GET to /common-grants/versions with no CG-Version."""
        data = {"versions": ["0.6.0"], "defaultVersion": "0.6.0"}
        client, seen = make_client(_discovery_response(data), version="0.6.0")
        client.get_versions()
        assert len(seen) == 1
        assert seen[0].method == "GET"
        assert seen[0].url.path == "/common-grants/versions"
        assert "CG-Version" not in seen[0].headers

    def test_404_returns_none(self, make_client):
        """A server without discovery (404) yields None."""
        body = {"status": 404, "message": "Not found", "errors": []}
        client, _ = make_client(lambda r: httpx.Response(404, json=body))
        assert client.get_versions() is None

    def test_500_raises_api_error(self, make_client):
        """A server error raises APIError."""
        body = {"status": 500, "message": "Boom", "errors": []}
        client, _ = make_client(lambda r: httpx.Response(500, json=body))
        with pytest.raises(APIError) as exc_info:
            client.get_versions()
        assert exc_info.value.status == 500
        assert exc_info.value.message == "Boom"
        assert exc_info.value.error is not None
        assert exc_info.value.error.status == 500

    def test_invalid_payload_raises_validation_error(self, make_client):
        """A payload that fails validation raises ValidationError."""
        data = {"versions": [], "defaultVersion": "0.6.0"}
        client, _ = make_client(_discovery_response(data))
        with pytest.raises(ValidationError):
            client.get_versions()


class TestVersionErrorSubclasses:
    """Each version.* code raises its own VersionError subclass."""

    @pytest.mark.parametrize(
        "code,status,extra,cls",
        [
            ("version.malformed", 400, {"requested": "v1"}, VersionMalformedError),
            ("version.conflict", 400, {}, VersionConflictError),
            (
                "version.unsupported",
                406,
                {"requested": "0.4.0", "scope": "operation"},
                VersionUnsupportedError,
            ),
            (
                "version.retired",
                406,
                {
                    "requested": "0.4.0",
                    "scope": "deployment",
                    "sunset": "2026-06-30T00:00:00Z",
                },
                VersionRetiredError,
            ),
        ],
    )
    def test_dispatches_on_code(self, make_client, code, status, extra, cls):
        """The raised class matches the code and carries headers."""
        body = _version_error_body(code, status, **extra)
        client, _ = make_client(
            lambda r: httpx.Response(
                status, json=body, headers={"X-Request-Id": "req-9"}
            ),
            version="0.4.0",
        )
        with pytest.raises(cls) as exc_info:
            client.get("/common-grants/opportunities")
        err = exc_info.value
        assert type(err) is cls
        assert isinstance(err, VersionError)
        assert isinstance(err, APIError)
        assert err.status == status
        assert err.headers is not None
        assert err.headers["X-Request-Id"] == "req-9"
        assert isinstance(err.error, Error)
        assert err.error.status == status
        assert err.message == "Version 0.4.0 is not supported"
        assert err.error.message == "Version error"

    def test_retired_is_unsupported(self, make_client):
        """VersionRetiredError is caught by ``except VersionUnsupportedError``."""
        body = _version_error_body(
            "version.retired",
            406,
            requested="0.4.0",
            scope="deployment",
            sunset="2026-06-30T00:00:00Z",
        )
        client, _ = make_client(
            lambda r: httpx.Response(406, json=body), version="0.4.0"
        )
        with pytest.raises(VersionUnsupportedError) as exc_info:
            client.get("/common-grants/opportunities")
        assert exc_info.value.sunset == "2026-06-30T00:00:00Z"
        assert exc_info.value.scope == "deployment"


class TestUnauthenticatedDiscovery:
    """Discovery works without an API key."""

    def test_get_versions_without_api_key(self, monkeypatch):
        """Client(config=Config(base_url=...)).get_versions() sends no credentials."""
        monkeypatch.delenv("CG_API_KEY", raising=False)
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(
                200,
                json={
                    "status": 200,
                    "message": "Success",
                    "data": {"versions": ["0.6.0"], "defaultVersion": "0.6.0"},
                },
            )

        client = Client(config=Config(base_url=BASE_URL))
        client.http = httpx.Client(transport=httpx.MockTransport(handler))
        discovery = client.get_versions()

        assert discovery is not None
        assert discovery.versions == ["0.6.0"]
        assert "X-API-Key" not in seen[0].headers
        assert "Authorization" not in seen[0].headers
        assert seen[0].headers["Accept"] == "application/json"

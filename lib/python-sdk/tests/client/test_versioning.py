"""Tests for CG-Version request pinning and version error handling."""

from typing import Any, Callable

import logging
import time

import httpx
import pytest
from pydantic import ValidationError

from common_grants_sdk.client import (
    APIError,
    Client,
    Config,
    UnconfirmedVersionError,
    VersionConflictError,
    VersionError,
    VersionLifecycleDate,
    VersionLifecycleEvent,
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
        **config: Any,
    ) -> tuple[Client, list[httpx.Request]]:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            if respond is not None:
                return respond(request)
            # Confirm the requested version, like an ADR 0032 server
            requested = request.headers.get("CG-Version")
            headers = {"CG-Version-Served": requested} if requested else {}
            return httpx.Response(200, json=_empty_page(), headers=headers)

        kwargs: dict[str, Any] = dict(config)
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

    def test_missing_header_is_not_a_mismatch(self, make_client):
        """A response without CG-Version-Served doesn't raise VersionMismatchError."""
        client, _ = make_client(
            lambda r: httpx.Response(200, json=_empty_page()),
            version="0.6.0",
            unconfirmed_version="allow",
        )
        assert client.get("/common-grants/opportunities").status_code == 200

    @pytest.mark.parametrize("value", ["", "   "])
    def test_blank_header_is_treated_as_missing(self, make_client, value):
        """A blank CG-Version-Served is unconfirmed, like a missing one."""
        client, _ = make_client(_served(value), version="0.6.0")
        with pytest.raises(UnconfirmedVersionError):
            client.get("/common-grants/opportunities")

    @pytest.mark.parametrize("value", ["0.6", "0.6.0, 0.5.0", "0.6.01"])
    def test_malformed_or_folded_served_version_raises(self, make_client, value):
        """Short or proxy-folded CG-Version-Served values raise VersionMismatchError."""
        client, _ = make_client(_served(value), version="0.6.0")
        with pytest.raises(VersionMismatchError) as exc_info:
            client.get("/common-grants/opportunities")
        assert exc_info.value.served == value

    def test_served_version_of_32_characters_passes(self, make_client):
        """The longest accepted CG-Version-Served is 32 characters."""
        client, _ = make_client(_served("0.6." + "1" * 28), version="0.6.0")
        assert client.get("/common-grants/opportunities").status_code == 200

    @pytest.mark.parametrize("length", [33, 5000])
    def test_oversized_served_version_raises(self, make_client, length):
        """A longer value is malformed, and only ``served`` holds all of it."""
        value = "0.6." + "1" * (length - 4)
        client, _ = make_client(_served(value), version="0.6.0")
        with pytest.raises(VersionMismatchError) as exc_info:
            client.get("/common-grants/opportunities")
        assert exc_info.value.served == value
        assert value not in str(exc_info.value)
        assert len(str(exc_info.value)) < 150

    def test_no_version_configured_passes(self, make_client):
        """Nothing is checked when no version was requested."""
        client, _ = make_client(_served("0.5.0"))
        assert client.get("/common-grants/opportunities").status_code == 200

    @pytest.mark.parametrize("status", [400, 404, 406, 500])
    @pytest.mark.parametrize("value", ["0.5.0", "0.6", "0.6.0, 0.5.0"])
    def test_low_level_error_response_is_returned(self, make_client, value, status):
        """get and post return an error response unchanged, whatever it was served at."""
        client, _ = make_client(_served(value, status=status), version="0.6.0")
        for response in (
            client.get("/common-grants/opportunities"),
            client.post("/common-grants/opportunities/search", json={}),
        ):
            assert response.status_code == status
            assert response.json() == _empty_page()

    @pytest.mark.parametrize("status", [404, 500])
    @pytest.mark.parametrize("value", ["0.5.0", "0.6", "0.6.0, 0.5.0"])
    def test_resource_error_response_raises_api_error(self, make_client, value, status):
        """Resource methods raise APIError with the real status."""
        client, _ = make_client(_served(value, status=status), version="0.6.0")
        for call in (
            lambda: client.opportunities.get("00000000-0000-0000-0000-000000000000"),
            client.opportunities.list,
            client.opportunities.search,
        ):
            with pytest.raises(APIError) as exc_info:
                call()
            assert exc_info.value.status == status

    def test_version_error_wins_over_a_mismatch(self, make_client):
        """A 400 version error raises its subclass despite a mismatched header."""
        body = _version_error_body("version.conflict", 400)
        client, _ = make_client(
            lambda r: httpx.Response(
                400, json=body, headers={"CG-Version-Served": "0.5.0"}
            ),
            version="0.6.0",
        )
        with pytest.raises(VersionConflictError):
            client.get("/common-grants/opportunities")

    def test_later_page_mismatch_raises(self, make_client):
        """Auto-pagination checks every page, not only the first."""

        def respond(request: httpx.Request) -> httpx.Response:
            page = int(request.url.params["page"])
            body = _empty_page()
            body["paginationInfo"] = {
                "page": page,
                "pageSize": 1,
                "totalItems": 2,
                "totalPages": 2,
            }
            served = "0.6.0" if page == 1 else "0.5.0"
            return httpx.Response(200, json=body, headers={"CG-Version-Served": served})

        client, seen = make_client(respond, version="0.6.0")
        with pytest.raises(VersionMismatchError):
            client.opportunities.list()
        assert len(seen) == 2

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


def _unconfirmed(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=_empty_page())


class TestUnconfirmedVersion:
    """Tests for 2xx responses without CG-Version-Served."""

    @pytest.fixture(autouse=True)
    def _fresh_dedupe(self, monkeypatch):
        """Reset the process-wide warning dedupe so each test sees a first warning."""
        from common_grants_sdk.client import lifecycle

        monkeypatch.setattr(lifecycle, "_logged", {})

    def test_errors_by_default_from_0_6(self, make_client):
        """Requesting 0.6.0 raises UnconfirmedVersionError naming both causes."""
        client, _ = make_client(_unconfirmed, version="0.6.0")
        with pytest.raises(UnconfirmedVersionError) as exc_info:
            client.get("/common-grants/opportunities")
        assert exc_info.value.requested == "0.6.0"
        message = str(exc_info.value)
        assert "predates version negotiation" in message
        assert "Access-Control-Expose-Headers" in message

    def test_errors_after_0_6(self, make_client):
        """Later versions also default to error."""
        client, _ = make_client(_unconfirmed, version="1.0.0")
        with pytest.raises(UnconfirmedVersionError):
            client.get("/common-grants/opportunities")

    def test_errors_through_a_resource_call(self, make_client):
        """Resource methods raise it too."""
        client, _ = make_client(_unconfirmed, version="0.6.0")
        with pytest.raises(UnconfirmedVersionError):
            client.opportunities.list(page=1)

    def test_warns_once_by_default_before_0_6(self, make_client, caplog):
        """Requesting 0.5.0 logs one warning per base URL and version."""
        client, _ = make_client(_unconfirmed, version="0.5.0")
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            assert client.get("/common-grants/opportunities").status_code == 200
            client.get("/common-grants/opportunities")
        records = [r for r in caplog.records if r.name == "common_grants_sdk.client"]
        assert len(records) == 1
        assert "0.5.0" in records[0].getMessage()
        assert "CG-Version-Served" in records[0].getMessage()

    def test_error_policy_before_0_6(self, make_client):
        """unconfirmed_version="error" raises below 0.6.0 too."""
        client, _ = make_client(
            _unconfirmed, version="0.5.0", unconfirmed_version="error"
        )
        with pytest.raises(UnconfirmedVersionError):
            client.get("/common-grants/opportunities")

    def test_warn_policy_from_0_6(self, make_client, caplog):
        """unconfirmed_version="warn" reads a 0.6.0 response with a warning."""
        client, _ = make_client(
            _unconfirmed, version="0.6.0", unconfirmed_version="warn"
        )
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            assert client.get("/common-grants/opportunities").status_code == 200
        assert len(caplog.records) == 1

    def test_allow_policy_is_silent(self, make_client, caplog):
        """unconfirmed_version="allow" reads the response without logging."""
        client, _ = make_client(
            _unconfirmed, version="0.6.0", unconfirmed_version="allow"
        )
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            assert client.get("/common-grants/opportunities").status_code == 200
        assert caplog.records == []

    def test_skipped_without_a_version(self, make_client):
        """Nothing is checked when no version was requested."""
        client, _ = make_client(_unconfirmed)
        assert client.get("/common-grants/opportunities").status_code == 200

    def test_skipped_on_custom_routes(self, make_client):
        """Routes outside /common-grants/ aren't checked, even with CG-Version."""
        client, _ = make_client(_unconfirmed, version="0.6.0")
        response = client.get("/custom/thing", headers={"CG-Version": "0.6.0"})
        assert response.status_code == 200

    def test_skipped_on_error_responses(self, make_client):
        """A non-2xx response is left for the caller."""
        client, _ = make_client(
            lambda r: httpx.Response(404, json={"message": "nope", "errors": []}),
            version="0.6.0",
        )
        assert client.get("/common-grants/opportunities").status_code == 404


_DEPRECATED_HEADERS = {
    "Deprecation": "@1767225600",
    "Sunset": "Wed, 30 Jun 2027 00:00:00 GMT",
    "Link": ", ".join(
        [
            '<https://api.example.com/docs/deprecation>; rel="deprecation"',
            '<https://api.example.com/docs/sunset>; rel=sunset; type="text/html"',
            "<https://api.example.com/common-grants/versions>; "
            'rel="successor-version version-history"',
        ]
    ),
    "CG-Version-Served": "0.5.0",
}


def _deprecated(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=_empty_page(), headers=_DEPRECATED_HEADERS)


class TestVersionLifecycle:
    """Tests for Deprecation, Sunset and Link handling."""

    @pytest.fixture(autouse=True)
    def _fresh_dedupe(self, monkeypatch):
        """Reset the process-wide logging dedupe."""
        from common_grants_sdk.client import lifecycle

        monkeypatch.setattr(lifecycle, "_logged", {})

    def test_callback_gets_a_parsed_event_every_time(self, make_client):
        """on_version_lifecycle receives every response's parsed signals."""
        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(
            _deprecated, version="0.5.0", on_version_lifecycle=events.append
        )
        client.get("/common-grants/opportunities", params={"page": 2})
        client.get("/common-grants/opportunities")

        assert len(events) == 2
        event = events[0]
        assert event.base_url == BASE_URL
        assert event.path == "/common-grants/opportunities"
        assert event.status == 200
        assert event.requested_version == "0.5.0"
        assert event.served_version == "0.5.0"
        assert event.signals == (
            "deprecation",
            "sunset",
            "successor-version",
            "version-history",
        )
        assert event.deprecation is not None
        assert event.deprecation.raw == "@1767225600"
        assert event.deprecation.date is not None
        assert event.deprecation.date.isoformat() == "2026-01-01T00:00:00+00:00"
        assert event.sunset is not None
        assert event.sunset.date is not None
        assert event.sunset.date.isoformat() == "2027-06-30T00:00:00+00:00"
        assert event.links == {
            "deprecation": "https://api.example.com/docs/deprecation",
            "sunset": "https://api.example.com/docs/sunset",
            "successor-version": f"{BASE_URL}/common-grants/versions",
            "version-history": f"{BASE_URL}/common-grants/versions",
        }

    def test_unparseable_deprecation_is_kept_raw(self, make_client):
        """A Deprecation value that isn't a date keeps only its raw text."""
        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(
            lambda r: httpx.Response(
                200, json=_empty_page(), headers={"Deprecation": "true"}
            ),
            on_version_lifecycle=events.append,
        )
        client.get("/common-grants/opportunities")
        assert events[0].signals == ("deprecation",)
        assert events[0].deprecation is not None
        assert events[0].deprecation.raw == "true"
        assert events[0].deprecation.date is None
        assert events[0].requested_version is None

    def test_whitespace_only_deprecation_is_ignored(self, make_client, caplog):
        """A whitespace-only Deprecation header makes no event and no warning."""
        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(
            lambda r: httpx.Response(
                200, json=_empty_page(), headers={"Deprecation": "   "}
            ),
            on_version_lifecycle=events.append,
        )
        default_client, _ = make_client(
            lambda r: httpx.Response(
                200, json=_empty_page(), headers={"Deprecation": "   "}
            )
        )
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            client.get("/common-grants/opportunities")
            default_client.get("/common-grants/opportunities")
        assert events == []
        assert caplog.records == []

    def test_unrelated_link_relations_are_ignored(self, make_client):
        """A Link with only other relations isn't a lifecycle signal."""
        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(
            lambda r: httpx.Response(
                200,
                json=_empty_page(),
                headers={"Link": '<https://x.example/next>; rel="next"'},
            ),
            on_version_lifecycle=events.append,
        )
        client.get("/common-grants/opportunities")
        assert events == []

    def test_custom_routes_are_not_reported(self, make_client):
        """Lifecycle headers outside /common-grants/ are ignored."""
        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(_deprecated, on_version_lifecycle=events.append)
        client.get("/custom/thing")
        assert events == []

    def test_logs_once_per_base_url_version_and_signal(self, make_client, caplog):
        """Without a callback, one warning per signal, not per page."""
        client, _ = make_client(_deprecated, version="0.5.0")
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            client.get("/common-grants/opportunities")
            client.get("/common-grants/opportunities")
            other, _ = make_client(_deprecated, version="0.5.0")
            other.get("/common-grants/opportunities")
        messages = [r.getMessage() for r in caplog.records]
        # One warning each for deprecation, sunset and successor-version;
        # version-history alone doesn't warn
        assert len(messages) == 3
        assert "is deprecated" in messages[0]
        assert BASE_URL in messages[0]
        assert "sunset" in messages[1]
        assert "has a successor version" in messages[2]
        # The successor URL appears only in its own warning
        assert "common-grants/versions" not in messages[0]
        assert "common-grants/versions" not in messages[1]

    def test_default_change_notice_warns_once(self, make_client, caplog):
        """An ADR 0032 default-change notice (successor-version only) warns once."""
        headers = {
            "CG-Version-Served": "0.4.0",
            "Link": f'<{BASE_URL}/common-grants/versions/0.5.0>; rel="successor-version", '
            f'<{BASE_URL}/common-grants/versions>; rel="version-history"',
        }
        client, _ = make_client(
            lambda r: httpx.Response(200, json=_empty_page(), headers=headers)
        )
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            client.get("/common-grants/opportunities")
            client.get("/common-grants/opportunities")
        messages = [r.getMessage() for r in caplog.records]
        assert messages == [
            f"Protocol version 0.4.0 at {BASE_URL}/common-grants/opportunities has a successor version "
            f"({BASE_URL}/common-grants/versions/0.5.0); "
            f"see {BASE_URL}/common-grants/versions. "
            "Pass on_version_lifecycle to handle this, or False to silence it."
        ]

    def test_version_history_only_reaches_callback_without_warning(
        self, make_client, caplog
    ):
        """A version-history link alone is informational: callback only."""
        headers = {
            "Link": f'<{BASE_URL}/common-grants/versions>; rel="version-history"'
        }

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=_empty_page(), headers=headers)

        events: list[VersionLifecycleEvent] = []
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            client, _ = make_client(respond, on_version_lifecycle=events.append)
            client.get("/common-grants/opportunities")
            default, _ = make_client(respond)
            default.get("/common-grants/opportunities")
        assert [e.signals for e in events] == [("version-history",)]
        assert caplog.records == []

    def test_malformed_served_version_is_dropped_without_a_version(
        self, make_client, caplog
    ):
        """In default-version mode, bogus CG-Version-Served values aren't kept."""
        counter = iter(range(1, 100))

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=_empty_page(),
                headers={
                    "Deprecation": "@1767225600",
                    "CG-Version-Served": f"evil-{next(counter)}",
                },
            )

        events: list[VersionLifecycleEvent] = []
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            client, _ = make_client(respond, on_version_lifecycle=events.append)
            client.get("/common-grants/opportunities")
            client.get("/common-grants/opportunities")
            default, _ = make_client(respond)
            default.get("/common-grants/opportunities")
            default.get("/common-grants/opportunities")
        assert [e.served_version for e in events] == [None, None]
        messages = [r.getMessage() for r in caplog.records]
        assert len(messages) == 1
        assert "Protocol version default" in messages[0]

    @pytest.mark.parametrize("version, status", [(None, 200), ("0.5.0", 404)])
    def test_oversized_served_version_is_dropped(
        self, make_client, caplog, version, status
    ):
        """An oversized CG-Version-Served reaches no event, log line or dedupe key."""
        from common_grants_sdk.client import lifecycle

        oversized = "0.5." + "1" * 29

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                status,
                json=_empty_page(),
                headers={"Deprecation": "@1767225600", "CG-Version-Served": oversized},
            )

        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(
            respond, version=version, on_version_lifecycle=events.append
        )
        client.get("/common-grants/opportunities")
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            default, _ = make_client(respond, version=version)
            default.get("/common-grants/opportunities")
        assert [e.served_version for e in events] == [None]
        assert len(caplog.records) == 1
        assert oversized not in caplog.text
        assert oversized not in str(lifecycle._logged)

    def test_dedupe_cache_is_bounded(self):
        """The process-wide dedupe evicts its oldest key past the cap."""
        from common_grants_sdk.client import lifecycle

        for i in range(lifecycle._MAX_LOGGED + 5):
            assert lifecycle._first_time(("u", str(i), "deprecation"))
        assert len(lifecycle._logged) == lifecycle._MAX_LOGGED
        assert ("u", "0", "deprecation") not in lifecycle._logged
        assert not lifecycle._first_time(
            ("u", str(lifecycle._MAX_LOGGED + 4), "deprecation")
        )

    @pytest.mark.parametrize("code", ["version.unsupported", "version.retired"])
    def test_not_reported_on_a_version_rejection(self, make_client, caplog, code):
        """A rejected version's lifecycle headers fire neither callback nor log."""
        body = _version_error_body(
            code,
            406,
            requested="0.4.0",
            scope="deployment",
            sunset="2026-06-30T00:00:00Z",
        )
        headers = {**_DEPRECATED_HEADERS, "CG-Version-Served": "0.6.0"}

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(406, json=body, headers=headers)

        events: list[VersionLifecycleEvent] = []
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            client, _ = make_client(
                respond, version="0.4.0", on_version_lifecycle=events.append
            )
            with pytest.raises(VersionUnsupportedError):
                client.get("/common-grants/opportunities")
            default, _ = make_client(respond, version="0.4.0")
            with pytest.raises(VersionUnsupportedError):
                default.get("/common-grants/opportunities")
        assert events == []
        assert caplog.records == []

    @pytest.mark.parametrize("served", ["0.6.0", "0.5.01", "0.5.0, 0.5.1"])
    def test_not_reported_on_a_served_version_mismatch(
        self, make_client, caplog, served
    ):
        """A mismatched or malformed served version fires neither callback nor log."""
        headers = {**_DEPRECATED_HEADERS, "CG-Version-Served": served}

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=_empty_page(), headers=headers)

        events: list[VersionLifecycleEvent] = []
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            client, _ = make_client(
                respond, version="0.5.0", on_version_lifecycle=events.append
            )
            with pytest.raises(VersionMismatchError):
                client.get("/common-grants/opportunities")
            default, _ = make_client(respond, version="0.5.0")
            with pytest.raises(VersionMismatchError):
                default.get("/common-grants/opportunities")
        assert events == []
        assert caplog.records == []

    def test_not_reported_on_an_unconfirmed_error(self, make_client, caplog):
        """An unconfirmed 0.6.0 response that raises fires neither callback nor log."""

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, json=_empty_page(), headers={"Deprecation": "@1767225600"}
            )

        events: list[VersionLifecycleEvent] = []
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            client, _ = make_client(
                respond,
                version="0.6.0",
                unconfirmed_version="error",
                on_version_lifecycle=events.append,
            )
            with pytest.raises(UnconfirmedVersionError):
                client.get("/common-grants/opportunities")
            default, _ = make_client(
                respond, version="0.6.0", unconfirmed_version="error"
            )
            with pytest.raises(UnconfirmedVersionError):
                default.get("/common-grants/opportunities")
        assert events == []
        assert caplog.records == []

    def test_does_not_use_deprecation_warning(self, make_client, recwarn):
        """The default goes to logging, not the warnings module."""
        client, _ = make_client(_deprecated, version="0.5.0")
        client.get("/common-grants/opportunities")
        assert not [w for w in recwarn if issubclass(w.category, DeprecationWarning)]

    def test_false_turns_default_logging_off(self, make_client, caplog):
        """on_version_lifecycle=False suppresses the default warning."""
        client, _ = make_client(
            _deprecated, version="0.5.0", on_version_lifecycle=False
        )
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            client.get("/common-grants/opportunities")
        assert caplog.records == []

    def test_reported_on_error_responses(self, make_client):
        """Lifecycle headers on a 404 still reach the callback."""
        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(
            lambda r: httpx.Response(
                404,
                json={"message": "nope", "errors": []},
                headers={"Sunset": "Wed, 30 Jun 2027 00:00:00 GMT"},
            ),
            on_version_lifecycle=events.append,
        )
        client.get("/common-grants/opportunities")
        assert events[0].status == 404
        assert events[0].signals == ("sunset",)

    @pytest.mark.parametrize(
        "served, reported",
        [("0.5.0", "0.5.0"), ("0.6.01", None), ("0.6.0, 0.5.0", None)],
    )
    def test_reported_on_error_responses_served_at_another_version(
        self, make_client, served, reported
    ):
        """A mismatched or malformed served version doesn't hide an error's lifecycle."""
        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(
            lambda r: httpx.Response(
                500,
                json={"message": "boom", "errors": []},
                headers={**_DEPRECATED_HEADERS, "CG-Version-Served": served},
            ),
            version="0.6.0",
            on_version_lifecycle=events.append,
        )
        client.get("/common-grants/opportunities")
        assert len(events) == 1
        assert events[0].status == 500
        assert events[0].requested_version == "0.6.0"
        assert events[0].served_version == reported

    def test_oversized_sunset_year_is_kept_raw(self, make_client):
        """An HTTP-date whose year overflows keeps only its raw text."""
        raw = "Thu, 01 Jan 999999999999999999999 00:00:00 GMT"
        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(
            lambda r: httpx.Response(200, json=_empty_page(), headers={"Sunset": raw}),
            on_version_lifecycle=events.append,
        )
        assert client.get("/common-grants/opportunities").status_code == 200
        assert events[0].sunset == VersionLifecycleDate(raw=raw, date=None)

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("1", None),
            ("2027", None),
            ("Tue, 01 Jan 2030 00:00:00 +0500", None),
            ("01 Jan 2030 00:00:00 GMT", None),
            ("Sun, 06 Nov 1994 08:49:37 GMT", "1994-11-06T08:49:37+00:00"),
            ("Sunday, 06-Nov-94 08:49:37 GMT", "1994-11-06T08:49:37+00:00"),
            ("Sun Nov  6 08:49:37 1994", "1994-11-06T08:49:37+00:00"),
            ("Sun Nov 13 08:49:37 1994", "1994-11-13T08:49:37+00:00"),
            ("Tue, 29 Feb 2028 00:00:00 GMT", "2028-02-29T00:00:00+00:00"),
            ("Mon, 29 Feb 2027 00:00:00 GMT", None),
            ("Wed, 31 Feb 2027 00:00:00 GMT", None),
            ("Wed Feb 31 00:00:00 2027", None),
            ("Sun, 00 Nov 2027 00:00:00 GMT", None),
            ("Sun, 06 Nov 2027 24:00:00 GMT", None),
            ("Sun, 06 Nov 2027 23:60:00 GMT", None),
            ("Sun, 06 Nov 2027 23:59:60 GMT", None),
            ("Sunday, 06-Nov-55 08:49:37 GMT", "2055-11-06T08:49:37+00:00"),
            ("Sunday, 06-Nov-00 08:49:37 GMT", "2000-11-06T08:49:37+00:00"),
            ("Sunday, 06-Nov-68 08:49:37 GMT", "2068-11-06T08:49:37+00:00"),
            ("Sunday, 06-Nov-69 08:49:37 GMT", "1969-11-06T08:49:37+00:00"),
            ("Sun, 06 Nov 055 08:49:37 GMT", "2055-11-06T08:49:37+00:00"),
            ("Sun, 06 Nov 155 08:49:37 GMT", "0155-11-06T08:49:37+00:00"),
            ("Sun Nov  6 08:49:37 0055", "2055-11-06T08:49:37+00:00"),
            ("Sun, 06 Xyz 2027 08:49:37 GMT", None),
            ("Sun, 06 nov 2027 08:49:37 GMT", "2027-11-06T08:49:37+00:00"),
            ("Sun, 06-Nov 2027 08:49:37 GMT", None),
            ("Xyz, 06 Nov 2027 08:49:37 GMT", "2027-11-06T08:49:37+00:00"),
            ("Xyz Nov  6 08:49:37 1994", None),
            # Keep this table the same as "parses Sunset" in the TypeScript SDK
        ],
    )
    def test_sunset_parses_only_http_dates(self, make_client, raw, expected):
        """Only an RFC 9110 HTTP-date gets a date; asctime is read as UTC."""
        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(
            lambda r: httpx.Response(200, json=_empty_page(), headers={"Sunset": raw}),
            on_version_lifecycle=events.append,
        )
        client.get("/common-grants/opportunities")
        sunset = events[0].sunset
        assert sunset is not None
        assert sunset.raw == raw
        assert (sunset.date.isoformat() if sunset.date else None) == expected

    def test_async_callback_is_closed_and_warned(self, make_client, caplog, recwarn):
        """An async def callback is closed with a warning, not left unawaited."""

        async def handler(event: VersionLifecycleEvent) -> None:
            return None

        client, _ = make_client(_deprecated, on_version_lifecycle=handler)
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            assert client.get("/common-grants/opportunities").status_code == 200
        assert any(
            r.name == "common_grants_sdk.client"
            and "returned an awaitable" in r.getMessage()
            for r in caplog.records
        )
        assert not [w for w in recwarn if issubclass(w.category, RuntimeWarning)]

    def test_empty_rel_link_parameter_is_ignored(self, make_client):
        """A Link header with rel=\"\" doesn't raise AttributeError."""
        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(
            lambda r: httpx.Response(
                200,
                json=_empty_page(),
                headers={"Link": '<https://example.com>; rel=""'},
            ),
            on_version_lifecycle=events.append,
        )
        assert client.get("/common-grants/opportunities").status_code == 200
        assert events == []

    @staticmethod
    def _links_from(make_client, link: str) -> dict[str, str] | None:
        """The event links the client reads from one Link header, if any."""
        events: list[VersionLifecycleEvent] = []
        client, _ = make_client(
            lambda r: httpx.Response(200, json=_empty_page(), headers={"Link": link}),
            on_version_lifecycle=events.append,
        )
        client.get("/common-grants/opportunities")
        return events[0].links if events else None

    @pytest.mark.parametrize(
        "link, expected",
        [
            (
                '<https://docs.example/guide>; title="Migration guide, <v0.5> to '
                '<v0.6>"; rel="deprecation"',
                {"deprecation": "https://docs.example/guide"},
            ),
            ('<https://a.example>; title="see; rel=deprecation "; rel="next"', None),
            (
                '<https://a.example>; title="a \\" , <https://b.example>; rel=sunset"; '
                "rel=deprecation",
                {"deprecation": "https://a.example"},
            ),
            ('<https://a.example>; rel="next"; rel="deprecation"', None),
            (
                "<https://a.example>; title=a,b; rel=sunset, "
                '<https://b.example>; rel="deprecation"',
                {"sunset": "https://a.example", "deprecation": "https://b.example"},
            ),
            ('<https://a.example>; title="unclosed; rel=deprecation', None),
            ('<https://a.example>; rel="deprecation', None),
            ("<https://a.example>; title=x, <https://b.example; rel=deprecation", None),
            (
                "<https://a.example, <https://b.example>; rel=deprecation",
                {"deprecation": "https://b.example"},
            ),
        ],
    )
    def test_link_parameters(self, make_client, link, expected):
        """Quoted values are opaque, and malformed headers don't raise."""
        assert self._links_from(make_client, link) == expected

    @pytest.mark.parametrize(
        "part",
        [
            ",<",
            '"\\',
            '\\"',
            ';rel="',
            ";rel=",
            '<a>;title="',
            ", ",
            "; ",
            ",<a>;rel=x ",
        ],
    )
    def test_long_hostile_link_is_linear(self, make_client, part):
        """A long hostile Link header is read quickly."""
        start = time.perf_counter()
        self._links_from(make_client, "<https://a.example>" + part * 100_000)
        self._links_from(make_client, '<https://a.example>; title="' + part * 100_000)
        assert time.perf_counter() - start < 2

    @pytest.mark.parametrize(
        "base_url, reported",
        [
            ("https://user:secret@api.example.com/v1/", "https://api.example.com/v1"),
            ("https://user:secret@api.example.com", "https://api.example.com"),
            ("https://API.example.com:443/v1//", "https://API.example.com:443/v1"),
        ],
    )
    def test_base_url_is_reported_without_userinfo(self, caplog, base_url, reported):
        """Events and warnings omit userinfo, but requests still authenticate."""
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            headers = {"Deprecation": "@1767225600"}
            return httpx.Response(200, json=_empty_page(), headers=headers)

        events: list[VersionLifecycleEvent] = []
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            for callback in (None, events.append):
                config = Config(
                    base_url=base_url, version="0.5.0", on_version_lifecycle=callback
                )
                client = Client(config=config)
                client.http = httpx.Client(transport=httpx.MockTransport(handler))
                client.get("/common-grants/opportunities")

        assert [event.base_url for event in events] == [reported]
        # One unconfirmed-version warning and one lifecycle warning
        unconfirmed, lifecycle = caplog.messages
        assert f"{reported} " in unconfirmed
        assert f"{reported}/common-grants/opportunities " in lifecycle
        assert "secret" not in unconfirmed + lifecycle
        has_userinfo = "@" in base_url
        assert all(("Authorization" in r.headers) is has_userinfo for r in seen)

    @pytest.mark.parametrize(
        "raw, shown",
        [
            ("x" * 200, "x" * 200),
            ("x" * 201, "x" * 200 + "..."),
            ("a\x1b[31mb\tc\x7f", "a\\x1b[31mb\\x09c\\x7f"),
            ("a\x85b\x9bc\xe9", "a\\x85b\\x9bc\\xe9"),
        ],
        ids=["200", "201", "ascii-controls", "c1"],
    )
    def test_default_warning_limits_and_escapes_server_values(
        self, make_client, caplog, raw, shown
    ):
        """Logged header values are cut and escaped; the event keeps them as sent."""
        relations = ("deprecation", "sunset", "successor-version", "version-history")
        link = ", ".join(f'<{raw}>; rel="{relation}"' for relation in relations)
        headers = {"Deprecation": raw, "Sunset": raw, "Link": link}

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=_empty_page(),
                headers=[(k, v.encode("latin-1")) for k, v in headers.items()],
            )

        events: list[VersionLifecycleEvent] = []
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            make_client(respond)[0].get("/common-grants/opportunities")
            client, _ = make_client(respond, on_version_lifecycle=events.append)
            client.get("/common-grants/opportunities")

        start = f"Protocol version default at {BASE_URL}/common-grants/opportunities "
        end = ". Pass on_version_lifecycle to handle this, or False to silence it."
        assert [r.getMessage() for r in caplog.records] == [
            f"{start}is deprecated ({shown}); see {shown}{end}",
            f"{start}has a sunset date ({shown}); see {shown}{end}",
            f"{start}has a successor version ({shown}); see {shown}{end}",
        ]
        [event] = events
        assert event.deprecation is not None and event.deprecation.raw == raw
        assert event.sunset is not None and event.sunset.raw == raw
        assert event.links == dict.fromkeys(relations, raw)

    def test_default_warning_omits_empty_link_targets(self, make_client, caplog):
        """An empty target adds no "see", as in the TypeScript SDK."""
        relations = ("deprecation", "successor-version", "version-history")
        link = ", ".join(f'<>; rel="{relation}"' for relation in relations)
        client, _ = make_client(
            lambda r: httpx.Response(200, json=_empty_page(), headers={"Link": link})
        )
        with caplog.at_level(logging.WARNING, logger="common_grants_sdk.client"):
            client.get("/common-grants/opportunities")
        assert [r.getMessage().split(". Pass")[0] for r in caplog.records] == [
            f"Protocol version default at {BASE_URL}/common-grants/opportunities is deprecated",
            f"Protocol version default at {BASE_URL}/common-grants/opportunities has a successor version ()",
        ]

    @pytest.mark.parametrize(
        "deprecation, sunset",
        [
            ("@\u0661\u0667", "Wed, \u0663\u0660 Jun 2027 00:00:00 GMT"),
            ("@\uff11", "Wed Jun \uff13\uff10 00:00:00 2027"),
        ],
    )
    def test_non_ascii_digits_are_kept_raw(self, make_client, deprecation, sunset):
        """Only ASCII digits make a date, as in the TypeScript SDK."""
        events: list[VersionLifecycleEvent] = []
        headers = [
            ("Deprecation", deprecation.encode()),
            ("Sunset", sunset.encode()),
        ]
        client, _ = make_client(
            lambda r: httpx.Response(200, json=_empty_page(), headers=headers),
            on_version_lifecycle=events.append,
        )
        client.get("/common-grants/opportunities")
        assert events[0].deprecation == VersionLifecycleDate(raw=deprecation)
        assert events[0].sunset == VersionLifecycleDate(raw=sunset)

    def test_throwing_lifecycle_callback_is_logged_without_failing_request(
        self, make_client, caplog
    ):
        """A buggy callback doesn't turn a 200 response into a request failure."""

        def boom(_event: VersionLifecycleEvent) -> None:
            raise RuntimeError("cb boom")

        client, _ = make_client(_deprecated, version="0.5.0", on_version_lifecycle=boom)
        with caplog.at_level(logging.ERROR, logger="common_grants_sdk.client"):
            response = client.get("/common-grants/opportunities")
        assert response.status_code == 200
        assert any("on_version_lifecycle" in r.message for r in caplog.records)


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

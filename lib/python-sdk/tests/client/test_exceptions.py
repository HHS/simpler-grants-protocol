"""Tests for mapping HTTP failures to APIError."""

import httpx
import pytest

from common_grants_sdk.client import Client
from common_grants_sdk.client.config import Config
from common_grants_sdk.client.exceptions import APIError, decode_json
from common_grants_sdk.schemas.pydantic.responses import Error

BASE_URL = "https://api.example.com"
OPP_ID = "573525f2-8e15-4405-83fb-e6523511d893"


def make_client(response: httpx.Response) -> Client:
    client = Client(config=Config(base_url=BASE_URL, api_key="test-key"))
    client.http = httpx.Client(transport=httpx.MockTransport(lambda r: response))
    return client


class TestSuccessWithoutJson:
    """Tests for 2xx responses whose body isn't JSON."""

    CALLS = [
        lambda c: c.get_versions(),
        lambda c: c.opportunities.get(OPP_ID),
        lambda c: c.opportunities.list(page=1),
        lambda c: c.opportunities.search(page=1),
    ]

    @pytest.mark.parametrize("call", CALLS, ids=["versions", "get", "list", "search"])
    @pytest.mark.parametrize(
        "body, content_type, message",
        [
            (
                b"<html>Sign in as applicant@example.org</html>",
                "text/html",
                "Expected a JSON response body (Content-Type: text/html)",
            ),
            (
                b"",
                "application/json",
                "Expected a JSON response body, got an empty body "
                "(Content-Type: application/json)",
            ),
            (b" \n ", None, "Expected a JSON response body, got an empty body"),
            (
                b'{"name": "applicant \xff"}',
                None,
                "Expected a JSON response body",
            ),
            (
                b'{"name": "applicant \xed\xa0\x80"}',
                None,
                "Expected a JSON response body",
            ),
        ],
        ids=["html", "empty", "blank", "invalid-utf-8", "encoded-surrogate"],
    )
    def test_raises_api_error_without_the_body(self, call, body, content_type, message):
        """APIError carries the 2xx status and headers, but no body text."""
        headers = {"X-Request-Id": "req-1"}
        if content_type is not None:
            headers["Content-Type"] = content_type
        client = make_client(httpx.Response(200, content=body, headers=headers))

        with pytest.raises(APIError) as exc_info:
            call(client)

        err = exc_info.value
        assert err.status == 200
        assert err.error is None
        assert err.headers is not None and err.headers["X-Request-Id"] == "req-1"
        assert err.message == message
        assert "applicant" not in str(err)
        assert str(err) == f"200: {message}"
        assert isinstance(err.__cause__, ValueError)

    @pytest.mark.parametrize("call", CALLS, ids=["versions", "get", "list", "search"])
    def test_deeply_nested_body_raises_api_error(self, call):
        """A body nested past the recursion limit is one that can't be decoded."""
        body = b"[" * 200_000 + b"]" * 200_000
        client = make_client(httpx.Response(200, content=body))

        with pytest.raises(APIError) as exc_info:
            call(client)

        assert exc_info.value.status == 200
        assert exc_info.value.message == "Expected a JSON response body"
        assert isinstance(exc_info.value.__cause__, RecursionError)

    @pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
    def test_other_json_encodings_still_decode(self, encoding):
        """Strict decoding keeps the encodings ``httpx`` detects."""
        body = '{"title": "café 🎓"}'.encode(encoding)
        assert decode_json(httpx.Response(200, content=body)) == {"title": "café 🎓"}


class TestRaiseApiError:
    """Tests for HTTP error responses that aren't the standard error envelope."""

    @pytest.mark.parametrize(
        "status,body,content_type,message",
        [
            (
                502,
                "<html><body>Bad Gateway</body></html>",
                "text/html",
                "<html><body>Bad Gateway</body></html>",
            ),
            (500, "", "text/plain", "Internal Server Error"),
            (500, "   \n ", "text/plain", "Internal Server Error"),
            (503, "Service Unavailable", "text/plain", "Service Unavailable"),
            (500, '{"detail": "boom"}', "application/json", '{"detail": "boom"}'),
        ],
    )
    def test_non_envelope_body_has_no_error(self, status, body, content_type, message):
        """A body that isn't an Error envelope raises APIError with error None."""
        client = make_client(
            httpx.Response(status, text=body, headers={"Content-Type": content_type})
        )
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        err = exc_info.value
        assert err.status == status
        assert err.message == message
        assert err.error is None
        assert str(err) == f"{status}: {message}"
        assert err.headers is not None
        assert err.headers["Content-Type"] == content_type
        assert isinstance(err.__cause__, httpx.HTTPStatusError)

    def test_non_envelope_message_is_trimmed(self):
        """Surrounding whitespace is stripped from the body text."""
        client = make_client(httpx.Response(503, text="  Service Unavailable\n"))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        assert exc_info.value.message == "Service Unavailable"

    def test_unknown_status_without_body_falls_back_to_status(self):
        """An empty body on a status with no reason phrase still has a message."""
        client = make_client(httpx.Response(599, text=""))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        assert exc_info.value.status == 599
        assert exc_info.value.message == "HTTP 599"
        assert exc_info.value.error is None

    def test_envelope_body_is_parsed(self):
        """A standard error envelope keeps its own message and errors."""
        body = {"status": 404, "message": "Not found", "errors": [{"field": "id"}]}
        client = make_client(httpx.Response(404, json=body))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        err = exc_info.value
        assert err.status == 404
        assert err.message == "Not found"
        assert str(err) == "404: Not found"
        assert err.error is not None
        assert err.error.status == 404
        assert err.error.message == "Not found"
        assert err.error.errors == [{"field": "id"}]

    @pytest.mark.parametrize(
        "body",
        [
            {"errors": []},
            {"status": 400, "message": "Bad", "errors": []},
        ],
    )
    def test_status_always_comes_from_the_http_response(self, body):
        """The HTTP status wins over a missing or mismatched body status."""
        client = make_client(httpx.Response(503, json=body))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        err = exc_info.value
        assert err.status == 503
        assert err.error is not None
        assert err.error.status == 503
        assert err.message == err.error.message

    def test_long_body_message_is_truncated(self):
        """A large non-envelope body is cut short so it doesn't flood logs."""
        page = "<html>" + "x" * 5000 + "</html>"
        client = make_client(httpx.Response(502, text=page))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        err = exc_info.value
        assert err.error is None
        assert len(err.message) == 1003
        assert err.message.endswith("...")

    def test_http_error_is_chained(self):
        """The original httpx error stays reachable, with the full response."""
        page = "<html>" + "x" * 5000 + "</html>"
        client = make_client(httpx.Response(502, text=page))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        cause = exc_info.value.__cause__
        assert isinstance(cause, httpx.HTTPStatusError)
        assert cause.response.text == page


class TestApiErrorAttributes:
    """APIError exposes the HTTP status, message and headers directly."""

    def test_404_carries_status_headers_and_body(self):
        """A 404 envelope surfaces status, headers and the parsed body."""
        body = {"status": 404, "message": "Not found", "errors": []}
        client = make_client(
            httpx.Response(404, json=body, headers={"X-Request-Id": "req-1"})
        )
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        err = exc_info.value
        assert err.status == 404
        assert err.message == "Not found"
        assert err.headers is not None
        assert err.headers["X-Request-Id"] == "req-1"
        assert err.error is not None
        assert err.error.message == "Not found"

    def test_500_carries_status(self):
        """A 500 surfaces as APIError with status 500."""
        client = make_client(
            httpx.Response(500, json={"message": "boom", "errors": []})
        )
        with pytest.raises(APIError) as exc_info:
            client.opportunities.list(page=1)
        assert exc_info.value.status == 500
        assert exc_info.value.message == "boom"

    def test_non_json_body_carries_headers(self):
        """A proxy page still produces an APIError with headers."""
        client = make_client(
            httpx.Response(
                502, text="<html>Bad Gateway</html>", headers={"Via": "proxy"}
            )
        )
        with pytest.raises(APIError) as exc_info:
            client.opportunities.search(page=1)
        assert exc_info.value.status == 502
        assert exc_info.value.error is None
        assert exc_info.value.headers is not None
        assert exc_info.value.headers["Via"] == "proxy"

    def test_network_error_has_no_response_details(self):
        """A transport failure has status 0, no headers, no error and no cause."""

        def fail(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused", request=request)

        client = Client(config=Config(base_url=BASE_URL, api_key="test-key"))
        client.http = httpx.Client(transport=httpx.MockTransport(fail))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        err = exc_info.value
        assert err.status == 0
        assert err.headers is None
        assert err.error is None
        assert "refused" in err.message
        assert str(err) == f"0: {err.message}"
        assert err.__cause__ is None

    def test_network_error_without_message_falls_back_to_type_name(self):
        """A transport error with empty text falls back to its class name."""

        def fail(request: httpx.Request) -> httpx.Response:
            raise httpx.PoolTimeout("", request=request)

        client = Client(config=Config(base_url=BASE_URL, api_key="test-key"))
        client.http = httpx.Client(transport=httpx.MockTransport(fail))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        err = exc_info.value
        assert err.status == 0
        assert err.headers is None
        assert err.error is None
        assert err.message == "PoolTimeout"
        assert str(err) == "0: PoolTimeout"
        assert err.__cause__ is None


class TestApiErrorConstructor:
    """APIError can be built from an Error body or from status and message."""

    def test_from_error_stays_backwards_compatible(self):
        """APIError(error) still works without headers."""
        err = APIError(Error(status=418, message="teapot", errors=[]))
        assert err.status == 418
        assert err.message == "teapot"
        assert err.headers is None
        assert err.error is not None
        assert str(err) == "418: teapot"

    def test_from_error_with_headers(self):
        """APIError(error, headers=...) keeps the headers."""
        headers = httpx.Headers({"X-Request-Id": "req-2"})
        err = APIError(Error(status=404, message="gone", errors=[]), headers=headers)
        assert err.headers is headers

    def test_from_status_and_message(self):
        """APIError without an Error body takes status and message directly."""
        headers = httpx.Headers({"Via": "proxy"})
        err = APIError(status=502, message="Bad Gateway", headers=headers)
        assert err.error is None
        assert err.status == 502
        assert err.message == "Bad Gateway"
        assert err.headers is headers
        assert str(err) == "502: Bad Gateway"

    def test_zero_status_and_empty_message_are_accepted(self):
        """Falsy status and message are valid values, not missing ones."""
        err = APIError(None, status=0, message="")
        assert err.error is None
        assert err.status == 0
        assert err.message == ""
        assert str(err) == "0: "

    @pytest.mark.parametrize(
        "kwargs",
        [{}, {"error": None}, {"status": 500}, {"message": "x"}],
    )
    def test_missing_status_or_message_raises(self, kwargs):
        """Without an Error body, both status and message are required."""
        with pytest.raises(ValueError):
            APIError(**kwargs)

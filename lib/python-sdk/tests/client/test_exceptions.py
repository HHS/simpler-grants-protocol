"""Tests for mapping HTTP failures to APIError."""

import httpx
import pytest

from common_grants_sdk.client import Client
from common_grants_sdk.client.config import Config
from common_grants_sdk.client.exceptions import APIError

BASE_URL = "https://api.example.com"
OPP_ID = "573525f2-8e15-4405-83fb-e6523511d893"


def make_client(response: httpx.Response) -> Client:
    client = Client(config=Config(base_url=BASE_URL, api_key="test-key"))
    client.http = httpx.Client(transport=httpx.MockTransport(lambda r: response))
    return client


class TestRaiseApiError:
    """Tests for HTTP error responses that aren't the standard error envelope."""

    @pytest.mark.parametrize(
        "status,body,content_type",
        [
            (502, "<html><body>Bad Gateway</body></html>", "text/html"),
            (500, "", "text/plain"),
            (503, "Service Unavailable", "text/plain"),
            (500, '{"detail": "boom"}', "application/json"),
        ],
    )
    def test_non_envelope_body_raises_api_error(self, status, body, content_type):
        """A body that isn't an Error envelope still raises APIError with the status."""
        client = make_client(
            httpx.Response(status, text=body, headers={"Content-Type": content_type})
        )
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        assert exc_info.value.error.status == status
        assert exc_info.value.error.errors == []

    def test_non_envelope_message_uses_body_text(self):
        """The raw body becomes the message so the cause isn't lost."""
        client = make_client(httpx.Response(503, text="Service Unavailable"))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        assert exc_info.value.error.message == "Service Unavailable"

    def test_empty_body_message_falls_back_to_reason_phrase(self):
        """An empty body uses the HTTP reason phrase as the message."""
        client = make_client(httpx.Response(500, text=""))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        assert exc_info.value.error.message == "Internal Server Error"

    def test_envelope_body_is_still_parsed(self):
        """A standard error envelope keeps its own message and errors."""
        body = {"status": 404, "message": "Not found", "errors": [{"field": "id"}]}
        client = make_client(httpx.Response(404, json=body))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        assert exc_info.value.error.status == 404
        assert exc_info.value.error.message == "Not found"
        assert exc_info.value.error.errors == [{"field": "id"}]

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
        assert exc_info.value.error.status == 503

    def test_long_body_message_is_truncated(self):
        """A large non-envelope body is cut short so it doesn't flood logs."""
        page = "<html>" + "x" * 5000 + "</html>"
        client = make_client(httpx.Response(502, text=page))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        message = exc_info.value.error.message
        assert len(message) < len(page)
        assert message.endswith("...")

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
    """APIError exposes the HTTP status and headers directly."""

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
        assert err.headers is not None
        assert err.headers["X-Request-Id"] == "req-1"
        assert err.error.message == "Not found"

    def test_500_carries_status(self):
        """A 500 surfaces as APIError with status 500."""
        client = make_client(
            httpx.Response(500, json={"message": "boom", "errors": []})
        )
        with pytest.raises(APIError) as exc_info:
            client.opportunities.list(page=1)
        assert exc_info.value.status == 500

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
        assert exc_info.value.headers is not None
        assert exc_info.value.headers["Via"] == "proxy"

    def test_network_error_has_no_headers(self):
        """A transport failure has status 0 and no headers."""

        def fail(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused", request=request)

        client = Client(config=Config(base_url=BASE_URL, api_key="test-key"))
        client.http = httpx.Client(transport=httpx.MockTransport(fail))
        with pytest.raises(APIError) as exc_info:
            client.opportunities.get(OPP_ID)
        assert exc_info.value.status == 0
        assert exc_info.value.headers is None

    def test_constructor_stays_backwards_compatible(self):
        """APIError(error) still works without headers."""
        from common_grants_sdk.schemas.pydantic.responses import Error

        err = APIError(Error(status=418, message="teapot", errors=[]))
        assert err.status == 418
        assert err.headers is None
        assert str(err) == "418: teapot"

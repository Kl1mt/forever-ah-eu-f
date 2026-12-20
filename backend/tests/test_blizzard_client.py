from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx
import orjson
import pytest

from fah.blizzard.client import (
    BlizzardAuthError,
    BlizzardClient,
    BlizzardError,
    RateLimiter,
    http_date,
    parse_http_date,
    parse_retry_after,
)
from fah.config import Secret

CLIENT_ID = "test-client-id-123"
SECRET = "test-secret-value-xyz"
LAST_MODIFIED = "Tue, 15 Dec 2026 10:03:12 GMT"


class FakeTime:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        if seconds >= 0.001:  # ignore the rate limiter's nanosecond spacing in tests
            self.sleeps.append(seconds)
        self.now += seconds


class Server:
    """Scripted fake of the token endpoint and the API host."""

    def __init__(self) -> None:
        self.token_count = 0
        self.api_responses: list[httpx.Response | Exception] = []
        self.requests: list[httpx.Request] = []
        self.expires_in = 86399
        self.token_status: int | None = None  # set: the token endpoint answers this

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host == "oauth.battle.net":
            if self.token_status is not None:
                return httpx.Response(self.token_status)
            self.token_count += 1
            return httpx.Response(
                200,
                json={
                    "access_token": f"tok{self.token_count}",
                    "token_type": "bearer",
                    "expires_in": self.expires_in,
                },
            )
        item = self.api_responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def api_requests(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.host != "oauth.battle.net"]


@pytest.fixture
def ft() -> FakeTime:
    return FakeTime()


@pytest.fixture
def server() -> Server:
    return Server()


@pytest.fixture
def client(server: Server, ft: FakeTime) -> BlizzardClient:
    return BlizzardClient(
        CLIENT_ID,
        Secret(SECRET),
        "eu",
        transport=httpx.MockTransport(server.handler),
        sleep=ft.sleep,
        clock=ft.clock,
        max_rps=1e9,
    )


def ok(body: object = None, **headers: str) -> httpx.Response:
    return httpx.Response(200, content=orjson.dumps(body or {"auctions": []}), headers=headers)


def test_get_builds_url_namespace_and_auth(client: BlizzardClient, server: Server) -> None:
    server.api_responses = [ok(**{"Last-Modified": LAST_MODIFIED})]
    r = client.get("/data/wow/ruleset/2/auctions/111", "dynamic-forever")
    assert r.status == 200
    assert r.last_modified == datetime(2026, 12, 15, 10, 3, 12, tzinfo=UTC)
    assert r.json() == {"auctions": []}
    req = server.api_requests()[0]
    assert str(req.url) == (
        "https://eu.api.blizzard.com/data/wow/ruleset/2/auctions/111?namespace=dynamic-forever-eu"
    )
    assert "locale" not in req.url.params
    assert req.headers["Authorization"] == "Bearer tok1"
    token_req = server.requests[0]
    assert token_req.method == "POST"
    assert token_req.content == b"grant_type=client_credentials"
    assert token_req.headers["Authorization"].startswith("Basic ")


def test_token_is_cached(client: BlizzardClient, server: Server) -> None:
    server.api_responses = [ok(), ok(), ok()]
    for _ in range(3):
        client.get("/x", "static-forever")
    assert server.token_count == 1


def test_token_refreshed_when_under_ten_minutes_left(
    client: BlizzardClient, server: Server, ft: FakeTime
) -> None:
    server.expires_in = 3600
    server.api_responses = [ok(), ok(), ok()]
    client.get("/x", "static-forever")
    ft.now += 3600 - 601  # 601 s left: still valid
    client.get("/x", "static-forever")
    assert server.token_count == 1
    ft.now += 2  # 599 s left: refresh
    client.get("/x", "static-forever")
    assert server.token_count == 2
    assert server.api_requests()[-1].headers["Authorization"] == "Bearer tok2"


def test_failed_refresh_inside_the_margin_keeps_the_valid_token(
    client: BlizzardClient, server: Server, ft: FakeTime
) -> None:
    """P15 A-11: the token endpoint is down while the cached token has minutes left.
    The request failed although its token was still good."""
    server.expires_in = 3600
    server.api_responses = [ok(), ok()]
    client.get("/x", "static-forever")
    ft.now += 3600 - 300  # 300 s left: inside the refresh margin, not expired
    server.token_status = 503
    assert client.get("/x", "static-forever").status == 200
    assert server.api_requests()[-1].headers["Authorization"] == "Bearer tok1"
    ft.now += 300  # expired: now the failed refresh is the request's failure
    with pytest.raises(BlizzardError) as exc:
        client.get("/x", "static-forever")
    assert exc.value.status == 503
    assert len(server.api_requests()) == 2


def test_token_refreshed_on_401(client: BlizzardClient, server: Server) -> None:
    server.api_responses = [httpx.Response(401), ok()]
    r = client.get("/x", "static-forever")
    assert r.status == 200
    assert server.token_count == 2
    auths = [q.headers["Authorization"] for q in server.api_requests()]
    assert auths == ["Bearer tok1", "Bearer tok2"]


def test_second_401_raises(client: BlizzardClient, server: Server) -> None:
    server.api_responses = [httpx.Response(401), httpx.Response(401)]
    with pytest.raises(BlizzardError) as exc:
        client.get("/x", "static-forever")
    assert exc.value.status == 401


def test_bad_credentials_raise_auth_error(ft: FakeTime) -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(401, json={"error": "invalid"}))
    c = BlizzardClient(
        CLIENT_ID, Secret(SECRET), transport=transport, sleep=ft.sleep, clock=ft.clock
    )
    with pytest.raises(BlizzardAuthError):
        c.get("/x", "static-forever")


def test_retry_on_5xx_with_backoff(client: BlizzardClient, server: Server, ft: FakeTime) -> None:
    server.api_responses = [httpx.Response(503), httpx.Response(502), ok()]
    r = client.get("/x", "dynamic-forever")
    assert r.status == 200
    assert ft.sleeps == [2.0, 5.0]


def test_retry_on_connection_error(client: BlizzardClient, server: Server, ft: FakeTime) -> None:
    server.api_responses = [httpx.ConnectError("boom"), httpx.ReadTimeout("slow"), ok()]
    assert client.get("/x", "dynamic-forever").status == 200
    assert ft.sleeps == [2.0, 5.0]


def test_retry_after_is_honoured(client: BlizzardClient, server: Server, ft: FakeTime) -> None:
    server.api_responses = [httpx.Response(429, headers={"Retry-After": "7"}), ok()]
    assert client.get("/x", "dynamic-forever").status == 200
    assert ft.sleeps == [7.0]


def test_gives_up_after_four_tries(client: BlizzardClient, server: Server, ft: FakeTime) -> None:
    server.api_responses = [httpx.Response(500)] * 4
    with pytest.raises(BlizzardError) as exc:
        client.get("/x", "dynamic-forever")
    assert exc.value.status == 500
    assert len(server.api_requests()) == 4
    assert ft.sleeps == [2.0, 5.0, 15.0]


def test_connection_errors_exhausted(client: BlizzardClient, server: Server) -> None:
    server.api_responses = [httpx.ConnectError("boom")] * 4
    with pytest.raises(BlizzardError, match="ConnectError after 4 tries"):
        client.get("/x", "dynamic-forever")


def test_304_with_if_modified_since(client: BlizzardClient, server: Server) -> None:
    server.api_responses = [httpx.Response(304, headers={"Last-Modified": LAST_MODIFIED})]
    since = datetime(2026, 12, 15, 10, 3, 12, tzinfo=UTC)
    status, last_modified, body = client.conditional_get("/x", "dynamic-forever", since)
    assert (status, body) == (304, b"")
    assert last_modified == since
    assert server.api_requests()[0].headers["If-Modified-Since"] == LAST_MODIFIED


def test_404_is_not_found_not_error(client: BlizzardClient, server: Server) -> None:
    server.api_responses = [httpx.Response(404)]
    assert client.get_json("/data/wow/item/1", "static-forever") is None


def test_other_4xx_raises_without_retry(client: BlizzardClient, server: Server) -> None:
    server.api_responses = [httpx.Response(403)]
    with pytest.raises(BlizzardError):
        client.get("/x", "dynamic-forever")
    assert len(server.api_requests()) == 1


def test_no_secret_in_logs_or_exceptions(
    server: Server, ft: FakeTime, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    c = BlizzardClient(
        CLIENT_ID,
        Secret(SECRET),
        transport=httpx.MockTransport(server.handler),
        sleep=ft.sleep,
        clock=ft.clock,
    )
    server.api_responses = [
        httpx.Response(401),
        httpx.Response(503),
        httpx.ConnectError(f"failed with token tok2 and {SECRET}"),
        httpx.Response(500),
        httpx.Response(500),
    ]
    with pytest.raises(BlizzardError) as exc:
        c.get("/x", "dynamic-forever")
    texts = [
        caplog.text,
        str(exc.value),
        repr(exc.value),
        repr(c),
        str(exc.value.__cause__),
        str(exc.value.__context__),
    ]
    for text in texts:
        for secret in (SECRET, "tok1", "tok2"):
            assert secret not in text


def test_auth_error_hides_secret(ft: FakeTime) -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(401, text=f"bad secret {SECRET}"))
    c = BlizzardClient(
        CLIENT_ID, Secret(SECRET), transport=transport, sleep=ft.sleep, clock=ft.clock
    )
    with pytest.raises(BlizzardAuthError) as exc:
        c.token()
    assert SECRET not in str(exc.value)


def test_response_headers_drop_cookies(client: BlizzardClient, server: Server) -> None:
    server.api_responses = [ok(**{"Set-Cookie": "a=b", "X-Thing": "1"})]
    r = client.get("/x", "dynamic-forever")
    assert "set-cookie" not in r.headers
    assert r.headers["x-thing"] == "1"


def test_rate_limiter_spaces_requests() -> None:
    ft = FakeTime()
    limiter = RateLimiter(20, clock=ft.clock, sleep=ft.sleep)
    for _ in range(5):
        limiter.wait()
    assert ft.sleeps == pytest.approx([0.05] * 4)


def test_http_dates() -> None:
    ts = datetime(2026, 12, 15, 10, 3, 12, tzinfo=UTC)
    assert http_date(ts) == LAST_MODIFIED
    assert parse_http_date(LAST_MODIFIED) == ts
    assert parse_http_date("garbage") is None
    with pytest.raises(ValueError):
        http_date(datetime(2026, 1, 1))  # noqa: DTZ001


def test_parse_retry_after() -> None:
    now = datetime(2026, 12, 15, 10, 3, 0, tzinfo=UTC)
    assert parse_retry_after("12") == 12.0
    assert parse_retry_after(LAST_MODIFIED, now) == 12.0
    assert parse_retry_after(None) is None
    assert parse_retry_after("soon") is None


def test_undecodable_body_is_a_blizzard_error(client: BlizzardClient, server: Server) -> None:
    """P15 A-8: a damaged gzip stream raised `httpx.DecodingError`, which callers that
    catch `BlizzardError` (the metadata job) did not see."""
    server.api_responses = [
        httpx.Response(
            200, stream=httpx.ByteStream(b"not gzip"), headers={"Content-Encoding": "gzip"}
        )
    ]
    with pytest.raises(BlizzardError, match="DecodingError"):
        client.get("/data/wow/item/1", "static-forever")
    assert len(server.api_requests()) == 1  # not retried: the caller's next run fetches again


def test_body_that_is_not_json_is_a_blizzard_error(client: BlizzardClient, server: Server) -> None:
    """P15 A-8: so did `orjson.JSONDecodeError` from a 200 with an HTML or empty body."""
    server.api_responses = [httpx.Response(200, content=b"<html>busy</html>"), httpx.Response(200)]
    with pytest.raises(BlizzardError, match="not JSON") as exc:
        client.get_json("/data/wow/item/1", "static-forever")
    assert "busy" not in str(exc.value)  # the message has the size, not the body
    with pytest.raises(BlizzardError, match="not JSON"):
        client.get("/data/wow/item/1", "static-forever").json()


@pytest.mark.parametrize(
    ("header", "wait"), [("299", 299.0), ("300", 300.0), ("301", 300.0), ("86400", 300.0)]
)
def test_retry_after_replaces_the_wait_up_to_300_s(
    client: BlizzardClient, server: Server, ft: FakeTime, header: str, wait: float
) -> None:
    """Spec 01 section 1: "a `Retry-After` header replaces the wait, up to 300 s".
    (P15, area K: the header was tested with 7 s only; the suite passed with a limit of
    3,000 s.)"""
    server.api_responses = [httpx.Response(503, headers={"Retry-After": header}), ok()]
    assert client.get("/x", "dynamic-forever").status == 200
    assert ft.sleeps == [wait]

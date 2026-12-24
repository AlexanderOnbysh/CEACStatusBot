import pytest
import requests
from conftest import FakeSession

from CEACStatusBot.request import FlareSolverrTransport, TransportError, make_transport
from CEACStatusBot.request.transport import DirectTransport


class JsonResponse:
    def __init__(self, body, status_code=200):
        self._body, self.status_code = body, status_code

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def transport_returning(body, calls=None):
    def fake_post(url, json=None, timeout=None):
        if calls is not None:
            calls.append((url, json))
        if isinstance(body, Exception) and not isinstance(body, ValueError):
            raise body
        return JsonResponse(body)

    return FlareSolverrTransport("http://flaresolverr:8191", session_factory=FakeSession, http_post=fake_post)


def test_flaresolverr_page_cookies_and_user_agent_carry_into_session():
    calls = []
    body = {
        "status": "ok",
        "message": "Challenge solved!",
        "solution": {
            "status": 200,
            "response": "<html>form</html>",
            "userAgent": "Mozilla/5.0 HeadlessChrome-ish",
            "cookies": [
                {"name": "cf_clearance", "value": "CLR", "domain": ".state.gov", "path": "/"},
                {"name": "ASP.NET_SessionId", "value": "SID", "domain": "ceac.state.gov", "path": "/"},
            ],
        },
    }
    page = transport_returning(body, calls).open("https://ceac.state.gov/x")
    assert calls == [("http://flaresolverr:8191/v1", {"cmd": "request.get", "url": "https://ceac.state.gov/x", "maxTimeout": 60000})]
    assert page.html == "<html>form</html>"
    assert page.status_code == 200
    assert page.session.headers["User-Agent"] == "Mozilla/5.0 HeadlessChrome-ish"
    assert page.session.cookies["cf_clearance"] == ("CLR", ".state.gov", "/")
    assert page.session.cookies["ASP.NET_SessionId"][0] == "SID"


def test_flaresolverr_error_status_raises():
    with pytest.raises(TransportError, match="Challenge not solved"):
        transport_returning({"status": "error", "message": "Error: Challenge not solved"}).open("u")


def test_flaresolverr_unreachable_raises():
    with pytest.raises(TransportError, match="unreachable"):
        transport_returning(requests.ConnectionError("refused")).open("u")


def test_flaresolverr_non_json_raises():
    with pytest.raises(TransportError, match="non-JSON"):
        transport_returning(ValueError("no json")).open("u")


def test_endpoint_with_v1_is_not_doubled():
    assert FlareSolverrTransport("http://f:8191/v1/")._endpoint == "http://f:8191/v1"


def test_make_transport_picks_by_url():
    assert isinstance(make_transport(None), DirectTransport)
    assert isinstance(make_transport("http://flaresolverr:8191"), FlareSolverrTransport)

"""How the bot reaches CEAC's status page.

Since late August 2026 ceac.state.gov sits behind a Cloudflare browser challenge ("Just a moment…",
HTTP 403) that plain HTTP clients can't pass. FlareSolverr (a headless Chrome behind a small HTTP API)
loads the page, waits out the challenge and returns the page plus its cookies and user agent. The
captcha image and the form POST then go through a normal requests.Session carrying that clearance:
Cloudflare ties cf_clearance to the user agent and IP, so the bot must run behind the same public IP
as FlareSolverr (same host or LAN) and send the same User-Agent.
"""

import requests

TIMEOUT = 30  # seconds per plain HTTP request
FLARESOLVERR_MAX_TIMEOUT_MS = 60_000  # how long Chrome may spend on the challenge

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/105.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    # No "br": requests only decodes Brotli when the brotli package is installed (it isn't).
    "Accept-Encoding": "gzip, deflate",
    "Accept-Language": "en,zh-CN;q=0.9,zh;q=0.8",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
}


class TransportError(Exception):
    """The page could not be loaded at all (network, FlareSolverr down or out-solved)."""


class Page:
    def __init__(self, html: str, status_code: int, session: requests.Session) -> None:
        self.html = html
        self.status_code = status_code
        self.session = session  # use for every follow-up request: it carries cookies + headers


class DirectTransport:
    """Plain requests, as the bot always did. Gets the Cloudflare challenge since 2026-08."""

    name = "direct"

    def __init__(self, session_factory=requests.Session) -> None:
        self._session_factory = session_factory

    def open(self, url: str) -> Page:
        session = self._session_factory()
        session.headers.update(HEADERS)
        try:
            r = session.get(url, timeout=TIMEOUT)
        except requests.RequestException as e:
            raise TransportError(f"GET {url} failed: {e}") from e
        return Page(r.text, r.status_code, session)


class FlareSolverrTransport:
    """Load the page through FlareSolverr, then continue in a requests.Session with its clearance."""

    name = "flaresolverr"

    def __init__(self, endpoint: str, session_factory=requests.Session, http_post=requests.post) -> None:
        self._endpoint = endpoint.rstrip("/")
        if not self._endpoint.endswith("/v1"):
            self._endpoint += "/v1"
        self._session_factory = session_factory
        self._http_post = http_post

    def open(self, url: str) -> Page:
        payload = {"cmd": "request.get", "url": url, "maxTimeout": FLARESOLVERR_MAX_TIMEOUT_MS}
        try:
            r = self._http_post(self._endpoint, json=payload, timeout=FLARESOLVERR_MAX_TIMEOUT_MS / 1000 + 30)
            body = r.json()
        except requests.RequestException as e:
            raise TransportError(f"FlareSolverr at {self._endpoint} unreachable: {e}") from e
        except ValueError as e:
            raise TransportError(f"FlareSolverr answered HTTP {r.status_code} with non-JSON") from e

        if body.get("status") != "ok":
            raise TransportError(f"FlareSolverr failed: {body.get('message') or body}")
        solution = body.get("solution") or {}

        session = self._session_factory()
        session.headers.update(HEADERS)
        if solution.get("userAgent"):
            session.headers["User-Agent"] = solution["userAgent"]  # cf_clearance is bound to it
        for c in solution.get("cookies") or []:
            session.cookies.set(c["name"], c["value"], domain=c.get("domain"), path=c.get("path", "/"))

        print(f"FlareSolverr: {body.get('message', 'ok')} (HTTP {solution.get('status')}, {len(solution.get('cookies') or [])} cookies)")
        return Page(solution.get("response") or "", int(solution.get("status") or 0), session)


def make_transport(flaresolverr_url: str | None):
    return FlareSolverrTransport(flaresolverr_url) if flaresolverr_url else DirectTransport()

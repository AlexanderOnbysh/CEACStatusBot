import pytest

from CEACStatusBot.request import query as query_mod

FORM_HTML = """<html><body><form>
<input type="hidden" name="__VIEWSTATE" value="VS-FROM-PAGE"/>
<input type="hidden" name="__VIEWSTATEGENERATOR" value="GEN1"/>
<input type="hidden" name="LBD_VCID_c_status_ctl00_contentplaceholder1_defaultcaptcha" value="VCID1"/>
<img id="c_status_ctl00_contentplaceholder1_defaultcaptcha_CaptchaImage" src="/ceacstattracker/BotDetectCaptcha.ashx?get=image&c=x"/>
<select id="Location_Dropdown"><option value="">- SELECT ONE -</option>
<option value="LND">UNITED KINGDOM, LONDON</option><option value="BEJ">CHINA, BEIJING</option></select>
</form></body></html>"""

CHALLENGE_HTML = "<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>cf-chl</body></html>"


def result_html(status="Issued", last_updated="19-Oct-2026", case="AA0020AKAX"):
    p = "ctl00_ContentPlaceHolder1_ucApplicationStatusView_"
    return f"""1|#||4|1234|updatePanel|ctl00_ContentPlaceHolder1_UpdatePanel1|
<span id="{p}lblCaseNo">{case}</span><span id="{p}lblStatus">{status}</span>
<span id="{p}lblAppName">NONIMMIGRANT VISA APPLICATION</span><span id="{p}lblSubmitDate">30-Aug-2026</span>
<span id="{p}lblStatusDate">{last_updated}</span><span id="{p}lblMessage">Your visa is in final processing.</span>|"""


class FakeResponse:
    def __init__(self, text="", status_code=200, content=b"", headers=None):
        self.text = text
        self.status_code = status_code
        self.content = content or text.encode()
        self.headers = headers or {}


class FakeSession:
    """Scripted requests.Session: get() serves the captcha image, post() pops from `posts`."""

    def __init__(self, posts=None, image=None):
        self.headers = {}
        self.cookies = FakeCookies()
        self.posts = list(posts or [])
        self.image = image or FakeResponse(content=b"\x89PNG", headers={"Content-Type": "image/png"})
        self.posted = []

    def get(self, url, timeout=None):
        return self.image

    def post(self, url, data=None, timeout=None):
        self.posted.append(data)
        return self.posts.pop(0)


class FakeCookies(dict):
    def set(self, name, value, domain=None, path="/"):
        self[name] = (value, domain, path)


class FakeTransport:
    name = "fake"

    def __init__(self, pages):
        from CEACStatusBot.request.transport import Page

        self._pages = [Page(html, code, session) for html, code, session in pages]
        self.opened = 0

    def open(self, url):
        self.opened += 1
        return self._pages.pop(0)


class FixedCaptcha:
    def solve(self, image):
        return "ABC123"


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    monkeypatch.setattr(query_mod, "BACKOFF", 0)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("TIMEZONE", "ACTIVE_HOURS", "STATE_FILE", "FLARESOLVERR_URL", "CAPTCHA_MODEL"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(f"{name}_FILE", raising=False)

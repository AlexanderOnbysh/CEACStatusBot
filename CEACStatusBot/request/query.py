import time

import requests
from bs4 import BeautifulSoup

from CEACStatusBot.captcha import CaptchaHandle, OnnxCaptchaHandle
from CEACStatusBot.config import captcha_model_path

from .transport import TIMEOUT, DirectTransport, TransportError

ROOT = "https://ceac.state.gov"
STATUS_URL = f"{ROOT}/ceacstattracker/status.aspx"
PAGE_URL = f"{STATUS_URL}?App=NIV"
ATTEMPTS = 5
BACKOFF = 5  # seconds between attempts

CAPTCHA_IMG_ID = "c_status_ctl00_contentplaceholder1_defaultcaptcha_CaptchaImage"
SPAN_PREFIX = "ctl00_ContentPlaceHolder1_ucApplicationStatusView_"


def _normalize_case_number(value: str | None) -> str:
    return "".join((value or "").split()).upper()


def is_challenge(html: str) -> bool:
    head = html[:5000]
    return "Just a moment" in head or "challenges.cloudflare.com" in head or "cf-chl" in head


def _describe_missing_form(html: str, status_code: int, transport_name: str) -> str:
    if is_challenge(html):
        hint = " (set FLARESOLVERR_URL)" if transport_name == "direct" else ""
        return f"CEAC answered HTTP {status_code} with a Cloudflare challenge via {transport_name}{hint}"
    return f"CEAC answered HTTP {status_code} without the status form via {transport_name} (site down or page changed?)"


def _span_text(soup: BeautifulSoup, suffix: str) -> str | None:
    tag = soup.find("span", id=SPAN_PREFIX + suffix)
    return tag.get_text(" ", strip=True) if tag else None


def load_form(transport, captchaHandle: CaptchaHandle):
    """Open the status page, download and solve its captcha.

    Returns (page, soup, location_dropdown, captcha_text). Raises TransportError when the form
    can't be reached (Cloudflare, network) and RuntimeError when the captcha image can't be fetched.
    """
    page = transport.open(PAGE_URL)
    soup = BeautifulSoup(page.html, features="lxml")
    captcha = soup.find(name="img", id=CAPTCHA_IMG_ID)
    location_dropdown = soup.find("select", id="Location_Dropdown")
    if captcha is None or location_dropdown is None:
        raise TransportError(_describe_missing_form(page.html, page.status_code, transport.name))

    try:
        img_resp = page.session.get(ROOT + captcha["src"], timeout=TIMEOUT)
    except requests.RequestException as e:
        raise RuntimeError(f"captcha image download failed: {e}") from e
    content_type = img_resp.headers.get("Content-Type", "")
    if img_resp.status_code != 200 or not content_type.startswith("image/"):
        blocked = " (Cloudflare challenge: clearance not accepted outside the browser)" if is_challenge(img_resp.text) else ""
        raise RuntimeError(f"captcha image: HTTP {img_resp.status_code} {content_type or 'no type'}{blocked}")

    return page, soup, location_dropdown, captchaHandle.solve(img_resp.content)


def query_status(
    location,
    application_num,
    passport_number,
    surname,
    captchaHandle: CaptchaHandle | None = None,
    transport=None,
):
    """Returns {"success": True, ...status fields...} or {"success": False, "error": "<why>"}."""
    captchaHandle = captchaHandle or OnnxCaptchaHandle(captcha_model_path())
    transport = transport or DirectTransport()
    last_error = "no attempt made"

    for attempt in range(1, ATTEMPTS + 1):
        if attempt > 1:
            print(f"Retrying... attempt {attempt} / {ATTEMPTS} in {BACKOFF} seconds ({last_error})")
            time.sleep(BACKOFF)

        try:
            page, soup, location_dropdown, captcha_num = load_form(transport, captchaHandle)
        except (TransportError, RuntimeError) as e:
            last_error = str(e)
            continue
        print(f"Captcha solved: {captcha_num}")

        location_value = None
        for option in location_dropdown.find_all("option"):
            if location in option.text:
                location_value = option["value"]
                break
        if not location_value:
            # Retrying won't help: wrong LOCATION. See LOCATION.md.
            return {"success": False, "error": f"location {location!r} not found in CEAC's dropdown (see LOCATION.md)"}

        data = {
            "ctl00$ToolkitScriptManager1": "ctl00$ContentPlaceHolder1$UpdatePanel1|ctl00$ContentPlaceHolder1$btnSubmit",
            "ctl00_ToolkitScriptManager1_HiddenField": ";;AjaxControlToolkit, Version=4.1.40412.0, Culture=neutral, PublicKeyToken=28f01b0e84b6d53e:en-US:acfc7575-cdee-46af-964f-5d85d9cdcf92:de1feab2:f9cec9bc:a67c2700:f2c8e708:8613aea7:3202a5a2:ab09e3fe:87104b7c:be6fb298",
            "__EVENTTARGET": "ctl00$ContentPlaceHolder1$btnSubmit",
            "__EVENTARGUMENT": "",
            "__LASTFOCUS": "",
            # Fallbacks from upstream; replaced below by the values on the page just loaded.
            "__VIEWSTATE": "8GJOG5GAuT1ex7KX3jakWssS08FPVm5hTO2feqUpJk8w5ukH4LG/o39O4OFGzy/f2XLN8uMeXUQBDwcO9rnn5hdlGUfb2IOmzeTofHrRNmB/hwsFyI4mEx0mf7YZo19g",
            "__VIEWSTATEGENERATOR": "DBF1011F",
            "__VIEWSTATEENCRYPTED": "",
            "ctl00$ContentPlaceHolder1$Visa_Application_Type": "NIV",
            "ctl00$ContentPlaceHolder1$Location_Dropdown": location_value,
            "ctl00$ContentPlaceHolder1$Visa_Case_Number": application_num,
            "ctl00$ContentPlaceHolder1$Captcha": captcha_num,
            "ctl00$ContentPlaceHolder1$Passport_Number": passport_number,
            "ctl00$ContentPlaceHolder1$Surname": surname,
            "LBD_VCID_c_status_ctl00_contentplaceholder1_defaultcaptcha": "a81747f3a56d4877bf16e1a5450fb944",
            "LBD_BackWorkaround_c_status_ctl00_contentplaceholder1_defaultcaptcha": "1",
            "__ASYNCPOST": "true",
        }
        for field in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "LBD_VCID_c_status_ctl00_contentplaceholder1_defaultcaptcha"):
            ele = soup.find(name="input", attrs={"name": field})
            if ele and ele.get("value") is not None:
                data[field] = ele["value"]

        try:
            r = page.session.post(url=STATUS_URL, data=data, timeout=TIMEOUT)
        except requests.RequestException as e:
            last_error = f"POST status form failed: {e}"
            continue
        if is_challenge(r.text):
            last_error = f"POST status form: HTTP {r.status_code} Cloudflare challenge (clearance not accepted outside the browser)"
            continue

        soup = BeautifulSoup(r.text, features="lxml")
        status = _span_text(soup, "lblStatus")
        if not status:
            # Most often a misread captcha; a fresh page brings a new one.
            last_error = "no status in the response (captcha misread or wrong case details)"
            continue

        application_num_returned = _span_text(soup, "lblCaseNo")
        if _normalize_case_number(application_num_returned) != _normalize_case_number(application_num):
            print(f"Warning: CEAC returned case {application_num_returned!r}, expected {application_num!r}")

        return {
            "success": True,
            "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
            "visa_type": _span_text(soup, "lblAppName"),
            "status": status,
            "case_created": _span_text(soup, "lblSubmitDate"),
            "case_last_updated": _span_text(soup, "lblStatusDate"),
            "description": _span_text(soup, "lblMessage"),
            "application_num": application_num_returned,
            "application_num_origin": application_num,
        }

    return {"success": False, "error": last_error}

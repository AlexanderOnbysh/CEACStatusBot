from conftest import CHALLENGE_HTML, FORM_HTML, FakeResponse, FakeSession, FakeTransport, FixedCaptcha, result_html

from CEACStatusBot.request import query_status


def run(transport, location="LONDON", number="AA0020AKAX"):
    return query_status(location, number, "X1234567", "SMITH", FixedCaptcha(), transport)


def test_success_parses_status_and_submits_page_state():
    session = FakeSession(posts=[FakeResponse(result_html())])
    res = run(FakeTransport([(FORM_HTML, 200, session)]))
    assert res["success"] is True
    assert res["status"] == "Issued"
    assert res["case_last_updated"] == "19-Oct-2026"
    assert res["description"] == "Your visa is in final processing."
    form = session.posted[0]
    assert form["ctl00$ContentPlaceHolder1$Location_Dropdown"] == "LND"
    assert form["ctl00$ContentPlaceHolder1$Captcha"] == "ABC123"
    assert form["__VIEWSTATE"] == "VS-FROM-PAGE"
    assert form["LBD_VCID_c_status_ctl00_contentplaceholder1_defaultcaptcha"] == "VCID1"


def test_case_number_with_spaces_is_not_a_crash():
    session = FakeSession(posts=[FakeResponse(result_html(case="20121183450001"))])
    res = run(FakeTransport([(FORM_HTML, 200, session)]), number="2012118 345 0001")
    assert res["success"] is True


def test_cloudflare_challenge_is_reported_after_all_attempts():
    transport = FakeTransport([(CHALLENGE_HTML, 403, FakeSession())] * 5)
    res = run(transport)
    assert res == {"success": False, "error": "CEAC answered HTTP 403 with a Cloudflare challenge via fake"}
    assert transport.opened == 5


def test_misread_captcha_retries_with_a_fresh_page():
    first = FakeSession(posts=[FakeResponse("1|#||4|0|updatePanel|nothing here|")])
    second = FakeSession(posts=[FakeResponse(result_html())])
    transport = FakeTransport([(FORM_HTML, 200, first), (FORM_HTML, 200, second)])
    assert run(transport)["success"] is True
    assert transport.opened == 2


def test_unknown_location_fails_without_retrying():
    transport = FakeTransport([(FORM_HTML, 200, FakeSession())])
    res = run(transport, location="ATLANTIS")
    assert res["success"] is False
    assert "ATLANTIS" in res["error"]
    assert transport.opened == 1


def test_captcha_image_blocked_by_cloudflare():
    blocked = FakeResponse(CHALLENGE_HTML, 403, headers={"Content-Type": "text/html"})
    transport = FakeTransport([(FORM_HTML, 200, FakeSession(image=blocked))] * 5)
    res = run(transport)
    assert "captcha image: HTTP 403" in res["error"]
    assert "clearance not accepted" in res["error"]


def test_post_blocked_by_cloudflare():
    sessions = [FakeSession(posts=[FakeResponse(CHALLENGE_HTML, 403)]) for _ in range(5)]
    res = run(FakeTransport([(FORM_HTML, 200, s) for s in sessions]))
    assert "POST status form: HTTP 403 Cloudflare challenge" in res["error"]

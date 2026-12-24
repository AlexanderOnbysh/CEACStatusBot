import datetime
import json

import pytest

from CEACStatusBot.__main__ import check_once
from CEACStatusBot.config import env
from CEACStatusBot.notification import NotificationManager
from CEACStatusBot.notification import manager as manager_mod
from CEACStatusBot.notification.handle import NotificationHandle
from CEACStatusBot.notification.manager import in_active_hours, parse_active_hours


class Recorder(NotificationHandle):
    def __init__(self, fail=False):
        self.sent, self.alerts, self.fail = [], [], fail

    def send(self, result):
        if self.fail:
            raise RuntimeError("down")
        self.sent.append(result["status"])

    def alert(self, text):
        self.alerts.append(text)


def ok(status="Issued", last_updated="19-Oct-2026"):
    return {"success": True, "status": status, "case_last_updated": last_updated, "application_num_origin": "AA1"}


@pytest.fixture
def make(tmp_path, monkeypatch):
    replies = []
    monkeypatch.setattr(manager_mod, "query_status", lambda *a, **k: replies.pop(0))

    def factory(*results, fail=False):
        replies.extend(results)
        m = NotificationManager("L", "AA1", "P", "S", status_file=str(tmp_path / "state.json"))
        rec = Recorder(fail=fail)
        m.addHandle(rec)
        return m, rec

    return factory


def test_notifies_on_first_status_then_only_on_change(make):
    m, rec = make(ok(), ok(), ok(last_updated="20-Oct-2026"), ok("Administrative Processing", "20-Oct-2026"))
    for _ in range(4):
        m.send()
    assert rec.sent == ["Issued", "Issued", "Administrative Processing"]
    assert len(m.load_state()["statuses"]) == 3


def test_failed_query_raises_with_reason(make):
    m, _ = make({"success": False, "error": "Cloudflare challenge"})
    with pytest.raises(RuntimeError, match="Cloudflare challenge"):
        m.send()


def test_status_not_saved_when_every_channel_fails(make):
    m, _ = make(ok(), fail=True)
    m.send()
    assert m.load_state().get("statuses") is None  # so the next check tries again


def test_refused_outside_active_hours_is_postponed_not_lost(make, monkeypatch):
    m, rec = make(ok("Refused"), ok("Refused"))
    monkeypatch.setattr(NotificationManager, "_NotificationManager__in_active_hours", lambda self: False)
    m.send()
    assert rec.sent == []
    monkeypatch.setattr(NotificationManager, "_NotificationManager__in_active_hours", lambda self: True)
    m.send()
    assert rec.sent == ["Refused"]


def test_health_alerts_once_after_threshold_and_on_recovery(make):
    fail = {"success": False, "error": "Cloudflare challenge"}
    m, rec = make(fail, fail, fail, fail, ok())
    results = [check_once(m, alert_after=3) for _ in range(5)]
    assert results == [False, False, False, False, True]
    assert len(rec.alerts) == 2
    assert "3 checks in a row failed" in rec.alerts[0] and "Cloudflare challenge" in rec.alerts[0]
    assert "working again (after 4" in rec.alerts[1]
    health = m.load_state()["health"]
    assert health["consecutive_failures"] == 0 and health["alerted"] is False
    assert rec.sent == ["Issued"]


def test_state_survives_round_trip_and_keeps_other_keys(make, tmp_path):
    m, _ = make(ok())
    (tmp_path / "state.json").write_text(json.dumps({"statuses": [], "health": {"consecutive_failures": 2}}))
    m.send()
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["health"] == {"consecutive_failures": 2}
    assert state["statuses"][0]["status"] == "Issued"


@pytest.mark.parametrize(
    ("window", "now", "expected"),
    [("08:00-22:00", "12:00", True), ("08:00-22:00", "23:00", False), ("22:00-02:00", "23:30", True),
     ("22:00-02:00", "01:00", True), ("22:00-02:00", "12:00", False), (None, "03:00", True)],
)
def test_active_hours(window, now, expected):
    start, end = parse_active_hours(window)
    assert in_active_hours(datetime.time.fromisoformat(now), start, end) is expected


def test_env_reads_file_variant(tmp_path, monkeypatch):
    secret = tmp_path / "s"
    secret.write_text("FROM-FILE\n")
    monkeypatch.setenv("SURNAME", "FROM-ENV")
    monkeypatch.setenv("SURNAME_FILE", str(secret))
    assert env("SURNAME") == "FROM-FILE"
    monkeypatch.delenv("SURNAME_FILE")
    assert env("SURNAME") == "FROM-ENV"
    monkeypatch.setenv("SURNAME", "  ")
    assert env("SURNAME", "dflt") == "dflt"

import datetime
import json
import os

import pytz

from CEACStatusBot.captcha import CaptchaHandle
from CEACStatusBot.config import env
from CEACStatusBot.request import query_status

from .handle import NotificationHandle

DEFAULT_ACTIVE_HOURS = "00:00-23:59"
DEFAULT_STATUS_FILE = "status_record.json"


def parse_active_hours(value: str | None) -> tuple[datetime.time, datetime.time]:
    start_str, end_str = (value or DEFAULT_ACTIVE_HOURS).split("-")
    start = datetime.datetime.strptime(start_str.strip(), "%H:%M").time()
    end = datetime.datetime.strptime(end_str.strip(), "%H:%M").time()
    return start, end


def in_active_hours(now: datetime.time, start: datetime.time, end: datetime.time) -> bool:
    if start <= end:
        return start <= now <= end
    return now >= start or now <= end  # window crosses midnight, e.g. 22:00-02:00


def local_timezone():
    name = env("TIMEZONE")
    if not name:
        return pytz.utc
    try:
        return pytz.timezone(name)
    except pytz.exceptions.UnknownTimeZoneError:
        print(f"TIMEZONE {name!r} invalid, defaulting to UTC")
        return pytz.utc


class NotificationManager:
    def __init__(
        self,
        location: str,
        number: str,
        passport_number: str,
        surname: str,
        captchaHandle: CaptchaHandle | None = None,
        transport=None,
        status_file: str | None = None,
    ) -> None:
        self.__handleList: list[NotificationHandle] = []
        self.__location = location
        self.__number = number
        self.__captchaHandle = captchaHandle
        self.__transport = transport
        self.__passport_number = passport_number
        self.__surname = surname
        self.status_file = status_file or env("STATE_FILE", DEFAULT_STATUS_FILE)

    def addHandle(self, notificationHandle: NotificationHandle) -> None:
        self.__handleList.append(notificationHandle)

    # --- state file: {"statuses": [...], "health": {...}} ---
    def load_state(self) -> dict:
        if os.path.exists(self.status_file):
            with open(self.status_file, encoding="utf-8") as file:
                return json.load(file)
        return {}

    def save_state(self, state: dict) -> None:
        tmp = f"{self.status_file}.tmp"
        with open(tmp, "w", encoding="utf-8") as file:
            json.dump(state, file, indent=2)
        os.replace(tmp, self.status_file)  # atomic: a crash never leaves half a file

    # --- checking ---
    def send(self) -> dict:
        """One check: query CEAC, notify on a change. Raises RuntimeError if the query failed."""
        res = query_status(
            self.__location,
            self.__number,
            self.__passport_number,
            self.__surname,
            self.__captchaHandle,
            self.__transport,
        )
        if not res["success"]:
            raise RuntimeError(f"Query status failed: {res.get('error', 'unknown error')}")

        current_status = res["status"]
        current_last_updated = res["case_last_updated"]
        print(f"Current status: {current_status} - Last updated: {current_last_updated}")

        state = self.load_state()
        statuses = state.get("statuses", [])
        last = statuses[-1] if statuses else {}
        if statuses and current_status == last.get("status") and current_last_updated == last.get("last_updated"):
            print("Status unchanged. No notification sent.")
            return res

        if current_status == "Refused" and not self.__in_active_hours():
            # Not saved, so the first check inside active hours still sends it.
            print(f"Outside active hours {env('ACTIVE_HOURS', DEFAULT_ACTIVE_HOURS)}. Refused notification postponed.")
            return res

        if self.__send_notifications(res):
            state = self.load_state()
            state.setdefault("statuses", []).append({
                "status": current_status,
                "last_updated": current_last_updated,
                "date": datetime.datetime.now().isoformat(),
            })
            self.save_state(state)
        else:
            print("Every notification channel failed; status not saved, next check retries.")
        return res

    def alert(self, text: str) -> None:
        for handle in self.__handleList:
            try:
                handle.alert(text)
            except Exception as e:  # noqa: BLE001 - one broken channel must not stop the others
                print(f"{type(handle).__name__} alert failed: {e}")

    def __in_active_hours(self) -> bool:
        start, end = parse_active_hours(env("ACTIVE_HOURS"))
        return in_active_hours(datetime.datetime.now(local_timezone()).time(), start, end)

    def __send_notifications(self, res: dict) -> bool:
        """True if at least one channel delivered (or none is configured)."""
        if not self.__handleList:
            return True
        delivered = False
        for handle in self.__handleList:
            try:
                handle.send(res)
                delivered = True
            except Exception as e:  # noqa: BLE001
                print(f"{type(handle).__name__} failed: {e}")
        return delivered

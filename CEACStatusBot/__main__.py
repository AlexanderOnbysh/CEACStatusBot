"""CEACStatusBot entry point.

    python -m CEACStatusBot           # service: check every CHECK_INTERVAL_MINUTES, forever (Docker)
    python -m CEACStatusBot --once    # one check, exit 1 if it failed (cron, GitHub Actions)
    python -m CEACStatusBot --probe   # reach the form and read its captcha; submits nothing
"""

import argparse
import datetime
import os
import random
import signal
import sys
import time

from dotenv import load_dotenv

from CEACStatusBot.captcha import OnnxCaptchaHandle
from CEACStatusBot.config import captcha_model_path, env
from CEACStatusBot.notification import EmailNotificationHandle, NotificationManager, TelegramNotificationHandle
from CEACStatusBot.request import TransportError, load_form, make_transport

REQUIRED = ("LOCATION", "NUMBER", "PASSPORT_NUMBER", "SURNAME")


def build_manager() -> NotificationManager:
    values = {name: env(name) for name in REQUIRED}
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise SystemExit(f"Missing required setting(s): {', '.join(missing)} (set NAME or NAME_FILE)")

    manager = NotificationManager(
        values["LOCATION"],
        values["NUMBER"],
        values["PASSPORT_NUMBER"],
        values["SURNAME"],
        captchaHandle=OnnxCaptchaHandle(captcha_model_path()),
        transport=make_transport(env("FLARESOLVERR_URL")),
    )

    bot_token, chat_id = env("TG_BOT_TOKEN"), env("TG_CHAT_ID")
    if bot_token and chat_id:
        manager.addHandle(TelegramNotificationHandle(bot_token, chat_id))
    else:
        print("Telegram notification config missing or incomplete")

    sender, to, password = env("FROM"), env("TO"), env("PASSWORD")
    if sender and to and password:
        manager.addHandle(EmailNotificationHandle(sender, to, password, env("SMTP", "")))
    else:
        print("Email notification config missing or incomplete")
    return manager


def record_health(manager: NotificationManager, error: str | None, alert_after: int) -> None:
    """Alert once after `alert_after` failed checks in a row, and once when checks recover."""
    state = manager.load_state()
    health = state.setdefault("health", {})
    failures = health.get("consecutive_failures", 0)
    now = datetime.datetime.now().isoformat(timespec="seconds")

    if error is None:
        if health.get("alerted"):
            manager.alert(f"Checks are working again (after {failures} failed in a row).")
        health.update(consecutive_failures=0, alerted=False, last_success=now, last_error=None)
    else:
        failures += 1
        health.update(consecutive_failures=failures, last_failure=now, last_error=error)
        if failures >= alert_after and not health.get("alerted"):
            manager.alert(f"{failures} checks in a row failed. Last error: {error}")
            health["alerted"] = True
    manager.save_state(state)


def check_once(manager: NotificationManager, alert_after: int) -> bool:
    started = time.monotonic()
    error = None
    try:
        manager.send()
    except Exception as e:  # noqa: BLE001 - the service loop must survive anything a check throws
        error = str(e) or type(e).__name__
        print(f"Check failed: {error}")
    print(f"Check took {time.monotonic() - started:.0f}s")
    record_health(manager, error, alert_after)
    return error is None


def probe() -> int:
    transport = make_transport(env("FLARESOLVERR_URL"))
    print(f"Transport: {transport.name}")
    try:
        _, _, dropdown, captcha = load_form(transport, OnnxCaptchaHandle(captcha_model_path()))
    except (TransportError, RuntimeError) as e:
        print(f"PROBE FAILED: {e}")
        return 1
    locations = len(dropdown.find_all("option"))
    wanted = env("LOCATION")
    found = wanted and any(wanted in o.text for o in dropdown.find_all("option"))
    print(f"PROBE OK: form loaded ({locations} locations), captcha image fetched and read as {captcha!r}")
    if wanted:
        print(f"LOCATION {wanted!r}: {'found' if found else 'NOT FOUND, see LOCATION.md'}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="CEACStatusBot")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="run one check and exit")
    mode.add_argument("--probe", action="store_true", help="only check that the form and captcha are reachable")
    args = parser.parse_args(argv)

    if os.path.exists(".env"):
        load_dotenv(dotenv_path=".env")

    if args.probe:
        return probe()

    alert_after = int(env("ALERT_AFTER_FAILURES", "3"))
    manager = build_manager()
    if args.once:
        return 0 if check_once(manager, alert_after) else 1

    # PID 1 in a container gets no default SIGTERM handling: exit promptly on docker stop.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    interval = float(env("CHECK_INTERVAL_MINUTES", "60")) * 60
    print(f"Checking every {interval / 60:.0f} min (±10%), state in {manager.status_file}")
    while True:
        check_once(manager, alert_after)
        delay = interval * random.uniform(0.9, 1.1)
        print(f"Next check in {delay / 60:.0f} min")
        sys.stdout.flush()
        time.sleep(delay)


if __name__ == "__main__":
    sys.exit(main())

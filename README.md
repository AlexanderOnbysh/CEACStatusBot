# CEACStatusBot🤖

[查看中文文档](README.Chinese.md)

Automatically check your U.S. visa application status in [CEAC](https://ceac.state.gov/CEACStatTracker/Status.aspx?App=NIV) and notify you instantly when it updates! 

## Usage

Since late August 2026 CEAC sits behind a Cloudflare browser challenge (HTTP 403 "Just a moment…"),
which plain HTTP clients can't pass. This fork is self-hosted and gets the page through
[FlareSolverr](https://github.com/FlareSolverr/FlareSolverr): a headless Chrome loads the page, and the bot
reuses its clearance cookie and user agent for the captcha and the form. The clearance is tied to the IP,
so FlareSolverr and the bot must share a public IP (same host or LAN). It works only as long as FlareSolverr
keeps up with Cloudflare; when checks keep failing the bot tells you (see `ALERT_AFTER_FAILURES`).

The GitHub Actions workflow no longer checks status: Actions only runs the tests and builds the image.

### Settings

All are environment variables; each can also be `NAME_FILE=/run/secrets/...` (Docker secrets, the file wins).
See [.env.example](.env.example).

| Setting | |
|---|---|
| `LOCATION` | embassy as in [LOCATION.md](LOCATION.md), e.g. `CHINA, BEIJING` (a unique part is enough) |
| `NUMBER` | application ID / case number, e.g. `AA0020AKAX` |
| `PASSPORT_NUMBER` | passport number |
| `SURNAME` | first 5 letters of the surname |
| `FLARESOLVERR_URL` | e.g. `http://flaresolverr:8191`; unset = plain requests (currently blocked) |
| `CHECK_INTERVAL_MINUTES` | service mode, default `60` (±10% jitter) |
| `ALERT_AFTER_FAILURES` | alert after this many failed checks in a row (and on recovery), default `3` |
| `STATE_FILE` | status history + failure counter, default `status_record.json` (`/data/...` in Docker) |
| `TIMEZONE`, `ACTIVE_HOURS` | e.g. `Europe/London`, `08:00-22:00`: a *Refused* status outside these hours is sent at the next check inside them |
| `TG_BOT_TOKEN`, `TG_CHAT_ID` | Telegram notifications ([how to get them](https://gist.github.com/nafiesl/4ad622f344cd1dc3bb1ecbe468ff9f8a)) |
| `FROM`, `TO`, `PASSWORD`, `SMTP` | email over SMTP-SSL; `TO` takes several addresses split by `\|` |

You get a message on the first successful check, then whenever the status or its "last updated" date changes.

### Run

```bash
uv sync
uv run python -m CEACStatusBot --probe   # can we reach the form and read the captcha? submits nothing
uv run python -m CEACStatusBot --once    # one check (exit 1 on failure); `uv run trigger.py` is the same
uv run python -m CEACStatusBot           # service: check every CHECK_INTERVAL_MINUTES
uv run pytest -q                         # tests, no network
```

### Docker

Every push to `main` builds `ghcr.io/alexanderonbysh/ceacstatusbot:main` (amd64). Run it next to FlareSolverr:

```yaml
services:
  flaresolverr:
    image: flaresolverr/flaresolverr:latest
  ceac-status-bot:
    image: ghcr.io/alexanderonbysh/ceacstatusbot:main
    environment:
      - FLARESOLVERR_URL=http://flaresolverr:8191
      - LOCATION_FILE=/run/secrets/ceac_location   # …and the other settings
    volumes:
      - ./data:/data   # owned by UID 1000
```

Check it from the host: `docker exec ceac-status-bot python -m CEACStatusBot --probe`.

## TODO

- [x] Send Email to multiple emails.
- [x] Add more third-party notification services.
- [ ] More human-friendly interface.

## Special Thanks

### Contributor

[h4x3rotab](https://github.com/h4x3rotab) : Telegram bot, Adaption to new CEAC interface

### Related Project

Part of the code in this repo refers to the following project. Thank you for your pretty work.

- [ceac_tracker](https://github.com/lixin-wei/ceac_tracker)
- [CEACStatTracker](https://github.com/yuzeming/CEACStatTracker)
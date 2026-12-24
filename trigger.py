"""Kept for old instructions (`uv run trigger.py`): one check, same as `python -m CEACStatusBot --once`."""

import sys

from CEACStatusBot.__main__ import main

if __name__ == "__main__":
    sys.exit(main(["--once"]))

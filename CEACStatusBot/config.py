import os
from pathlib import Path

# Repo root (…/CEACStatusBot/CEACStatusBot/config.py → …/CEACStatusBot), so captcha.onnx is
# found no matter what the working directory is (cron, Docker, GitHub Actions).
ROOT_DIR = Path(__file__).resolve().parent.parent


def env(name: str, default: str | None = None) -> str | None:
    """Read NAME, or the file named by NAME_FILE (Docker secrets). NAME_FILE wins if both are set."""
    file_path = os.getenv(f"{name}_FILE")
    if file_path:
        try:
            return Path(file_path).read_text(encoding="utf-8").strip()
        except OSError as e:
            raise RuntimeError(f"{name}_FILE={file_path} can't be read: {e}") from e
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def captcha_model_path() -> str:
    return env("CAPTCHA_MODEL", str(ROOT_DIR / "captcha.onnx"))

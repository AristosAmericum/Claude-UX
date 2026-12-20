from __future__ import annotations
import json
import os
import time
from pathlib import Path

DEFAULT_COOKIE_PATH = Path.home() / ".config" / "nlm" / "cookies.json"
MAX_AGE_DAYS = 7


class CookieError(Exception):
    pass


def load_cookies(path: Path = DEFAULT_COOKIE_PATH) -> list[dict]:
    env_cookies = os.environ.get("NLM_COOKIES")
    if env_cookies:
        try:
            data = json.loads(env_cookies)
        except json.JSONDecodeError as e:
            raise CookieError(f"Failed to parse NLM_COOKIES environment variable: {e}")
        if not isinstance(data, list):
            raise CookieError(
                "Invalid cookie format in NLM_COOKIES env var: expected a list of cookie dicts."
            )
        return data

    if not path.exists():
        raise CookieError(
            f"Cookie file not found: {path}\n"
            "Export cookies via EditThisCookie (Chrome) or Cookie-Editor (Firefox) "
            f"and save to {path}"
        )
    age_days = (time.time() - path.stat().st_mtime) / 86400
    if age_days > MAX_AGE_DAYS:
        raise CookieError(
            f"Cookies in {path} are {age_days:.0f} days old (max {MAX_AGE_DAYS}).\n"
            "Re-export cookies from your browser."
        )
    data = json.loads(path.read_text())
    if not isinstance(data, list):
        raise CookieError(
            f"Invalid cookie format in {path}: expected a list of cookie dicts."
        )
    return data


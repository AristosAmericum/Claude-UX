import json
import time
from pathlib import Path
import pytest
from render.auth import CookieError, load_cookies


def _write_cookies(path: Path, data: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def test_load_cookies_returns_list(tmp_path):
    p = tmp_path / "cookies.json"
    cookies = [{"name": "SID", "value": "abc", "domain": ".google.com"}]
    _write_cookies(p, cookies)
    result = load_cookies(p)
    assert result == cookies


def test_missing_file_raises(tmp_path):
    with pytest.raises(CookieError, match="not found"):
        load_cookies(tmp_path / "missing.json")


def test_invalid_format_raises(tmp_path):
    p = tmp_path / "cookies.json"
    p.write_text('{"not": "a list"}')
    with pytest.raises(CookieError, match="expected a list"):
        load_cookies(p)


def test_stale_cookies_raise(tmp_path, monkeypatch):
    p = tmp_path / "cookies.json"
    cookies = [{"name": "SID", "value": "abc"}]
    _write_cookies(p, cookies)
    # Backdate the file mtime by 8 days
    old_mtime = time.time() - (8 * 86400)
    import os
    os.utime(p, (old_mtime, old_mtime))
    with pytest.raises(CookieError, match="days old"):
        load_cookies(p)


def test_fresh_cookies_do_not_raise(tmp_path):
    p = tmp_path / "cookies.json"
    cookies = [{"name": "SID", "value": "abc"}]
    _write_cookies(p, cookies)
    result = load_cookies(p)
    assert len(result) == 1


def test_load_cookies_from_env(monkeypatch):
    cookies = [{"name": "SID", "value": "abc", "domain": ".google.com"}]
    monkeypatch.setenv("NLM_COOKIES", json.dumps(cookies))
    result = load_cookies()
    assert result == cookies


def test_load_cookies_from_env_invalid_json(monkeypatch):
    monkeypatch.setenv("NLM_COOKIES", "{invalid json}")
    with pytest.raises(CookieError, match="Failed to parse NLM_COOKIES"):
        load_cookies()


def test_load_cookies_from_env_not_list(monkeypatch):
    monkeypatch.setenv("NLM_COOKIES", '{"not": "a list"}')
    with pytest.raises(CookieError, match="expected a list"):
        load_cookies()


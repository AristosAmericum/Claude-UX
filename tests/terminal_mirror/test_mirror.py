import httpx
import pytest
from terminal_mirror.mirror import (
    format_time,
    format_progress,
    render_line,
    fetch_state,
)


def _fake_get_capturing(captured):
    def fake_get(url, headers=None, timeout=None):
        captured["headers"] = headers
        req = httpx.Request("GET", url)
        return httpx.Response(200, json={"current": {}, "queue": []}, request=req)
    return fake_get


def test_fetch_state_sends_bearer_when_token_set(monkeypatch):
    import terminal_mirror.mirror as mirror
    captured = {}
    monkeypatch.setattr(mirror.httpx, "get", _fake_get_capturing(captured))
    fetch_state("http://localhost:8000", token="s3cret")
    assert captured["headers"]["Authorization"] == "Bearer s3cret"


def test_fetch_state_no_auth_header_when_token_unset(monkeypatch):
    import terminal_mirror.mirror as mirror
    captured = {}
    monkeypatch.setattr(mirror.httpx, "get", _fake_get_capturing(captured))
    fetch_state("http://localhost:8000", token=None)
    assert "Authorization" not in (captured["headers"] or {})


def test_format_time_minutes_and_seconds():
    assert format_time(75.0) == "01:15"
    assert format_time(0.0) == "00:00"
    assert format_time(3661.0) == "61:01"


def test_format_progress_known_duration():
    result = format_progress(30.0, 120.0)
    assert "00:30" in result
    assert "02:00" in result
    assert "[" in result and "]" in result


def test_format_progress_unknown_duration():
    result = format_progress(30.0, None)
    assert "00:30" in result
    assert "--:--" in result


def test_format_progress_zero_duration():
    result = format_progress(0.0, 0.0)
    assert "--:--" in result


def test_render_line_idle():
    state = {
        "current": {
            "artifact_id": None,
            "kind": None,
            "uri": None,
            "duration": None,
            "position": 0.0,
            "status": "idle",
        },
        "queue": [],
    }
    line = render_line(state)
    assert "\r" in line
    assert "IDLE" in line


def test_render_line_playing():
    state = {
        "current": {
            "artifact_id": "abc-123",
            "kind": "lecture",
            "uri": "http://localhost:8000/audio/abc-123.m4a",
            "duration": 600.0,
            "position": 120.0,
            "status": "playing",
        },
        "queue": [],
    }
    line = render_line(state)
    assert "PLAYING" in line
    assert "lecture" in line
    assert "02:00" in line
    assert "10:00" in line

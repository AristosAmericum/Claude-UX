import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch, call
import pytest
from render.cli import parse_args, resolve_plan_text


def test_parse_args_defaults():
    args = parse_args([
        "--plan", "My plan",
        "--notebook", "https://notebooklm.google.com/notebook/abc",
    ])
    assert args.plan == "My plan"
    assert args.kind == "lecture"
    assert args.coordinator == "http://localhost:8000"


def test_parse_args_explicit_values():
    args = parse_args([
        "--plan", "My plan",
        "--notebook", "https://notebooklm.google.com/notebook/abc",
        "--kind", "lecture",
        "--coordinator", "http://192.0.2.5:8000",
        "--out", "/tmp/audio",
    ])
    assert args.kind == "lecture"
    assert args.coordinator == "http://192.0.2.5:8000"


def test_parse_args_headed_defaults_false():
    args = parse_args([
        "--plan", "My plan",
        "--notebook", "https://notebooklm.google.com/notebook/abc",
    ])
    assert args.headed is False


def test_parse_args_headed_flag():
    args = parse_args([
        "--plan", "My plan",
        "--notebook", "https://notebooklm.google.com/notebook/abc",
        "--headed",
    ])
    assert args.headed is True


def test_parse_args_rejects_podcast():
    # Podcast is deferred — CLI must reject it at the argument boundary.
    with pytest.raises(SystemExit):
        parse_args([
            "--plan", "My plan",
            "--notebook", "https://notebooklm.google.com/notebook/abc",
            "--kind", "podcast",
        ])


def test_run_render_rejects_podcast():
    # Guard fires before any browser launch, so no source is uploaded.
    import asyncio
    from render.cli import run_render
    with pytest.raises(ValueError):
        asyncio.run(run_render(plan="p", notebook="https://x", kind="podcast"))


def test_resolve_plan_text_inline():
    assert resolve_plan_text("My plan text") == "My plan text"


def test_resolve_plan_text_from_file(tmp_path):
    p = tmp_path / "plan.txt"
    p.write_text("Plan from file")
    assert resolve_plan_text(str(p)) == "Plan from file"


def test_resolve_plan_text_missing_file():
    # A path that looks like a file (has extension) but doesn't exist → error
    with pytest.raises(FileNotFoundError):
        resolve_plan_text("/nonexistent/plan.txt")


def _args_for_run(tmp_path):
    m4a = tmp_path / "x.m4a"
    m4a.write_bytes(b"fake")
    return parse_args([
        "--plan", "p",
        "--notebook", "https://notebooklm.google.com/notebook/abc",
        "--coordinator", "http://localhost:8000",
    ]), m4a


def test_run_handles_coordinator_rejection_without_traceback(tmp_path, monkeypatch, capsys):
    import asyncio
    import httpx
    import render.cli as cli

    args, m4a = _args_for_run(tmp_path)

    async def fake_run_render(**kw):
        return m4a, "artifact-1"

    def fake_post(url, json=None, timeout=None, headers=None):
        req = httpx.Request("POST", url)
        return httpx.Response(400, text="Audio file not found in cache", request=req)

    monkeypatch.setattr(cli, "run_render", fake_run_render)
    monkeypatch.setattr(cli.httpx, "post", fake_post)

    with pytest.raises(SystemExit) as exc:
        asyncio.run(cli._run(args))
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "rejected enqueue (400)" in err
    assert "Manual enqueue" in err


def test_run_enqueues_extracted_duration(tmp_path, monkeypatch):
    import asyncio
    import httpx
    import render.cli as cli

    args, m4a = _args_for_run(tmp_path)
    captured = {}

    async def fake_run_render(**kw):
        return m4a, "artifact-1"

    def fake_post(url, json=None, timeout=None, headers=None):
        captured["json"] = json
        req = httpx.Request("POST", url)
        return httpx.Response(200, json={"ok": True}, request=req)

    monkeypatch.setattr(cli, "run_render", fake_run_render)
    monkeypatch.setattr(cli, "extract_duration", lambda p: 99.0)
    monkeypatch.setattr(cli.httpx, "post", fake_post)

    asyncio.run(cli._run(args))
    assert captured["json"]["duration"] == 99.0


def test_run_enqueue_sends_bearer_when_token_set(tmp_path, monkeypatch):
    import asyncio
    import httpx
    import render.cli as cli

    args, m4a = _args_for_run(tmp_path)
    captured = {}

    async def fake_run_render(**kw):
        return m4a, "artifact-1"

    def fake_post(url, json=None, timeout=None, headers=None):
        captured["headers"] = headers
        req = httpx.Request("POST", url)
        return httpx.Response(200, json={"ok": True}, request=req)

    monkeypatch.setattr(cli, "run_render", fake_run_render)
    monkeypatch.setattr(cli.httpx, "post", fake_post)
    monkeypatch.setenv("COORDINATOR_TOKEN", "s3cret")

    asyncio.run(cli._run(args))
    assert captured["headers"]["Authorization"] == "Bearer s3cret"


def test_run_handles_coordinator_unreachable(tmp_path, monkeypatch, capsys):
    import asyncio
    import httpx
    import render.cli as cli

    args, m4a = _args_for_run(tmp_path)

    async def fake_run_render(**kw):
        return m4a, "artifact-1"

    def fake_post(url, json=None, timeout=None, headers=None):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(cli, "run_render", fake_run_render)
    monkeypatch.setattr(cli.httpx, "post", fake_post)

    with pytest.raises(SystemExit) as exc:
        asyncio.run(cli._run(args))
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "unreachable" in err
    assert "Manual enqueue" in err

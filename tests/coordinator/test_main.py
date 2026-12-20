# tests/coordinator/test_main.py
import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def reset_state(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_AUDIO_CACHE", str(tmp_path))
    import coordinator.main as m
    from coordinator.state import CoordinatorState
    m.state = CoordinatorState()
    m.STATE_FILE = tmp_path / "state.json"
    m.CACHE_DIR = tmp_path
    # Re-mount StaticFiles on the new cache dir
    from fastapi.staticfiles import StaticFiles
    routes_to_remove = [r for r in m.app.routes if getattr(r, "name", None) == "audio"]
    for r in routes_to_remove:
        m.app.routes.remove(r)
    m.app.mount("/audio", StaticFiles(directory=str(tmp_path)), name="audio")
    yield


@pytest.fixture()
def client():
    from coordinator.main import app
    return TestClient(app)


def test_get_state_default(client):
    resp = client.get("/state")
    assert resp.status_code == 200
    data = resp.json()
    assert data["current"]["status"] == "idle"
    assert data["queue"] == []


def test_enqueue_sets_current_when_idle(client, tmp_path):
    # Create a fake audio file so validation passes
    (tmp_path / "abc.m4a").write_bytes(b"fake")
    resp = client.post("/enqueue", json={
        "artifact_id": "abc",
        "uri": f"http://localhost:8000/audio/abc.m4a",
        "kind": "lecture",
        "duration": 120.0,
    })
    assert resp.status_code == 200
    state = client.get("/state").json()
    assert state["current"]["artifact_id"] == "abc"
    assert state["current"]["status"] == "queued"


def test_play_sets_status(client, tmp_path):
    (tmp_path / "abc.m4a").write_bytes(b"fake")
    client.post("/enqueue", json={
        "artifact_id": "abc",
        "uri": f"http://localhost:8000/audio/abc.m4a",
        "kind": "lecture",
        "duration": 120.0,
    })
    resp = client.post("/play")
    assert resp.status_code == 200
    assert client.get("/state").json()["current"]["status"] == "playing"


def test_pause_sets_status(client, tmp_path):
    (tmp_path / "abc.m4a").write_bytes(b"fake")
    client.post("/enqueue", json={
        "artifact_id": "abc",
        "uri": "http://localhost:8000/audio/abc.m4a",
        "kind": "lecture",
        "duration": 120.0,
    })
    client.post("/play")
    resp = client.post("/pause")
    assert resp.status_code == 200
    assert client.get("/state").json()["current"]["status"] == "paused"


def test_seek_updates_position(client, tmp_path):
    (tmp_path / "abc.m4a").write_bytes(b"fake")
    client.post("/enqueue", json={
        "artifact_id": "abc",
        "uri": "http://localhost:8000/audio/abc.m4a",
        "kind": "lecture",
        "duration": 120.0,
    })
    client.post("/play")
    resp = client.post("/seek", json={"position": 45.0})
    assert resp.status_code == 200
    assert client.get("/state").json()["current"]["position"] == 45.0


def test_seek_rejected_when_nothing_loaded(client):
    resp = client.post("/seek", json={"position": 45.0})
    assert resp.status_code == 409


def test_position_callback_updates_matching_artifact(client, tmp_path):
    (tmp_path / "abc.m4a").write_bytes(b"fake")
    client.post("/enqueue", json={
        "artifact_id": "abc",
        "uri": "http://localhost:8000/audio/abc.m4a",
        "kind": "lecture",
        "duration": 120.0,
    })
    resp = client.post("/position", json={"artifact_id": "abc", "position": 60.0})
    assert resp.status_code == 200
    assert client.get("/state").json()["current"]["position"] == 60.0


def test_position_callback_ignores_wrong_artifact(client, tmp_path):
    (tmp_path / "abc.m4a").write_bytes(b"fake")
    client.post("/enqueue", json={
        "artifact_id": "abc",
        "uri": "http://localhost:8000/audio/abc.m4a",
        "kind": "lecture",
        "duration": 120.0,
    })
    client.post("/position", json={"artifact_id": "wrong", "position": 99.0})
    assert client.get("/state").json()["current"]["position"] == 0.0


def test_play_with_nothing_queued_returns_409(client):
    resp = client.post("/play")
    assert resp.status_code == 409


def test_pause_rejected_when_not_playing(client):
    resp = client.post("/pause")
    assert resp.status_code == 409


def test_enqueue_rejects_unsupported_kind(client, tmp_path):
    (tmp_path / "abc.m4a").write_bytes(b"fake")
    resp = client.post("/enqueue", json={
        "artifact_id": "abc",
        "uri": "http://localhost:8000/audio/abc.m4a",
        "kind": "podcast",
        "duration": 120.0,
    })
    assert resp.status_code == 501


def test_enqueue_rejects_invalid_kind(client, tmp_path):
    (tmp_path / "abc.m4a").write_bytes(b"fake")
    resp = client.post("/enqueue", json={
        "artifact_id": "abc",
        "uri": "http://localhost:8000/audio/abc.m4a",
        "kind": "garbage",
        "duration": 120.0,
    })
    assert resp.status_code == 422


def test_render_rejects_podcast(client):
    resp = client.post("/render", json={
        "plan": "p",
        "notebook": "https://notebooklm.google.com/notebook/123",
        "kind": "podcast",
    })
    assert resp.status_code == 501


def test_show_image_stores_image_url(client):
    client.post(
        "/show-image",
        json={"image_url": "http://example.com/img.png", "display_target": "watch"},
    )
    assert client.get("/state").json()["current_image"] == "http://example.com/img.png"


def test_enqueue_rejects_missing_file(client):
    resp = client.post("/enqueue", json={
        "artifact_id": "missing",
        "uri": "http://localhost:8000/audio/missing.m4a",
        "kind": "lecture",
        "duration": 60.0,
    })
    assert resp.status_code == 400


def test_show_image(client):
    resp = client.post(
        "/show-image",
        json={"image_url": "http://example.com/img.png", "display_target": "airplay:123"},
    )
    assert resp.status_code == 200
    state = client.get("/state").json()
    assert state["display_target"] == "airplay:123"


def test_get_receivers_returns_state_receivers(client):
    import coordinator.main as m

    m.state.devices["receivers"] = ["tv-1", "tv-2"]
    resp = client.get("/receivers")
    assert resp.status_code == 200
    assert resp.json() == {"receivers": ["tv-1", "tv-2"]}


def test_render_to_coordinator_seam(client, tmp_path):
    # Simulate the render CLI handoff: it downloads <artifact_id>.m4a into the
    # shared cache and POSTs /enqueue with a URI built from the filename. This
    # guards the field-name contract (artifact_id/uri/kind/duration) across the seam.
    artifact_id = "550e8400-uuid"
    m4a = tmp_path / f"{artifact_id}.m4a"
    m4a.write_bytes(b"audio")
    uri = f"http://localhost:8000/audio/{m4a.name}"

    resp = client.post("/enqueue", json={
        "artifact_id": artifact_id,
        "uri": uri,
        "kind": "lecture",
        "duration": None,
    })
    assert resp.status_code == 200
    current = client.get("/state").json()["current"]
    assert current["artifact_id"] == artifact_id
    assert current["uri"] == uri
    assert current["kind"] == "lecture"
    assert current["status"] == "queued"


def test_render_triggers_background_task(client, monkeypatch, tmp_path):
    # Mock run_render to bypass Playwright and create a fake m4a file
    m4a_path = tmp_path / "mock-generated.m4a"
    m4a_path.write_bytes(b"rendered audio")

    async def mock_run_render(plan, notebook, kind, out_dir, cookies_path):
        return m4a_path, "mock-artifact-id"

    import render.cli

    monkeypatch.setattr(render.cli, "run_render", mock_run_render)

    # Set up mock cookies environment variable to bypass auth checks in mock execution
    monkeypatch.setenv("NLM_COOKIES", "[]")

    # Trigger render
    resp = client.post(
        "/render",
        json={
            "plan": "My render plan",
            "notebook": "https://notebooklm.google.com/notebook/123",
            "kind": "lecture",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["artifact_id"] == "rendering-lecture"

    # Immediately after POST /render, state should have transitioned from rendering to queued
    # since TestClient runs background tasks synchronously.
    state = client.get("/state").json()
    assert state["current"]["status"] == "queued"
    assert state["current"]["artifact_id"] == "mock-artifact-id"
    assert "mock-generated.m4a" in state["current"]["uri"]


def test_render_populates_duration(client, monkeypatch, tmp_path):
    import coordinator.main as main
    import render.cli

    m4a_path = tmp_path / "mock-generated.m4a"
    m4a_path.write_bytes(b"rendered audio")

    async def mock_run_render(plan, notebook, kind, out_dir, cookies_path):
        return m4a_path, "mock-artifact-id"

    monkeypatch.setattr(render.cli, "run_render", mock_run_render)
    monkeypatch.setattr(main, "extract_duration", lambda p: 222.0)
    monkeypatch.setenv("NLM_COOKIES", "[]")

    resp = client.post(
        "/render",
        json={
            "plan": "My render plan",
            "notebook": "https://notebooklm.google.com/notebook/123",
            "kind": "lecture",
        },
    )
    assert resp.status_code == 200
    state = client.get("/state").json()
    assert state["current"]["duration"] == 222.0


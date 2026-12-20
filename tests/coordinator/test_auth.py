# tests/coordinator/test_auth.py
import pytest
from fastapi.testclient import TestClient

TOKEN = "s3cret"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(autouse=True)
def reset_state(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_AUDIO_CACHE", str(tmp_path))
    import coordinator.main as m
    from coordinator.state import CoordinatorState
    m.state = CoordinatorState()
    m.STATE_FILE = tmp_path / "state.json"
    m.CACHE_DIR = tmp_path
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


def _enqueue_body(tmp_path):
    (tmp_path / "abc.m4a").write_bytes(b"fake")
    return {
        "artifact_id": "abc",
        "uri": "http://localhost:8000/audio/abc.m4a",
        "kind": "lecture",
        "duration": 120.0,
    }


def test_mutation_without_token_rejected(client, monkeypatch):
    monkeypatch.setenv("COORDINATOR_TOKEN", TOKEN)
    resp = client.post("/play")
    assert resp.status_code == 401


def test_mutation_with_wrong_token_rejected(client, monkeypatch):
    monkeypatch.setenv("COORDINATOR_TOKEN", TOKEN)
    resp = client.post("/play", headers={"Authorization": "Bearer nope"})
    assert resp.status_code == 401


def test_mutation_with_token_allowed(client, monkeypatch, tmp_path):
    monkeypatch.setenv("COORDINATOR_TOKEN", TOKEN)
    resp = client.post("/enqueue", json=_enqueue_body(tmp_path), headers=AUTH)
    assert resp.status_code == 200


def test_state_requires_token_when_set(client, monkeypatch):
    monkeypatch.setenv("COORDINATOR_TOKEN", TOKEN)
    assert client.get("/state").status_code == 401
    assert client.get("/state", headers=AUTH).status_code == 200


def test_audio_mount_is_tokenless(client, monkeypatch, tmp_path):
    monkeypatch.setenv("COORDINATOR_TOKEN", TOKEN)
    (tmp_path / "song.m4a").write_bytes(b"audio")
    # No Authorization header — the media mount must stay reachable for AVPlayer.
    resp = client.get("/audio/song.m4a")
    assert resp.status_code == 200
    assert resp.content == b"audio"


def test_default_open_when_token_unset(client, monkeypatch):
    monkeypatch.delenv("COORDINATOR_TOKEN", raising=False)
    # No token configured → endpoints reachable without a header (dev/test mode).
    assert client.get("/state").status_code == 200

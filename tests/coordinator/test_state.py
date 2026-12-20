import json
from pathlib import Path
import pytest
from coordinator.state import CoordinatorState, PlaybackState


def test_default_state_is_idle():
    s = CoordinatorState()
    assert s.current.status == "idle"
    assert s.current.artifact_id is None
    assert s.queue == []


def test_to_dict_shape():
    s = CoordinatorState()
    d = s.to_dict()
    assert "current" in d
    assert "queue" in d
    assert d["current"]["status"] == "idle"
    assert d["current"]["position"] == 0.0


def test_persist_and_load_roundtrip(tmp_path):
    path = tmp_path / "state.json"
    s = CoordinatorState(
        current=PlaybackState(
            artifact_id="abc",
            kind="lecture",
            uri="http://localhost:8000/audio/abc.m4a",
            duration=120.0,
            position=30.5,
            status="playing",
        ),
        queue=[{"artifact_id": "def"}],
    )
    s.persist(path)
    loaded = CoordinatorState.load(path)
    assert loaded.current.artifact_id == "abc"
    assert loaded.current.status == "playing"
    assert loaded.current.position == 30.5
    assert len(loaded.queue) == 1


def test_load_missing_file_returns_default(tmp_path):
    path = tmp_path / "nonexistent.json"
    s = CoordinatorState.load(path)
    assert s.current.status == "idle"


def test_persist_writes_valid_json(tmp_path):
    path = tmp_path / "state.json"
    CoordinatorState().persist(path)
    data = json.loads(path.read_text())
    assert data["current"]["status"] == "idle"


def test_persist_leaves_no_temp_file(tmp_path):
    path = tmp_path / "state.json"
    CoordinatorState().persist(path)
    assert not (tmp_path / "state.json.tmp").exists()


def test_load_corrupt_json_returns_default(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{ this is not valid json")
    s = CoordinatorState.load(path)
    assert s.current.status == "idle"
    # Bad file is set aside so the coordinator can still start.
    assert (tmp_path / "state.json.corrupt").exists()


def test_load_schema_drift_returns_default(tmp_path):
    path = tmp_path / "state.json"
    # Valid JSON but an unknown field would blow up PlaybackState(**...)
    path.write_text(json.dumps({"current": {"bogus_field": 1}}))
    s = CoordinatorState.load(path)
    assert s.current.status == "idle"


def test_show_image_field_roundtrip(tmp_path):
    path = tmp_path / "state.json"
    s = CoordinatorState(current_image="http://example.com/img.png")
    s.persist(path)
    assert CoordinatorState.load(path).current_image == "http://example.com/img.png"

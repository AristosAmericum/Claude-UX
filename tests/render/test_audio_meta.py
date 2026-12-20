from types import SimpleNamespace

import pytest

from render.audio_meta import extract_duration


def test_extract_duration_reads_mp4(monkeypatch, tmp_path):
    import render.audio_meta as audio_meta

    fake = SimpleNamespace(info=SimpleNamespace(length=123.4))
    monkeypatch.setattr(audio_meta, "MP4", lambda path: fake)

    f = tmp_path / "x.m4a"
    f.write_bytes(b"ignored")
    assert extract_duration(f) == 123.4


def test_extract_duration_returns_none_on_garbage(tmp_path):
    f = tmp_path / "x.m4a"
    f.write_bytes(b"not a real mp4 container")
    assert extract_duration(f) is None


def test_extract_duration_returns_none_on_missing_file(tmp_path):
    assert extract_duration(tmp_path / "nope.m4a") is None

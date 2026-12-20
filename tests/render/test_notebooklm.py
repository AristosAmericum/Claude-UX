import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
import pytest
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from render.notebooklm import (
    NotebookLMDriver,
    RenderTimeout,
    SelectorMiss,
    load_selectors,
)
from render.auth import CookieError

_SELECTOR_KEYS = {
    "add_source",
    "text_paste",
    "text_area",
    "insert_btn",
    "audio_tab",
    "generate_btn",
    "download",
}


def _clear_selector_env(monkeypatch):
    monkeypatch.delenv("NLM_SELECTORS_FILE", raising=False)
    for key in _SELECTOR_KEYS:
        monkeypatch.delenv(f"NLM_SEL_{key.upper()}", raising=False)


def _make_page(url: str = "https://notebooklm.google.com/notebook/abc") -> MagicMock:
    page = AsyncMock()
    page.url = url
    page.goto = AsyncMock()
    page.wait_for_selector = AsyncMock(return_value=AsyncMock())
    page.click = AsyncMock()
    page.fill = AsyncMock()
    page.locator = MagicMock(return_value=AsyncMock())
    # expect_download context manager
    download = AsyncMock()
    download.save_as = AsyncMock()
    download_info = AsyncMock()
    download_info.__aenter__ = AsyncMock(return_value=download_info)
    download_info.__aexit__ = AsyncMock(return_value=False)
    future = asyncio.Future()
    future.set_result(download)
    download_info.value = future
    page.expect_download = MagicMock(return_value=download_info)
    return page


@pytest.mark.asyncio
async def test_upload_source_sets_artifact_id():
    page = _make_page()
    driver = NotebookLMDriver(page, "https://notebooklm.google.com/notebook/abc")
    await driver.upload_source("My plan text")
    assert driver.artifact_id is not None
    assert len(driver.artifact_id) == 36  # UUID4


@pytest.mark.asyncio
async def test_upload_source_raises_on_login_redirect():
    page = _make_page(url="https://accounts.google.com/signin/v2")
    driver = NotebookLMDriver(page, "https://notebooklm.google.com/notebook/abc")
    with pytest.raises(CookieError, match="Cookies expired"):
        await driver.upload_source("My plan text")


@pytest.mark.asyncio
async def test_poll_raises_render_timeout(tmp_path):
    page = _make_page()
    page.wait_for_selector = AsyncMock(
        side_effect=asyncio.TimeoutError("selector not found")
    )
    driver = NotebookLMDriver(
        page,
        "https://notebooklm.google.com/notebook/abc",
        poll_interval=1,
        timeout=2,
    )
    driver.artifact_id = "test-uuid"
    with pytest.raises(RenderTimeout, match="did not complete"):
        await driver.poll_until_ready(tmp_path)


def test_load_selectors_returns_all_keys(monkeypatch):
    _clear_selector_env(monkeypatch)
    sel = load_selectors()
    assert set(sel) == _SELECTOR_KEYS
    assert all(isinstance(v, str) and v for v in sel.values())


def test_load_selectors_env_override(monkeypatch):
    _clear_selector_env(monkeypatch)
    monkeypatch.setenv("NLM_SEL_DOWNLOAD", "button#dl")
    sel = load_selectors()
    assert sel["download"] == "button#dl"
    # Untouched keys keep their defaults.
    assert sel["add_source"] != "button#dl"


def test_load_selectors_file_override(monkeypatch, tmp_path):
    _clear_selector_env(monkeypatch)
    f = tmp_path / "sel.json"
    f.write_text(json.dumps({"add_source": "button#add", "unknown_key": "ignored"}))
    monkeypatch.setenv("NLM_SELECTORS_FILE", str(f))
    sel = load_selectors()
    assert sel["add_source"] == "button#add"
    assert "unknown_key" not in sel


def test_load_selectors_env_beats_file(monkeypatch, tmp_path):
    _clear_selector_env(monkeypatch)
    f = tmp_path / "sel.json"
    f.write_text(json.dumps({"download": "from-file"}))
    monkeypatch.setenv("NLM_SELECTORS_FILE", str(f))
    monkeypatch.setenv("NLM_SEL_DOWNLOAD", "from-env")
    sel = load_selectors()
    assert sel["download"] == "from-env"


@pytest.mark.asyncio
async def test_selector_miss_names_selector_and_dumps_debug(monkeypatch, tmp_path):
    monkeypatch.setenv("NLM_DEBUG_DIR", str(tmp_path))
    page = _make_page()
    page.wait_for_selector = AsyncMock(side_effect=PlaywrightTimeoutError("nope"))
    page.content = AsyncMock(return_value="<html>logged-in page</html>")
    page.screenshot = AsyncMock()
    driver = NotebookLMDriver(page, "https://notebooklm.google.com/notebook/abc")
    with pytest.raises(SelectorMiss) as exc:
        await driver.upload_source("plan")
    msg = str(exc.value)
    assert "add_source" in msg
    assert "notebooklm.google.com/notebook/abc" in msg
    page.screenshot.assert_awaited()
    assert list(tmp_path.glob("*.html"))


@pytest.mark.asyncio
async def test_poll_continues_on_playwright_timeout(tmp_path):
    page = _make_page()
    page.wait_for_selector = AsyncMock(side_effect=PlaywrightTimeoutError("not ready"))
    driver = NotebookLMDriver(
        page,
        "https://notebooklm.google.com/notebook/abc",
        poll_interval=1,
        timeout=2,
    )
    driver.artifact_id = "test-uuid"
    with pytest.raises(RenderTimeout, match="did not complete"):
        await driver.poll_until_ready(tmp_path)


@pytest.mark.asyncio
async def test_poll_returns_m4a_path_on_success(tmp_path):
    page = _make_page()
    # Simulate download: save_as writes a fake file
    async def fake_save_as(dest: str):
        Path(dest).write_bytes(b"audio data")

    download = AsyncMock()
    download.save_as = fake_save_as
    download_info = AsyncMock()
    download_info.__aenter__ = AsyncMock(return_value=download_info)
    download_info.__aexit__ = AsyncMock(return_value=False)
    future = asyncio.Future()
    future.set_result(download)
    download_info.value = future
    page.expect_download = MagicMock(return_value=download_info)

    driver = NotebookLMDriver(
        page,
        "https://notebooklm.google.com/notebook/abc",
        poll_interval=1,
        timeout=10,
    )
    driver.artifact_id = "test-uuid"
    result = await driver.poll_until_ready(tmp_path)
    assert result == tmp_path / "test-uuid.m4a"
    assert result.exists()

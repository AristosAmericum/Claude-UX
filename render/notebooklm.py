from __future__ import annotations
import asyncio
import json
import logging
import os
import time
import uuid
from pathlib import Path

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from render.auth import CookieError

logger = logging.getLogger("render.notebooklm")

# Default selectors, keyed by stable name. These are the gating risk for live
# render — verify them against the real NotebookLM DOM and lock the working
# values back in here. Iterate without editing source via load_selectors():
# set NLM_SELECTORS_FILE (a JSON map of these keys) or per-key NLM_SEL_<KEY>.
_DEFAULT_SELECTORS: dict[str, str] = {
    "add_source": 'button[aria-label*="Add source"], button:has-text("Add source")',
    "text_paste": '[aria-label*="Paste text"], button:has-text("Copied text")',
    "text_area": "textarea",
    "insert_btn": 'button:has-text("Insert"), button:has-text("Add")',
    "audio_tab": '[role="tab"]:has-text("Audio overview"), button:has-text("Audio overview")',
    "generate_btn": 'button:has-text("Generate"), button[aria-label*="Generate"]',
    "download": 'a[download], button:has-text("Download audio")',
}


def load_selectors() -> dict[str, str]:
    """Resolve selectors: defaults < NLM_SELECTORS_FILE (JSON) < NLM_SEL_<KEY> env."""
    selectors = dict(_DEFAULT_SELECTORS)

    file_path = os.environ.get("NLM_SELECTORS_FILE")
    if file_path and Path(file_path).exists():
        try:
            overrides = json.loads(Path(file_path).read_text())
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("Ignoring NLM_SELECTORS_FILE %s: %s", file_path, e)
        else:
            for key, value in overrides.items():
                if key in selectors:
                    selectors[key] = value
                else:
                    logger.warning("Ignoring unknown selector key %r in %s", key, file_path)

    for key in selectors:
        env_value = os.environ.get(f"NLM_SEL_{key.upper()}")
        if env_value:
            selectors[key] = env_value

    return selectors


class RenderTimeout(Exception):
    pass


class SelectorMiss(Exception):
    """A required selector was not found — usually means the NotebookLM UI drifted."""


class NotebookLMDriver:
    def __init__(
        self,
        page,
        notebook_url: str,
        poll_interval: int = 30,
        timeout: int = 600,
        selectors: dict[str, str] | None = None,
    ) -> None:
        self.page = page
        self.notebook_url = notebook_url
        self.poll_interval = poll_interval
        self.timeout = timeout
        self.selectors = selectors or load_selectors()
        self.artifact_id: str | None = None

    def _debug_dir(self) -> Path:
        return Path(os.environ.get("NLM_DEBUG_DIR", "render-debug"))

    async def _dump_debug(self, key: str) -> Path:
        """Capture a screenshot + page HTML so a selector miss is diagnosable.
        Best-effort: a capture failure must never mask the original SelectorMiss."""
        debug_dir = self._debug_dir()
        try:
            debug_dir.mkdir(parents=True, exist_ok=True)
            base = f"{time.strftime('%Y%m%d-%H%M%S')}_{key}"
            try:
                await self.page.screenshot(path=str(debug_dir / f"{base}.png"), full_page=True)
            except Exception as e:  # noqa: BLE001 - capture is best-effort
                logger.warning("Screenshot capture failed for %s: %s", key, e)
            try:
                html = await self.page.content()
                (debug_dir / f"{base}.html").write_text(html)
            except Exception as e:  # noqa: BLE001 - capture is best-effort
                logger.warning("HTML capture failed for %s: %s", key, e)
        except Exception as e:  # noqa: BLE001 - capture is best-effort
            logger.warning("Debug capture failed for %s: %s", key, e)
        return debug_dir

    async def _wait(self, key: str, timeout: int):
        """wait_for_selector that, on timeout, dumps debug and raises a named miss."""
        try:
            return await self.page.wait_for_selector(self.selectors[key], timeout=timeout)
        except (PlaywrightTimeoutError, asyncio.TimeoutError):
            debug_dir = await self._dump_debug(key)
            raise SelectorMiss(
                f"Selector '{key}' ({self.selectors[key]!r}) not found at "
                f"{self.page.url}. Debug artifacts in {debug_dir}/"
            )

    async def upload_source(self, text: str) -> None:
        await self.page.goto(self.notebook_url)
        if "accounts.google.com" in self.page.url or "signin" in self.page.url:
            raise CookieError(
                "Cookies expired — redirected to Google login.\n"
                "Re-export cookies from your browser."
            )
        self.artifact_id = str(uuid.uuid4())
        await self._wait("add_source", 15_000)
        await self.page.click(self.selectors["add_source"])
        await self._wait("text_paste", 10_000)
        await self.page.click(self.selectors["text_paste"])
        await self._wait("text_area", 10_000)
        await self.page.fill(self.selectors["text_area"], text)
        await self._wait("insert_btn", 5_000)
        await self.page.click(self.selectors["insert_btn"])

    async def trigger_audio_overview(self, kind: str = "lecture") -> None:
        if kind != "lecture":
            raise NotImplementedError(
                f"Audio overview kind={kind!r} not yet implemented. "
                "NotebookLM UI selector for podcast mode is not known."
            )
        await self._wait("audio_tab", 15_000)
        await self.page.click(self.selectors["audio_tab"])
        await self._wait("generate_btn", 10_000)
        await self.page.click(self.selectors["generate_btn"])

    async def poll_until_ready(self, out_dir: Path) -> Path:
        assert self.artifact_id is not None, "Call upload_source() first"
        deadline = asyncio.get_running_loop().time() + self.timeout
        while asyncio.get_running_loop().time() < deadline:
            try:
                # Direct wait (not _wait): a timeout here is the normal
                # "not ready yet, keep polling" path, not a selector miss.
                btn = await self.page.wait_for_selector(
                    self.selectors["download"], timeout=self.poll_interval * 1000
                )
                dest = out_dir / f"{self.artifact_id}.m4a"
                async with self.page.expect_download() as dl_info:
                    await btn.click()
                download = await dl_info.value
                await download.save_as(str(dest))
                return dest
            except (asyncio.TimeoutError, PlaywrightTimeoutError):
                continue
        raise RenderTimeout(
            f"NotebookLM did not complete within {self.timeout}s. "
            f"Check page manually: {self.notebook_url}"
        )

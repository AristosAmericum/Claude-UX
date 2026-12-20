from __future__ import annotations

import logging
from pathlib import Path

from mutagen.mp4 import MP4

logger = logging.getLogger("render.audio_meta")


def extract_duration(path: Path | str) -> float | None:
    """Return the duration of an M4A/MP4 file in seconds, or None on any failure.

    A metadata read failure must degrade gracefully (mirror shows --:--), never
    fail an otherwise-successful render.
    """
    try:
        return float(MP4(str(path)).info.length)
    except Exception as e:  # noqa: BLE001 - duration is best-effort metadata
        logger.warning("Could not extract duration from %s: %s", path, e)
        return None

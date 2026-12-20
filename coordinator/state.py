from __future__ import annotations
import json
import logging
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

logger = logging.getLogger(__name__)


@dataclass
class PlaybackState:
    artifact_id: str | None = None
    kind: Literal["lecture", "podcast"] | None = None
    uri: str | None = None
    duration: float | None = None
    position: float = 0.0
    status: Literal["idle", "rendering", "queued", "playing", "paused"] = "idle"


@dataclass
class CoordinatorState:
    current: PlaybackState = field(default_factory=PlaybackState)
    queue: list[dict] = field(default_factory=list)
    display_target: str = "watch"
    current_image: str | None = None
    devices: dict = field(default_factory=lambda: {"phone": {}, "watch": {}, "receivers": []})

    def to_dict(self) -> dict:
        return {
            "current": asdict(self.current),
            "queue": self.queue,
            "display_target": self.display_target,
            "current_image": self.current_image,
            "devices": self.devices,
        }

    def persist(self, path: Path) -> None:
        # Atomic write: dump to a temp file in the same dir, then rename over the
        # target. Prevents a truncated/corrupt state.json if interrupted mid-write.
        tmp = path.with_name(f"{path.name}.tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2))
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: Path) -> CoordinatorState:
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text())
            return cls(
                current=PlaybackState(**data["current"]),
                queue=data.get("queue", []),
                display_target=data.get("display_target", "watch"),
                current_image=data.get("current_image"),
                devices=data.get("devices", {"phone": {}, "watch": {}, "receivers": []}),
            )
        except (json.JSONDecodeError, TypeError, KeyError) as e:
            # Corrupt or schema-drifted state must never block startup. Set the
            # bad file aside and start fresh.
            logger.warning("Discarding unreadable state file %s: %s", path, e)
            try:
                path.replace(path.with_name(f"{path.name}.corrupt"))
            except OSError:
                pass
            return cls()


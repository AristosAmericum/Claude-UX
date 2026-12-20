from __future__ import annotations
import hmac
import logging
import os
import threading
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, BackgroundTasks, Depends, Header, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from coordinator.audio import AudioError, resolve_cache_path
from coordinator.state import CoordinatorState, PlaybackState
from render.audio_meta import extract_duration

CACHE_DIR = Path(os.environ.get("LOCAL_AUDIO_CACHE", Path.home() / "audio-cache"))
STATE_FILE = Path(os.environ.get("COORDINATOR_STATE_FILE", CACHE_DIR / "state.json"))

# Kinds the render pipeline can actually produce today. Podcast is accepted by
# the type but rejected at the boundary until the NotebookLM podcast flow exists.
SUPPORTED_KINDS = {"lecture"}

# Serializes all access to the module-level `state`: sync endpoints run in
# Starlette's threadpool and `_bg_render` mutates from the event loop.
_state_lock = threading.Lock()

CACHE_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI()
state = CoordinatorState.load(STATE_FILE)

app.mount("/audio", StaticFiles(directory=str(CACHE_DIR)), name="audio")


def _require_supported_kind(kind: str) -> None:
    if kind not in SUPPORTED_KINDS:
        raise HTTPException(status_code=501, detail=f"{kind} mode not yet implemented")


def require_token(authorization: str | None = Header(default=None)) -> None:
    """Shared-secret bearer auth for the JSON API. The /audio mount is exempt.

    Reads COORDINATOR_TOKEN per-request (not at import) so tests can toggle it and
    so the default-open path is evaluated live. When unset, runs open with a loud
    warning — set it before exposing the coordinator over Tailscale.
    """
    expected = os.environ.get("COORDINATOR_TOKEN")
    if not expected:
        logging.getLogger("coordinator").warning(
            "COORDINATOR_TOKEN unset — coordinator running WITHOUT auth. "
            "Set COORDINATOR_TOKEN before exposing over Tailscale."
        )
        return
    if not hmac.compare_digest(authorization or "", f"Bearer {expected}"):
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token")


class EnqueueBody(BaseModel):
    artifact_id: str
    uri: str
    kind: Literal["lecture", "podcast"]
    duration: float | None = None


class SeekBody(BaseModel):
    position: float


class PositionBody(BaseModel):
    artifact_id: str
    position: float


def _persist() -> None:
    state.persist(STATE_FILE)


@app.get("/state", dependencies=[Depends(require_token)])
def get_state():
    with _state_lock:
        return state.to_dict()


@app.post("/enqueue", dependencies=[Depends(require_token)])
def enqueue(body: EnqueueBody):
    _require_supported_kind(body.kind)
    try:
        resolve_cache_path(body.uri, CACHE_DIR)
    except AudioError as e:
        raise HTTPException(status_code=400, detail=str(e))

    job = body.model_dump()
    with _state_lock:
        if state.current.status == "idle":
            state.current = PlaybackState(
                artifact_id=body.artifact_id,
                uri=body.uri,
                kind=body.kind,
                duration=body.duration,
                status="queued",
            )
        else:
            state.queue.append(job)
        _persist()
    return {"ok": True}


@app.post("/play", dependencies=[Depends(require_token)])
def play():
    with _state_lock:
        if state.current.status not in ("queued", "paused") or state.current.uri is None:
            raise HTTPException(status_code=409, detail="Nothing playable queued")
        state.current.status = "playing"
        _persist()
    return {"ok": True}


@app.post("/pause", dependencies=[Depends(require_token)])
def pause():
    with _state_lock:
        if state.current.status != "playing":
            raise HTTPException(status_code=409, detail="Nothing playing")
        state.current.status = "paused"
        _persist()
    return {"ok": True}


@app.post("/seek", dependencies=[Depends(require_token)])
def seek(body: SeekBody):
    with _state_lock:
        if state.current.status not in ("playing", "paused"):
            raise HTTPException(status_code=409, detail="Nothing to seek")
        state.current.position = body.position
        _persist()
    return {"ok": True}


@app.post("/position", dependencies=[Depends(require_token)])
def position(body: PositionBody):
    with _state_lock:
        if state.current.artifact_id == body.artifact_id:
            state.current.position = body.position
            _persist()
    return {"ok": True}


class RenderBody(BaseModel):
    plan: str
    notebook: str
    kind: Literal["lecture", "podcast"] = "lecture"


class ShowImageBody(BaseModel):
    image_url: str
    display_target: str | None = None


COOKIES_PATH = Path(
    os.environ.get("NLM_COOKIES_PATH", Path.home() / ".config" / "nlm" / "cookies.json")
)


async def _bg_render(
    body: RenderBody, cookies_path: Path | str, base_url: str, placeholder_id: str
):
    from render.cli import run_render

    try:
        m4a_path, artifact_id = await run_render(
            plan=body.plan,
            notebook=body.notebook,
            kind=body.kind,
            out_dir=CACHE_DIR,
            cookies_path=cookies_path,
        )

        uri = f"{base_url.rstrip('/')}/audio/{m4a_path.name}"
        duration = extract_duration(m4a_path)

        with _state_lock:
            # If the placeholder is still the current state, replace it with the actual queued state
            if (
                state.current.status == "rendering"
                and state.current.artifact_id == placeholder_id
            ):
                state.current = PlaybackState(
                    artifact_id=artifact_id,
                    uri=uri,
                    kind=body.kind,
                    duration=duration,
                    status="queued",
                )
            else:
                # Otherwise, just append it to the queue
                state.queue.append(
                    {
                        "artifact_id": artifact_id,
                        "uri": uri,
                        "kind": body.kind,
                        "duration": duration,
                    }
                )
            _persist()
    except Exception as e:
        import logging

        logging.error(f"Error rendering audio overview: {e}")
        with _state_lock:
            # Reset if we were rendering this placeholder
            if (
                state.current.status == "rendering"
                and state.current.artifact_id == placeholder_id
            ):
                state.current = PlaybackState()
                _persist()


@app.post("/render", dependencies=[Depends(require_token)])
def render(body: RenderBody, request: Request, background_tasks: BackgroundTasks):
    _require_supported_kind(body.kind)
    base_url = str(request.base_url)
    placeholder_id = f"rendering-{body.kind}"

    with _state_lock:
        if state.current.status == "idle":
            state.current = PlaybackState(
                artifact_id=placeholder_id,
                kind=body.kind,
                status="rendering",
            )
            _persist()

    background_tasks.add_task(
        _bg_render, body, COOKIES_PATH, base_url, placeholder_id
    )
    return {"ok": True, "artifact_id": placeholder_id}


@app.post("/show-image", dependencies=[Depends(require_token)])
def show_image(body: ShowImageBody):
    with _state_lock:
        state.current_image = body.image_url
        if body.display_target:
            state.display_target = body.display_target
        _persist()
    return {"ok": True}


@app.get("/receivers", dependencies=[Depends(require_token)])
def get_receivers():
    with _state_lock:
        return {"receivers": state.devices.get("receivers", [])}


# POC Design: Plan-to-Ears Pipeline (Milestones 0–3)

**Date:** 2026-06-21  
**Scope:** Proof of concept covering the full audio path — render → coordinate → playback. Lecture mode only. Podcast mode explicitly deferred.

---

## Context

The Plan-to-Ears Pipeline converts Claude `/plan` outputs into audio via NotebookLM, delivers files to a local coordinator, and plays them to AirPods with live status mirrored in an SSH terminal. This spec covers the POC (Milestones 0–3): proving the end-to-end audio path without Watch triggers, AirPlay casting, or network infrastructure.

The hardest dependency is NotebookLM automation — it has no clean consumer API and uses async cloud rendering. This POC validates that dependency first.

---

## Architecture

**Pattern: Coordinator + render CLI (Option B)**

- `render/` — standalone CLI that drives NotebookLM via Playwright, downloads M4A, then POSTs to coordinator
- `coordinator/` — FastAPI state machine that holds play state, serves audio files over HTTP, and accepts callbacks from the phone
- `playback/` — iOS Shortcut (no Python code); fetches state from coordinator, plays audio, POSTs position
- `terminal_mirror/` — Python script; polls coordinator `/state` and renders ANSI now-playing display

`render/` and `coordinator/` are fully independent — `render/` is a client of the coordinator, not a peer.

**Stack:** Python 3.11+, FastAPI, Playwright (Python), uvicorn. No database — state is in-memory with JSON persistence.

---

## Module Specs

### `render/`

| File | Purpose |
|------|---------|
| `auth.py` | Loads Google session cookies from `~/.config/nlm/cookies.json` (exported via browser extension). Detects cookie expiry by checking for redirect to Google login on first page load. |
| `notebooklm.py` | `NotebookLMDriver(notebook_url, cookies)` — Playwright async class. Methods: `upload_source(text)`, `trigger_audio_overview(kind)`, `poll_until_ready(timeout=600)`, `download(dest_path)`. Polls every 30s. Raises `RenderTimeout` after 10 min. |
| `cli.py` | Entrypoint: `python -m render.cli --plan PATH_OR_TEXT --kind lecture --notebook URL --out DIR --coordinator http://localhost:8000`. On success: saves M4A, POSTs `POST /enqueue` to coordinator, prints artifact path. |

**Cookie management:** User exports cookies once via EditThisCookie or similar. `auth.py` warns if cookies are >7 days old.

### `coordinator/`

| File | Purpose |
|------|---------|
| `state.py` | `PlaybackState` and `CoordinatorState` dataclasses. Mutation methods persist state to `state.json` after every write. |
| `main.py` | FastAPI app. All endpoints below. StaticFiles mount at `/audio` from `LOCAL_AUDIO_CACHE`. |
| `audio.py` | Helper that resolves a URI from `/enqueue` body to a file path in the cache dir; validates file exists before accepting job. |

**Coordinator endpoints:**

| Method | Path | Body | Behavior |
|--------|------|------|----------|
| GET | `/state` | — | Returns full `CoordinatorState` as JSON |
| POST | `/enqueue` | `{artifact_id, uri, kind, duration}` | Appends to queue; if status is `idle`, immediately advances to `current` |
| POST | `/play` | — | `status → playing` |
| POST | `/pause` | — | `status → paused` |
| POST | `/seek` | `{position: float}` | Sets `current.position` |
| POST | `/position` | `{artifact_id: str, position: float}` | Phone callback; updates `current.position` only if `artifact_id` matches |
| GET | `/audio/<filename>` | — | StaticFiles mount (range-request capable for AirPlay compatibility) |

`/receivers`, `/render`, and `/show-image` were out of the original POC scope but have since been added beyond it: `/render` runs an async background render; `/show-image` and `/receivers` are partial (display target + image stored; receiver list returned from state, no live discovery). Podcast is rejected (501) at `/enqueue` and `/render` until the NotebookLM podcast flow exists.

**State schema:**

```python
@dataclass
class PlaybackState:
    artifact_id: str | None = None
    kind: Literal["lecture", "podcast"] | None = None
    uri: str | None = None
    duration: float | None = None
    position: float = 0.0
    status: Literal["idle", "queued", "playing", "paused"] = "idle"

@dataclass
class CoordinatorState:
    current: PlaybackState = field(default_factory=PlaybackState)
    queue: list[dict] = field(default_factory=list)
```

### `playback/`

iOS Shortcut (exported as `shortcut.json` with import instructions in `README.md`):

1. GET `http://MAC_IP:8000/state` → parse JSON
2. If `current.status == "playing"` and `current.uri` is set: play `current.uri` in AVPlayer
3. Every 5 seconds: POST `http://MAC_IP:8000/position` with `{artifact_id, position}`

No Python code in this module. `MAC_IP` is a Shortcut variable set once by the user.

### `terminal_mirror/`

| File | Purpose |
|------|---------|
| `mirror.py` | Polls `GET /state` every 2s. Renders to terminal: title, status, ANSI progress bar (`[===>     ] 12:34 / 45:00`). Handles coordinator unreachable gracefully (prints "waiting for coordinator..."). |

---

## Data Flow

```
1. User pastes Claude /plan output
       ↓
2. python -m render.cli --plan "..." --kind lecture
       ↓ Playwright (headless Chrome, Google session cookie)
3. notebooklm.py: upload source → trigger audio overview → poll (30s interval, 10 min timeout)
                  → download M4A to LOCAL_AUDIO_CACHE/<artifact_id>.m4a
       ↓
4. cli.py: POST /enqueue {artifact_id, uri, kind, duration}
       ↓
5. POST /play → coordinator: status = "playing"
       ↓
6. iPhone Shortcut: GET /state → plays current.uri via AVPlayer
                    → every 5s: POST /position {artifact_id, position}
       ↓
7. SSH terminal: mirror.py → polls /state every 2s → renders ANSI now-playing
```

---

## Error Handling

| Failure | Handling |
|---------|---------|
| Google session cookie expired | `auth.py` detects login redirect on first page load; exits with message: "Cookies expired. Re-export from browser." |
| NotebookLM generation timeout | `RenderTimeout` after 10 min; logs current page URL for manual inspection |
| NotebookLM rate limited | Detected by polling loop; backs off to 60s interval; surfaces to CLI |
| Coordinator unreachable (during enqueue) | `cli.py` prints M4A path and manual curl command so file isn't lost |
| Phone position callback stale | Coordinator accepts last known position; stale is acceptable for POC |
| M4A not found at enqueue time | `audio.py` returns 400; `cli.py` aborts before posting |

---

## Verification (Milestone DoDs)

**Milestone 0 — Contracts frozen:**
- `GET /state` on a fresh coordinator returns `{"current": {"status": "idle", ...}, "queue": []}`

**Milestone 1 — Render:**
- Run `python -m render.cli --plan "Test plan" --kind lecture`
- Verify: M4A file appears in LOCAL_AUDIO_CACHE; coordinator `/state` shows the artifact in `current`

**Milestone 2 — Coordinator:**
- `POST /play` → `GET /state` shows `status: "playing"`
- `POST /pause` → `GET /state` shows `status: "paused"`
- `GET /audio/<filename>` serves the M4A (verify with curl --range 0-1023)

**Milestone 3 — Playback + terminal mirror:**
- Import Shortcut on iPhone; run it → audio plays in AirPods
- `GET /state` from Mac shows `position` incrementing
- `python terminal_mirror/mirror.py` shows scrolling progress bar in SSH terminal

---

## Out of Scope (this POC)

- Watch triggers (`Control & Display Lead` — Milestone 5)
- AirPlay receiver enumeration and casting (Milestone 6)
- Travel router / mDNS reflector (`Network Lead` — Milestone 4)
- Podcast mode (deferred per spec: "ship lecture mode first" — now rejected at the CLI + coordinator boundary, not silently accepted)
- ~~`POST /render` endpoint~~ (since added: coordinator triggers an async background render)
- Authentication on coordinator endpoints (open on local network for POC)

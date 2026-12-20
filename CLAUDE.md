# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**Plan-to-Ears Pipeline**: A one-directional system that converts Claude `/plan` outputs into audio (lecture or two-host podcast) via NotebookLM, delivers them to a local network, and plays to AirPods with live status mirrored in an iPhone terminal. The Watch serves as a trigger interface and optional display.

This is an **agent-team project** — development is orchestrated through multi-agent execution with explicit contracts between subsystems. The canonical spec is `project-init-agent-team.md`.

## Non-Negotiable Constraints

These are platform facts. Any design violating these must be blocked:

1. **NotebookLM rendering is cloud-only** — no way to make it local. Only distribution/playback/orchestration are local.
2. **NotebookLM has no clean consumer API** — automate via unofficial CLI/MCP or Enterprise API. Expect async generation, session-auth expiry, and rate limits as failure modes.
3. **Apple Watch is not a LAN peer** — all Watch requests route through the paired iPhone: `Watch → iPhone → coordinator`.
4. **iOS sandboxing blocks system Now-Playing reads** — the coordinator is the single source of truth for playback status.
5. **AirPods are a Bluetooth sink on the phone** — router cannot reduce BT latency.
6. **AirPlay/Bonjour discovery requires mDNS on a shared L2 segment** — a travel router with an mDNS reflector (avahi/igmpproxy) is needed for reliable discovery.
7. **No voice input to Claude** — triggers are predefined buttons only. SSH free-form text is a last-resort escape hatch, not the normal loop.

## Team Structure

Shallow hierarchy: Strategic Partner orchestrating 5 functional leads, ephemeral specialists, and cross-domain Critics.

**Functional Leads:**
- **Render Lead** — `/plan` capture hook → NotebookLM upload → audio-overview generation (lecture|podcast) → poll → download to cache
- **Coordinator Lead** — state broker + HTTP API; single source of truth for system state
- **Playback Lead** — phone-side playback to AirPods; serves M4A over LAN; pushes position feedback; produces terminal now-playing display
- **Control & Display Lead** — Watch → iPhone → coordinator triggers; image display defaulting to Watch; AirPlay receiver enumeration and casting
- **Network Lead** — travel router / OpenWRT: DHCP, mDNS reflector, link-local fallback, WAN uplink gating

**Critics (empowered to block):**
- **Reality/Cost Critic** — blocks designs that assume unavoidable cloud, ignore NotebookLM limits, or assume missing platform capabilities
- **Integration/Seam Critic** — owns cross-lead interfaces; every contract must be published before building
- **Security Critic** — session tokens at rest, public-path guessability, terminal exposure, coordinator access control

## Coordinator State Contract

The coordinator is the single integration hub. All leads are clients of its API, not peers.

```jsonc
state = {
  current: { artifact_id, kind: "lecture"|"podcast", uri, duration, position, status },
  queue:   [ job, ... ],
  display_target: "watch" | "airplay:<receiver_id>",
  devices: { phone: {...}, watch: {...}, receivers: [ ... ] }
}
```

**Minimum endpoints:** `GET /state` · `POST /enqueue` · `POST /render` · `POST /play` · `POST /pause` · `POST /seek` · `POST /show-image` · `POST /position` · `GET /receivers`

**Cache co-location (POC):** render downloads the M4A to a local directory and `/enqueue` references it by filename; the coordinator serves and validates that file from its own `LOCAL_AUDIO_CACHE`. For the POC, render and coordinator **must share that cache filesystem** (same host or same Docker volume) — there is no file-transfer step. If the file is missing, `/enqueue` returns 400 and the render CLI surfaces it as an actionable message.

## Build Order (Definition of Done = Demoable on Real Hardware)

0. **Contracts frozen** — `GET /state` returns valid empty state
1. **Render** — NotebookLM generates + downloads M4A from a pasted plan (lecture proven; podcast deferred — rejected at CLI + coordinator until the NotebookLM podcast flow is built)
2. **Coordinator** — serves state, holds queue; `/play` flips status, `/state` reflects it
3. **Phone playback + terminal mirror** — audio in AirPods, now-playing scrolls in SSH, position POSTs back
4. **Network** — ~~travel router + mDNS reflector~~ **superseded by Tailscale** (2026-06-23): LAN-first constraint dropped; render+coordinator run on the Mac, devices reach it over a tailnet via MagicDNS. AirPlay image casting (M6) remains inherently local.
5. **Watch trigger + image** — button → predefined render job; image shows on Watch
6. **AirPlay target selection** — image cast to chosen nearby screen via iPhone

**Ship lecture mode end-to-end before podcast mode.**

## Current Status (as of 2026-06-23)

- **M0–M2 proven in tests only** (55 passing). Coordinator state contract, queue, play/pause/seek/position, render→coordinator enqueue seam all green against mocks.
- **An audit pass hardened the seams**: render CLI now surfaces coordinator HTTP errors (no silent orphan), `kind` is validated and podcast is rejected at the CLI + coordinator boundary (501), state persistence is atomic + corruption-safe, state mutations are locked, `/play|/pause|/seek` enforce a state machine (409 on invalid transition), `STATE_FILE` is configurable, `/show-image` stores the image URL.
- **Render hardened for live validation (2026-06-23)**: `render.cli --headed` (no source edit to watch selectors); selectors overridable via `NLM_SELECTORS_FILE` / `NLM_SEL_<KEY>` env without code edits; selector misses raise `SelectorMiss` naming the key + URL and dump a screenshot + HTML to `NLM_DEBUG_DIR` (default `render-debug/`); `poll_until_ready` now also catches Playwright timeouts. M4A `duration` is extracted via `mutagen` (`render/audio_meta.py`) and flows to the mirror (no more `--:--`).
- **Coordinator auth (2026-06-23)**: shared-secret bearer token (`COORDINATOR_TOKEN`) guards all JSON endpoints via the `require_token` dependency; unset → runs open with a warning (keeps tests green). The `/audio` mount stays tokenless (UUID4 filenames + Tailscale). Render CLI, terminal mirror, and the iOS Shortcut all send the bearer header.
- **Nothing proven on real hardware yet.** The whole point of the next step — now de-risked: run `render.cli --headed` against live NotebookLM, fix the selectors, lock them.

## Milestone 1 Validation Playbook (next step — do this in a fresh session)

Goal: turn render from "tests pass" into "demoable" against **live NotebookLM**. This is the gating risk — `render/notebooklm.py` selectors (`_SEL_*`) are unverified guesses and constraint #2 says expect selector drift / auth expiry.

1. **Cookies:** export real NotebookLM cookies to `~/.config/nlm/cookies.json` (EditThisCookie/Cookie-Editor, JSON list of cookie dicts). Must be <7 days old (`render/auth.py` enforces). Or set `NLM_COOKIES` env.
2. **Run headed** to watch selectors hit/miss: temporarily flip `headless=True`→`False` at `render/cli.py:48`, then
   `venv/bin/python -m render.cli --plan "<short plan>" --notebook "<real notebook URL>" --kind lecture`
3. **Fix selectors** in `render/notebooklm.py:9-15` against the live DOM — `_SEL_ADD_SOURCE`, `_SEL_TEXT_PASTE`, `_SEL_TEXT_AREA`, `_SEL_INSERT_BTN`, `_SEL_AUDIO_TAB`, `_SEL_GENERATE_BTN`, `_SEL_DOWNLOAD`. Generation is async (minutes); `poll_until_ready` waits up to 600s.
4. **Confirm the pipe:** M4A lands in the shared cache → start coordinator → `/enqueue` succeeds → `POST /play` flips status → mirror line advances.
5. **Known gap to expect:** `duration` is always `None` (no M4A metadata extraction), so the mirror shows `--:--`. Extracting duration is the natural follow-on, not a blocker.

Cache co-location applies (see Coordinator State Contract): render + coordinator must share the cache filesystem for the POC.

## Working Style

- **Contract-first** — publish interface contracts before implementation; no integration by assumption
- **Real-hardware demos over mocks** — seams only fail in the real world
- **Verify capabilities** — when unsure if iOS/watchOS/AirPlay/NotebookLM has a feature, verify before designing around it
- **Block rationalizations** — if a design violates constraints or assumes missing platform features, the relevant Critic blocks it
- **Shallow hierarchy** — if you feel the urge to add an organizational layer, add a contract instead

## When to Escalate

- **Constraint violation** → relevant Critic reviews; Strategic Partner adjudicates
- **Seam ambiguity** → Integration Critic blocks until contract is published
- **Capability assumption** → Reality Critic verifies before the team commits to a design

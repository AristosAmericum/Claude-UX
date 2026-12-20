# GEMINI.md

This file provides guidance to Gemini AI / Antigravity CLI (`agy`) when working with code in this repository.

## Project Overview

**Plan-to-Ears Pipeline**: A one-directional system that converts Gemini or Claude `/plan` (or text artifact plan) outputs into audio (lecture or two-host podcast) via NotebookLM, delivers them to a local network, and plays to AirPods with live status mirrored in an iPhone terminal. The Watch serves as a trigger interface and optional display.

This is an **agent-team project** — development is orchestrated through multi-agent execution with explicit contracts between subsystems. The canonical spec is `project-init-agent-team.md`.

## Non-Negotiable Constraints

These are platform facts. Any design violating these must be blocked:

1. **NotebookLM rendering is cloud-only** — no way to make it local. Only distribution/playback/orchestration are local.
2. **NotebookLM has no clean consumer API** — automate via unofficial CLI/MCP or Enterprise API. Expect async generation, session-auth expiry, and rate limits as failure modes.
3. **Apple Watch is not a LAN peer** — all Watch requests route through the paired iPhone: `Watch → iPhone → coordinator`.
4. **iOS sandboxing blocks system Now-Playing reads** — the coordinator is the single source of truth for playback status.
5. **AirPods are a Bluetooth sink on the phone** — router cannot reduce BT latency.
6. **AirPlay/Bonjour discovery requires mDNS on a shared L2 segment** — a travel router with an mDNS reflector (avahi/igmpproxy) is needed for reliable discovery.
7. **No voice input to Gemini/Claude** — triggers are predefined buttons only. SSH free-form text is a last-resort escape hatch, not the normal loop.

## Team Structure

Shallow hierarchy: Strategic Partner orchestrating 5 functional leads, ephemeral specialists, and cross-domain Critics.

**Functional Leads:**
- **Render Lead** — Plan capture hook → NotebookLM upload → audio-overview generation (lecture|podcast) → poll → download to cache
- **Coordinator Lead** — state broker + HTTP API; single source of truth for system state
- **Playback Lead** — phone-side playback to AirPods; serves M4A over LAN; pushes position feedback; produces terminal now-playing display
- **Control & Display Lead** — Watch → iPhone → coordinator triggers; image display defaulting to Watch; AirPlay receiver enumeration and casting
- **Network Lead** — travel router / OpenWRT: DHCP, mDNS reflector, link-local fallback, WAN uplink gating

**Critics (empowered to block):**
- **Reality/Cost Critic** — blocks designs that assume unavoidable cloud, ignore NotebookLM limits, or assume missing platform capabilities
- **Integration/Seam Critic** — owns cross-lead interfaces; every contract must be published before building
- **Security Critic** — session cookies/tokens at rest, public-path guessability, terminal exposure, coordinator access control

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

## Build Order (Definition of Done = Demoable on Real Hardware)

0. **Contracts frozen** — `GET /state` returns valid empty state
1. **Render** — NotebookLM generates + downloads M4A from a pasted plan (lecture AND podcast proven)
2. **Coordinator** — serves state, holds queue; `/play` flips status, `/state` reflects it
3. **Phone playback + terminal mirror** — audio in AirPods, now-playing scrolls in SSH, position POSTs back
4. **Network** — travel router + mDNS reflector; AirPlay receiver discoverable; WAN uplink gated to render only
5. **Watch trigger + image** — button → predefined render job; image shows on Watch
6. **AirPlay target selection** — image cast to chosen nearby screen via iPhone

**Ship lecture mode end-to-end before podcast mode.**

## Useful Commands

- **Run all tests**: `venv/bin/pytest`
- **Start Coordinator**: `venv/bin/uvicorn coordinator.main:app --host 0.0.0.0 --port 8000`
- **Run Renderer CLI**: `venv/bin/python -m render.cli --plan "Plan content or file path" --notebook "NotebookLM URL"`
- **Start Terminal Mirror**: `venv/bin/python -m terminal_mirror.mirror`

# Cloud-Ready Single Deploy Operation Plan

This plan details how to package and deploy the entire **Plan-to-Ears Pipeline** (FastAPI coordinator and Playwright NotebookLM renderer) into a single containerized cloud application. By deploying to the cloud, all devices (iPhone, Watch) can interact with the system via a public URL without LAN restrictions.

## User Review Required

> [!IMPORTANT]
> **Authentication Security**: Since this service will be hosted publicly on the cloud, your Google/NotebookLM session cookies must be supplied as an environment variable (`NLM_COOKIES`). These cookies grant full access to your Google Account/NotebookLM, so the container/deployment must be kept secure.

> [!NOTE]
> **Persistent Volumes**: If hosted on an ephemeral cloud platform (e.g., Fly.io or Render free tier), the coordinator state (`state.json`) and the downloaded M4A cache (`audio-cache/`) will reset upon container restarts unless mapped to a persistent volume. However, for prototyping and testing, local ephemeral storage inside the container is sufficient.

## Proposed Changes

We will package the backend, render drivers, and static files into a single deployable container.

---

### [Component: Deployment & Dockerization]

#### [NEW] [Dockerfile](file:///Users/user/Developer/Claude-UX/Dockerfile)
A Dockerfile using the official Playwright Python image. It pre-installs Chromium, runs dependency installation, and starts the FastAPI server.

#### [NEW] [docker-compose.yml](file:///Users/user/Developer/Claude-UX/docker-compose.yml)
A Docker Compose file to easily test the containerized deployment locally.

---

### [Component: Coordinator]

#### [MODIFY] [coordinator/main.py](file:///Users/user/Developer/Claude-UX/coordinator/main.py)
1. Implement the `POST /render` endpoint to start a background task running the Playwright renderer.
2. Implement the `POST /show-image` endpoint.
3. Automatically determine the base public URL (coordinator URL) to form correct file URIs when serving audio files.

---

### [Component: Renderer & Auth]

#### [MODIFY] [render/auth.py](file:///Users/user/Developer/Claude-UX/render/auth.py)
Extend `load_cookies` to load cookies directly from the `NLM_COOKIES` environment variable (as a JSON string) if present, skipping file modification age-checks in this mode.

#### [MODIFY] [render/cli.py](file:///Users/user/Developer/Claude-UX/render/cli.py)
Refactor the execution flow to expose a clean Python API function (e.g., `run_render`) that can be imported and executed from the FastAPI coordinator background task.

---

## Verification Plan

### Automated Tests
Run current tests in the virtual environment to ensure no regressions:
```bash
venv/bin/pytest
```
Add new tests for the `/render` and `/show-image` endpoints.

### Manual Verification
1. Build and run the docker container locally using:
   ```bash
   docker build -t plan-to-ears .
   docker run -p 8000:8000 -e NLM_COOKIES="$(cat ~/.config/nlm/cookies.json)" plan-to-ears
   ```
2. Make a `POST /render` request to test the background generation pipeline:
   ```bash
   curl -X POST http://localhost:8000/render \
     -H "Content-Type: application/json" \
     -d '{"plan": "Test plan content", "notebook": "https://notebooklm.google.com/notebook/example", "kind": "lecture"}'
   ```
3. Verify that the file is generated, enqueued, and served at `http://localhost:8000/audio/<id>.m4a`.

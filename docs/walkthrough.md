# Walkthrough: Single-Deploy Cloud Architecture

We have successfully containerized and updated the **Plan-to-Ears Pipeline** so that the FastAPI coordinator and Playwright rendering engine can be deployed in the cloud as a single operation. This allows all external client devices (like iPhones and Apple Watches) to connect and trigger renders directly over the internet without local LAN constraints.

## Changes Completed

1. **Environment-Based Auth**:
   - Updated [render/auth.py](file:///Users/user/Developer/Claude-UX/render/auth.py) to parse Google/NotebookLM cookies directly from the `NLM_COOKIES` environment variable if present.

2. **Render CLI Refactoring**:
   - Refactored [render/cli.py](file:///Users/user/Developer/Claude-UX/render/cli.py) to export an async `run_render` function. This enables programmatically invoking the Playwright browser automation without spinning up separate subprocesses.

3. **New Coordinator Endpoints**:
   - Implemented `POST /render` in [coordinator/main.py](file:///Users/user/Developer/Claude-UX/coordinator/main.py) which runs the rendering process as a background task.
   - Implemented `POST /show-image` to support rendering targets.
   - Updated `GET /receivers` to return dynamic device information.
   - Expanded state model [coordinator/state.py](file:///Users/user/Developer/Claude-UX/coordinator/state.py) to store `display_target`, `devices`, and accept a `"rendering"` status.

4. **Containerization**:
   - Created [Dockerfile](file:///Users/user/Developer/Claude-UX/Dockerfile) using the Playwright Python image.
   - Created [docker-compose.yml](file:///Users/user/Developer/Claude-UX/docker-compose.yml) for simple deployment and environment setup.

5. **Test Integration**:
   - Added environment-based auth tests to [tests/render/test_auth.py](file:///Users/user/Developer/Claude-UX/tests/render/test_auth.py).
   - Added endpoint tests (including mocks for Playwright browser generation) to [tests/coordinator/test_main.py](file:///Users/user/Developer/Claude-UX/tests/coordinator/test_main.py).

## Verification Results

We verified the build by running the full test suite in the virtual environment. All **40 tests passed** successfully (including all 8 new test cases covering env-based cookies and the new FastAPI endpoints).

```bash
======================== 40 passed, 1 warning in 2.39s =========================
```

---

## Deployment & Usage Instructions

### Run Locally via Docker Compose
1. Ensure your cookies are stored in your environment (or pass them dynamically):
   ```bash
   export NLM_COOKIES="$(cat ~/.config/nlm/cookies.json)"
   ```
2. Build and launch:
   ```bash
   docker-compose up --build
   ```

### Deploy to Cloud
You can deploy this container directly to services like **Fly.io** or **Render**:
1. Add the Dockerfile to the service's build setup.
2. Set the `NLM_COOKIES` environment variable on the cloud dashboard/config to your Google/NotebookLM cookies JSON string.
3. Expose port `8000`.
4. Point your iOS Shortcut URL in the Shortcuts app to your cloud app domain (e.g. `https://your-app-domain.com`) instead of the local Mac IP address.

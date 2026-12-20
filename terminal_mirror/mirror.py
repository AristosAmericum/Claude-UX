from __future__ import annotations
import argparse
import os
import time

import httpx

_BAR_WIDTH = 30


def _auth_headers(token: str | None) -> dict:
    return {"Authorization": f"Bearer {token}"} if token else {}


def fetch_state(coordinator_url: str, token: str | None = None, timeout: float = 3.0) -> dict:
    resp = httpx.get(
        f"{coordinator_url}/state", headers=_auth_headers(token), timeout=timeout
    )
    resp.raise_for_status()
    return resp.json()


def format_time(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"


def format_progress(position: float, duration: float | None) -> str:
    if not duration:
        return f"[{' ' * _BAR_WIDTH}] {format_time(position)} / --:--"
    pct = min(position / duration, 1.0)
    filled = int(_BAR_WIDTH * pct)
    if filled >= _BAR_WIDTH:
        bar = "=" * _BAR_WIDTH
    else:
        bar = "=" * filled + ">" + " " * (_BAR_WIDTH - filled - 1)
    return f"[{bar}] {format_time(position)} / {format_time(duration)}"


def render_line(state: dict) -> str:
    current = state["current"]
    status = current["status"].upper()
    kind = current.get("kind") or "unknown"
    artifact = current.get("artifact_id") or "none"
    title = f"{kind}: {artifact}"
    progress = format_progress(current["position"], current.get("duration"))
    return f"\r\033[K[{status}] {title}  {progress}"


def run(
    coordinator_url: str = "http://localhost:8000",
    poll_interval: float = 2.0,
    token: str | None = None,
) -> None:
    if token is None:
        token = os.environ.get("COORDINATOR_TOKEN")
    while True:
        try:
            print(render_line(fetch_state(coordinator_url, token)), end="", flush=True)
        except (httpx.RequestError, httpx.HTTPStatusError):
            print("\r\033[Kwaiting for coordinator...", end="", flush=True)
        time.sleep(poll_interval)


def main() -> None:
    p = argparse.ArgumentParser(description="Mirror coordinator playback state to terminal")
    p.add_argument("--coordinator", default="http://localhost:8000")
    p.add_argument("--interval", type=float, default=2.0)
    p.add_argument(
        "--token",
        default=None,
        help="Coordinator bearer token (defaults to COORDINATOR_TOKEN env)",
    )
    args = p.parse_args()
    run(args.coordinator, args.interval, args.token)


if __name__ == "__main__":
    main()

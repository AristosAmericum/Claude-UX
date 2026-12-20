from __future__ import annotations
import argparse
import asyncio
import os
import sys
from pathlib import Path

import httpx

from render.audio_meta import extract_duration


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Render a Claude/Gemini plan to NotebookLM audio")
    p.add_argument("--plan", required=True, help="Plan text or path to a .txt file")
    p.add_argument("--notebook", required=True, help="NotebookLM notebook URL")
    p.add_argument("--kind", default="lecture", choices=["lecture"])
    p.add_argument("--out", default=str(Path.home() / "audio-cache"), help="Audio cache directory")
    p.add_argument("--coordinator", default="http://localhost:8000")
    p.add_argument("--cookies", default=str(Path.home() / ".config" / "nlm" / "cookies.json"))
    p.add_argument(
        "--headed",
        action="store_true",
        help="Run Chromium with a visible window (for fixing selectors against live NotebookLM)",
    )
    return p.parse_args(argv)


def resolve_plan_text(plan_arg: str) -> str:
    path = Path(plan_arg)
    if path.suffix or "/" in plan_arg or "\\" in plan_arg:
        if not path.exists():
            raise FileNotFoundError(f"Plan file not found: {path}")
        return path.read_text()
    return plan_arg


async def run_render(
    plan: str,
    notebook: str,
    kind: str = "lecture",
    out_dir: Path | str = Path.home() / "audio-cache",
    cookies_path: Path | str = Path.home() / ".config" / "nlm" / "cookies.json",
    headed: bool = False,
) -> tuple[Path, str]:
    from playwright.async_api import async_playwright
    from render.auth import load_cookies
    from render.notebooklm import NotebookLMDriver

    # Reject unsupported kinds before any browser launch or upload, so we never
    # leave an orphaned source in NotebookLM for a kind we can't render.
    if kind != "lecture":
        raise ValueError(f"{kind} mode not yet supported")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cookies = load_cookies(Path(cookies_path))
    plan_text = resolve_plan_text(plan)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=not headed)
        context = await browser.new_context()
        await context.add_cookies(cookies)
        page = await context.new_page()
        await page.goto(notebook)

        driver = NotebookLMDriver(page, notebook)
        try:
            print("[render] Uploading source to NotebookLM...")
            await driver.upload_source(plan_text)
            print("[render] Triggering audio overview (this takes minutes)...")
            await driver.trigger_audio_overview(kind)
            print("[render] Polling for completion...")
            m4a_path = await driver.poll_until_ready(out_dir)
            return m4a_path, driver.artifact_id
        finally:
            await browser.close()


async def _run(args: argparse.Namespace) -> None:
    try:
        m4a_path, artifact_id = await run_render(
            plan=args.plan,
            notebook=args.notebook,
            kind=args.kind,
            out_dir=args.out,
            cookies_path=args.cookies,
            headed=args.headed,
        )
    except Exception as e:
        print(f"[render] Error: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"[render] Downloaded: {m4a_path}")

    uri = f"{args.coordinator.rstrip('/')}/audio/{m4a_path.name}"
    payload = {
        "artifact_id": artifact_id,
        "uri": uri,
        "kind": args.kind,
        "duration": extract_duration(m4a_path),
    }
    import json as json_lib

    token = os.environ.get("COORDINATOR_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    # Placeholder in the printed hint so we never leak the real token to the terminal.
    auth_hint = "-H 'Authorization: Bearer <COORDINATOR_TOKEN>' " if token else ""
    manual_hint = (
        f"[render] M4A at: {m4a_path}\n"
        f"[render] Manual enqueue: curl -X POST {args.coordinator}/enqueue "
        f"-H 'Content-Type: application/json' {auth_hint}-d '{json_lib.dumps(payload)}'"
    )
    try:
        resp = httpx.post(
            f"{args.coordinator}/enqueue", json=payload, timeout=5.0, headers=headers
        )
        resp.raise_for_status()
        print(f"[render] Enqueued: {artifact_id}")
        print(f"[render] To play: curl -X POST {args.coordinator}/play")
    except httpx.HTTPStatusError as e:
        # Coordinator reachable but rejected the enqueue (e.g. 400 file-not-in-cache).
        print(
            f"[render] Coordinator rejected enqueue ({e.response.status_code}): "
            f"{e.response.text}\n{manual_hint}",
            file=sys.stderr,
        )
        sys.exit(1)
    except httpx.RequestError:
        print(f"[render] Coordinator unreachable.\n{manual_hint}", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    args = parse_args()
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()


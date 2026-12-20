# Playback Shortcut

Build this shortcut in the iOS Shortcuts app. Name it **"Plan-to-Ears Play"**.

## Prerequisites (Tailscale — no LAN required)

The coordinator is reached over a **Tailscale** tailnet, not the local LAN. This replaces
the travel-router + mDNS reflector approach: the Mac and iPhone can be on different
networks and still connect.

- **Mac:** install Tailscale, run `tailscale up`, and enable **MagicDNS** in the tailnet
  admin console. Note the Mac's MagicDNS name (e.g. `mymac` / `mymac.tailXXXX.ts.net`).
- **iPhone:** install the Tailscale app and sign into the **same** tailnet.
- **Coordinator** running on the Mac with a token set:
  ```
  COORDINATOR_TOKEN=<secret> uvicorn coordinator.main:app --host 0.0.0.0 --port 8000
  ```
  Binding `0.0.0.0` is fine — Tailscale device auth + the bearer token gate access.
- If MagicDNS is off, use the Mac's `100.x.y.z` Tailscale IP instead of the name. Ensure
  any tailnet ACL permits iPhone → Mac:8000.

## Shortcut Variables (set once)

Add a **Text** action with the Mac's MagicDNS name, name it `CoordinatorBase`:
```
http://<mac-magicdns-name>:8000
```

Add a second **Text** action with the shared secret, name it `CoordinatorToken`:
```
<secret>
```
This must match the `COORDINATOR_TOKEN` the coordinator was started with. Every JSON
request below sends it as a bearer header; the `/audio` media URL needs no header.

## Shortcut Actions (in order)

> **Note on position:** iOS Shortcuts has no native "get playback position" action for audio played from a URL. Position is estimated using elapsed time from when play started — accurate enough for the terminal mirror in a POC.

1. **Get Contents of URL**
   - URL: `CoordinatorBase` + `/state`
   - Method: GET
   - Headers: `Authorization` = `Bearer ` + `CoordinatorToken`
   - Save result as: `StateJSON`

2. **Get Dictionary Value**
   - Dictionary: `StateJSON`
   - Key: `current`
   - Save as: `Current`

3. **Get Dictionary Value**
   - Dictionary: `Current`
   - Key: `uri`
   - Save as: `AudioURI`

4. **Get Dictionary Value**
   - Dictionary: `Current`
   - Key: `artifact_id`
   - Save as: `ArtifactID`

5. **If** `AudioURI` **has any value**:

6. &nbsp;&nbsp;&nbsp;&nbsp;**Get Current Date** → save as `StartTime`

7. &nbsp;&nbsp;&nbsp;&nbsp;**Open URLs** (`AudioURI`) *(plays via Files/Music app through AirPods)*
   *(no Authorization header — the `/audio` mount is tokenless; the UUID4 filename is the capability, and it's only learnable after authenticating to `/state`.)*

**IMPORTANT — POC Limitation:** The `Open URLs` action is a terminal action that hands off to another app and does not return control to the Shortcut. The position-reporting loop below (steps 8–13) will not execute on real hardware. Position reporting requires:
- Option A: Use a `Play Sound` action instead (requires downloading the M4A to the iPhone first), or
- Option B: Build a separate Automation-triggered Shortcut that periodically POSTs position updates in the background.

For this POC, position callbacks are **best-effort only** and require manual workaround. Milestone 3's definition of done notes this as a known limitation.

8. &nbsp;&nbsp;&nbsp;&nbsp;**Repeat** (repeat count: 720, i.e. ~1 hour at 5s intervals):

9. &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;**Wait** 5 seconds

10. &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;**Get Current Date** → save as `Now`

11. &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;**Calculate between Dates** (`Now` minus `StartTime`, in seconds) → save as `Position`

12. &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;**Get Contents of URL**
    - URL: `CoordinatorBase` + `/position`
    - Method: POST
    - Headers: `Authorization` = `Bearer ` + `CoordinatorToken`
    - Request Body: JSON `{"artifact_id": ArtifactID, "position": Position}`

13. **End Repeat**

14. **End If**

## Testing

All commands assume `COORDINATOR_TOKEN=<secret>` is exported in the shell.

1. Start coordinator: `COORDINATOR_TOKEN=<secret> uvicorn coordinator.main:app --host 0.0.0.0 --port 8000`
2. Run the render CLI to enqueue a file (it reads `COORDINATOR_TOKEN` from env), then
   `curl -X POST -H "Authorization: Bearer <secret>" http://<mac-magicdns-name>:8000/play`
3. Run the Shortcut on iPhone (over Tailscale) → audio should play in AirPods
4. In an SSH terminal on the Mac, run the mirror (reads `COORDINATOR_TOKEN` from env, or pass `--token`):
   `COORDINATOR_TOKEN=<secret> python -m terminal_mirror.mirror --coordinator http://localhost:8000`
5. Verify position increments in the terminal every ~5s, and the bar shows a real `M:SS / M:SS` total

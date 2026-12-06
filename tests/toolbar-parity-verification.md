# Toolbar parity verification

Use the newly built executable and a disposable profile, never the installed
profile. Record the executable path, build identity, display scale, and images.
Do not call a visual comparison a pass until the captured pixels have been
inspected; the existing automated fixtures do not check all of these states.

## Home startup

Launch the candidate in a new profile with `--no-first-run` and Home as its
initial page. Capture after it settles. Verify the resting compact placeholder
appears, with no Google icon, focus ring, or AI Mode chip. Press Ctrl+L and
verify the centered editor opens and accepts input; Escape should restore the
resting toolbar. Repeat by opening Home from the Browsr menu and navigating
back to Home. Check a normal new-tab command still supports keyboard input.
Run `tests/arc_empty_space_smoke.ps1` as the existing focused regression.

## Loading pulse

Run `python -m tests.slow_loading_fixture` and use its printed loopback URL.
The fixture sends headers and a partial body, holds the connection for six
seconds, then completes it.
Navigate the disposable profile to the URL and capture the toolbar at roughly
200 ms intervals while the request is held. The short centered bar must be
visible, show smooth opacity changes without moving the address controls, and
disappear after completion. Repeat with Stop, a failed request, a switch to a
finished tab, and a switch back to a still-loading tab. Under Windows reduced
motion the indicator should stay static and still disappear. Record all frames
and timing; a single still cannot establish a pulse or completion behavior.

## Frame and hover

Run the existing synthetic window fixture on a private desktop:

```powershell
python -m tests.private_desktop python -m tests.arc_visual_smoke <candidate-exe> <new-output-directory> --private-capture
```

Inspect `window.png` at actual pixel size. Compare the top edge of the content
card and its left and right gutters against the adjacent frame; check for a
blue or contrasting one-pixel horizontal line. Compare the toolbar, sidebar,
and bottom gutter in both active and inactive windows, at normal and maximized
sizes, and with both dark and light Space colors. A consistent flat color does
not by itself prove the requested gradient matches Arc. Repeat with the
sidebar collapsed and with a side panel open.

On the physical desktop, use only a disposable fixture window and run
`tests/arc_secure_address_smoke.ps1` for compact address interaction. Capture
idle and hover states for sidebar toggle, back, forward, reload, copy, host,
and site controls. Check the hover surface is a rounded square, only the target
changes, tooltip placement is intact, and controls still activate. Include
disabled back/forward and Home placeholder states. The existing
`--pointer-only` fixture checks sidebar targets but does not by itself cover
the toolbar controls.

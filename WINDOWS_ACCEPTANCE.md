# Windows acceptance checklist

An item is checked only within the scope stated on its line. Recheck affected items on the installed candidate. Record its version or receipt, Windows scale and profile type with each screenshot or interaction result. Keep personal browsing evidence local.

For every frame change capture the entire maximized window with the sidebar anchored, temporarily revealed and closed. Inspect the four page corners and all four outer edges, the complete toolbar from the menu to the window controls, the sidebar and the bottom shelf. Detail crops supplement these captures.

Use the same Windows display scale and window bounds for each reference pair. Record the page's left, top, right and bottom insets and inspect each corner separately. Compare the relative positions of the menu glyph, sidebar toggle, navigation buttons, address controls, extensions, split control and minimize/maximize/close buttons. Repeat the full-window check after reanchoring the sidebar. Keep restored-window and fullscreen comparisons separate from maximized results.

## December 2 Windows crash investigation

The 15:30 daily-workspace crash occurred in the browser process during Windows WebAuthn initialization. The native library on this machine exports all eleven required entry points. Browsr now serializes binding and publishes the complete table before other authentication requests can use it.

Installed release `ab018682634905a1` opened UTD Galaxy, followed its Orion link, and reached the credential form on idp.utdallas.edu. The browser exited normally with no crash report. A separate synthetic sign-in page exercised both passkey capability queries. Three further sessions exercised date, time and number fields, Back navigation and shutdown. Password submission, MFA and authenticated portal pages remain unverified.

The registered-link test passed on the ordinary Windows desktop with a minimized disposable window. It forwarded one full URL, rendered the form controls, preserved both default associations and closed without a fatal log or dump. On an alternate test desktop the network utility logged Windows error 1114 initializing USER32.dll and Chromium restarted the service. That happened on both builds. Its signature differs from the sign-in and renderer locale failures.

On this installed release a populated Space stayed unselected through import, switching, last-Today-tab closure and restart. Two windows reopened with independently remembered pins in the same Space. A native context-menu export preserved nested folders, empty folders, duplicate URLs and pin homes through an offline restore. The Space theme editor passed Apply, Cancel and persisted-opacity checks.

In three paired restarts of a loopback workspace with 63 tabs across seven Spaces, the old browser fetched 13, 2 and 13 saved pins during the first eight seconds. The updated browser fetched only the selected pin in all three and successfully fetched a sleeping Favorite when selected. Median time from process launch to the server receiving the selected page's request was 1.25 s before and 1.27 s after. Compilation and other desktop activity continued during these runs. This measures background loading and the start of navigation, not first paint or total sign-in time.

With the same 63-tab fixture, `python -m tests.arc_restore_loading <executable> --trace-sidebar` measured deferred full sidebar scans during import and restart. Build `e98da6105001adc1` performed 64 scans during import (18.91 ms total) and 63 during restart (26.79 ms). Build `24b5b8a7ee95a414` performed two during import (13.80 ms) and one during restart (10.74 ms). Both runs on the newer build retained all tabs and loaded the selected page first.

On the installed `a94baf006ed4f7ef` and `24b5b8a7ee95a414` previews, the native Space context menu exported its pinned contents into a folder in the selected destination. A synthetic fixture confirmed order, nested and empty folders, independent row identities, original home URLs, exclusion of Today tabs, and the original Space's unchanged rows. The copied folder passed the same checks after portable workspace export, restore into a new directory, and browser restart.

The populated, unselected Space is a separate acceptance case. Use a window with twelve Favorites and five Space pins. On first visit without a selection, verify the tinted empty surface, centered address hint, inactive page controls, and no highlighted row. Open a pin deliberately, switch away and return, then close the last Today tab and relaunch. Compare the whole frame with the reference in both sidebar states.

Right-clicking a Space chip should target that Space. Compare the context menu with the December 2 Arc capture, including icon, rename, theme, profile, folder, Live Folders, export-to-folder and deletion. Verify color editing and cancellation, persisted opacity, and export ordering with duplicate pin addresses. Profile assignment needs real separation of cookies, history, extensions and passwords. Live Folders needs a working subscription.

An Arc source-folder preview and a second preview using only its new offline ZIP agreed on all 58 saved tab records in the December 2 snapshot. The offline preview restored the cached artwork for twelve Favorites, 45 pins and one Today tab. Older ZIPs can restore only the artwork included when they were created.

The December 2 07:43 daily-workspace report identified its process as `browser`. Its matching PDB resolved the exception to `views::Widget::ThemeChanged` called by the bubble's anchor observer. The observer could receive an anchor theme update before its own bubble had a widget. The source fix guards that interval and preserves theme propagation to attached bubbles. This report and the earlier synthetic renderer locale IPC report have different signatures.

Before that fix, installed revision `1c5a69146f38a12d` loaded public HTTPS documents at example.com and github.com with scripting enabled in a fresh headless profile. Three additional isolated sessions rendered date and number controls, ran JavaScript, navigated forward, returned through browser history, and closed without a fatal log or dump. These checks cover the tested navigation paths. The archived dispatch log places the locale failure 92 ms after the browser began destroying its Mojo message loop. The renderer source now uses invariant formatting if the broker is unavailable. The registered-handler check now verifies the final log after browser exit and inspects each Crashpad report directory.

## Window frame at 150% display scale

The installed 965960c7 package passed 30 of 31 checks in a single run, including physical pin transfer, all four split directions through the command bar, three-monitor controls, forced-color contrast, Meadow, offline import, and Windows notification attribution. The remaining check caught a white row above the top outline at 150%. It now checks for page color on the outside of the stroke as well as the color of the stroke itself.

The rebuilt Windows DLL beginning `7c1581cc` passed the white and gray straight-edge and fullscreen checks at 100%, 150% and 200%. At 150%, the first straight pixel on each edge measured 240 on a white page and 120 on gray. Three top-left probes from the Arc reference excluded the page color. The reference did not capture all four corners under identical conditions.

The ordinary crash-recovery launch previously crashed while anchoring the Restore prompt, then produced an extra pin-home tab when recovery was invoked. In the corrected fixture the native Restore action reopened the selected pin on its last page with working Back history and its original home, plus exactly one independent Today tab. Catalog mirroring waits until Chromium resolves the crash-recovery decision.

Installed runtime `1c5a69146f38a12d` passed 31 of the 34 Windows checks on the first run. Three checks passed on isolated retest: registered URL dispatch, command-palette/recent-tab navigation, and the Home suggestion in an empty Space. The latter two tests now wait for rendered artwork and for the accessible suggestion list to settle. The first dispatch run left a fatal renderer dump during a short-lived fixture. A subsequent log identified a failed Windows locale IPC call. Three further dispatches executed the forwarded page's script, retained Windows defaults and closed cleanly. At the time of this December 1 run the cause was unresolved. See the December 2 investigation above.

The standalone EXE and ZIP each installed 1,218 files, and each installed browser executed a loopback page in its sandbox. Reinstall retained the destination, and a modified download failed integrity verification. The installed daily shortcut opened the intended workspace. Inspection of the full window confirmed the green Space frame, 12 Favorite tiles, pins, Today rows and the bottom Space switcher. The native macOS package tests and remaining full-app requirements are in [Mac acceptance](MACOS_ACCEPTANCE.md).

- [x] Measure Arc with its sidebar open and a Favorite selected, open with an audible Today tab selected, and closed. Use the page boundary as the reference for measuring the browser.
- [x] Compare the running browser with the open Arc reference. The first measured frame placed content at (344,65). The revised frame placed it at (333,44) against (333,45) in the second reference.
- [x] Measure the four Favorites row tops at 47, 127, 206 and 286 physical pixels on the revised open frame. Verify the normal green tile and Space background colors.
- [x] Inspect complete anchored, folded, hover and reopened frames on installed build 825ab9d2 at 144 DPI. With the sidebar folded, the page insets were 9 px left, 48 px top, 6 px right and 3 px bottom. Each corner inset was 5 px on its first solid scanline. Revealing the overlay retained the 2550-DIP page width. The split button appeared beside Reload and requires a follow-up comparison.
- [x] On 0f34000a, remeasured the folded fixture after subtracting the 11-pixel invisible Windows resize margin on each side. Its visible left/top/right/bottom insets were 9/48/6/3 px. The corresponding center scanlines of the supplied folded Arc crop reached the first dark border pixel at 10/48/5/3 px. Different crop bounds leave a one-pixel uncertainty on the horizontal pair. All four first-solid-scanline corner insets in the fixture measured 5 px. Verified the split control at the trailing end of the toolbar in anchored and folded states.
- [ ] Compare all four viewport corners, the left and right gutters, the bottom mat and any separator stroke in both sidebar states.
- [ ] Check the temporary Arc menu glyph against the supplied screenshot. Keep it independently replaceable with the owner's future Browsr artwork.
- [ ] Measure menu, sidebar toggle, Back, Forward and Reload separately. Check normal, disabled, hovered, pressed and keyboard-focused appearance. Click both top-left controls with the sidebar closed.
- [ ] Verify address position and typography, copy-link feedback, site settings and permissions. Check editing, warnings, non-web pages and fullscreen. Check extension, split and caption controls on the right.
- [ ] Compare the two-slider site controls button and its anchored panel with the supplied Arc reference. Exercise Share URL, installed extension tiles, the pinned indicator, Add, the per-site automatic picture-in-picture switch, Secure and More. Recheck navigation, keyboard dismissal and protected warning states.
- [x] Compared the upper-left application menu with the Arc capture and recorded the command differences in the workspace notes. On installed build `36ffe4fe`, F10/Enter and Alt+F opened it in both sidebar states, Help exposed About Browsr, and the Arc-style frame had exactly one application-menu launcher.
- [ ] Check drag and resize hit targets, restore/maximize, snap, mixed DPI, secondary monitor, high contrast and reduced motion.
- [x] On installed build `a1f109fa`, moved a restored window to all three attached displays, including two with negative desktop coordinates. On each display, physical clicks folded and reopened the sidebar and opened the split menu. The page remained selected. All three displays reported 144 DPI.

The latest Windows reference opens the grouped application menu below the upper-left glyph. The site panel opens below the two sliders beside the address. The split control opens a separate four-direction menu. Verify the anchor, hit target, divider spacing, icons, dismissal and keyboard focus of each on the installed candidate.

## Sidebar and navigation

- [x] Compare all twelve real imported Favorite icons and their order in a local browser window. Confirm the selected eighth Favorite uses its source icon.
- [ ] Compare the favicon mask on a fully opaque square icon separately from the card radius. Compare transparent edges, tile width, column gaps and selected fill. Check live unread badges with available account state.
- [ ] Compare Space name/icon, pin rows, divider, New Tab plus and label, Today rows, clipping, text ellipsis, selected background, close affordance and audible/muted indicator.
- [ ] Verify Library, all Space glyphs and Add align on the bottom baseline. Exercise tooltips, overflow, narrow widths and drag resizing through the three/four-column breakpoint.
- [x] Check that hiding the sidebar expands the viewport, hovering reveals a temporary overlay without reflow, leaving retracts it, and reanchoring restores the prior width. Four trials on the frame candidate.
- [ ] Match the closed outline to the closed reference. Confirm that only the edge remains beside the page and the top controls remain available. Compare reveal and dismissal timings on the same machine.
- [x] Exercise direct numbered Space switching, both directions of keyboard wraparound, and independent selected tabs in two windows.
- [x] On installed build `36ffe4fe`, eight visited pages produced the recorded five-card Ctrl+Tab order. Six forward steps wrapped while Ctrl was held. Two reverse steps selected the fifth-most-recent target on release. Escape preserved both selection and recency.
- [x] On installed build b2adb24e, visit eight pages, cycle six steps while holding Ctrl, verify the underlying page remains selected, release to switch, cancel with Ctrl+Escape and use a quick Ctrl+Tab to return. Favicon click also returned a navigated pin to its original home.
- [ ] Compare the New Tab hover tint, plus, Ctrl+T hint and neighboring Clear action with the new hover reference. Verify the command panel magnifier, selected Space tint, favicon, five visible suggestions and trailing Switch to Tab labels.
- [ ] Exercise Ctrl+T and Ctrl+L, command search, existing-tab suggestions, paste, Escape and focus return from the web page, sidebar and fullscreen.
- [ ] Verify pin/unpin placement, rename, reset home after navigation, double-click a Favorite, duplicate, drag between sections/windows, close/reopen and undo without merging same-URL entries.
- [ ] Verify Space creation, renaming, theme, reorder, removal, per-window selection and profiles sharing or isolating cookies as intended.
- [x] On 965960c7 a loopback server received the same persistent cookie from two imported Spaces in one profile. A second imported profile initially sent no cookie at the same origin and subsequently kept its own cookie. Both profiles retained the expected values after relaunch.
- [x] Dragged an inactive Space in both directions and cancelled a drop outside the shelf. Both windows kept their selected pages and agreed on the order. Cancelled a rename with Escape and saved one with Enter. Deleting a Space preserved its nested folders and tabs after restart.
- [x] Exercise Peek opening from a pin, Escape dismissal, retention of the original pin and promotion without a second network request.
- [ ] Verify split creation, promotion from Peek, drag resizing, pane focus, closing a pane and retained navigation after restarting.
- [x] Verify folder creation, nesting, rename, moving pins and Today tabs, empty folders, accessible expand/collapse and restart. Passed through Windows accessibility controls on the installed controls candidate.

## Migration and recovery

- [x] Compare local source inventory with staged Spaces, stable IDs, order, icons, Favorites, pins, Today tabs, hierarchy, archive and selected tab. Report held entries individually.
- [x] Exercise two-window import with distinct selections, shared pinned identities and explicit versus inferred Today membership. Preserve intentional duplicates.
- [x] Open and restart a disposable installed browser with one original pin and one Today tab. Verify both pages appear exactly once and both launches exit normally.
- [ ] Verify selected tab, mute state, home address, current address when recoverable, and folders for every applicable input variant, including historical records missing newer fields.
- [x] Synthetic folder and pin imports cover ID-bearing and alternating records, old and new section maps, missing mute or selection, explicit mute and unmute, and parent-only pins. Explicit placements keep priority. An unlisted Today record stays out of the live session. Recovering a separate current address from Arc session-restoration payloads remains unverified.
- [x] Checked current Windows restoration format v1. Its two entries map a profile context, window and item to an integer. The current sidebar exposes only `savedURL`, as do all 27 dated sidebar snapshots inspected. Neither current nor dated window snapshots expose navigation addresses. This profile holds recently closed-tab journals and no live-window journal. The importer discloses the saved-address fallback. A synthetic test reuses one integer across two pins and normal/private contexts and verifies that history and redirect URLs do not enter the staged tabs. A future format with a verifiable live address needs its own fixture.
- [ ] Verify native split pairs, orientation, proportions, pane order and focus. Account for every retained member of unsupported layouts.
- [x] Transfer tests cover `layout`, `layoutOrientation`, `orientation` and `axis`, explicit pane order, keyed width factors and focus on the second visible pane. Nested, three- and four-pane layouts preserve all supported links in source order. An invalid layout, conflicting pane IDs or malformed weights produces a reported fallback. The installed 0f34000a split measurement below covers a vertical pair. Other geometry variants have parser coverage only. [Ardia synthetic sidebar](https://github.com/ardia-browser/ardia/blob/e16e5087f956622cdeb98b184ce17badae3617f1/packages/import/fixtures/arc-sidebar/StorableSidebar.json)
- [x] Exercise the native Library with archived pages, nested and empty folders, ordered children and no requests to archived URLs during import.
- [x] Manually close a Today tab with Ctrl+W, open the native Library, restore it, switch away and back, and check the selected page and original Space.
- [x] On installed 188b1f46, one expired Today page archived exactly once at each configured interval (12, 24, 168 and 720 hours). In each restart fixture the recent page, selected page and pin stayed open. With archiving disabled, an entry over 30 days old also stayed open past the next native timer sweep.
- [ ] Exercise timed archiving at each interval and across sleep/restart. Check selected, pinned and playing pages, clean shutdown and exact archive counts.
- [x] Verify private transfer of supported Chromium history and download records; inventory on-disk extensions. Preserve source backup checksums and report exceptions.
- [x] Open the owner's staged workspace on installed build 68be2c65. The native verifier confirmed all ordered Space and tab identities, pin homes and selection in one window. Independently matched all 1,750 archive identifiers against the saved bookmark library. Inspecting the rendered window exposed Favorite icons changing on signed-out redirects and a Chromium startup banner.
- [x] Export a used, cleanly closed Windows fixture with native clear and encrypted session journals. Restore to a fresh directory, open in installed build b2adb24e, verify the live pin and Today URL exactly once and find the original archived entry.
- [x] Round-trip a used installed 188b1f46 fixture through a fresh user-data directory. Its pin catalog, folder rows and expansion settings, archive interval, bookmarks and restored pin and Today pages matched after export. Recheck on the final package.

## Extras, distribution and everyday use

- [x] Installed package `ce1c260a` served the offline, selectable Meadow on both native new-tab paths. A real sun drag changed it to moonlight, and Windows reduced-motion mode showed still artwork. Drawing paused in a background tab and resumed when selected. Three labels passed measured contrast in daylight and after dragging into night.
- [x] Upload a photo with the actual Windows file picker from each native new-tab page. Switch between that photo, Meadow and a painted palette. Both pages reflected the choice through five clean launches and both the original and cached photo retained their exact bytes.
- [x] In a disposable profile, interrupt the browser process after opening a new tab and reopen the same profile. Its existing pages and newly opened page returned. Separately verify that an external link containing encoded spaces and punctuation opens intact in the intended workspace.
- [x] On installed build 188b1f46, find the unique loopback test notification in Windows history under the registered Browsr app ID and verify Windows displays the originating host and port in its attribution field.
- [x] Restore two Windows browser windows, including a two-pane split. Inspect the full-window capture and measure both rendered page colors. The first pane occupied 60.1% of the combined page area against the 60% source ratio.

- [ ] Inspect the entire installed window in split view with each pane focused. Compare divider position, pane borders and corners, pane actions, focus indication, resizing and return to a single pane against the Windows reference.
- [ ] Verify Browsr identity in the Start menu, taskbar, title, About, Settings, first run, permission prompts and Windows notifications. Check a real disposable notification for Browsr attribution and the originating website. Retain engine attribution in credits and use the temporary menu glyph until replacement artwork is supplied.

- [x] Verify the full-window Meadow oil painting from Ardia’s landing page as the default on both new-tab paths. Drag the sun past the hills into night, check grass motion and wet-paint interaction, and compare daylight and moonlight against the upstream scene. Check that the smaller painted mark, palette and uploaded photo remain selectable. Check custom wallpaper persistence, reduced motion and contrast. Verify the difference between an empty Space and explicitly opening home.
- [ ] Check media controls, picture-in-picture, downloads, extensions and their popups, passwords/autofill, printing/PDF, find, zoom, DevTools, notifications and private browsing through the new frame.
- [ ] Track privacy and VPN components individually with their upstream license, service dependency and actual tested integration. No VPN is bundled at this checkpoint.
- [x] Preserve an owner-selected Easel ZIP as an offline collection. The packaged picker and CLI each saved a byte-identical synthetic export with its HTML and assets. The command-line importer also staged it alongside a workspace. The inventory lists archive members. No Easel page opens during import.
- [ ] Distinguish applicable Windows behaviors from cloud-backed or other-platform features when reviewing sync, shared items, Live Folders, Max, Easels, Notes, Boosts, Little Arc and link routing.
- [x] Build against direct Chromium and run a standalone installation from the laptop. Verify the main executable and browser library load from the installation directory. Source and personal data use separate destinations.
- [ ] Complete final checks on the same installed package, record failures and retests, and verify the daily shortcut uses the intended profile. Check update, external URL handling and crash recovery separately.

## Evidence

### Frame and contrast

On `18e09229`, the native New Tab action and the enabled Add shortcut label on the new-tab page each reached 21:1 contrast under Chromium’s forced-white contrast setting. Earlier versions measured 1.82:1 and 1.21:1 respectively. F11 removed the frame and restored the maximized bounds on exit. The test kept Windows appearance settings intact.

The installed hidden-sidebar fixture also verified that folding clears the Add glyph from the narrow hover strip. On `6a0afda9` the expanded page measured 2335 DIPs wide, the folded page measured 2550, and revealing the sidebar over the page kept that folded width. Four reveals reached the measurement point in 79–90 ms.

### Service-dependent Windows features

Arc shipped GitHub Live Folders, calendar countdowns and meeting joins, and the Max features Tidy Tabs and Ask on Page on Windows. Browsr's imported folders and Favorite artwork preserve local content. Live PR subscriptions, calendar authorization and AI responses still need separate implementations and end-to-end verification. Cross-device synchronization also needs an independent service. [Arc for Windows release notes](https://resources.arc.net/hc/en-us/articles/22513842649623-Arc-for-Windows-2023-2026-Release-Notes)

Arc's own Easel export saves authored Easels as web pages with an index. Shared-only Easels and Boosts are outside that export. Arc deprecated Notes in April 2024. Treat existing exports as user documents when checking migration and keep the offline Space importer independent of Arc's account service. [Arc export guide](https://resources.arc.net/hc/en-us/articles/25583851606039-How-Do-I-Export-My-Data-from-Arc) · [Arc release notes](https://resources.arc.net/hc/en-us/articles/20498293324823-Arc-for-macOS-2024-2026-Release-Notes)

The first installed Meadow build (`1e6f8cc5`) displayed the original landscape on both native new-tab pages. Dragging its sun into night produced the moon, stars and fireflies. Search accepted typed input, reduced motion displayed still day and night artwork, and a previously selected Yellow palette survived a restart. Background tabs stopped issuing drawing calls and resumed when shown. The next build (`0b72cee0`) painted the same Windows-selected photo on both pages.

On `1e6f8cc5`, four fresh launches passed the upper-left menu, keyboard opening, packaged importer and New Tab hover checks. Four maximized and twenty restored-window reveal/dismiss cycles retained the folded page width while the sidebar overlay was visible. Two earlier runs under load timed out waiting for hover feedback. Separate real timer runs retained a hidden playing video in both muted and unmuted cases. Equally old paused-video and idle tabs each produced one archive entry, and both browsers closed cleanly.

On installed build 51d38d52, the site-controls panel painted the six extension icons in their six distinct fixture colors, including icons loaded after opening the panel. Selecting a tile opened the real extension popup. Share URL opened its menu with Copy link. Automatic picture-in-picture changed the per-site permission in both directions, and Secure opened connection details. The address field showed the full HTTPS host at rest and the full path while editing. A local file retained its separate origin presentation.

The 0f34000a installation passed the two-window maximized split fixture (60.2% against a saved 60%), timed archive across restart, workspace recovery, and delivery of a website notification under Browsr. The keyboard run passed existing-tab and archive search, recent-tab traversal and cancellation, and pinned-home navigation. That same run measured the command field 166 physical pixels right of center in a restored window.

Isolated desktop reruns confirmed the empty Space and explicit home, the Add tooltip, and twelve Favorites reflowing from three columns to four. Imported Favorite artwork survived a live icon update, an off-site redirect and a legacy profile restart. With the sidebar folded, all four hover trials kept the page at 2,550 logical pixels wide. Reanchoring restored its original 2,335-pixel width. The secure address check read the complete rendered host, HTTPS path and local file path.

On d699d475 the same restored window placed the command field within one physical pixel of the window center. The keyboard and pin-home sequence passed again. Inspection of both new-tab documents confirmed a light Browsr wordmark on their dark backgrounds. The wordmark now follows the theme's foreground color.

On 188b1f46, the installed command overlay displayed a fixture page's distinctive favicon in its result row. The title and action occupied opposite ends of the row, and all keyboard checks passed with a one-pixel center offset. Both new-tab documents passed the theme, contrast and motion checks. The installed Settings accessibility tree included About Browsr.

After the daily profile closed normally, its portable workspace export passed verification for all four included files. A separate offline restore opened all 63 browser tabs. Fifty-nine current addresses exactly matched the original transfer including duplicates. Four had advanced from mail, calendar or task Favorites to their providers' public landing or sign-in addresses in the saved session. The original pin homes were verified during import. Neither export nor the recovery check required copying account sessions.

All 19 checks in the Windows acceptance runner passed on installed package 188b1f46 across the suite and one isolated retest. The populated-window test stopped when the physical pointer left the fixture during the suite. On the rerun it captured the complete populated frame, read the Add tooltip and verified the resize breakpoint. The daily Start shortcut subsequently opened this package with the intended profile. The maximized daily-window capture showed the green Space, the twelve Favorites, saved sidebar and signed-out web page. The broader interaction and visual checklist above remains open.

On the 0c535da9 intermediate installation, selecting right, left, top or bottom in the visible split menu put the second test page on the corresponding side. On 38035df4, command search showed five rows, matched the reference green selection and centered the overlay to one physical pixel. The command fixture exercised history and bookmarks in a regular window and confirmed private exclusion. A real Favorite kept its current page on single click, returned home on double-click, and retained an edited home across restart. An ordinary pinned tab still returned home from a single favicon click.

The private Arc behavior recordings and frame references are indexed in the local project notes. The synthetic acceptance runner is in [tools/verify_windows.ps1](tools/verify_windows.ps1). The direct Chromium revision and ordered changes are in [CHROMIUM_REVISION](CHROMIUM_REVISION) and [patches/series](patches/series).

The comparison notes trace [frame behavior](docs/stedding-frame.md), [workspace behavior](docs/stedding-workspace.md) and [keyboard commands](docs/stedding-commands.md) to the inspected Stedding revision.

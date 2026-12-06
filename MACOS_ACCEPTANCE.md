# Browsr on macOS

Apply the patches in `patches/series` to the pinned Chromium revision, followed by those in `patches/macos-series`. The Mac overlay uses the same Space, pin, tab-switcher and command-bar implementation as Windows. Cocoa maps the shortcuts to that implementation and supplies the native application menus.

| Interaction | macOS binding in source |
| --- | --- |
| Open the command bar or edit the current address | Command+T or Command+L |
| Fold or show the sidebar | Command+S |
| Save the current page as a file | Command+Shift+S |
| Toggle a pin in the selected Space | Command+D, or Tab → Toggle Space Pin |
| Previous or next Space, including wraparound | Command+Option+Left or Right |
| Jump to a numbered Browsr Space | Control+1 through Control+9, including keypad digits |
| Cycle recent tabs and commit on Control release | Control+Tab or Control+Shift+Tab |
| Find in the current page | Command+F |

Spaces in this table are Browsr workspaces. macOS Mission Control can intercept a Control+number shortcut for a desktop. The sidebar's Spaces menu offers direct selection in that case. The Cocoa menu keeps Chromium bookmarks available alongside Browsr pins. An empty command bar includes Browsr Home as its final result.

The expected app is `Browsr.app`, with executable `Contents/MacOS/Browsr` and bundle identifier `io.github.yuvrajkashyap.Browsr`. Its default profile root is `~/Library/Application Support/Browsr`; its Keychain service is `Browsr Safe Storage` with account `Browsr`. Each macOS helper inherits its bundle identity from Chromium's product build settings.

## Native verification

Run the following on each supported architecture from the repository root. The app test requires Python 3 and Node.js 22 or newer. It reads the actual bundle metadata and launches a fresh profile on loopback, checks that native migration opened both source tabs, closes the browser, relaunches it and checks Space order and original pin identity and home. It uses a test Keychain.

    python3 tests/macos_workspace_smoke.py "/Applications/Browsr.app" /tmp/browsr-tests

In a Chromium checkout built with the Mac overlay, run the native keyboard mapping and workspace behavior tests.

    autoninja -C out/Browsr unit_tests browser_tests
    out/Browsr/unit_tests --gtest_filter='GlobalKeyboardShortcuts.*'
    out/Browsr/browser_tests --gtest_filter='BrowserCommandsCoreTest.SpaceCommandsWrapAndSelect'

Before marking either Mac download verified, exercise the real menu, keyboard and trackpad on that architecture. Compare the open, folded and temporarily revealed sidebar with Arc on macOS, including traffic lights, fullscreen and the menu bar. Test selected Favorite artwork, pin-home reset after navigation, keyboard release and cancellation, four split directions, native permissions and notification attribution. Confirm a new tab can reach Meadow, reduced motion works, and an empty Space stays distinct. Verify that a native launch opens the expected profile and that installing it beside Chromium leaves both profiles independent.

The Windows screenshots establish target behavior. Mac geometry, system dialogs and pointer behavior still need comparison with Arc running on a Mac.

## Importing Arc data on Mac

Open the Browsr logo menu and choose **Import from Another Browser → Arc Workspace…**. The bundled importer previews a Mac Arc folder, an Arc Markdown export or a verified workspace ZIP and lists the Spaces and roles recovered from it. Markdown records the links under each heading. Favorites grouped by Space become pins in that Space. Profile ownership, live addresses and authenticated sessions cannot be reconstructed from Markdown. A separately exported Easels ZIP can be saved as a collection with its original bytes.

Choose a new destination and open a staged profile to use its own Browsr data directory. **Open saved workspace…** reopens a profile from an existing import. **Other Browsers…** opens Chromium's ordinary browser import settings. The native folder option reads sidebar and archive data from `~/Library/Application Support/Arc` into a frozen snapshot before staging each selected profile. When each selected profile has a matching User Data folder, the optional checkbox also transfers bookmarks, history and download records. The backup preserves StorableLinkRouting.json when present. Importing a workspace currently leaves its routing rules inactive. Account sessions require signing in again. The macOS download smoke test invokes the installed helper for native Arc folders, Markdown and Easels before testing the staged workspace through a browser restart.

The importer ran against Ardia’s public Mac fixture on Windows. It staged two separate profiles containing three Spaces, four Favorites, seven pins, two Today tabs, three folders, one native split and two restorable archive items. The backup passed ZIP integrity checks and preserved the routing file. The native DMG and macOS UI still require a Mac run. [Ardia fixture at the tested revision](https://github.com/ardia-browser/ardia/tree/e16e5087f956622cdeb98b184ce17badae3617f1/packages/import/fixtures/home/Library/Application%20Support/Arc)

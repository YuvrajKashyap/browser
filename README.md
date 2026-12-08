# <img src="src/branding/browsr.png" width="44" height="44" alt=""> browsr

a browser for windows built on chromium, with a vertical sidebar, spaces, peek, and split view.

browsr is in development and is available for windows only right now. i want to work on macos and ios once i have a permanent mac to build in xcode and debug whenever something goes wrong. there are experimental macos build and packaging notes in the repo, but there is no supported macos or ios release yet.

[install](#install) · [get started](#get-started) · [coming from arc](#coming-from-arc) · [build from source](#build-from-source) · [back up your workspace](#back-up-a-browsr-workspace-on-windows)

## install

### windows

there isn't a published browsr download yet. you can [check the releases page](https://github.com/YuvrajKashyap/browser/releases) for a future release. until one is published, installing browsr means building it yourself or getting a build from someone you trust.

if you already have a browsr windows package:

1. open **Install Browsr**. if you have the zip instead, extract it and open **Install Browsr.cmd**.
2. follow the installer prompt, then open **Browsr** from the start menu.
3. to make it your default browser, open **Default Browser Settings** from the browsr menu and choose browsr in windows settings.

browsr installs for your windows account and keeps its workspace in your user folder. installing a newer build keeps the workspace selected by your existing browsr shortcut. updates currently use a newer installer.

to uninstall, close browsr and open **Settings → Apps → Installed apps → Browsr → Uninstall**. your profiles and imported workspaces stay on disk so you can reuse them later. see [desktop downloads](docs/desktop-downloads.md) for package details.

### macos and ios

browsr is windows only for now. there are [experimental macos build notes](docs/desktop-downloads.md#macos-on-apple-silicon-and-intel), but they are for development and testing. macos and ios support will need a permanent mac for xcode builds and ongoing debugging.

## get started

- **spaces** keep related tabs together. use the icons at the bottom of the sidebar to switch spaces, or drag an icon to reorder them. each space has its own color and pinned tabs.
- **favorites and pins** stay in the sidebar. favorites sit at the top. pins stay in their space even after you close their page.
- **search and navigation** live in the address bar. click it, press **Ctrl+L**, or press **Ctrl+T** to open the centered command bar. search the web, find a tab or history entry, or run a browser action.
- **peek** opens a linked page over the page you're reading. links opened from a pinned page can open in peek, and **Shift+click** opens a link in peek. close it to return, or use the controls beside it to open it as a tab or split.
- **split view** puts pages side by side. use the toolbar's split control, or press **Ctrl+T** and search for **Add Right Split**, **Add Left Split**, **Add Top Split**, or **Add Bottom Split**.
- **recent tabs** are available from the keyboard tab switcher. your sidebar also keeps today's tabs separate from the pages you've pinned.

## browsr home

open the upper-left browser menu and choose **Tabs → Open Browsr Home**. you can also press **Ctrl+T**, choose **Browsr Home**, or type **Meadow** and press **Enter**.

the home scene changes with the time of day. drag the sun toward the hills to bring out the moon, or brush the foreground grass. use **Personalize** to choose a day or night scene, a painted palette, or your own photo. windows reduced motion displays a still scene. an empty space stays clear until you choose a page.

## coming from arc

on windows, open **Browsr menu → Import from Another Browser → Arc Workspace…**. the importer can read an arc workspace on your computer, a saved workspace zip, or arc's markdown export. preview the profiles and spaces, choose a fresh destination, then select **Open in Browsr…**.

browsr can bring over supported spaces, favorites, pins, today tabs, and related workspace information. the optional chromium profile import can also include bookmarks and a consistent copy of browsing history and download records. sign-ins and downloaded files need separate handling. the preview shows what the selected source contains and any limitations. the original workspace is left in place.

you can also open **Import Arc Workspace.cmd** from a packaged build. for easels, choose **Save Easels ZIP…** in the importer and select the zip from arc's export. see [import an arc workspace](#import-an-arc-workspace-on-windows) for the details and command-line options.

## where things stand

browsr is an early project, and some interactions are still being checked. the [windows acceptance checklist](WINDOWS_ACCEPTANCE.md) records what has been tested and what remains open. peek sharing and extension actions have targeted checks, but cast, send to device, screenshot sharing, and pdf-specific save restrictions still need end-to-end verification. some extension operations that require a tab-strip-only property can return an error while a page is in peek.

before trying a development build, keep a separate backup of your workspace. the [workspace backup instructions](#back-up-a-browsr-workspace-on-windows) explain what is included and what needs to be backed up separately.

## build from source

Use a dedicated checkout following the [Chromium Windows build instructions](https://chromium.googlesource.com/chromium/src/+/main/docs/windows_build_instructions.md). From its src directory, with depot_tools configured, run the following in PowerShell. Set $browsr to this repository's absolute path.

    git checkout --detach (Get-Content "$browsr/CHROMIUM_REVISION")
    gclient sync -D
    foreach ($name in Get-Content "$browsr/patches/series") {
        git apply "$browsr/patches/$name"
        if ($LASTEXITCODE) { throw "Failed to apply $name" }
    }
    gn gen out/Browsr --args="generate_about_credits=true is_debug=false is_component_build=false symbol_level=0"
    autoninja -j 4 -C out/Browsr chrome notification_helper

The patch changes Windows product and profile names on the pinned revision. Use a disposable user-data directory for local development. The workspace patch integrates the Windows Space shortcuts and a five-card recent-tab switcher into Chromium keyboard dispatch. Its browser tests cover Space wraparound and delayed activation on Ctrl release. The small standalone recent-tab test exercises ordering separately.

## Workspace recovery tool

    python tools/arc_snapshot.py OFFLINE_ARC_FOLDER NEW_PRIVATE_ZIP

Preserves the original sidebar, window, restore and archive JSON files present in an offline Arc workspace. The archive includes a file inventory, checksums and workspace counts. Keep the ZIP private. A successful snapshot does not establish that a browser restore succeeded. Profile credentials and Chromium browsing history are outside this tool's scope.

## Local checks

    python -m unittest discover -s tests
    cl /std:c++17 /EHsc tests/recent_tabs_test.cc
    .\recent_tabs_test.exe

Use a Visual Studio developer prompt for the native test. Original Browsr code is GPL-3.0-only. Chromium retains its BSD notice and third-party licenses. Upstream patch context is covered by LICENSE.chromium.

To recover the source documents into a new offline directory, run `python tools/arc_snapshot.py PRIVATE_ZIP NEW_DIRECTORY`. Every document must pass checksum verification before the directory is published.
For a pinned checkout with its parent .gclient configured, PowerShell 7 can run dependency sync, patch application, hooks, generation and compilation in one invocation:

    ./tools/build_windows.ps1 -SourceDirectory E:/chromium/src -DepotToolsDirectory E:/tools/depot_tools

Use -PrepareOnly for dependency sync and patching. A patched checkout can be reused. The patch also selects native vertical tabs and Chromium recent-tab navigation by default for new profiles.

The native workspace patch adapts Stedding's frame, Spaces, command bar and recent-tab switcher patches (0002, 0004, 0005 and 0023) to the pinned Chromium revision. See the [upstream source](https://github.com/ysalitrynskyi/stedding-browser/tree/c66e12b3c3005540b957119ce82441541ba71198) and [BSD license](third_party/stedding/LICENSE).

## install a local build on windows

After compilation finishes, install a local copy and create a Browsr shortcut in your Start menu. Run from the repository with a 64-bit Windows CPython 3.11 or later installation that includes Tcl/Tk.

    python -m tools.install_windows --build E:/chromium/src/out/Browsr --evidence C:/path/to/new-install-receipt.json

The installer copies Chromium's Windows runtime to a versioned directory under `%LOCALAPPDATA%\Browsr\Application`. Browsr uses `%LOCALAPPDATA%\Browsr\User Data` by default and runs with the build drive disconnected. Use `--profile` to select an existing Browsr user-data directory, including a workspace opened through the Arc importer. Use `--destination` to choose a different application directory. Running the installer after a rebuild verifies the files and switches the shortcut to the new version. Earlier installed versions stay available. Updates preserve the workspace selected by the existing Start shortcut unless you pass a new profile. The canonical install also lists Browsr under Windows Settings > Apps > Default apps for HTTP, HTTPS, HTML and HTM. To choose it, open Default Browser Settings in the Browsr menu and make your selection in Windows. Links open in the same workspace as the Start shortcut.

From an installed browser, open **Browsr menu → Import from Another Browser → Arc Workspace…**. The picker previews the available Arc profiles and Spaces. Stage selected profiles into a new folder, then choose **Open in Browsr…** to launch one with this installed version. **Other Browsers…** opens Chromium's standard importer. The release also includes **Import Arc Workspace.cmd** for launching the same picker directly. Its bundled Python/Tk runtime works without a system Python installation or the build drive.

The version manifest hashes the importer, its local runtime and the licenses along with Chromium. The installation receipt lists the launcher and the packaged license files. The `licenses` directory contains Browsr's GPL license, Chromium's notice, the Stedding license and Ardia's Apache 2.0 license and attribution.

**First launch with a staged Arc workspace.** Install with `--profile "C:/path/to/new-workspace/Profile 1"`, then open Browsr from Start. A pending transfer is claimed once. Later launches reopen the same profile. You can also open a staged profile explicitly through the graphical importer.

## Import an Arc workspace on Windows

Double-click **Import Arc Workspace.cmd** from the repository. The picker detects Arc's local workspace and also accepts a saved workspace ZIP or Arc’s official Markdown export. The original workspace provides the most detail. The Windows Markdown export can group shared Favorites, pins and Today links together under “Favorites” in each Space. Browsr preserves those links as per-Space pins, including duplicates and their original order. The preview shows counts and source limitations. Choose a fresh destination. Staging saves a verified copy of the source documents and keeps live pages closed until you open the staged profile with Browsr.

The optional Chromium profile import includes standard bookmarks when present and a consistent copy of browsing history and download records. Downloaded files require separate handling. Archive links and imported folder and split groups appear under **Other bookmarks â†’ Arc Library**. Split groups in the Library retain their member links and order. The importer maps supported two-page groups to Chromium split views. More complex layouts retain their ordered links in the Library.

**Keep me signed in where possible** is off by default. Quit Arc and select its installed local folder in the Windows picker. Select your profiles, check the option and review the confirmation. Browsr creates separate profiles under %LOCALAPPDATA%/Browsr/Workspaces. Treat each folder as access to your accounts. Never share it. Compatible persistent encrypted cookies retain their original Windows protection. These profiles share the protected encryption key with Arc. Cookie values and keys stay out of the workspace ZIP and import report.

The result counts copied and skipped cookies. Verify your accounts after opening each profile. App-bound, expired, plaintext and session-only cookies are skipped. Sites may still require login or verification. Passwords, passkeys, local storage, payment data and browser sync identities do not transfer. This option is unavailable for ZIP or Markdown imports.

For a command-line preview and staging, run:

    python -m tools.arc_migrate preview
    python -m tools.arc_migrate stage --all --destination C:/path/to/new-workspace --include-chromium

For Easels, choose **Save Easels ZIP…** in the picker and select an export from Arc’s **Export All Easels** command. This works without an Arc installation. The destination contains the original **Arc Easels.zip** and **Inventory.json**, which lists its HTML pages and assets. To browse the collection yourself, extract the whole ZIP together and open Arc’s included browsing page. The importer keeps all pages closed. Arc’s export covers Easels you created and omits sharing permissions and shared-only Easels. [Arc’s export guide](https://resources.arc.net/hc/en-us/articles/25583851606039-How-Do-I-Export-My-Data-from-Arc)

    python -m tools.arc_migrate easels --source "C:/exports/Arc Easels.zip" --destination C:/exports/Browsr-Easels

Add `--easels "C:/exports/Arc Easels.zip"` to the workspace staging command to save the collection under its **Easels** folder.

Use the same user-data directory on later launches. The initial development launch accepts the staged transfer with `--browsr-import-workspace`. The native migration and keyboard checks use disposable loopback pages. Private workspace backups, browsing records and visual references should stay outside the repository.

## Back up a Browsr workspace on Windows

Close Browsr, then choose a private ZIP outside its user-data folder. Each export covers one profile. Add `--profile "Profile 2"` to select a numbered profile, or `--history` to include its history and download records.

    python -m tools.browsr_workspace export C:/Browsr/UserData C:/Backups/workspace.zip
    python -m tools.browsr_workspace restore C:/Backups/workspace.zip C:/Browsr/Restored
    & E:/chromium/src/out/Browsr/chrome.exe "--user-data-dir=C:/Browsr/Restored"

Restore creates a fresh user-data directory with the selected profile as Default, sets it to reopen its previous session, and verifies the files before publishing the directory. It preserves native session records, shared Space and pin catalogs, sidebar settings, the selected Meadow day/night mode, painted palette or uploaded wallpaper, and bookmarks including the Browsr Library and archive. The ZIP is unencrypted and can contain private page addresses and serialized navigation state. Password databases, cookies, sign-in tokens, encryption keys, site storage, extension files and downloaded files are excluded. When Chromium writes both portable and encrypted session journals, export verifies matching record boundaries and copies the portable journals. Encrypted-only sessions cannot be exported.

## Change the Browsr logo

The full-color octopus master is [src/branding/browsr.png](src/branding/browsr.png). To change it, replace that transparent PNG and regenerate the desktop artwork in a checkout of the pinned Chromium revision before rebuilding. The same artwork supplies the app icons, the menu mark and the browser's product favicons.

    python -m tools.prepare_product_art E:/chromium/src

## Test a populated Windows workspace

Run the native interaction checks with disposable profiles and a new local evidence directory. These checks open and focus test windows, then save logs and a screenshot of a populated workspace.

    ./tools/verify_windows.ps1 -Executable E:/chromium/src/out/Browsr/chrome.exe -EvidenceDirectory C:/path/to/new-test-results

For an installed copy, pass the executable from its installation receipt and add `-Installed`. This also checks that the registered Windows link handler names that installation. The test opens a loopback link in a disposable profile and verifies that Windows retained the user's HTTP and HTTPS default choices. Add `-IncludePublicSite` to exercise the address bar and site controls on HTTPS.

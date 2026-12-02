# Browsr

A Windows-first browser in development on a direct Chromium desktop base. Browsr adds a Space-colored frame, sidebar Favorites, per-Space pins and Today tabs, a keyboard tab switcher, and migration from Arc for Windows. Local builds can be installed per user. Updates currently require building and installing a new version.

The [Windows acceptance checklist](WINDOWS_ACCEPTANCE.md) records Arc comparisons, tested interactions, migration coverage and outstanding verification.

Drag a Space icon along the bottom of the sidebar to reorder it. Both windows reflect the new order and keep their selected pages. For split view, open the toolbar's split control or press **Ctrl+T**, type **Add Right Split**, **Add Left Split**, **Add Top Split** or **Add Bottom Split**, and press **Enter**.

## Meadow home

Open the upper-left browser menu and choose **Tabs → Open Browsr Home**, or press **Ctrl+T** and choose **Browsr Home**, the last suggestion when the field is empty. You can also type **Meadow** and press **Enter**. Drag the sun toward the hills to bring out the moon, or brush the foreground grass. Personalize lets you choose automatic daylight and night, a fixed scene, one of nine painted palettes or your own photo. Windows reduced motion displays a still scene. Switching to an empty Space keeps the Space clear.

## Chromium development checkout

Use a dedicated checkout following the [Chromium Windows build instructions](https://chromium.googlesource.com/chromium/src/+/main/docs/windows_build_instructions.md). From its src directory, with depot_tools configured, run the following in PowerShell. Set $browsr to this repository's absolute path.

    git checkout --detach (Get-Content "$browsr/CHROMIUM_REVISION")
    gclient sync -D
    foreach ($name in Get-Content "$browsr/patches/series") {
        git apply "$browsr/patches/$name"
        if ($LASTEXITCODE) { throw "Failed to apply $name" }
    }
    gn gen out/Browsr
    autoninja -j 4 -C out/Browsr chrome notification_helper

The patch changes Windows product and profile names on the pinned revision. Installer and OS service registration are still under development. Use a disposable user-data directory for local development. The workspace patch integrates the Windows Space shortcuts and a five-card recent-tab switcher into Chromium keyboard dispatch. Its browser tests cover Space wraparound and delayed activation on Ctrl release. The small standalone recent-tab test exercises ordering separately.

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

## Install the Windows build

After compilation finishes, install a local copy and create a Browsr shortcut in your Start menu. Run from the repository with a 64-bit Windows CPython 3.11 or later installation that includes Tcl/Tk.

    python -m tools.install_windows --build E:/chromium/src/out/Browsr --evidence C:/path/to/new-install-receipt.json

The installer copies Chromium's Windows runtime to a versioned directory under `%LOCALAPPDATA%\Browsr\Application`. Browsr uses `%LOCALAPPDATA%\Browsr\User Data` by default and runs with the build drive disconnected. Use `--profile` to select an existing Browsr user-data directory, including a workspace opened through the Arc importer. Use `--destination` to choose a different application directory. Running the installer after a rebuild verifies the files and switches the shortcut to the new version. Earlier installed versions stay available. Updates preserve the workspace selected by the existing Start shortcut unless you pass a new profile. The canonical install also lists Browsr under Windows Settings > Apps > Default apps for HTTP, HTTPS, HTML and HTM. To choose it, open Default Browser Settings in the Browsr menu and make your selection in Windows. Links open in the same workspace as the Start shortcut.

From an installed browser, open **Browsr menu → Import from Another Browser → Arc Workspace…**. The picker previews the available Arc profiles and Spaces. Stage selected profiles into a new folder, then choose **Open in Browsr…** to launch one with this installed version. **Other Browsers…** opens Chromium's standard importer. The release also includes **Import Arc Workspace.cmd** for launching the same picker directly. Its bundled Python/Tk runtime works without a system Python installation or the build drive.

The version manifest hashes the importer, its local runtime and the licenses along with Chromium. The installation receipt lists the launcher and the packaged license files. The `licenses` directory contains Browsr's GPL license, Chromium's notice, the Stedding license and Ardia's Apache 2.0 license and attribution.

**First launch with a staged Arc workspace.** Install with `--profile "C:/path/to/new-workspace/Profile 1"`, then open Browsr from Start. A pending transfer is claimed once. Later launches reopen the same profile. You can also open a staged profile explicitly through the graphical importer.

## Import an Arc workspace on Windows

Double-click **Import Arc Workspace.cmd** from the repository. The picker detects Arc's local workspace and also accepts a saved workspace ZIP or Arc’s official Markdown export. The original workspace provides the most detail. The Windows Markdown export can group shared Favorites, pins and Today links together under “Favorites” in each Space. Browsr preserves those links as per-Space pins, including duplicates and their original order. The preview shows counts and source limitations. Choose a fresh destination. Staging saves a verified copy of the source documents and keeps live pages closed until you open the staged profile with Browsr.

The optional Chromium profile import includes standard bookmarks when present and a consistent copy of browsing history and download records. Sign-ins and downloaded files require separate handling. Archive links and imported folder and split groups appear under **Other bookmarks â†’ Arc Library**. Split groups in the Library retain their member links and order. The importer maps supported two-page groups to Chromium split views. More complex layouts retain their ordered links in the Library.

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

## Change the menu mark

The leftmost header control opens the Browsr menu. To use your own mark, supply a square transparent PNG between 8 and 64 pixels before compiling. Browsr uses the image's alpha channel so the mark follows the current Space's text color. The generated override lives in your local Chromium checkout. The repository includes a default vector mark.

    python -m tools.prepare_menu_glyph C:/path/to/menu-mark.png E:/chromium/src

## Test a populated Windows workspace

Run the native interaction checks with disposable profiles and a new local evidence directory. These checks open and focus test windows, then save logs and a screenshot of a populated workspace.

    ./tools/verify_windows.ps1 -Executable E:/chromium/src/out/Browsr/chrome.exe -EvidenceDirectory C:/path/to/new-test-results

For an installed copy, pass the executable from its installation receipt and add `-Installed`. This also checks that the registered Windows link handler names that installation. The test opens a loopback link in a disposable profile and verifies that Windows retained the user's HTTP and HTTPS default choices. Add `-IncludePublicSite` to exercise the address bar and site controls on HTTPS.

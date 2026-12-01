# Browsr

A Windows-first browser in development on a direct Chromium desktop base. Browsr adds a Space-colored frame, sidebar Favorites, per-Space pins and Today tabs, a keyboard tab switcher, and migration from Arc for Windows. Local builds can be installed per user. Updates currently require building and installing a new version.

## Chromium development checkout

Use a dedicated checkout following the [Chromium Windows build instructions](https://chromium.googlesource.com/chromium/src/+/main/docs/windows_build_instructions.md). From its src directory, with depot_tools configured, run the following in PowerShell. Set $browsr to this repository's absolute path.

    git checkout --detach (Get-Content "$browsr/CHROMIUM_REVISION")
    gclient sync -D
    foreach ($name in Get-Content "$browsr/patches/series") {
        git apply "$browsr/patches/$name"
        if ($LASTEXITCODE) { throw "Failed to apply $name" }
    }
    gn gen out/Browsr
    autoninja -j 4 -C out/Browsr chrome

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

After compilation finishes, install a local copy and create a Browsr shortcut in your Start menu. Run from the repository with Python 3.11 or later.

    python -m tools.install_windows --build E:/chromium/src/out/Browsr --evidence C:/path/to/new-install-receipt.json

The installer copies Chromium's Windows runtime to a versioned directory under `%LOCALAPPDATA%\Browsr\Application`. Browsr uses `%LOCALAPPDATA%\Browsr\User Data` by default and runs with the build drive disconnected. Use `--profile` to select an existing Browsr user-data directory, including a workspace opened through the Arc importer. Use `--destination` to choose a different application directory. Running the installer after a rebuild verifies the files and switches the shortcut to the new version. Earlier installed versions stay available.

**First launch with a staged Arc workspace.** Pass the staged user-data directory as `--profile` when installing. Before using the Start menu shortcut, open that same directory once through the importer. In PowerShell, use the install receipt from the command above.

    $install = Get-Content C:/path/to/new-install-receipt.json -Raw | ConvertFrom-Json
    python -m tools.arc_migrate open --browser $install.executable --profile $install.profile

The importer consumes its staged transfer once and closes its unused blank launcher after the imported window opens. Subsequent launches use the ordinary Start menu shortcut. A fresh Browsr profile can use the shortcut immediately.

To verify the installation, run the following check with its receipt. It opens a local test page in a fresh temporary profile, checks which browser files Windows loaded, and closes the test browser.

    python -m tests.installed_browser_smoke C:/path/to/new-install-receipt.json

## Import an Arc workspace on Windows

Double-click **Import Arc Workspace.cmd** from the repository. The picker detects Arc's local workspace and also accepts a saved workspace ZIP. It shows the Spaces, Favorites, pins, Today tabs and archive counts for each profile. Choose a fresh destination. Staging saves a verified copy of the source documents and keeps live pages closed until you open the staged profile with Browsr.

The optional Chromium profile import includes standard bookmarks when present and a consistent copy of browsing history and download records. Sign-ins and downloaded files require separate handling. Archive links and imported folder and split groups appear under **Other bookmarks → Arc Library**. Split groups in the Library retain their member links and order. The importer maps supported two-page groups to Chromium split views. More complex layouts retain their ordered links in the Library.

For a command-line preview and staging, run:

    python -m tools.arc_migrate preview
    python -m tools.arc_migrate stage --all --destination C:/path/to/new-workspace --include-chromium

Use the same user-data directory on later launches. The initial development launch accepts the staged transfer with `--browsr-import-workspace`. The native migration and keyboard checks use disposable loopback pages. Private workspace backups, browsing records and visual references should stay outside the repository.

## Back up a Browsr workspace on Windows

Close Browsr, then choose a private ZIP outside its user-data folder. Each export covers one profile. Add `--profile "Profile 2"` to select a numbered profile, or `--history` to include its history and download records.

    python -m tools.browsr_workspace export C:/Browsr/UserData C:/Backups/workspace.zip
    python -m tools.browsr_workspace restore C:/Backups/workspace.zip C:/Browsr/Restored
    & E:/chromium/src/out/Browsr/chrome.exe "--user-data-dir=C:/Browsr/Restored"

Restore creates a fresh user-data directory with the selected profile as Default, sets it to reopen its previous session, and verifies the files before publishing the directory. It preserves native session records, shared Space and pin catalogs, sidebar settings, and bookmarks including the Browsr Library and archive. The ZIP is unencrypted and can contain private page addresses and serialized navigation state. Password databases, cookies, sign-in tokens, encryption keys, site storage, extension files and downloaded files are excluded. Windows-encrypted native sessions are unsupported.

## Test a populated Windows workspace

Run the native interaction checks with disposable profiles and a new local evidence directory. These checks open and focus test windows, then save logs and a screenshot of a populated workspace.

    ./tools/verify_windows.ps1 -Executable E:/chromium/src/out/Browsr/chrome.exe -EvidenceDirectory C:/path/to/new-test-results

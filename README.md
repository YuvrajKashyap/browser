# Browsr

A Windows-first browser in development on a direct Chromium desktop base. The repository currently contains the first independently tested pieces. There is no installer or supported daily-use build yet.

## Chromium development checkout

Use a dedicated checkout following the [Chromium Windows build instructions](https://chromium.googlesource.com/chromium/src/+/main/docs/windows_build_instructions.md). From its src directory, with depot_tools configured, run the following in PowerShell. Set $browsr to this repository's absolute path.

    git checkout --detach (Get-Content "$browsr/CHROMIUM_REVISION")
    gclient sync -D
    git apply --check "$browsr/patches/windows-brand.patch"
    git apply "$browsr/patches/windows-brand.patch"
    git apply --check "$browsr/patches/windows-workspace.patch"
    git apply "$browsr/patches/windows-workspace.patch"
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

The native workspace patch adapts Stedding’s frame, Spaces, command bar and recent-tab switcher patches (0002, 0004, 0005 and 0023) to the pinned Chromium revision. See the [upstream source](https://github.com/ysalitrynskyi/stedding-browser/tree/c66e12b3c3005540b957119ce82441541ba71198) and [BSD license](third_party/stedding/LICENSE).

Inspect workspace relationships with `python -m tools.arc_import OFFLINE_ARC_FOLDER`. Add `--user-data OFFLINE_CHROMIUM_ROOT` for a per-profile inventory of bookmarks, history and download records. The inventory also identifies categories that require separate user action.

The development migration path stages a new user-data directory on NTFS. A single source profile is selected automatically. For a multi-profile source, choose one of its Space IDs with --space. Staging retains the original Arc documents in a verified ZIP alongside the transfer file. The Windows build reads the transfer on explicit launch:

    python -m tools.arc_transfer OFFLINE_ARC_FOLDER NEW_USER_DATA_DIR --space SOURCE_SPACE_ID
    & E:/chromium/src/out/Browsr/chrome.exe "--user-data-dir=ABSOLUTE_NEW_USER_DATA_DIR" --browsr-import-workspace

Subsequent launches use the same user-data directory. Integration testing is in progress. This path handles ordinary web addresses, Spaces, Favorites and per-Space pins. Archives, folder hierarchy, split arrangements and unsupported addresses stay in the source backup. The JSON transfer and ZIP contain private browsing data.

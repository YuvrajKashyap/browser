# Browsr

A Windows-first browser in development on a direct Chromium desktop base. The repository currently contains the first independently tested pieces. There is no installer or supported daily-use build yet.

## Chromium development checkout

Use a dedicated checkout following the [Chromium Windows build instructions](https://chromium.googlesource.com/chromium/src/+/main/docs/windows_build_instructions.md). From its src directory, with depot_tools configured, run the following in PowerShell. Set $browsr to this repository's absolute path.

    git checkout --detach (Get-Content "$browsr/CHROMIUM_REVISION")
    gclient sync -D
    git apply --check "$browsr/patches/windows-brand.patch"
    git apply "$browsr/patches/windows-brand.patch"
    gn gen out/Browsr
    autoninja -C out/Browsr chrome

The patch changes Windows product and profile names on the pinned revision. Installer and OS service registration are still under development. Use a disposable user-data directory for local development. The native recent-tab model has its own executable test and still needs integration with Chromium keyboard dispatch.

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

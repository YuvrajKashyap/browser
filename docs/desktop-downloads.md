# Desktop downloads

## Windows x64

Set `generate_about_credits = true` in the Windows build arguments before running GN. The installer includes the generated notices in `licenses/chromium-credits.html`. Packaging rejects Chromium's sample credits page. Check the installed `chrome://credits` page and the standalone notices after rebuilding.

The standalone **Install Browsr** executable carries the browser, its Arc importer and the per-user installer. Opening it prompts for confirmation and installs Browsr in the Windows Start menu. The ZIP contains the same runtime. Extract it and double-click **Install Browsr.cmd**. Both routes preserve the workspace selected by an existing Browsr shortcut. Windows retains the user's HTTP and HTTPS default choices.

To remove it, close Browsr and its importer, then open **Settings → Apps → Installed apps → Browsr → Uninstall**. The uninstaller checks each installed version's manifest before removing its files. Edited or unlisted files, profiles and imported workspaces stay on disk. Reinstalling Browsr can reuse them. Updates currently use a newer installer.

To create a candidate, build and install from the same committed source tree and keep its JSON receipt. The packager verifies each installed file against that receipt, embeds the source archive and compiles the small native Windows setup launcher using the system .NET Framework compiler. Use a new output directory. Nothing is uploaded by these commands.

    python -m tools.package_windows_download C:/path/to/install.json C:/path/to/downloads
    python -m tests.windows_download_smoke C:/path/to/downloads/Browsr-<version>-<id>-windows-x64.zip C:/path/to/scratch

The smoke installs the EXE and ZIP into separate temporary directories and launches each installed sandbox against a loopback page. It also checks that the ZIP can update the EXE installation and that a modified runtime fails installation. The sibling SHA-256 file covers both downloads. Verify the appropriate entry with `Get-FileHash -Algorithm SHA256`. The packager creates an unsigned setup binary. A publisher that signs it must regenerate the checksum for the signed file.

## macOS on Apple Silicon and Intel

The Mac build uses the same pinned Chromium commit and common patches as Windows, followed by the patches in `patches/macos-series`. Use a dedicated APFS checkout with its dependencies synced to `CHROMIUM_REVISION`, Xcode 26b4 or newer and the matching macOS SDK. The build recompiles Chromium's prebuilt asset catalog from Browsr's patched `Assets.xcassets` before bundling it, so Finder and Dock use Browsr's layered icon. Install same-architecture Python 3.11 or newer with Tk and PyInstaller 6.x on the builder. The build embeds the importer before sealing the development app. Users need no Python installation. Use an Apple Silicon host for the arm64 build and an Intel host for x64. Each architecture requires its own native test run. [Chromium’s macOS build instructions](https://chromium.googlesource.com/chromium/src/+/main/docs/mac_build_instructions.md)

    bash tools/build_macos.sh /path/to/chromium/src /path/to/depot_tools arm64
    python3 -m tools.package_macos_download /path/to/chromium/src/out/Browsr-arm64/Browsr.app /path/to/downloads
    python3 -m tests.macos_download_smoke /path/to/downloads/Browsr-<version>-macos-arm64-development.dmg

The development DMG includes an Applications shortcut. The packager checks the actual executable, bundle ID, product name, Mach-O architecture and helper/library slices, verifies the app's signature, then mounts the new image and checks its contents. The install smoke copies the mounted app into a temporary Applications directory, unmounts the image, launches the copied executable and exercises Browsr workspaces and Meadow. The Windows UI captures establish the intended product behavior. macOS retains its traffic lights, system menus and keyboard conventions. Record native keyboard, sidebar, menu, Space, pin, split and restart results on both architectures before recording behavioral parity.

A public Mac download requires a Developer ID signed and notarized application with a stapled ticket. Supply that app and both `--signing-identity` and `--notary-profile` to explicitly sign the resulting DMG, submit the image to Apple's notary service and staple the ticket. The public path checks Gatekeeper for both the app and the final image. The development command performs no submission. [Apple notarization documentation](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)

## CI and publication

**Desktop candidate downloads** runs manually on a dedicated self-hosted builder for the chosen architecture. Set `BROWSR_CHROMIUM_SRC` and `BROWSR_DEPOT_TOOLS` on the runner. Install Git, Node with built-in WebSocket support and Python 3.11 or newer. Windows packaging uses 64-bit CPython with Tcl/Tk. Windows interaction checks need an interactive desktop. The workflow only accepts the main branch and uploads the candidate to that Actions run after its install tests. It does not create a GitHub Release. The hosted Mac packaging check separately tests signed Mach-O fixture transport through a real DMG.

The first public download needs a tested immutable artifact, its checksums, the matching Browsr source archive and the exact upstream Chromium revision. A release page should identify the supported systems, processor architectures, verified behavior, signing status and update procedure. Current updates use a newer installer or app bundle. Never include build logs, browser profiles, user captures or personal imports in public downloads.

# Desktop downloads

## Windows x64

Set `generate_about_credits = true` in the Windows build arguments before running GN. The installer includes the generated notices in `licenses/chromium-credits.html`. Packaging rejects Chromium's sample credits page. Check the installed `chrome://credits` page and the standalone notices after rebuilding.

The standalone **Install Browsr** executable carries the browser, its Arc importer and the per-user installer. Opening it prompts for confirmation and installs Browsr in the Windows Start menu. The ZIP contains the same runtime. Extract it and double-click **Install Browsr.cmd**. Both routes preserve the workspace selected by an existing Browsr shortcut. Windows retains the user's HTTP and HTTPS default choices.

To remove it, close Browsr and its importer, then open **Settings → Apps → Installed apps → Browsr → Uninstall**. The uninstaller checks each installed version's manifest before removing its files. Edited or unlisted files, profiles and imported workspaces stay on disk. Reinstalling Browsr can reuse them. Updates currently use a newer installer.

To create a candidate, build and install from the same committed source tree and keep its JSON receipt. The packager verifies each installed file against that receipt, embeds the source archive and compiles the small native Windows setup launcher using the system .NET Framework compiler. Use a new output directory. Nothing is uploaded by these commands.

    python -m tools.package_windows_download C:/path/to/install.json C:/path/to/downloads
    python -m tests.windows_download_smoke C:/path/to/downloads/Browsr-<version>-<id>-windows-x64.zip C:/path/to/scratch

The smoke installs the EXE and ZIP into separate temporary directories and launches each installed sandbox against a loopback page. It also checks that the ZIP can update the EXE installation and that a modified runtime fails installation. The sibling SHA-256 file covers both downloads. Verify the appropriate entry with `Get-FileHash -Algorithm SHA256`. The default command creates an unsigned development installer.

### Private Windows signing

Use a reviewed, clean checkout and a matching trusted local build receipt. Keep credentials and metadata outside the checkout. This command contacts Microsoft for signing and timestamping and consumes signing quota. It leaves the installed browser unchanged and does not publish files.

1. Follow the [Microsoft Artifact Signing quickstart](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart). Create a Public Trust profile after identity validation and grant the operator the Artifact Signing Certificate Profile Signer role scoped to that profile.
2. Use x64 Windows SDK SignTool, the x64 .NET 8 runtime and the [Microsoft signing client](https://learn.microsoft.com/en-us/azure/artifact-signing/how-to-signing-integrations). For a portable runtime set DOTNET_ROOT and DOTNET_ROOT_X64 to the directory containing dotnet.exe. Authenticate with the intended Azure identity.
3. Create metadata.json with Endpoint (the exact regional HTTPS service URL), CodeSigningAccountName and CertificateProfileName from the Azure resource. Use a new private output directory.

    python -m tools.windows_signing C:/private/install.json C:/private/signed C:/sdk/x64/signtool.exe C:/client/bin/x64/Azure.CodeSigning.Dlib.dll C:/private/metadata.json

The signer checks the source inventory, signs staged browser components and the uninstaller, then rebuilds the runtime manifest. It signs the EXE after embedding the ZIP and calculates the final hashes last. SignTool verifies trust and timestamps. Third-party files retain their original signatures. The ZIP and its CMD entry point do not provide an Authenticode publisher prompt. Prefer the signed EXE for downloads.

Before distribution, match the certificate subject to the approved publisher, check both hashes, run the download smoke above and repeat installation, launch, restart, update and uninstall on clean supported Windows systems using the exact signed bytes. Check SmartScreen separately on a downloaded copy. A valid signature does not guarantee reputation. Keep the previous installer for recovery.

### Clean Windows test

Use a fresh disposable x64 Windows VM with a standard local account named BrowsrCheck. Keep the developer profile, shared folders and credentials out of the guest. Mount the installer and test script on read-only media and compare the SHA-256 with the original build record. From that account run the following in Windows PowerShell, substituting the actual drive and hash.

    powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File D:\windows_clean_install.ps1 -Setup D:\setup.exe -Sha256 <64-hex-digits>

The test checks the default shortcut, a fresh profile, persistent default space across two launches, absence of imported pins and favorites, and removal of the installed app while preserving preferences. It leaves the profile in place. Restore the clean VM snapshot before testing another candidate. Record Windows edition, build, architecture, account type and package hash. A window title alone does not verify rendering. Inspect the new tab and run the separate loopback smoke.

## macOS on Apple Silicon and Intel

The Mac build uses the same pinned Chromium commit and common patches as Windows, followed by the patches in `patches/macos-series`. Use a dedicated APFS checkout with its dependencies synced to `CHROMIUM_REVISION`, Xcode 26b4 or newer and the matching macOS SDK. The build recompiles Chromium's prebuilt asset catalog from Browsr's patched `Assets.xcassets` before bundling it, so Finder and Dock use Browsr's layered icon. Install same-architecture Python 3.11 or newer with Tk and PyInstaller 6.x on the builder. The build embeds the importer before sealing the development app. Users need no Python installation. Use an Apple Silicon host for the arm64 build and an Intel host for x64. Each architecture requires its own native test run. [Chromium’s macOS build instructions](https://chromium.googlesource.com/chromium/src/+/main/docs/mac_build_instructions.md)

    bash tools/build_macos.sh /path/to/chromium/src /path/to/depot_tools arm64
    python3 -m tools.package_macos_download /path/to/chromium/src/out/Browsr-arm64/Browsr.app /path/to/downloads
    python3 -m tests.macos_download_smoke /path/to/downloads/Browsr-<version>-macos-arm64-development.dmg

The development DMG includes an Applications shortcut. The packager checks the actual executable, bundle ID, product name, Mach-O architecture and helper/library slices, verifies the app's signature, then mounts the new image and checks its contents. The install smoke copies the mounted app into a temporary Applications directory, unmounts the image, launches the copied executable and exercises Browsr workspaces and Meadow. The Windows UI captures establish the intended product behavior. macOS retains its traffic lights, system menus and keyboard conventions. Record native keyboard, sidebar, menu, Space, pin, split and restart results on both architectures before recording behavioral parity.

A public Mac download requires a Developer ID signed and notarized application with a stapled ticket. Supply that app and both `--signing-identity` and `--notary-profile` to explicitly sign the resulting DMG, submit the image to Apple's notary service and staple the ticket. The public path checks Gatekeeper for both the app and the final image. The development command performs no submission. [Apple notarization documentation](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)

## CI and publication

**Desktop candidate downloads** runs manually on a dedicated self-hosted builder for the chosen architecture. Set `BROWSR_CHROMIUM_SRC` and `BROWSR_DEPOT_TOOLS` on the runner. Install Git, Node with built-in WebSocket support and Python 3.11 or newer. The reviewed Windows runtime uses 64-bit CPython 3.14.11 with embedded Tcl/Tk 9 from the official Windows x64 distribution (ZIP SHA-256 3cc72b5a42e613a1927f9fcf8c595760164fb488ec86db37bda4d6c6f0e75d6e). Compare any new runtime inventory with tools/distribution/windows-runtime-paths.txt and review each change before updating that list. The list checks file names. Review nested archives and contents independently. Both platforms archive only the committed source and reject tracked edits. Windows interaction checks need an interactive desktop. The workflow accepts only the main branch. Upload is off by default. Enabling upload_downloads exposes the tested files to repository readers. Actions logs remain visible even without uploads, so use a dedicated builder without personal data. It does not create a GitHub Release. The hosted Mac packaging check separately tests signed Mach-O fixture transport through a real DMG.

The first public download needs a tested immutable artifact, its checksums, the matching Browsr source archive and the exact upstream Chromium revision. A release page should identify the supported systems, processor architectures, verified behavior, signing status and update procedure. Current updates use a newer installer or app bundle. Never include build logs, browser profiles, user captures or personal imports in public downloads.

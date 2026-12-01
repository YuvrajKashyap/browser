# Ardia new-tab artwork

Browsr includes the nine sets of painted hills and sun layers from Ardia revision `e16e5087f956622cdeb98b184ce17badae3617f1`, copyright 2026 Mantra Patel. The 27 original double-resolution PNG files are packaged in the Windows patch with their pixel data intact. The [file list](artwork.git-hashes) records the upstream Git blob IDs. [Original files](https://github.com/ardia-browser/ardia/tree/e16e5087f956622cdeb98b184ce17badae3617f1/apps/browser/assets) · [Artwork origin](https://github.com/ardia-browser/ardia/blob/e16e5087f956622cdeb98b184ce17badae3617f1/docs/brand/ardia/README.md)

Browsr adapts Ardia’s three-layer layout, rise distances, sun drift, timing and spring, and the nine profile-color choices to Chromium WebUI. The native Browsr preference stores the selected color. The chooser explicitly credits Ardia and keeps the user's uploaded wallpaper available. [New-tab layout](https://github.com/ardia-browser/ardia/blob/e16e5087f956622cdeb98b184ce17badae3617f1/apps/browser/src/components/ntp/NewTabPage.tsx) · [Personalize panel](https://github.com/ardia-browser/ardia/blob/e16e5087f956622cdeb98b184ce17badae3617f1/apps/browser/src/components/ntp/Personalize.tsx) · [Color choices](https://github.com/ardia-browser/ardia/blob/e16e5087f956622cdeb98b184ce17badae3617f1/apps/browser/src/components/ui/tokens.ts)

Ardia distributes its app under GPLv3 and its original source files under Apache-2.0. Browsr distributes the included artwork as part of its GPLv3 browser and retains the original source notice. The Ardia name identifies the artwork’s source. [Upstream notice](NOTICE) · [Apache license](LICENSE.Apache-2.0) · [GPLv3](../../LICENSE)

## Windows rendering

The backdrop uses Ardia desktop’s light and dark material colors and opacity, per-profile hue treatment, vertical display-P3 interpolation, and deterministic 128-pixel film-grain tile. Choosing one of the nine colors updates the background and painted layers together. The upstream grain opacity is 0.05 in light mode and 0.006 in dark mode. [Profile tint](https://github.com/ardia-browser/ardia/blob/e16e5087f956622cdeb98b184ce17badae3617f1/apps/browser/src/lib/windowTint.ts) · [Desktop material](https://github.com/ardia-browser/ardia/blob/e16e5087f956622cdeb98b184ce17badae3617f1/apps/desktop/src/shims/web/gl/material.ts) · [Grain](https://github.com/ardia-browser/ardia/blob/e16e5087f956622cdeb98b184ce17badae3617f1/apps/desktop/src/shims/web/gl/themeSwatch.ts)

Browsr uses Ardia’s desktop CSS PowerUp and halo rendering path. At speed 1, the blurred wash rises for 1.2 seconds and fades over 3.4 seconds. Reduced motion shows the settled frame immediately. The 100-pixel mark meets the search bar at the original 84.1-pixel crop and follows Ardia’s responsive bar width and vertical offset. [Intro and halo](https://github.com/ardia-browser/ardia/blob/e16e5087f956622cdeb98b184ce17badae3617f1/apps/desktop/src/shims/web/gl/fallbacks.tsx) · [Placement](https://github.com/ardia-browser/ardia/blob/e16e5087f956622cdeb98b184ce17badae3617f1/apps/browser/src/components/ntp/newTabLayout.ts)

Browsr keeps its own name, its Chromium search controls and profile-local uploaded wallpaper. The alternate new-tab page hands search directly to the browser address bar. One Personalize menu provides labeled color choices and opens the browser’s wallpaper settings. High-contrast mode uses system colors and hides decorative art.

## Interactive Meadow

The default new-tab scene uses Mantra Patel’s Meadow renderer from Ardia revision `e16e5087f956622cdeb98b184ce17badae3617f1`. Its WebGL shaders draw the sky, wind-blown grass, flowers, moon, stars and fireflies. Dragging the sun or moon moves through the cycle. Browsr draws its own controls above the painting. Browsr loads six offline resources on an isolated origin. Together they occupy 240,039 bytes before Chromium’s pack compression. [Scene source](https://github.com/ardia-browser/ardia/tree/e16e5087f956622cdeb98b184ce17badae3617f1/apps/site/src/scripts/meadow) · [Upstream build](https://github.com/ardia-browser/ardia/blob/e16e5087f956622cdeb98b184ce17badae3617f1/packages/shaders/scripts/meadow.mjs) · [Creator’s description](https://www.barreloflube.dev/ardia)

The blank-profile default follows the system’s light or dark appearance. Personalize can lock the Meadow to day or night, switch back to Ardia’s nine little painted hills, or choose a photo. Explicit artwork values 0–8 keep their original meanings, including Yellow (6). System, Day and Night use 9–11. An existing uploaded wallpaper stays selected until the user explicitly chooses Meadow or a palette. My wallpaper restores the cached photo instantly, and choosing a different photo through the native file picker activates it. Reduced-motion or unavailable WebGL displays a still poster. The renderer stops requesting frames when its document becomes hidden. High-contrast mode uses the browser’s system colors.

### Updating the artwork

1. Check out the pinned Ardia revision above. In the upstream workspace install its locked dependencies. From `packages/shaders` run `node scripts/meadow.mjs --check` to verify the checked-in outputs, or `node scripts/meadow.mjs` to rebuild them. Both upstream Windows onboarding and iOS package the same scene entry, `apps/site/src/scripts/meadowApp.ts`.
2. Extract the single inline script between `<script>` and `</script>` from `packages/shaders/ios/Meadow/index.html` as UTF-8, without extra leading/trailing bytes. Use it as the resource `meadow.js`. The original HTML SHA-256 is `506e5b2bb0f6fdc80b8f405501c1f8e37519a298cbdafae036b83e32d5c587a8`. The extracted script SHA-256 is `75fbc7c61da21f53d536d6edf8b97a04b6677491d01cf2c38aa313d7c6586c25`.
3. Copy the upstream day fallback `apps/site/src/assets/hero/morning-wide-1280.webp` byte-for-byte as `meadow-day.webp`. Its SHA-256 is `9bbe921dd83a7d3d3fd2b9a049c19bb6c8f07ddeb41e1be6ed5ec9cb68413eec`.
4. The upstream desktop poster set has dawn and morning variants. Browsr generated its night poster by rendering the original HTML with `#night`, a 1280×720 viewport, device scale factor 1, and reduced motion. Wait for `[data-meadow="ready"]`, capture the viewport and save the RGB result as WebP with Pillow quality 90, method 6. The shipped night image SHA-256 is `62535f0e975e89dd8699c82640d5cfc24308c162c458e6fcc934c0322087481c`. GPU and browser versions can affect regenerated pixels.
5. Update the resources and binary diff in `patches/windows-ardia-meadow.patch`, rerun the installed browser tests, and refresh these hashes. The original landscape and shaders retain the [upstream notice](NOTICE) and [Apache-2.0 license](LICENSE.Apache-2.0).

### Wind, grass brush and wet paint

On December 1, 2026, the Windows release `7eeeef4e8824a795` and the pinned original Ardia HTML both ran at 640 × 480, device scale 1, in the same headless Chromium executable with SwiftShader. The test moved the pointer across 13 points in the lower field, then into clear sky. No mouse button was pressed. It observed the wind-enabled grass draws and sampled the two textures the renderer uploaded to WebGL. [Reproducible test](../../tests/arc_meadow_brush_smoke.mjs)

| Observed signal | Installed Browsr | Original Ardia |
| --- | ---: | ---: |
| Grass shader wind clock across four draws with no input | 2.900 → 3.300 s | 2.546 → 2.883 s |
| Grass bend and paint displacement before input | Both zero | Both zero |
| Peak absolute grass bend during the sweep (84 × 30 texture) | 1.345 | 1.333 |
| Peak wet-paint displacement during the sweep (64 × 40 texture, normalized coordinates) | 0.0450 | 0.0450 |
| Grass bend after lifting the brush into the sky | 0.117 | 0.098 |
| Wet-paint displacement after lifting the brush | 0.0090 | 0.0088 |

The screenshot sequence shows the blades bending along the pointer path, a dark streak through the paint, and the grass recovering. With the pointer still outside the field, 57.5% of Browsr’s 480 × 140 foreground crop changed by at least eight RGB levels in one channel between idle captures. Ardia measured 55.0%. The shader clock and zero brush readings establish that the scene animated before any interaction. Each renderer advances on its own frame schedule, so individual frames and moving animals can differ.

The left column is Browsr and the right column is Ardia. The rows show the field before the sweep, during the stroke and after recovery began.

![Browsr and Ardia foreground grass before brushing, during the stroke, and after recovery](meadow-brush-comparison.webp)

#!/usr/bin/env bash
# Build a provisioned, dedicated Chromium checkout on Intel or Apple Silicon.
set -euo pipefail
repo="$(cd "$(dirname "$0")/.." && pwd)"
src="$(cd "${1:?pass Chromium src directory}" && pwd)"
depot="$(cd "${2:?pass depot_tools directory}" && pwd)"
cpu="${3:?pass arm64 or x64}"
[[ "$(uname -s)" == Darwin ]] || { echo "This build needs macOS" >&2; exit 1; }
case "$(uname -m):$cpu" in arm64:arm64|x86_64:x64) ;; *) echo "Use the matching native build machine" >&2; exit 1;; esac
export PATH="$depot:$PATH"
cd "$src"
[[ -f ../.gclient && "$(git rev-parse HEAD)" == "$(cat "$repo/CHROMIUM_REVISION")" ]] || {
  echo "Expected a provisioned Chromium checkout at Browsr's pinned revision" >&2; exit 1;
}
tmp="$(mktemp -d)"
asset_dir="$src/chrome/app/theme/chromium/mac"
restore_icon_sources() {
  for name in Assets.car app.icns; do
    if [[ -f "$tmp/$name.original" ]]; then
      cp -p "$tmp/$name.original" "$asset_dir/$name"
    fi
  done
}
cleanup() {
  status=$?
  restore_icon_sources || status=1
  rm -f "$tmp/index" "$tmp/changes.patch" \
    "$tmp/Assets.car.original" "$tmp/app.icns.original"
  rmdir "$tmp" || status=1
  exit "$status"
}
trap cleanup EXIT
# Build one expected tree. Later patches can change files introduced by earlier ones.
apply_expected() {
  export GIT_INDEX_FILE="$tmp/index"
  git read-tree HEAD
  for series in series macos-series; do
    while IFS= read -r patch || [[ -n "$patch" ]]; do
      [[ -n "$patch" && "$patch" != \#* ]] || continue
      git apply --cached --whitespace=nowarn "$repo/patches/$patch"
    done < "$repo/patches/$series"
  done
  git diff --cached --binary HEAD > "$tmp/changes.patch"
}
(apply_expected)
# An already patched tree may be reused; otherwise require a clean base.
if ! GIT_INDEX_FILE="$tmp/index" git diff --quiet --; then
  git diff --quiet HEAD -- || { echo "Chromium checkout differs from both expected source trees" >&2; exit 1; }
  git apply --check "$tmp/changes.patch"
  git apply --whitespace=nowarn "$tmp/changes.patch"
fi
GIT_INDEX_FILE="$tmp/index" git diff --quiet -- || { echo "Patched checkout mismatch" >&2; exit 1; }
unset GIT_INDEX_FILE
# Chromium checks in a precompiled asset catalog because actool is macOS-only.
# Rebuild it from the patched Browsr catalog before GN bundles Assets.car.
cp -p "$asset_dir/Assets.car" "$tmp/Assets.car.original"
cp -p "$asset_dir/app.icns" "$tmp/app.icns.original"
python3 "$src/tools/mac/icons/compile_car.py" \
  "$asset_dir/Assets.xcassets"
gclient runhooks
out="out/Browsr-$cpu"
gn gen "$out" --args="is_debug=false is_component_build=false target_cpu=\"$cpu\" symbol_level=0"
autoninja -C "$out" chrome
app="$src/$out/Browsr.app"
test -x "$app/Contents/MacOS/Browsr"
(cd "$repo" && python3 -m tools.install_macos_importer "$app" --arch "$cpu")
# Chromium and the helper already signed their nested components. Seal the
# changed development bundle while preserving its browser entitlements.
codesign --force --sign - --timestamp=none --preserve-metadata=identifier,entitlements,flags,runtime "$app"
codesign --verify --deep --strict "$app"

#!/usr/bin/env bash
# For a rehearsal: put Mozilla's own Firefox where the build leaves the finished Brizo, so that
# every step after the compile can be tried in minutes instead of hours.
#   stand-in.sh <macos-arm64|windows-x64> <official-dir> <dist-dir> <package-log>
# <official-dir> comes from fetch-official-binary.sh. The result is Mozilla's program with Brizo's
# file names and updater (build-updater.sh). It has Mozilla's name inside and must never be
# published; the rehearsal has no upload step for it. Works in bash 3.2.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ "$#" -eq 4 ] || { sed -n '4s/^#  *//p' "${BASH_SOURCE[0]}"; exit 2; }
PLATFORM="$1"; OFFICIAL="$2"; DIST="$3"; LOG="$4"
PY="$(command -v python3 || command -v python)"
brand() { "$PY" -B "$HERE/brand.py" get "$1" | tr -d '\r'; }
BINARY="$(brand BINARY_NAME)"
STAGED="$DIST/$(brand PACKAGE_DIR)"
mkdir -p "$STAGED"

# The files that every package of Brizo must have, and the file in which a build of Brizo says what it is
# and where it looks for updates.
# The build number has to be the one in the programs, which are Mozilla's here.
add_brizo() {
  local number
  number="$(sed -n 's/^BuildID=\([0-9]*\).*/\1/p' "$1/application.ini")"
  [ "${#number}" -eq 14 ] || { echo "::error::Mozilla's application.ini has no build number"; exit 1; }
  "$PY" -B "$HERE/own_files.py" copy "$1"
  sed "s/^BuildID=.*/BuildID=$number/" "$DIST/../build/application.ini" > "$1/application.ini"
}

case "$PLATFORM" in
  macos-arm64)
    app="$STAGED/$(brand MACOS_APP)"
    mount="$(mktemp -d)"
    hdiutil attach -nobrowse -readonly -mountpoint "$mount" "$OFFICIAL/firefox.dmg" >/dev/null
    ditto "$mount/Firefox.app" "$app"
    hdiutil detach "$mount" >/dev/null
    mv "$app/Contents/MacOS/firefox" "$app/Contents/MacOS/$BINARY"
    plutil -replace CFBundleExecutable -string "$BINARY" "$app/Contents/Info.plist"
    plutil -replace CFBundleIdentifier -string "$(brand MACOS_BUNDLE_ID)" "$app/Contents/Info.plist"
    # Apple's papers for Mozilla's signature. They do not fit the new one.
    rm -f "$app/Contents/CodeResources" "$app/Contents/embedded.provisionprofile"
    add_brizo "$app/Contents/Resources"
    rm -r "$app/Contents/MacOS/updater.app"
    ditto "$DIST/bin/updater.app" "$app/Contents/MacOS/updater.app"
    ;;
  windows-x64)
    # The installer is a self-extracting 7-Zip archive with the browser in core/.
    7z x -y -bso0 -bsp0 "-o$STAGED.tmp" "$OFFICIAL/firefox-setup.exe" "core/*"
    rmdir "$STAGED"
    mv "$STAGED.tmp/core" "$STAGED"
    rmdir "$STAGED.tmp"
    mv "$STAGED/firefox.exe" "$STAGED/$(brand WINDOWS_EXE)"
    add_brizo "$STAGED"
    cp "$DIST/bin/updater.exe" "$DIST/bin/update-settings.ini" "$STAGED/"
    zip="$(brand MACH_PACKAGE_WINDOWS)"
    (cd "$DIST" && 7z a -bso0 -bsp0 -mx=1 "$zip" "$(brand PACKAGE_DIR)")
    echo "Created package: $DIST/$zip" >> "$LOG"
    ;;
  *) echo "::error::no rehearsal for $PLATFORM"; exit 2 ;;
esac
echo "rehearsal: Mozilla's Firefox stands in for $(brand APP_NAME) in $STAGED"

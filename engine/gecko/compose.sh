#!/usr/bin/env bash
# Put a real, running Brizo together in a few minutes, without compiling anything.
#   compose.sh <linux-x64|macos-arm64|windows-x64> <source-dir> <official-dir> <out-dir>
# <source-dir>:   a Firefox source tree after `prepare-source.sh <source-dir> <platform>`
# <official-dir>: Mozilla's Firefox of the same version, from `fetch-official-binary.sh` for that platform
#
# Almost everything that Brizo changes is not compiled: pages, scripts, colours, pictures, texts and default
# settings. Firefox's own build system can make that part alone (--disable-compile-environment), and its own
# packager puts it together with the compiled programs of Mozilla's Firefox. The result shows in minutes what
# a full build shows after hours: whether the changed browser packages, starts, and looks right.
#
# It is for tests only and must never be published: the programs inside are Mozilla's. What is compiled stays
# Mozilla's as well, for example the name that websites see, the icon of the program on Windows, and the
# parts of patches/ that change C++ code. Start it with smoke_test.py --composed, or on Linux by hand.
# Runs on the system it is for (Windows: inside MozillaBuild). Works in bash 3.2, which macOS has.
set -euo pipefail
[ "$#" -eq 4 ] || { sed -n '3s/^#  *//p' "${BASH_SOURCE[0]}"; exit 2; }
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLATFORM="$1"; SRC="$(cd "$2" && pwd)"; OFFICIAL="$(cd "$3" && pwd)"
[ ! -e "$4" ] || { echo "::error::$4 already exists"; exit 1; }
mkdir -p "$4"; OUT="$(cd "$4" && pwd)"
LOG="$OUT/compose.log"
PY="$(command -v python3 || command -v python)"
brand() { "$PY" -B "$HERE/brand.py" get "$1" | tr -d '\r'; }
BINARY="$(brand BINARY_NAME)"; FOLDER="$(brand PACKAGE_DIR)"
logged() { "$@" >> "$LOG" 2>&1 || { tail -n 60 "$LOG"; echo "::error::failed: $*"; exit 1; }; }

# Mozilla's Firefox as it is on a user's computer.
case "$PLATFORM" in
  linux-x64) MOZILLA="$OFFICIAL" ;;
  macos-arm64)
    MOZILLA="$OUT/mozilla/Firefox.app/Contents"
    volume="$(mktemp -d)"
    hdiutil attach -nobrowse -readonly -mountpoint "$volume" "$OFFICIAL/firefox.dmg" >/dev/null
    ditto "$volume/Firefox.app" "$OUT/mozilla/Firefox.app"
    hdiutil detach "$volume" >/dev/null
    ;;
  windows-x64)
    MOZILLA="$OUT/mozilla/core"
    7z x -y -bso0 -bsp0 "-o$OUT/mozilla" "$OFFICIAL/firefox-setup.exe" "core/*"
    ;;
  *) echo "::error::unknown platform $PLATFORM"; exit 2 ;;
esac

# Its compiled programs go where the compiler would leave them, under the names of this browser.
add_programs() {
  local folder name
  case "$PLATFORM" in
    linux-x64)
      cp -a "$MOZILLA"/*.so "$MOZILLA"/*.so.sig "$MOZILLA/gfxtest" "$MOZILLA/pingsender" "$1/"
      for name in "" -bin; do cp -a "$MOZILLA/firefox$name" "$1/$BINARY$name"; done
      ;;
    macos-arm64)
      # All in one folder. The build sorts them, and makes the small apps for child processes itself.
      for folder in "$MOZILLA/MacOS" "$MOZILLA"/MacOS/*.app/Contents/MacOS "$MOZILLA/Library/LaunchServices"; do
        find "$folder" -maxdepth 1 -type f -exec cp -p {} "$1/" \;
      done
      # The build has put the other files of a framework there already, as links into the source.
      for folder in "$MOZILLA"/Frameworks/*.framework; do
        name="$(basename "$folder" .framework)"
        mkdir -p "$1/$name.framework"; cp -p "$folder/$name" "$1/$name.framework/"
      done
      mv "$1/firefox" "$1/$BINARY"
      MOZILLA="$MOZILLA/Resources"
      ;;
    windows-x64)
      cp "$MOZILLA"/*.exe "$MOZILLA"/*.dll "$1/"
      cp -R "$MOZILLA/installation_dir_layout" "$1/"
      mv "$1/firefox.exe" "$1/$(brand WINDOWS_EXE)"
      ;;
  esac
  cp "$MOZILLA/dependentlibs.list" "$1/"
  cp -R "$MOZILLA/gmp-clearkey" "$1/"
}

cd "$SRC"
# The options of a real build, without those that only make sense with a compiler. The one tool that Windows
# lacks is Firefox's own version of make: as in a real build, Firefox fetches it itself.
{ grep -v "ccache\|enable-bootstrap\|with-macos-sdk\|debug-symbols" mozconfig
  echo "ac_add_options --disable-compile-environment"
  if [ "$PLATFORM" = windows-x64 ]; then echo "ac_add_options --enable-bootstrap=mozmake"
  else echo "ac_add_options --disable-bootstrap"; fi; } > mozconfig.compose
export MOZCONFIG="$PWD/mozconfig.compose"
# Python packages from the internet are only needed to fetch that make.
[ "$PLATFORM" = windows-x64 ] || export MACH_BUILD_PYTHON_NATIVE_PACKAGE_SOURCE=none
OBJ="$(sed -n 's/^mk_add_options MOZ_OBJDIR=//p' mozconfig)"; OBJ="${OBJ//@TOPSRCDIR@/$SRC}"
logged ./mach --no-interactive configure
logged ./mach --no-interactive build pre-export
add_programs "$OBJ/dist/bin"
logged ./mach --no-interactive build
rm -rf "${OBJ:?}/dist/$FOLDER"
logged ./mach --no-interactive build -C browser/installer stage-package
cp -a "$OBJ/dist/$FOLDER" "$OUT/$FOLDER"

# Mozilla's program has Mozilla's name built in. It takes another one from a file (see its option -app),
# and looks for the parts of the browser next to that file.
cd "$OUT/$FOLDER"
RESOURCES=.; PROGRAM="$BINARY"
case "$PLATFORM" in
  linux-x64)
    cp "$MOZILLA"/*.so .  # without a compiler, Firefox's list leaves out the part for Wayland
    cat > "$BINARY" <<'START'
#!/bin/sh
here="$(dirname "$(readlink -f "$0")")"
XUL_APP_FILE="$here/browser/application.ini" exec "$0-bin" "$@"
START
    ;;
  macos-arm64)
    APP="$(brand MACOS_APP)/Contents"; RESOURCES="$APP/Resources"; PROGRAM="$APP/MacOS/$BINARY"
    # The names of the apps for child processes are built in as well.
    for helper in "$APP"/MacOS/*.app; do
      rm -r "$helper"; ditto "$OUT/mozilla/Firefox.app/Contents/MacOS/$(basename "$helper")" "$helper"
    done
    ;;
  windows-x64) PROGRAM="$(brand WINDOWS_EXE)" ;;
esac
rm -rf "$OUT/mozilla"
cp "$RESOURCES/application.ini" "$RESOURCES/browser/"
"$PY" -B "$HERE/own_files.py" check "$RESOURCES"
# Mozilla's signature does not fit the new content.
if [ "$PLATFORM" = macos-arm64 ]; then logged codesign --force --deep --sign - "$(brand MACOS_APP)"; fi
echo "$PWD/$PROGRAM: $(brand APP_NAME) $(brand BRAND_VERSION), for tests only"

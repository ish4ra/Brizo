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

# Mozilla's compiled programs, under the names that the package list of this browser asks for.
add_programs() {
  local from
  case "$PLATFORM" in
    linux-x64)
      from="$OFFICIAL"
      cp -a "$from"/*.so "$from"/*.so.sig "$from/dependentlibs.list" "$from/gfxtest" "$from/pingsender" "$from/gmp-clearkey" "$1/"
      for ending in "" -bin; do cp -a "$from/firefox$ending" "$1/$BINARY$ending"; done
      ;;
    macos-arm64)
      from="$(mktemp -d)"
      hdiutil attach -nobrowse -readonly -mountpoint "$from" "$OFFICIAL/firefox.dmg" >/dev/null
      # The build keeps all of this in one folder, and sorts it into the folders of the app at the end.
      for part in MacOS Frameworks Library/LaunchServices; do ditto "$from/Firefox.app/Contents/$part" "$1"; done
      for part in dependentlibs.list gmp-clearkey; do ditto "$from/Firefox.app/Contents/Resources/$part" "$1/$part"; done
      hdiutil detach "$from" >/dev/null
      mv "$1/firefox" "$1/$BINARY"
      ;;
    windows-x64)
      from="$OUT/setup"
      7z x -y -bso0 -bsp0 "-o$from" "$OFFICIAL/firefox-setup.exe" "core/*"
      cp "$from"/core/*.exe "$from"/core/*.dll "$from/core/dependentlibs.list" "$1/"
      cp -R "$from/core/gmp-clearkey" "$from/core/installation_dir_layout" "$1/"
      mv "$1/firefox.exe" "$1/$(brand WINDOWS_EXE)"
      rm -r "$from"
      ;;
  esac
}

cd "$SRC"
# The options of a real build, without those that only make sense with a compiler.
{ grep -v "ccache\|enable-bootstrap\|with-macos-sdk" mozconfig
  echo "ac_add_options --disable-compile-environment"
  echo "ac_add_options --disable-bootstrap"; } > mozconfig.compose
export MOZCONFIG="$PWD/mozconfig.compose" MACH_BUILD_PYTHON_NATIVE_PACKAGE_SOURCE=none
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
    cp "$OFFICIAL"/*.so .  # without a compiler, Firefox's list leaves out the part for Wayland
    cat > "$BINARY" <<'START'
#!/bin/sh
here="$(dirname "$(readlink -f "$0")")"
XUL_APP_FILE="$here/browser/application.ini" exec "$0-bin" "$@"
START
    ;;
  macos-arm64) PROGRAM="$(brand MACOS_APP)/Contents/MacOS/$BINARY"; RESOURCES="$(brand MACOS_APP)/Contents/Resources" ;;
  windows-x64) PROGRAM="$(brand WINDOWS_EXE)" ;;
esac
cp "$RESOURCES/application.ini" "$RESOURCES/browser/"
"$PY" -B "$HERE/own_files.py" check "$RESOURCES"
# Mozilla's signature does not fit the new content.
if [ "$PLATFORM" = macos-arm64 ]; then logged codesign --force --deep --sign - "$(brand MACOS_APP)"; fi
echo "$PWD/$PROGRAM: $(brand APP_NAME) $(brand BRAND_VERSION), for tests only"

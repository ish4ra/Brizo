#!/usr/bin/env bash
# Put a real, running Brizo together in a few minutes, without compiling anything.
#   compose.sh <source-dir> <official-dir> <out-dir>
# <source-dir>:   a Firefox source tree after `prepare-source.sh <source-dir> linux-x64`
# <official-dir>: Mozilla's Firefox of the same version, from `fetch-official-binary.sh linux-x64`
#
# Almost everything that Brizo changes is not compiled: pages, scripts, colours, pictures, texts and default
# settings. Firefox's own build system can make that part alone (--disable-compile-environment), and its own
# packager puts it together with the compiled programs of Mozilla's Firefox. The result shows in minutes what
# a full build shows after hours: whether the changed browser packages, starts, and looks right.
#
# It is for tests only and must never be published: the programs inside are Mozilla's. What is compiled stays
# Mozilla's as well, for example the name that websites see, the icon in the taskbar, and the parts of
# patches/ that change C++ code. Linux only.
set -euo pipefail
[ "$#" -eq 3 ] || { sed -n '3s/^#  *//p' "${BASH_SOURCE[0]}"; exit 2; }
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$(cd "$1" && pwd)"; OFFICIAL="$(cd "$2" && pwd)"
[ ! -e "$3" ] || { echo "::error::$3 already exists"; exit 1; }
mkdir -p "$3"; OUT="$(cd "$3" && pwd)"
LOG="$OUT/compose.log"
brand() { python3 -B "$HERE/brand.py" get "$1"; }
BINARY="$(brand BINARY_NAME)"; FOLDER="$(brand PACKAGE_DIR)"
logged() { "$@" >> "$LOG" 2>&1 || { tail -n 60 "$LOG"; echo "::error::failed: $*"; exit 1; }; }

cd "$SRC"
# The options of a real build, without the two that only make sense with a compiler.
{ grep -v "ccache\|enable-bootstrap" mozconfig
  echo "ac_add_options --disable-compile-environment"
  echo "ac_add_options --disable-bootstrap"; } > mozconfig.compose
export MOZCONFIG="$PWD/mozconfig.compose" MACH_BUILD_PYTHON_NATIVE_PACKAGE_SOURCE=none
OBJ="$(sed -n 's/^mk_add_options MOZ_OBJDIR=//p' mozconfig)"; OBJ="${OBJ//@TOPSRCDIR@/$SRC}"
logged ./mach --no-interactive configure
logged ./mach --no-interactive build

# The compiled part, under the names that the package list of this browser asks for.
cd "$OFFICIAL"
cp -a ./*.so ./*.so.sig dependentlibs.list gfxtest pingsender gmp-clearkey "$OBJ/dist/bin/"
for ending in "" -bin; do cp -a "firefox$ending" "$OBJ/dist/bin/$BINARY$ending"; done
rm -rf "${OBJ:?}/dist/$FOLDER"
logged make -C "$OBJ/browser/installer" stage-package
cp -a "$OBJ/dist/$FOLDER" "$OUT/$FOLDER"

# Mozilla's program has Mozilla's name built in. It takes another one from a file (see its option -app).
cd "$OUT/$FOLDER"
cp "$OFFICIAL"/*.so .  # without a compiler, Firefox's list leaves out the part for Wayland
cp application.ini browser/
cat > "$BINARY" <<'START'
#!/bin/sh
here="$(dirname "$(readlink -f "$0")")"
XUL_APP_FILE="$here/browser/application.ini" exec "$0-bin" "$@"
START
python3 -B "$HERE/own_files.py" check .
echo "$PWD/$BINARY: $(brand APP_NAME) $(brand BRAND_VERSION), for tests only"

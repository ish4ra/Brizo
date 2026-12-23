#!/usr/bin/env bash
# For a rehearsal: compile the updater of a channel build, and nothing else. It takes minutes, not
# hours. It is the real program with Brizo's key, channel and version in it.
#   build-updater.sh <source-dir>
# The source has to be prepared for a channel and configured, exactly as for a real build.
# stand-in.sh then puts the program into Mozilla's Firefox. Works in bash 3.2.
set -euo pipefail
cd "${1:?usage: build-updater.sh <source-dir>}"
export MOZCONFIG="$PWD/mozconfig"
UPDATER=toolkit/mozapps/update/updater
build() { ./mach --no-interactive build "$@"; }
build pre-export export         # headers, and the settings that the updater reads
build -C . "$UPDATER/target"    # the program, after everything that it needs
build -C "$UPDATER" libs        # on a Mac: the small app around it

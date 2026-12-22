#!/usr/bin/env bash
# Turn an unpacked, verified Firefox source tree into Brizo: patches, branding, default settings
# and mozconfig. Every platform workflow runs this after unpacking and before configure.
#   prepare-source.sh <source-dir> <linux-x64|macos-arm64|windows-x64>
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="${1:?usage: prepare-source.sh <source-dir> <platform>}"
PLATFORM="${2:?usage: prepare-source.sh <source-dir> <platform>}"
"$HERE/apply-patches.sh" "$SRC"
"$(command -v python3 || command -v python)" -B "$HERE/apply-branding.py" "$SRC" "$PLATFORM"

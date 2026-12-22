#!/usr/bin/env bash
# Download, VERIFY and unpack the official Firefox source from archive.mozilla.org.
#   fetch-source.sh <dest-dir>
# The version and its SHA-256 come from engine/gecko/VERSION. Two independent checks must pass:
#   1. Mozilla release KEY -> GPG signature on SHA256SUMS -> hash of the tarball;
#   2. the hash pinned in VERSION -> hash of the tarball.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="${1:?usage: fetch-source.sh <dest-dir>}"
PY="$(command -v python3 || command -v python)"
# Python on Windows ends lines with \r\n.
V="$("$PY" -B "$HERE/brand.py" get FIREFOX_VERSION | tr -d '\r')"
PINNED="$("$PY" -B "$HERE/brand.py" get FIREFOX_SOURCE_SHA256 | tr -d '\r')"
BASE="https://archive.mozilla.org/pub/firefox/releases/${V}"
TAR="firefox-${V}.source.tar.xz"
# The folder is called "firefox" for every version. The compiler cache compares full file names, so
# a folder with the version in its name would make every Firefox update compile from zero.
SRC="$DEST/firefox"
if [ -e "$SRC" ]; then echo "::error::$SRC exists already; unpack into a new folder"; exit 1; fi
mkdir -p "$DEST/dl"; cd "$DEST/dl"
curl -fsSL --retry 4 -o KEY "$BASE/KEY"
curl -fsSL --retry 4 -o SHA256SUMS "$BASE/SHA256SUMS"
curl -fsSL --retry 4 -o SHA256SUMS.asc "$BASE/SHA256SUMS.asc"
GNUPGHOME="$(mktemp -d)"; export GNUPGHOME
gpg --batch --quiet --import KEY
gpg --batch --verify SHA256SUMS.asc SHA256SUMS
echo "GPG signature on SHA256SUMS: OK"
SIGNED="$(awk -v name="source/${TAR}" '$2 == name {print $1}' SHA256SUMS)"
if [ -z "$SIGNED" ] || [ "$SIGNED" != "$PINNED" ]; then
  echo "::error::engine/gecko/VERSION pins $PINNED for $TAR, but Mozilla's signed list says ${SIGNED:-nothing}"; exit 1
fi
curl -fsSL --retry 4 -o "$TAR" "$BASE/source/$TAR"
ACTUAL="$("$PY" -c 'import hashlib,sys;h=hashlib.sha256();f=open(sys.argv[1],"rb");[h.update(c) for c in iter(lambda:f.read(1<<20),b"")];print(h.hexdigest())' "$TAR" | tr -d '\r')"
if [ "$ACTUAL" != "$SIGNED" ]; then
  echo "::error::SHA-256 mismatch for $TAR: expected $SIGNED, got $ACTUAL"; exit 1
fi
echo "SHA-256 matches Mozilla's signed list and engine/gecko/VERSION: OK"
echo "source_sha256=$ACTUAL" | tee -a "${GITHUB_OUTPUT:-/dev/null}"
echo "tarball_bytes=$("$PY" -c 'import os,sys;print(os.path.getsize(sys.argv[1]))' "$TAR")" | tee -a "${GITHUB_OUTPUT:-/dev/null}"
mkdir "$SRC"
tar -xf "$TAR" -C "$SRC" --strip-components=1
rm -f "$TAR"
echo "srcdir=$SRC" | tee -a "${GITHUB_OUTPUT:-/dev/null}"
echo "unpacked_gib=$("$PY" -c 'import os,sys;print(round(sum(os.path.getsize(os.path.join(r,f)) for r,_,fs in os.walk(sys.argv[1]) for f in fs if not os.path.islink(os.path.join(r,f)))/2**30,2))' "$SRC")" | tee -a "${GITHUB_OUTPUT:-/dev/null}"

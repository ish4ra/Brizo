#!/usr/bin/env bash
# Download and VERIFY Mozilla's official Firefox, as a comparison or as a stand-in in a rehearsal.
# Never part of Brizo and never published.
#   fetch-official-binary.sh <version> <dest-dir> [linux-x64|macos-arm64|windows-x64]
# Linux: unpacks to <dest-dir>/firefox. macOS: leaves <dest-dir>/firefox.dmg.
# Windows: leaves <dest-dir>/firefox-setup.exe.
# Verification chain: Mozilla release KEY -> GPG signature on SHA256SUMS -> file hash.
set -euo pipefail
V="${1:?usage: fetch-official-binary.sh <version> <dest-dir> [platform]}"
DEST="${2:?usage: fetch-official-binary.sh <version> <dest-dir> [platform]}"
case "${3:-linux-x64}" in
  linux-x64) REL="linux-x86_64/en-US/firefox-${V}.tar.xz"; FILE=firefox.tar.xz ;;
  macos-arm64) REL="mac/en-US/Firefox ${V}.dmg"; FILE=firefox.dmg ;;
  windows-x64) REL="win64/en-US/Firefox Setup ${V}.exe"; FILE=firefox-setup.exe ;;
  *) echo "::error::unknown platform $3"; exit 2 ;;
esac
BASE="https://archive.mozilla.org/pub/firefox/releases/${V}"
PY="$(command -v python3 || command -v python)"
mkdir -p "$DEST/dl"; cd "$DEST/dl"
curl -fsSL --retry 4 -o KEY "$BASE/KEY"
curl -fsSL --retry 4 -o SHA256SUMS "$BASE/SHA256SUMS"
curl -fsSL --retry 4 -o SHA256SUMS.asc "$BASE/SHA256SUMS.asc"
GNUPGHOME="$(mktemp -d)"; export GNUPGHOME
gpg --batch --quiet --import KEY; gpg --batch --verify SHA256SUMS.asc SHA256SUMS
curl -fsSL --retry 4 -o "$FILE" "$BASE/${REL// /%20}"
# A line of SHA256SUMS is the hash, two spaces, and the name; the name can contain spaces.
EXPECTED="$(awk -v name="$REL" 'substr($0, 67) == name {print $1}' SHA256SUMS)"
ACTUAL="$("$PY" -c 'import hashlib,sys;h=hashlib.sha256();f=open(sys.argv[1],"rb");[h.update(c) for c in iter(lambda:f.read(1<<20),b"")];print(h.hexdigest())' "$FILE" | tr -d '\r')"
if [ -z "$EXPECTED" ] || [ "$EXPECTED" != "$ACTUAL" ]; then
  echo "::error::SHA-256 mismatch for $REL: expected ${EXPECTED:-nothing}, got $ACTUAL"; exit 1
fi
echo "official binary verified: $REL $ACTUAL"
case "$FILE" in
  *.tar.xz) tar -xf "$FILE" -C "$DEST"; rm -f "$FILE" ;;
  *) mv "$FILE" "$DEST/$FILE" ;;
esac

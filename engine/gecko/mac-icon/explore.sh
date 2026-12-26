#!/usr/bin/env bash
# What does macOS show in the Dock after an update in place? Uses the published Betas and their real updater.
#   explore.sh <work folder>
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; W="$1"; mkdir -p "$W/out" "$W/keep"; cd "$W"; W="$PWD"
sw_vers
R=https://github.com/ish4ra/Brizo/releases/download
for f in v0.1.0-beta.1/brizo-0.1.0-beta.1-gecko161.0.1-macos-arm64.dmg v0.1.0-beta.2/brizo-0.1.0-beta.2-gecko161.0.1-macos-arm64.mar; do
  curl -sSfL -O "$R/$f" & done; wait
for t in probe nudge; do clang -fobjc-arc -framework Cocoa -o $t "$HERE/$t.m" || exit 1; done
clang -fobjc-arc -framework Cocoa -dynamiclib -o inside.dylib "$HERE/inside.m" || exit 1
APP=/Applications/Brizo.app; CACHE="$(getconf DARWIN_USER_CACHE_DIR)"
picture() {
  screencapture -x "out/$1.png"; sips -c 170 1024 --cropOffset 600 0 "out/$1.png" >/dev/null 2>&1
  ./probe "$APP" "out/$1-file.png"; sips -Z 96 "out/$1-file.png" >/dev/null; echo "picture $1"
}
end() { osascript -e 'quit app "Brizo"' >/dev/null 2>&1; sleep 1; pkill -x brizo; sleep 2; }
dock() { killall Dock; sleep 5; }
pin() { defaults write com.apple.dock persistent-apps -array "$@"; }
TILE="<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>$APP</string><key>_CFURLStringType</key><integer>0</integer></dict></dict></dict>"
pin "$TILE"; defaults write com.apple.dock persistent-others -array; defaults write com.apple.dock show-recents -bool false
defaults write com.apple.dock tilesize -int 100

mkdir m; hdiutil attach -nobrowse -readonly -mountpoint m brizo-0.1.0-beta.1*.dmg >/dev/null; ditto m/Brizo.app "$APP"; hdiutil detach m >/dev/null
xattr -dr com.apple.quarantine "$APP"; dock; picture 01-beta1
mkdir -p patch/0; cp brizo-0.1.0-beta.2*.mar patch/0/update.mar; echo pending > patch/0/update.status
U="$APP/Contents/MacOS/updater.app/Contents/MacOS/org.mozilla.updater"; P="$W/patch/0"
"$U" 3 "$P" "$APP" "$P/Updated.app" first -1; cat patch/0/update.status
"$U" 3 "$P" "$APP" "$P/Updated.app" first 0/replace; cat patch/0/update.status
ditto "$APP" keep/Brizo.app; xattr -l "$APP"; sleep 3; picture 02-beta2

echo "--- what the Dock keeps"
defaults read com.apple.dock persistent-apps | cut -c1-200
find "$CACHE" "$(getconf DARWIN_USER_TEMP_DIR)" ~/Library/Caches \( -iname '*dock*' -o -iname '*icon*' \) -maxdepth 3 -ls 2>/dev/null
for f in "$CACHE"/com.apple.dock.iconcache*; do [ -f "$f" ] || continue; file "$f"; strings -n 5 "$f" | grep -i -n "brizo\|finder\|16126" | cut -c1-300 | head -20; done
lsof -p "$(pgrep -x Dock)" 2>/dev/null | grep -i "cache\|icon" | awk '{print $NF}' | sort -u | head

echo "--- ways to tell macOS, while Brizo is closed"
for how in note register noicon; do ./nudge $how "$APP"; sleep 3; picture "03-$how"; done
codesign --verify --deep --strict --verbose=1 "$APP" 2>&1 | tail -1; dock; picture 04-after-all-killall

echo "--- inside the running app"
codesign -d --entitlements - --xml "$APP" 2>/dev/null > e.plist; plutil -convert xml1 e.plist
codesign --force --deep --sign - "$APP" 2>&1 | tail -1
rm -f in.*; open --env "INSIDE=$W/in" --env "DYLD_INSERT_LIBRARIES=$W/inside.dylib" "$APP"; sleep 8
tell() { echo "$1" > in.cmd; sleep 2; }
tell info; picture 05-running; tell file; picture 06-from-file; tell info; tell resource; picture 07-from-resource
tell nil; picture 08-nil; tell file; picture 09-from-file-again; cat in.log; end; picture 10-closed

echo "--- a new Dock tile, then the Dock's store"
pin; dock; pin "$TILE"; dock; picture 11-pinned-again
defaults write -g AppleInterfaceStyle Dark; defaults write -g AppleIconAppearanceTheme RegularDark; dock; picture 12-dark
defaults delete -g AppleInterfaceStyle; defaults delete -g AppleIconAppearanceTheme; dock; picture 13-light-again
mkdir -p store; mv "$CACHE"/com.apple.dock.iconcache* store/; ls -l store; dock; picture 14-without-store
echo "--- never saw beta.1: another name"
APP="/Applications/Brizo New.app"; ditto keep/Brizo.app "$APP"; pin; dock; open "$APP"; sleep 9; picture 15-new-place-running; end
for f in out/*.png; do echo "BEGIN-PNG $(basename "$f")"; base64 -i "$f" -b 200; echo "END-PNG"; done

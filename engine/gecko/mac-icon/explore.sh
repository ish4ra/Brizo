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
xattr -dr com.apple.quarantine "$APP"; ditto "$APP" keep/1.app
mkdir -p patch/0 keep/2.app; cp brizo-0.1.0-beta.2*.mar patch/0/update.mar; echo pending > patch/0/update.status
U="$APP/Contents/MacOS/updater.app/Contents/MacOS/org.mozilla.updater"; P="$W/patch/0"
"$U" 3 "$P" "$APP" "$P/Updated.app" first -1; "$U" 3 "$P" "$APP" "$P/Updated.app" first 0/replace; cat patch/0/update.status
rmdir keep/2.app; ditto "$APP" keep/2.app
put() { rm -rf new.app; ditto "keep/$1.app" new.app; mv "$APP" old.app; mv new.app "$APP"; rm -rf old.app; }
LSR=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
D=/System/Library/CoreServices/Dock.app/Contents/MacOS/Dock
strings -a $D | grep -i "iconcache\|icon.*cache\|iconchang\|updateicon\|refresh.*icon\|LaunchServices\.\|applicationRegistered" | sort -u | head -40

echo "--- the moment to set the image in the running app"
codesign --force --deep --sign - keep/2.app 2>&1 | tail -1; put 2; pin "$TILE"; dock
for at in NSApplicationDidFinishLaunching NSApplicationDidFinishLaunching+display NSApplicationDidBecomeActive NSWindowDidBecomeMain; do
  echo "$at"; rm -f in.*; open --env "INSIDE=$W/in" --env "INSIDE_AT=$at" --env "DYLD_INSERT_LIBRARIES=$W/inside.dylib" "$APP"; sleep 8
  picture "1-${at#NS}"; cat in.log; end
done

echo "--- ways to a fresh tile, each after the same old picture"
for how in moved unregister guid tile store; do
  put 1; pin; dock; pin "$TILE"; dock; put 2; sleep 2; picture "2-$how-a-before"
  case $how in
    moved) mv "$APP" away.app; sleep 4; mv away.app "$APP";;
    unregister) $LSR -u "$APP"; sleep 3; $LSR -f "$APP";;
    store) rm -f "$CACHE"/com.apple.dock.iconcache*; killall Dock;;
    *) ./nudge $how "$APP";;
  esac
  sleep 6; picture "2-$how-b-after"; defaults read com.apple.dock persistent-apps | grep "GUID\|URLString\""
done
for f in out/*.png; do case "$f" in *-file.png) continue;; esac; echo "BEGIN-PNG $(basename "$f")"; base64 -i "$f" -b 200; echo "END-PNG"; done

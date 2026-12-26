#!/usr/bin/env bash
# What does macOS show in the Dock after an update in place? Uses the published Betas and their real updater.
#   explore.sh <work folder>
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; W="$1"; mkdir -p "$W/out" "$W/keep"; cd "$W"; W="$PWD"
sw_vers
R=https://github.com/ish4ra/Brizo/releases/download
for f in v0.1.0-beta.1/brizo-0.1.0-beta.1-gecko161.0.1-macos-arm64.dmg v0.1.0-beta.2/brizo-0.1.0-beta.2-gecko161.0.1-macos-arm64.mar; do
  curl -sSfL -O "$R/$f" & done; wait
clang -fobjc-arc -framework Cocoa -o probe "$HERE/probe.m" || exit 1
curl -sSfL -O https://raw.githubusercontent.com/mozilla-firefox/firefox/FIREFOX_161_0_1_RELEASE/widget/cocoa/nsMacDockSupport.mm
python3 "$HERE/patched.py" patched.mm "$HERE"/../patches/0009-*.patch nsMacDockSupport.mm || exit 1
clang -std=c++20 -Wall -fno-objc-arc -I. -framework Cocoa -dynamiclib -o inside.dylib "$HERE/inside.mm" || exit 1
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
codesign --force --deep --sign - keep/2.app 2>&1 | tail -1
run() { rm -f in.log; open --env "INSIDE=$W/in.log" --env "DYLD_INSERT_LIBRARIES=$W/inside.dylib" --env MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1 "$APP" --args --marionette --remote-allow-system-access; }
others() { defaults export com.apple.dock - | python3 -c "
import plistlib,sys
d=plistlib.load(sys.stdin.buffer)
for l in ('persistent-apps','recent-apps'):
  for t in d.get(l,[]): t.pop('GUID',None)
print(plistlib.dumps(d).decode())"; }
story() {
  picture "$1-1-old-box"; others > before; echo "Dock $(pgrep -x Dock)"
  run; sleep 4; picture "$1-2-running"; sleep 8; echo "Dock $(pgrep -x Dock)"; picture "$1-3-running-new-dock"; others > after; diff before after
  python3 -B "$HERE/progress.py" 50 100; sleep 1; picture "$1-4-download"; python3 -B "$HERE/progress.py" 0 0; sleep 1; picture "$1-5-after-download"
  cat in.log; end; picture "$1-6-closed"; defaults read io.github.ish4ra.brizo BrizoIconInDock
  run; sleep 11; echo "Dock $(pgrep -x Dock)"; picture "$1-7-second-start"; end; picture "$1-8-closed"
}
put 1; pin; dock; pin "$TILE"; dock; put 2; sleep 2; story pinned
echo "--- not pinned, only among the recent apps"
defaults delete io.github.ish4ra.brizo BrizoIconInDock
put 1; pin; defaults delete com.apple.dock recent-apps; defaults write com.apple.dock show-recents -bool true; dock; open "$APP"; sleep 7; end; put 2; sleep 1; story recent
rm -rf "$APP"; ditto keep/2.app keep/3.app; P3=keep/3.app/Contents/Info.plist
plutil -replace LSEnvironment -json "{\"INSIDE\":\"$W/check.log\",\"DYLD_INSERT_LIBRARIES\":\"$W/inside.dylib\"}" $P3; codesign --force --deep --sign - keep/3.app 2>&1 | tail -1
defaults delete io.github.ish4ra.brizo BrizoIconInDock
python3 -B "$HERE/../dock_check.py" keep/1.app keep/2.app checked-2; echo "dock_check with 0.1.0-beta.2: $? (must be 1)"
defaults delete io.github.ish4ra.brizo BrizoIconInDock; rm -rf "$APP"
python3 -B "$HERE/../dock_check.py" keep/1.app keep/3.app checked-3; echo "dock_check with the new code: $? (must be 0)"
for n in 2 3; do for f in checked-$n/*.png; do sips -c 170 1024 --cropOffset 600 0 "$f" --out "out/check$n-$(basename "$f")" >/dev/null 2>&1; done; done
for f in out/*.png; do case "$f" in *-file.png) continue;; esac; echo "BEGIN-PNG $(basename "$f")"; base64 -i "$f" -b 200; echo "END-PNG"; done

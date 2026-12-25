#!/usr/bin/env bash
# run.sh <icns> <out>: build the test apps, put them in the Dock and take pictures.
set -uo pipefail
ICNS="$1"; OUT="$2"; SRC="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$OUT"
CC="clang -fobjc-arc -framework Cocoa -mmacosx-version-min=11.0"
sw_vers | tee "$OUT/system.txt"; xcrun --show-sdk-version | tee -a "$OUT/system.txt"
$CC -o "$OUT/probe" "$SRC/probe.m" || exit 1
app() {  # app <Name> <mode>
  local dir="/Applications/$1.app"
  mkdir -p "$dir/Contents/MacOS" "$dir/Contents/Resources"
  cp "$ICNS" "$dir/Contents/Resources/boat.icns"
  $CC -o "$dir/Contents/MacOS/$1" "$SRC/app.m" || exit 1
  local extra=""
  if [ "$2" = plugin ]; then
    mkdir -p "$dir/Contents/PlugIns/Boat.docktileplugin/Contents/MacOS"
    $CC -bundle -o "$dir/Contents/PlugIns/Boat.docktileplugin/Contents/MacOS/Boat" "$SRC/tile.m" || exit 1
    cat > "$dir/Contents/PlugIns/Boat.docktileplugin/Contents/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>test.boat.$1.tile</string><key>CFBundleExecutable</key><string>Boat</string><key>CFBundlePackageType</key><string>BNDL</string>
<key>CFBundleVersion</key><string>1</string><key>NSPrincipalClass</key><string>BoatTile</string></dict></plist>
P
    extra="<key>NSDockTilePlugIn</key><string>Boat.docktileplugin</string>"
  fi
  cat > "$dir/Contents/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>test.boat.$1</string><key>CFBundleExecutable</key><string>$1</string><key>CFBundleName</key><string>$1</string>
<key>CFBundlePackageType</key><string>APPL</string><key>CFBundleVersion</key><string>1</string><key>CFBundleShortVersionString</key><string>1</string>
<key>CFBundleIconFile</key><string>boat.icns</string><key>LSMinimumSystemVersion</key><string>11.0</string><key>NSHighResolutionCapable</key><true/>
<key>BoatMode</key><string>$2</string>$extra</dict></plist>
P
  if [ "$2" = plugin ]; then codesign --force --sign - --options runtime "$dir/Contents/PlugIns/Boat.docktileplugin"; fi
  codesign --force --sign - --options runtime "$dir"
  codesign --verify --deep --strict --verbose=2 "$dir" 2>&1 | tail -2 | sed "s/^/$1: /" | tee -a "$OUT/signatures.txt"
}
csrutil status | tee -a "$OUT/system.txt"; spctl --status 2>&1 | tee -a "$OUT/system.txt"
strings -a /System/Library/CoreServices/Dock.app/Contents/MacOS/Dock | grep -i "anchor \|trusted for binding\|extra for" | sort -u | head -20 | tee "$OUT/dock-strings.txt"
app Plain plain; app IconImage image; app Myself self; app Plugin plugin
defaults write com.apple.dock persistent-apps -array
for n in Plain IconImage Myself Plugin; do
  defaults write com.apple.dock persistent-apps -array-add "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>/Applications/$n.app</string><key>_CFURLStringType</key><integer>0</integer></dict></dict></dict>"
done
defaults write com.apple.dock persistent-others -array
defaults write com.apple.dock show-recents -bool false
defaults write com.apple.dock tilesize -int 112
picture() { screencapture -x "$OUT/$1.png"; echo "screencapture $1: $?"; }
killall Dock; sleep 5; picture 1-closed
for n in Plain IconImage Myself; do open "/Applications/$n.app"; sleep 2; done
sleep 3; picture 2-running
osascript -e 'tell application "System Events"' -e 'key down command' -e 'key code 48' -e 'end tell' 2>&1 | head -3; sleep 1; picture 3-switcher
osascript -e 'tell application "System Events" to key up command' 2>&1 | head -3
cat /tmp/self.txt; ls -la@ /Applications/Myself.app
codesign --verify --deep --strict --verbose=1 /Applications/Myself.app 2>&1 | sed 's/^/Myself, strict: /'
codesign --verify --deep --verbose=1 /Applications/Myself.app 2>&1 | sed 's/^/Myself, normal: /'
for n in Plain IconImage Myself; do pkill -x "$n"; done; sleep 3; picture 4-closed-again
killall Dock; sleep 5; picture 5-new-dock
open /Applications/Myself.app; sleep 3; echo "starts again: $(pgrep -x Myself | wc -l)"; picture 6-started-again
log show --last 3m --style compact --info --predicate 'subsystem == "com.apple.TCC" AND (eventMessage CONTAINS "AppBundles" OR eventMessage CONTAINS "test.boat")' 2>/dev/null | cut -c1-300 | head -30 | sed 's/^/TCC: /'
log show --last 3m --style compact --predicate 'process == "Dock" AND eventMessage CONTAINS "boat"' 2>/dev/null | cut -c1-300 | tail -12 > "$OUT/dock-log.txt"
# Claude's sandbox cannot load artifacts, but it can read the log.
for f in "$OUT"/*.png; do echo "BEGIN-PNG $(basename "$f")"; base64 -i "$f" -b 200; echo "END-PNG"; done
echo "BEGIN-TXT dock-log"; cat "$OUT/dock-log.txt"; echo "END-TXT"

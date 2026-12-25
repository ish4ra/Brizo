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
app Plain plain; app TileView view; app IconImage image; app Workspace workspace; app Plugin plugin; app Custom plain
"$OUT/probe" custom /Applications/Custom.app "$ICNS"; echo "custom icon set: $?" | tee -a "$OUT/signatures.txt"
ls -la@ /Applications/Custom.app | tee -a "$OUT/signatures.txt"
codesign --verify --deep --strict --verbose=2 /Applications/Custom.app 2>&1 | sed 's/^/Custom, strict: /' | tee -a "$OUT/signatures.txt"
codesign --verify --verbose=2 /Applications/Custom.app 2>&1 | sed 's/^/Custom, normal: /' | tee -a "$OUT/signatures.txt"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f /Applications/{Plain,TileView,IconImage,Workspace,Plugin,Custom}.app

defaults write com.apple.dock persistent-apps -array
for n in Plain TileView IconImage Workspace Plugin Custom; do
  defaults write com.apple.dock persistent-apps -array-add "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>/Applications/$n.app</string><key>_CFURLStringType</key><integer>0</integer></dict></dict></dict>"
done
defaults write com.apple.dock persistent-others -array
defaults write com.apple.dock show-recents -bool false
defaults write com.apple.dock tilesize -int 112
defaults write com.apple.dock autohide -bool false
picture() { screencapture -x "$OUT/$1.png"; echo "screencapture $1: $?"; }
killall Dock; sleep 6; picture dock-nothing-running-light
for n in Plain TileView IconImage Workspace Custom; do open -g "/Applications/$n.app"; sleep 1; done
sleep 4; picture dock-running-light
osascript -e 'tell application "System Events" to tell appearance preferences to set dark mode to true'; sleep 3; picture dock-running-dark
mkdir -p "$HOME/Boats"; for n in Plain Plugin Custom; do ditto "/Applications/$n.app" "$HOME/Boats/$n.app"; done
open "$HOME/Boats"; sleep 4; picture finder-dark
for n in Plain TileView IconImage Workspace Plugin Custom; do
  "$OUT/probe" icon "/Applications/$n.app" "$OUT/icon-$n.png"
  "$OUT/probe" running "test.boat.$n" "$OUT/running-$n.png" || true
done
ps ax -o pid,command | grep -i "dock" | grep -v grep | tee "$OUT/dock-processes.txt"
log show --last 3m --style compact --predicate 'process CONTAINS "dock" OR process CONTAINS "Dock"' 2>/dev/null | grep -i "plugin\|plug-in\|boat" | tail -40 > "$OUT/dock-log.txt" || true
osascript -e 'tell application "System Events" to tell appearance preferences to set dark mode to false'
for n in Plain TileView IconImage Workspace Custom; do pkill -x "$n"; done; sleep 3; picture dock-quit-light
rm "$OUT/probe"; ls -la "$OUT"
# Claude's sandbox cannot load artifacts, but it can read the log.
for f in "$OUT"/*.png; do echo "BEGIN-PNG $(basename "$f")"; base64 -i "$f" -b 200; echo "END-PNG"; done
echo "BEGIN-TXT dock-log"; cat "$OUT/dock-log.txt"; echo "END-TXT"

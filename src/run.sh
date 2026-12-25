#!/usr/bin/env bash
# run.sh <icns> <out>: build the test apps, put them in the Dock and take pictures.
set -uo pipefail
ICNS="$1"; OUT="$2"; SRC="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$OUT"
sw_vers; xcrun --show-sdk-version
clang -fobjc-arc -framework Cocoa -mmacosx-version-min=11.0 -o "$OUT/probe" "$SRC/probe.m" || exit 1
sed -n '/^+static void ShowIconWithoutPlate/,/^+}/p' "$SRC/0009.patch" | sed 's/^+//' > "$OUT/patch.inc"; cat "$OUT/patch.inc"
app() {  # app <Name> <mode>
  local dir="/Applications/$1.app"
  mkdir -p "$dir/Contents/MacOS" "$dir/Contents/Resources"
  cp "$ICNS" "$dir/Contents/Resources/firefox.icns"
  clang++ -std=c++20 -Wall -Werror -fno-objc-arc -framework Cocoa -mmacosx-version-min=11.0 -I "$OUT" -o "$dir/Contents/MacOS/$1" "$SRC/app.mm" || exit 1
  cat > "$dir/Contents/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>test.boat.$1</string><key>CFBundleExecutable</key><string>$1</string><key>CFBundleName</key><string>$1</string>
<key>CFBundlePackageType</key><string>APPL</string><key>CFBundleVersion</key><string>1</string><key>CFBundleShortVersionString</key><string>1</string>
<key>CFBundleIconFile</key><string>firefox.icns</string><key>LSMinimumSystemVersion</key><string>11.0</string><key>NSHighResolutionCapable</key><true/>
<key>BoatMode</key><string>$2</string></dict></plist>
P
  codesign --force --sign - --options runtime "$dir"
}
app Patch patch; app Progress progress; app Chosen patch
"$OUT/probe" custom /Applications/Chosen.app /System/Applications/Calculator.app/Contents/Resources/AppIcon.icns; echo "chosen icon: $?"
xattr -px com.apple.FinderInfo /Applications/Chosen.app
defaults write com.apple.dock persistent-apps -array
for n in Patch Progress Chosen; do
  defaults write com.apple.dock persistent-apps -array-add "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>/Applications/$n.app</string><key>_CFURLStringType</key><integer>0</integer></dict></dict></dict>"
done
defaults write com.apple.dock persistent-others -array
defaults write com.apple.dock show-recents -bool false
defaults write com.apple.dock tilesize -int 112
picture() { screencapture -x "$OUT/$1.png"; echo "screencapture $1: $?"; }
killall Dock; sleep 5; picture 1-closed
for n in Patch Progress Chosen; do open "/Applications/$n.app"; sleep 2; done
sleep 3; picture 2-running; for n in Patch Progress Chosen; do echo "$n runs: $(pgrep -x "$n" | wc -l)"; done
codesign --verify --deep --strict --verbose=1 /Applications/Patch.app 2>&1 | sed 's/^/Patch, strict: /'
# Claude's sandbox cannot load artifacts, but it can read the log.
for f in "$OUT"/*.png; do echo "BEGIN-PNG $(basename "$f")"; base64 -i "$f" -b 200; echo "END-PNG"; done

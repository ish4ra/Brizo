#!/usr/bin/env bash
# What does macOS show in the Dock after an update in place? Uses the published Betas and their real updater.
#   explore.sh <work folder>
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; W="$1"; mkdir -p "$W/out"; cd "$W"
sw_vers
R=https://github.com/ish4ra/Brizo/releases/download
for f in v0.1.0-beta.1/brizo-0.1.0-beta.1-gecko161.0.1-macos-arm64.dmg v0.1.0-beta.2/brizo-0.1.0-beta.2-gecko161.0.1-macos-arm64.mar; do
  curl -sSfL -O "$R/$f" & done; wait
clang -fobjc-arc -framework Cocoa -o probe "$HERE/probe.m" || exit 1
APP=/Applications/Brizo.app
picture() {  # closed, as the file system and the Dock show it, or running
  screencapture -x "out/$1.png"; sips -c 170 1024 --cropOffset 600 0 "out/$1.png" >/dev/null 2>&1
  ./probe "$APP" "out/$1-file.png"; sips -Z 96 "out/$1-file.png" >/dev/null
}
start() { open "$APP"; sleep 9; picture "$1"; osascript -e 'quit app "Brizo"' >/dev/null 2>&1; pkill -x brizo; sleep 4; }
dock() { killall Dock; sleep 6; }
defaults write com.apple.dock persistent-apps -array "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>$APP</string><key>_CFURLStringType</key><integer>0</integer></dict></dict></dict>"
defaults write com.apple.dock persistent-others -array; defaults write com.apple.dock show-recents -bool false
defaults write com.apple.dock tilesize -int 100

mkdir m; hdiutil attach -nobrowse -readonly -mountpoint m brizo-0.1.0-beta.1*.dmg >/dev/null; ditto m/Brizo.app "$APP"; hdiutil detach m >/dev/null
ditto "$APP" b1/Brizo.app
xattr -dr com.apple.quarantine "$APP"; dock; picture 01-beta1-closed; start 02-beta1-running

update() {  # with the updater of the installed app, in the two steps of the browser
  mkdir -p "patch/0"; cp "$1" patch/0/update.mar; echo pending > patch/0/update.status
  local u="$APP/Contents/MacOS/updater.app/Contents/MacOS/org.mozilla.updater" p="$PWD/patch/0"
  "$u" 3 "$p" "$APP" "$p/Updated.app" first -1; cat patch/0/update.status
  "$u" 3 "$p" "$APP" "$p/Updated.app" first 0/replace; cat patch/0/update.status
}
update brizo-0.1.0-beta.2*.mar; ditto "$APP" b2/Brizo.app; ls -ld "$APP"; shasum -a 256 "$APP/Contents/Resources/firefox.icns"
sleep 5; picture 03-beta2-closed; start 04-beta2-running; picture 05-beta2-closed-again
touch "$APP"; dock; picture 06-beta2-touch-killall; start 07-beta2-touch-killall-running

swap() {  # replace the app like the updater does: rename both, then the new time
  codesign --force --sign - --preserve-metadata=entitlements,flags,identifier new/Brizo.app 2>&1 | tail -1
  mv "$APP" old.app; mv new/Brizo.app "$APP"; rm -rf old.app; touch "$APP"; sleep 5
}
mkdir new; ditto "$APP" new/Brizo.app
mv new/Brizo.app/Contents/Resources/firefox.icns new/Brizo.app/Contents/Resources/brizo-boat.icns
plutil -replace CFBundleIconFile -string brizo-boat.icns new/Brizo.app/Contents/Info.plist
swap; picture 08-renamed-closed; start 09-renamed-running; dock; picture 10-renamed-killall

# The other looks of icons on macOS 26
defaults write -g AppleInterfaceStyle Dark; defaults write -g AppleIconAppearanceTheme RegularDark; dock; picture 11-renamed-dark

# Can an asset catalogue avoid the plate of macOS 26?
sizes="16 32 128 256 512"; for kind in catalogue composer; do
  rm -rf src car; mkdir -p src car
  if [ $kind = catalogue ]; then
    mkdir -p src/A.xcassets/AppIcon.appiconset; I=""; iconutil -c iconset "$APP/Contents/Resources/brizo-boat.icns" -o b.iconset
    for s in $sizes; do for x in 1 2; do n="icon_${s}x$s$([ $x = 2 ] && echo @2x).png"; [ -f "b.iconset/$n" ] || continue
      cp "b.iconset/$n" src/A.xcassets/AppIcon.appiconset/; I="$I{\"idiom\":\"mac\",\"size\":\"${s}x$s\",\"scale\":\"${x}x\",\"filename\":\"$n\"},"; done; done
    echo "{\"images\":[${I%,}],\"info\":{\"version\":1,\"author\":\"xcode\"}}" > src/A.xcassets/AppIcon.appiconset/Contents.json
    echo '{"info":{"version":1,"author":"xcode"}}' > src/A.xcassets/Contents.json; IN=src/A.xcassets
  else
    mkdir -p src/AppIcon.icon/Assets; cp b.iconset/icon_512x512@2x.png src/AppIcon.icon/Assets/boat.png
    echo '{"fill":"none","groups":[{"layers":[{"image-name":"boat.png","name":"boat","glass":false}],"shadow":{"kind":"none","opacity":0},"translucency":{"enabled":false,"value":0}}],"supported-platforms":{"squares":["macOS"]}}' > src/AppIcon.icon/icon.json
    IN=src/AppIcon.icon
  fi
  xcrun actool "$IN" --compile car --platform macosx --minimum-deployment-target 11.0 --app-icon AppIcon --output-partial-info-plist car/p.plist 2>&1 | tail -15; ls -l car
  [ -f car/Assets.car ] || continue
  rm -rf new; mkdir new; ditto "$APP" new/Brizo.app; cp car/Assets.car new/Brizo.app/Contents/Resources/
  plutil -replace CFBundleIconName -string AppIcon new/Brizo.app/Contents/Info.plist
  swap; dock; picture "12-$kind-dark"
  defaults delete -g AppleInterfaceStyle; defaults delete -g AppleIconAppearanceTheme; dock; picture "13-$kind-light"
  defaults write -g AppleInterfaceStyle Dark; defaults write -g AppleIconAppearanceTheme RegularDark
done
python3 -B "$HERE/live_loop.py" macos-arm64 "$W/b1/Brizo.app" "$W/b2/Brizo.app"
for f in out/*.png; do echo "BEGIN-PNG $(basename "$f")"; base64 -i "$f" -b 200; echo "END-PNG"; done

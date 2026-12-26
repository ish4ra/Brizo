#!/usr/bin/env bash
# Sign the macOS app, put it on a disk image, and check both. Runs on macOS only.
#   mac_package.sh build <source-dir> <dist-dir> <out-dir> <metrics-dir>
#   mac_package.sh extract <disk-image> <dest-dir> <metrics-dir>
#
# build:   takes the app that `mach package` left in <dist-dir>, signs a copy of it, and writes
#          <out-dir>/<artifact>-macos-arm64.dmg and SHA256SUMS.txt. Appends pkg=<path> to
#          $GITHUB_OUTPUT.
# extract: copies the app out of the disk image, as a user does, and checks the signature again. It also
#          takes the image of an older version, which had other files of its own.
#
# Brizo has no Apple certificate, so the signature is "ad hoc": it proves that the app is complete
# and unchanged, but not who made it. `mach package` alone leaves a bundle in which only the single
# programs carry the linker's signature. macOS then reports "code has no resources but signature
# indicates they must be present", and calls a downloaded copy damaged. Firefox's own signing
# command fixes that and turns on Apple's hardened runtime.
#
# Works in bash 3.2, the version that macOS ships.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$(command -v python3 || command -v python)"
brand() { "$PY" -B "$HERE/brand.py" get "$1"; }
die() { echo "::error::$*"; exit 1; }
usage() { sed -n '3,4s/^#  *//p' "${BASH_SOURCE[0]}"; exit 2; }

APP_LEAF="$(brand MACOS_APP)"
BINARY="$(brand BINARY_NAME)"

# Complete, unchanged, and hardened in every part.
check_app() {
  local app="$1" file info count=0
  [ -x "$app/Contents/MacOS/$BINARY" ] || die "$app has no Contents/MacOS/$BINARY"
  case " $(lipo -archs "$app/Contents/MacOS/$BINARY") " in
    *" arm64 "*) ;; *) die "$BINARY is not an Apple Silicon program" ;;
  esac
  if ! codesign --verify --deep --strict --verbose=2 "$app"; then
    xattr -lr "$app" | head -n 40 || true  # attached data is the usual reason
    die "the signature of $app is not valid"
  fi
  while IFS= read -r -d '' file; do
    case "$(file -b "$file")" in Mach-O*) ;; *) continue ;; esac
    info="$(codesign -d --verbose=2 "$file" 2>&1)" || die "${file#"$app"/} is not signed"
    case "$info" in *"runtime"*) ;; *) die "${file#"$app"/} is signed without the hardened runtime" ;; esac
    count=$((count + 1))
  done < <(find "$app" -type f -print0)
  info="$(codesign -d --entitlements - --xml "$app" 2>/dev/null || true)"
  case "$info" in
    *get-task-allow* | *allow-dyld-environment-variables*) die "$app is signed with debugging rights" ;;
  esac
  echo "signature valid: $count programs and libraries, all with the hardened runtime"
}

# This version's own files are there, and the signature covers them.
check_own_files() {
  local app="$1" name
  "$PY" -B "$HERE/own_files.py" check "$app/Contents/Resources" || die "$app does not have the right files"
  for name in $("$PY" -B "$HERE/own_files.py" list); do
    grep -q "<key>Resources/$name</key>" "$app/Contents/_CodeSignature/CodeResources" \
      || die "the signature does not cover $name"
  done
}

# For the logs. Without a certificate, Gatekeeper refuses the app; the reason has to be the missing
# certificate, and not a broken bundle.
record_app() {
  local app="$1" metrics="$2"
  codesign -d --verbose=4 "$app" > "$metrics/codesign.txt" 2>&1 || true
  spctl --assess --verbose=2 "$app" > "$metrics/gatekeeper-assessment.txt" 2>&1 || true
  file "$app/Contents/MacOS/$BINARY" > "$metrics/arch.txt"
  cat "$metrics/codesign.txt" "$metrics/gatekeeper-assessment.txt" "$metrics/arch.txt"
  if grep -q "code has no resources" "$metrics/gatekeeper-assessment.txt"; then
    die "macOS still sees a broken bundle"
  fi
}

MOUNT=""
detach() {
  [ -n "$MOUNT" ] || return 0
  local i
  for i in 1 2 3 4 5; do
    if hdiutil detach "$MOUNT" >/dev/null 2>&1; then MOUNT=""; return 0; fi
    sleep 3
  done
  hdiutil detach -force "$MOUNT" || true
  MOUNT=""
}

extract() {
  local image="$1" dest="$2" metrics="$3"
  mkdir -p "$dest" "$metrics"
  dest="$(cd "$dest" && pwd)"
  [ ! -e "$dest/$APP_LEAF" ] || die "$dest/$APP_LEAF already exists"
  MOUNT="$(mktemp -d)"
  trap detach EXIT
  hdiutil attach -nobrowse -readonly -mountpoint "$MOUNT" "$image" >/dev/null
  [ "$(readlink "$MOUNT/Applications")" = /Applications ] || die "the disk image has no link to Applications"
  ditto "$MOUNT/$APP_LEAF" "$dest/$APP_LEAF"
  detach
  check_app "$dest/$APP_LEAF"
  case "$(basename "$image")" in "$(brand ARTIFACT_NAME)"-*) check_own_files "$dest/$APP_LEAF" ;; esac
  record_app "$dest/$APP_LEAF" "$metrics"
  echo "extracted $image -> $dest/$APP_LEAF"
}

build() {
  local source="$1" dist="$2" out="$3" metrics="$4" staged work app name try
  mkdir -p "$out" "$metrics"
  out="$(cd "$out" && pwd)"; metrics="$(cd "$metrics" && pwd)"
  staged="$dist/$(brand PACKAGE_DIR)/$APP_LEAF"
  [ -d "$staged" ] || die "mach package did not leave an app at $staged"
  name="$(brand ARTIFACT_NAME)-macos-arm64.dmg"

  # The folder that becomes the disk image: the app, and a link to drag it to.
  work="$(mktemp -d)"
  mkdir "$work/image"
  app="$work/image/$APP_LEAF"
  ditto --norsrc --noextattr "$staged" "$app"
  chmod -R a+rX,a-st,u+w,go-w "$app"

  # The bundle ID is Brizo's, so the tool cannot guess the channel. "release" only picks the list
  # of files to sign; without a certificate it uses security/mac/hardenedruntime/developer.
  (cd "$source" && MOZCONFIG="$PWD/mozconfig" ./mach --no-interactive macos-sign --verbose \
    --channel release --app-path "$app") > "$metrics/macos-sign.log" 2>&1 \
    || { tail -n 60 "$metrics/macos-sign.log"; die "signing failed"; }
  check_app "$app"
  check_own_files "$app"

  # Firefox's mozpack/dmg.py uses `hdiutil makehybrid`. That attaches Finder information to the
  # programs, and macOS refuses the signature of an app with attached data. A plain copy doesn't.
  # It fails now and then, because something on the machine looks into the new volume meanwhile.
  ln -s /Applications "$work/image/Applications"
  for try in 1 2 3 4 5; do
    hdiutil create -srcfolder "$work/image" -volname "$(brand APP_NAME)" -fs HFS+ -format UDRW \
      -ov "$work/copy.dmg" && break
    [ "$try" -lt 5 ] || die "the disk image could not be made"
    sleep "${RETRY_SECONDS:-10}"
  done
  hdiutil convert -format UDBZ -imagekey bzip2-level=9 -ov "$work/copy.dmg" -o "$out/$name"
  hdiutil verify "$out/$name"
  rm -rf "$work"
  (cd "$out" && shasum -a 256 "$name" > SHA256SUMS.txt && cat SHA256SUMS.txt)
  echo "pkg=$out/$name" | tee -a "${GITHUB_OUTPUT:-/dev/null}"
}

case "${1:-}:$#" in
  build:5) shift; build "$@" ;;
  extract:4) shift; extract "$@" ;;
  *) usage ;;
esac

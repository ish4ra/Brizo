#!/usr/bin/env bash
# Apply the patches listed in patches/series to an unpacked Firefox source tree.
#   apply-patches.sh <source-dir> [<patch-dir>]
# Does nothing if the series is empty. Stops with an error if a patch does not apply completely,
# and leaves the tree as it was before that patch. Running it twice on the same tree is safe.
set -euo pipefail
export LC_ALL=C

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="${1:?usage: apply-patches.sh <source-dir> [<patch-dir>]}"
PATCHES="${2:-$HERE/patches}"
SRC="$(cd "$SRC" && pwd)"
PATCHES="$(cd "$PATCHES" && pwd)"
[ -f "$PATCHES/series" ] || { echo "::error::$PATCHES/series does not exist"; exit 1; }

NAMES=()
while IFS= read -r line || [ -n "$line" ]; do
  line="${line%$'\r'}"
  case "$line" in ''|'#'*) ;; *) NAMES+=("$line") ;; esac
done < "$PATCHES/series"
if [ "${#NAMES[@]}" -eq 0 ]; then echo "patches/series is empty: nothing to apply"; exit 0; fi

# Remember what was applied, so that a second run does not patch again.
MARK="$SRC/.brizo/patches"
STATE="$(cd "$PATCHES" && for name in "${NAMES[@]}"; do git hash-object --no-filters -- "$name"; done)"
if [ -f "$MARK" ]; then
  if [ "$(cat "$MARK")" = "$STATE" ]; then echo "patches are already applied"; exit 0; fi
  echo "::error::this source tree was patched with other patches; unpack a fresh one"; exit 1
fi

# Inside a subfolder of another git repository, `git apply` skips files without an error. The
# ceiling keeps git from finding such a repository, and the count below proves every file changed.
export GIT_CEILING_DIRECTORIES="$(dirname "$SRC")"
cd "$SRC"
for name in "${NAMES[@]}"; do
  patch="$PATCHES/$name"
  wanted="$(git apply --numstat "$patch" 2>/dev/null | grep -c . || true)"
  # Git for Windows would otherwise write the changed files with Windows line ends.
  if ! log="$(git -c core.autocrlf=false -c core.eol=lf apply --verbose --whitespace=nowarn "$patch" 2>&1)"; then
    printf '%s\n' "$log"; echo "::error::$name does not apply to this Firefox source"; exit 1
  fi
  done_="$(grep -c '^Applied patch .* cleanly\.$' <<<"$log" || true)"
  if [ "$wanted" -eq 0 ] || [ "$done_" -ne "$wanted" ]; then
    printf '%s\n' "$log"; echo "::error::$name changed $done_ of $wanted files"; exit 1
  fi
  echo "applied $name ($done_ file(s))"
done
mkdir -p "$SRC/.brizo"
printf '%s\n' "$STATE" > "$MARK"

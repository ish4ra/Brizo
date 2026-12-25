#!/usr/bin/env bash
# Run a command with a wall-clock budget, without coreutils `timeout`.
#   budget.sh <seconds> <command...>
# Exit status: the command's own, or 124 if the budget ran out (same as GNU timeout). The command
# is asked to stop, and killed after BUDGET_GRACE seconds (default 10) if it does not.
#
# Why: on the GitHub windows-2025-vs2026 image 20261207.335.1, MozillaBuild 4.2.1's MSYS2
# `timeout` could not fork its child ("child_info_fork::abort: ...msys-iconv-2.dll: Loaded to
# different address", then "timeout: fork system call failed", exit 125; Windows #2, run
# 48963693749), so `mach build` never started. bash's own fork/exec kept working on the same
# image (step.sh and the whole configure step), so this wrapper relies on bash alone. macOS has no
# `timeout` at all. Works in bash 3.2, the version that macOS ships.
set -u
LIMIT="$1"; shift
EXPIRED="${TMPDIR:-/tmp}/budget-expired.$$"
rm -f "$EXPIRED"

# On macOS and Linux the command gets a process group of its own, so that all of it can be stopped:
# mach alone would leave its compilers running while the next step packs the compiler cache.
case "$(uname -s)" in
  MSYS*|MINGW*|CYGWIN*) GROUP="" ;;
  *) GROUP=yes; set -m ;;
esac
"$@" &
CHILD=$!
set +m

stop_all() {
  if [ -n "$GROUP" ]; then
    kill "-$1" -- "-$CHILD" 2>/dev/null || true
    return
  fi
  # On MSYS2/Cygwin the command may be a native Windows process tree (mach -> python ->
  # compilers), so kill the whole tree by its Windows PID; plain `kill` only reaches the MSYS
  # stub process.
  if [ -r "/proc/$CHILD/winpid" ] && command -v taskkill >/dev/null 2>&1; then
    taskkill //F //T //PID "$(cat "/proc/$CHILD/winpid")" >&2 || true
  fi
  kill "-$1" "$CHILD" 2>/dev/null || true
}

# Watchdog: wait LIMIT seconds, then stop the command.
(
  # $! is the sleep from the moment it exists; before that, it is still the command itself.
  trap '[ "$!" = "$CHILD" ] || kill "$!" 2>/dev/null; exit 0' TERM
  sleep "$LIMIT" &
  wait "$!"
  trap '' TERM
  : > "$EXPIRED"
  echo "budget.sh: ${LIMIT} s budget used up; stopping the command" >&2
  stop_all TERM
  if [ -n "$GROUP" ]; then
    # Whatever does not stop when asked would keep writing to the cache.
    for ((i = 0; i < ${BUDGET_GRACE:-10}; i++)); do kill -0 -- "-$CHILD" 2>/dev/null || break; sleep 1; done
    stop_all KILL
  fi
) &
WATCHDOG=$!

wait "$CHILD" 2>/dev/null
RC=$?
[ -e "$EXPIRED" ] || kill -TERM "$WATCHDOG" 2>/dev/null
wait "$WATCHDOG" 2>/dev/null
if [ -e "$EXPIRED" ]; then
  rm -f "$EXPIRED"
  exit 124
fi
exit "$RC"

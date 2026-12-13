#!/usr/bin/env bash
# Run a command with a wall-clock budget, without coreutils `timeout`.
#   budget.sh <seconds> <command...>
# Exit status: the command's own, or 124 if the budget ran out (same as GNU timeout).
#
# Why: on the GitHub windows-2025-vs2026 image 20261207.335.1, MozillaBuild 4.2.1's MSYS2
# `timeout` could not fork its child ("child_info_fork::abort: ...msys-iconv-2.dll: Loaded to
# different address", then "timeout: fork system call failed", exit 125; Windows #2, run
# 48963693749), so `mach build` never started. bash's own fork/exec kept working on the same
# image (step.sh and the whole configure step), so this wrapper relies on bash alone.
set -u
LIMIT="$1"; shift
EXPIRED="${TMPDIR:-/tmp}/budget-expired.$$"
rm -f "$EXPIRED"

"$@" &
CHILD=$!

# Watchdog: wait LIMIT seconds, then stop the command. On MSYS2/Cygwin the command may be a
# native Windows process tree (mach -> python -> compilers), so kill the whole tree by its
# Windows PID; plain `kill` only reaches the MSYS stub process.
(
  SLEEPER=""
  trap '[ -n "$SLEEPER" ] && kill "$SLEEPER" 2>/dev/null; exit 0' TERM
  sleep "$LIMIT" &
  SLEEPER=$!
  wait "$SLEEPER"
  : > "$EXPIRED"
  echo "budget.sh: ${LIMIT} s budget used up; stopping the command" >&2
  if [ -r "/proc/$CHILD/winpid" ] && command -v taskkill >/dev/null 2>&1; then
    taskkill //F //T //PID "$(cat "/proc/$CHILD/winpid")" >&2 || true
  fi
  kill -TERM "$CHILD" 2>/dev/null || true
) &
WATCHDOG=$!

wait "$CHILD"
RC=$?
kill -TERM "$WATCHDOG" 2>/dev/null || true
wait "$WATCHDOG" 2>/dev/null || true
if [ -e "$EXPIRED" ]; then
  rm -f "$EXPIRED"
  exit 124
fi
exit "$RC"

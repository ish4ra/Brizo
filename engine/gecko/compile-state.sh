#!/usr/bin/env bash
# Tell from timings.csv (written by step.sh) how the compile ended.
#   compile-state.sh <timings.csv>
# Prints state=done, state=continue (the time budget ran out, so the next stage goes on) or
# state=failed (a real error, or the compile never started; another stage would not help).
CSV="${1:?usage: compile-state.sh <timings.csv>}"
RC="$(awk -F, '$1 == "compile" {rc = $5} END {print rc}' "$CSV" 2>/dev/null | tr -d '\r')"
case "$RC" in
  0) echo "state=done" ;;
  124) echo "state=continue" ;;
  *) echo "state=failed" ;;
esac

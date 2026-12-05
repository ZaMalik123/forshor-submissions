#!/usr/bin/env bash
# Download the Lean toolchains the trusted trees pin, with retries, so the first `lake` call does not do it lazily (a lazy download
# that failed once cost a whole run). Usage: POLICY_TOOLCHAIN_DIR=<dir> prefetch_toolchain.sh <tree-dir>...
#
# Run in the background by .github/actions/policy-lean-environment, and in the foreground by scripts/ci/policy_environment.py when
# the background run failed or vanished. The outcome is a marker in POLICY_TOOLCHAIN_DIR: `pid` (this process, written first),
# then `done` or `failed`. Only names of the form leanprover/lean4:<version> are installed; any other name is left to `lake`, as before.
set -uo pipefail
dir="${POLICY_TOOLCHAIN_DIR:?POLICY_TOOLCHAIN_DIR names the marker directory}"
mkdir -p "$dir"
rm -f "$dir/done" "$dir/failed"
echo "$$" > "$dir/pid"
status=0
seen=" "
for tree in "$@"; do
  name=$(tr -d '[:space:]' < "$tree/lean-toolchain" 2>/dev/null || true)
  if ! [[ "$name" =~ ^leanprover/lean4:[v0-9A-Za-z._-]+$ ]]; then
    echo "not prefetching '${name}' (from $tree): lake installs it on first use"
    continue
  fi
  case "$seen" in *" $name "*) continue ;; esac
  seen="$seen$name "
  ok=1
  for delay in 0 5 20; do
    sleep "$delay"
    if elan toolchain install "$name"; then ok=0; break; fi
    echo "toolchain install of $name failed; retrying"
  done
  [ "$ok" -eq 0 ] || status=1
done
if [ "$status" -eq 0 ]; then touch "$dir/done"; else touch "$dir/failed"; fi
exit "$status"

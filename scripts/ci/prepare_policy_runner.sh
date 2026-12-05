#!/usr/bin/env bash
# Only touch disposable GitHub-hosted Linux machines. Custom runners provision themselves.
set -euo pipefail
if [ "${RUNNER_ENVIRONMENT:-}" != github-hosted ] || [ "${RUNNER_OS:-}" != Linux ]; then
  echo "Using the custom runner's existing resource configuration"
  exit 0
fi
free -h
df -h "$RUNNER_TEMP"
# Make room for two Lean trees, their disposable verification copy, and swap. The hosted image has about 84 GB free before this
# (measured), so the 1-4 minute `rm -rf` of preinstalled SDKs is only done when the free space is below POLICY_RECLAIM_BELOW_GIB
# (default 40). An unreadable `df` answer counts as "not enough": the old behaviour.
avail_gib=$(df --output=avail -BG "$RUNNER_TEMP" 2>/dev/null | tail -n 1 | tr -dc 0-9 || true)
if [ -z "${avail_gib:-}" ] || [ "$avail_gib" -lt "${POLICY_RECLAIM_BELOW_GIB:-40}" ]; then
  sudo rm -rf /usr/share/dotnet /usr/local/lib/android /opt/ghc /opt/hostedtoolcache/CodeQL
else
  echo "Free disk ${avail_gib} GiB: not reclaiming preinstalled SDKs"
fi
swapfile="$RUNNER_TEMP/forshor-policy.swap"
if [ ! -e "$swapfile" ]; then
  sudo fallocate -l 8G "$swapfile"
  sudo chmod 600 "$swapfile"
  sudo mkswap "$swapfile"
  sudo swapon "$swapfile"
fi
free -h
df -h "$RUNNER_TEMP"

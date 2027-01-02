#!/bin/bash
# Called immediately after fetching the exact AROS commit on a publication run.
set -euo pipefail
day=$(TZ=UTC git -C "$ROOT/src" log -1 --date=format-local:%Y%m%d --format=%cd)
short=$(git -C "$ROOT/src" rev-parse HEAD | cut -c1-8)
args=()
if [ "$TARGET" = pc-x86_64 ]; then
  args+=(--channel "$RUNNER_TEMP/channel-check/channel")
else
  args+=(--raspi)
  if [ -n "${CHANNEL_HOST:-}" ]; then
    for p in "$TARGET" "$TARGET-smp"; do
      args+=(--channel "$RUNNER_TEMP/channel-check-$p/channel")
    done
  fi
fi
# A draft may be incomplete or have the wrong revision. Never use it as
# evidence of a published build. Fail on any page that cannot be read.
rev=$(gh api --paginate "repos/$GITHUB_REPOSITORY/releases?per_page=100" \
  --jq '.[] | select(.draft == false) | .tag_name' |
  python3 scripts/nightly_revision.py "$day" "$short" "${args[@]}" --requested "${REQUESTED:-}")
echo "revision=$rev" >> "$GITHUB_OUTPUT"
echo "- $TARGET: AROS $short, aros-base $day revision $rev" >> "$GITHUB_STEP_SUMMARY"

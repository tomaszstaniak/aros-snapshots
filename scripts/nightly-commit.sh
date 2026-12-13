#!/bin/sh
# Prints the AROS commit of the newest official nightly build (pc-x86_64,
# or the check run named as the first argument, such as
# aros-development-team.AROS-raspi-aarch64-llvm), as a tab-separated line: commit, start time of the nightly,
# state (in_progress or success), Azure Pipelines build page.
#
# The official nightly is built on Azure Pipelines at 00:00 UTC and reports
# itself as a GitHub check run on the commit it built. That build takes
# until about 05:00-07:00 UTC, but its commit is fixed when it starts, so a
# nightly still running is accepted; failed or cancelled ones are skipped.
# The newest master commits of the last few days are searched.
#
# Needs gh with a token (GH_TOKEN). Exits 1 if none was found.
set -eu

repo=aros-development-team/AROS
check=${1:-aros-development-team.AROS-pc-x86_64}
since=$(date -u -d '5 days ago' +%Y-%m-%dT%H:%M:%SZ 2>/dev/null ||
        date -u -v-5d +%Y-%m-%dT%H:%M:%SZ)

for sha in $(gh api "repos/$repo/commits?sha=master&since=$since&per_page=100" --jq '.[].sha'); do
    line=$(gh api "repos/$repo/commits/$sha/check-runs?check_name=$check" \
        --jq '.check_runs[] | select(.status != "completed" or .conclusion == "success")
              | [.started_at, (.conclusion // .status), .details_url] | @tsv' | head -n 1)
    if [ -n "$line" ]; then
        printf '%s\t%s\n' "$sha" "$line"
        exit 0
    fi
done
echo "No running or successful nightly of $check since $since." >&2
exit 1

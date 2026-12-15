#!/usr/bin/env bash
# Cloud entry point (GitHub Actions): restore encrypted state, run the day's production, save state back.
# Usage: bash cloud/run.sh <profile>   ("" = YouTube channel, "tiktok-vi" = TikTok channel)
set -uo pipefail
PROFILE="${1:-}"
NAME="${PROFILE:-youtube}"
export YF_PROFILE="$PROFILE" TZ="Asia/Ho_Chi_Minh" PYTHONUTF8=1
STATE_FILE="state-$NAME.bin"
TMP="${RUNNER_TEMP:-/tmp}/state-wt"

if git fetch -q origin state && git show "origin/state:$STATE_FILE" > "$STATE_FILE" 2>/dev/null; then
  python -m yf.cloudstate unpack "$STATE_FILE" || { echo "cannot decrypt state (check STATE_KEY)"; exit 1; }
else
  echo "no saved state for $NAME; starting fresh"
fi

if [ "${PROFILE#tiktok}" != "$PROFILE" ]; then
  # TikTok: one run per posting day; catch up to a week of lead, then add finished videos to the weekly release
  rc=0
  for day in $(python -m yf.weekly plan); do
    python -m yf daily --no-upload --run-date "$day" || rc=$?
  done
  python -m yf.weekly || rc=$?
else
  python -m yf daily
  rc=$?
fi

python -m yf.cloudstate pack "$STATE_FILE"
saved=1
for i in 1 2 3 4 5; do
  git fetch -q origin state
  rm -rf "$TMP"; git worktree prune
  git worktree add -q --detach "$TMP" origin/state
  cp "$STATE_FILE" "$TMP/"
  cd "$TMP"
  git add "$STATE_FILE"
  if git diff --cached --quiet; then saved=0; cd - >/dev/null; break; fi
  git -c user.name="factory-bot" -c user.email="factory-bot@users.noreply.github.com" \
      commit -qm "state: $NAME $(date +%F)"
  if git push -q origin HEAD:state; then saved=0; cd - >/dev/null; break; fi
  cd - >/dev/null
  sleep $((i * 7))
done
[ "$saved" -eq 0 ] || { echo "could not save state"; exit 1; }
exit "$rc"

#!/usr/bin/env bash
# One paper-test run from a clone of main: bash paper_test/run.sh          picks for the next session, saved in paper_test/log. No orders.
# Repeat a logged evening and compare:     bash paper_test/run.sh compare 2026-12-23      (writes nothing to the log)
# exit: 0 fine, 2 stopped, 3 waiting for data (a later run tries again), 4 missed, 5 log could not be saved (then nothing from this run counts)
set -uo pipefail
export PYTHONDONTWRITEBYTECODE=1
DATA=f1aa988507e29182f764bf8364a468c02f9dcee1        # locked commit of branch paper-test-data: NSE history up to 22 Dec 2026
cd "$(dirname "$0")/.." || exit 2; P=paper_test; L=$P/log; E=$P/tests/top2_fno_1223/paper/evening.py; W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
stop(){ echo "STOPPED: $*"; exit 2; }
now(){ TZ=Asia/Kolkata date '+%Y-%m-%d %H:%M IST'; }
MODE=${1:-run}
if [ "$MODE" = run ]; then
  [ "$(git branch --show-current)" = main ] || stop "not on branch main"
  [ -z "$(git status --porcelain)" ] || stop "this copy has unsaved changes"
  git pull -q --ff-only origin main || stop "could not get the latest log"
  [ "$(git rev-parse HEAD)" = "$(git rev-parse FETCH_HEAD)" ] || stop "this copy holds commits that are not on GitHub"
  if grep -qE '^[^,]*,(TEST OVER|TEST STOPPED),' $L/runs.csv; then echo "THE TEST HAS ENDED, see $L/SUMMARY.md. Nothing to do."; exit 0; fi
fi
if [ "$(cat $P/data/.commit 2>/dev/null)" != "$DATA" ]; then
  git fetch -q --depth 1 origin "$DATA" && git archive "$DATA" ca_parsed.pkl data tests | tar -x -C $P && echo "$DATA" > $P/data/.commit || stop "market history could not be fetched"
fi
if [ "$MODE" = compare ]; then python3 $P/compare.py "$W" "${2:-2026-12-23}"; exit $?; fi
[ "$MODE" = run ] || stop "unknown mode $MODE"
python3 $E --pub . --work "$W/w" --log $L; RC=$?
undo(){ git reset -q; git checkout -q -- $L; git clean -fdq $L; }
case $RC in 0|2|3|4) ;; *) undo; echo "STOPPED: evening.py crashed (code $RC), nothing saved"; exit 2;; esac
if [ "${KEEP:-}" != 1 ] && tail -n 1 $L/runs.csv | grep -q '^[^,]*,NOTHING NEW,'; then undo; exit 0; fi       # quiet runs leave no trace
git add $L
git commit -qm "Paper test log $(now)" || { undo; echo "PUSH FAILED: the log could not be committed; nothing from this run counts"; exit 5; }
# picks count only if GitHub holds them before 08:55 IST on the entry day
if git diff --quiet HEAD~1 -- $L/picks.csv; then DUE=9; else DUE="$(tail -n 1 $L/picks.csv | cut -d, -f3) 08:55"; fi
late(){ [[ "$(TZ=Asia/Kolkata date '+%Y-%m-%d %H:%M')" < "$DUE" ]] && return; echo "MISSED: not on GitHub before 08:55, these picks are dropped"; exit 4; }
for i in 2 4 8 16; do late; git pull -q --rebase origin main && git push -q origin HEAD:main && break; git rebase --abort 2>/dev/null; sleep $i; done
for i in 2 4 8; do git fetch -q origin main && OK=1 && break; sleep $i; done
[ "${OK:-}" = 1 ] || { echo "PUSH FAILED: could not confirm that GitHub holds the log; look at paper_test/log on GitHub"; exit 5; }
if ! git diff --quiet HEAD FETCH_HEAD -- $L || ! git merge-base --is-ancestor HEAD FETCH_HEAD; then echo "PUSH FAILED: GitHub does not hold this run's log; nothing from it counts"; exit 5; fi
echo "log is on GitHub at $(now)"
exit $RC

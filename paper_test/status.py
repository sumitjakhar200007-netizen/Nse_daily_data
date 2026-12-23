"""Is the paper test healthy? Reads the log only and prints one line. Needs nothing but Python. usage: status.py [--now "YYYY-MM-DD HH:MM"] [--log DIR]
exit codes: 0 fine, 1 needs a look (NO PICKS, STOPPED, NO PRICES, OVERDUE), 9 the test has ended"""
import argparse, csv, datetime as dt, os
ap = argparse.ArgumentParser(); ap.add_argument("--now"); ap.add_argument("--log", default=os.path.dirname(os.path.abspath(__file__)) + "/log"); A = ap.parse_args()
IST = dt.timezone(dt.timedelta(hours=5, minutes=30)); now = dt.datetime.strptime(A.now, "%Y-%m-%d %H:%M") if A.now else dt.datetime.now(IST).replace(tzinfo=None)
HOL = {"2026-12-25", "2027-01-26"}; rows = lambda f: list(csv.DictReader(open(A.log + "/" + f, newline="")))
trading = lambda d: d.weekday() < 5 and str(d) not in HOL
def out(code, s): print(s); raise SystemExit(code)
runs, picks = rows("runs.csv"), {}
for p in rows("picks.csv"): picks.setdefault(p["entry_date"], []).append(f"{p['side']} {p['symbol']}")
start = dt.date.fromisoformat(open(A.log + "/start.txt").read().strip()); last = runs[-1]
summary = open(A.log + "/SUMMARY.md").read() if os.path.exists(A.log + "/SUMMARY.md") else ""
end = [r for r in runs if r["status"] in ("TEST OVER", "TEST STOPPED")]
if end: out(9, f"{end[-1]['status']}: {end[-1]['message']}\n{summary}")
day = now.date()                                                                  # the next session whose 08:55 deadline has not passed
if now.time() >= dt.time(8, 55): day += dt.timedelta(days=1)
while not trading(day): day += dt.timedelta(days=1)
past = [start + dt.timedelta(days=i) for i in range((day - start).days)]; missed = [str(d) for d in past if trading(d) and str(d) not in picks]
tail = f" | sessions with picks {len(picks)}, missed {len(missed)}{' (' + ', '.join(missed[-3:]) + ')' if missed else ''} | last run {last['run_ist']} {last['status']}"
if last["status"] == "STOPPED": out(1, f"STOPPED: {last['message']}{tail}")
res = {r["entry_date"] for r in rows("results.csv") if r["cost_side"] or r["state"] != "priced"} if os.path.exists(A.log + "/results.csv") else set()
done = [d for d in past if trading(d)][:-2]; unpriced = [str(d) for d in done if str(d) in picks and str(d) not in res]     # two sessions of grace
bad = f"NO PRICES for {', '.join(unpriced[-3:])}: the 9:15 cost of those picks is unknown, see the update-nse-futures job" if unpriced else ""
if len(picks) >= 20 or now.date() > dt.date(2027, 2, 5):                          # picks are over or nearly; the verdict should follow within days
    if now - dt.datetime.strptime(max([r["run_ist"] for r in runs if r["status"] == "LOGGED"]), "%Y-%m-%d %H:%M") > dt.timedelta(days=6): out(1, f"OVERDUE: the picks are over but there is no verdict yet{tail}")
    out(0, f"OK: the picks are over or nearly over, the verdict comes next{tail}")
if str(day) in picks: out(1 if bad else 0, f"{bad or 'OK'}: picks for {day} are on record: {' and '.join(picks[str(day)])}{tail}")
due = now.date() == day and now.time() >= dt.time(6, 0)
out(1 if due else 0, f"{'NO PICKS yet for today' if due else 'WAITING: no picks yet for'} {day}{' | ' + bad if bad else ''}{tail}")

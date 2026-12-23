"""One evening of the paper test: data in, two picks out, past picks priced. Rules: RULES.md (locked). Places no orders.
usage: python3 evening.py --pub <clone of Nse_daily_data> --work <scratch dir> [--log <dir>]
dry run on past days: add --cut YYYY-MM-DD (data after it is thrown away) and --now "YYYY-MM-DD HH:MM" and a --log that is not log/
exit codes: 0 picks logged or nothing to do; 3 waiting for data (run again later); 4 too late, session missed; 2 stopped by a check"""
import argparse, csv, datetime as dt, hashlib, json, os, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); T2 = os.path.dirname(HERE); ROOT = os.path.abspath(T2 + "/../..")
ap = argparse.ArgumentParser(); ap.add_argument("--pub", required=True); ap.add_argument("--work", required=True); ap.add_argument("--log", default=HERE + "/log")
ap.add_argument("--cut"); ap.add_argument("--cut-shares"); ap.add_argument("--now"); A = ap.parse_args()
import numpy as np, pandas as pd
IST = dt.timezone(dt.timedelta(hours=5, minutes=30)); DRY = bool(A.cut or A.now or A.cut_shares)
if DRY and os.path.realpath(A.log) == os.path.realpath(HERE + "/log"): sys.exit("a dry run may not write to the real log")
clock = lambda: dt.datetime.strptime(A.now, "%Y-%m-%d %H:%M") if A.now else dt.datetime.now(IST).replace(tzinfo=None)
W, LOG = os.path.abspath(A.work), os.path.abspath(A.log); START = clock(); CUT = pd.Timestamp(A.cut) if A.cut else None; CUS = pd.Timestamp(A.cut_shares) if A.cut_shares else CUT
os.makedirs(LOG + "/ranks", exist_ok=True); os.makedirs(W, exist_ok=True)
PICKS, RUNS = LOG + "/picks.csv", LOG + "/runs.csv"
PCOL = ["logged_ist", "signal_date", "entry_date", "rank", "symbol", "side", "p", "score", "expiry", "lot", "fut_close", "ban_skipped", "flag", "data_commit", "code"]
def add(path, cols, rows):
    first = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if first: w.writerow(cols)
        w.writerows(rows); f.flush(); os.fsync(f.fileno())
def end(code, status, msg, sig="", ent=""):
    add(RUNS, ["run_ist", "status", "signal_date", "entry_date", "message"], [[clock().strftime("%Y-%m-%d %H:%M"), status, sig, ent, msg]]); print(f"{status}: {msg}"); sys.exit(code)
sh = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
day = lambda t: str(pd.Timestamp(t).date())
def sub(cmd, **env):
    r = subprocess.run(cmd, env=dict(os.environ, **env), capture_output=True, text=True); open(W + "/steps.txt", "a").write(" ".join(cmd) + "\n" + r.stdout[-3000:] + r.stderr[-3000:] + "\n")
    if r.returncode: end(2, "STOPPED", f"{os.path.basename(cmd[1])} failed: {(r.stderr or r.stdout).strip().splitlines()[-1][:200]}")
    return r.stdout

# 1 frozen code and library
for ln in open(HERE + "/frozen_sha256.txt"):
    h, f = ln.split()
    if sh(ROOT + "/" + f) != h: end(2, "STOPPED", f"{f} is not the locked version")
import sklearn
if not sklearn.__version__.startswith("1.9."): end(2, "STOPPED", f"scikit-learn {sklearn.__version__}, need 1.9.x (pip install -r requirements.txt)")

# 2 data
P = os.path.abspath(A.pub); rd = lambda f: pd.read_parquet(f)
if not os.path.exists(P + "/fno/fut.parquet"): end(3, "WAITING", "the public data has no futures file yet")
commit = subprocess.run(["git", "-C", P, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip() or "none"
pf, base = rd(P + "/fno/fut.parquet"), rd(ROOT + "/tests/gemini_1216/data/fo/fo_2026.parquet"); base = base[base.INSTR.isin(["FUTSTK", "FUTIDX"])]
eq0, eq1 = rd(ROOT + "/data/raw/eqbe_2026.parquet"), rd(P + "/eqbe_2026.parquet")
if CUT is not None: pf, base, eq0, eq1 = pf[pf.DATE <= CUT], base[base.DATE <= CUT], eq0[eq0.Date <= CUS], eq1[eq1.Date <= CUS]
pf["DATE"] = pf.DATE.astype(base.DATE.dtype); pf["EXPIRY"] = pf.EXPIRY.astype(base.EXPIRY.dtype)
fut = pd.concat([base, pf[pf.DATE > base.DATE.max()][base.columns]], ignore_index=True)
eq = pd.concat([eq0, eq1[eq1.Date > eq0.Date.max()]], ignore_index=True).sort_values(["Symbol", "Date"])
HOL = {"2026-12-25", "2027-01-26"}                                             # weekdays the exchange is shut during the test
DROP = {pd.Timestamp("2026-11-08")}                                            # Muhurat hour, left out by build_master.py
fd = set(pd.to_datetime(fut.DATE.unique())); cd = set(pd.to_datetime(eq.Date.unique())) - DROP; T = max(fd)
since = pd.Timestamp("2026-06-01"); hole = sorted(day(x) for x in (fd ^ cd) if x >= since and x <= min(T, max(cd)))
if hole: end(2, "STOPPED", f"futures and share files disagree on these sessions: {hole[:5]}", day(T))
ago = np.busday_count(day(T), day(START)) - (START.hour < 16) - sum(day(T) < h < day(START) for h in HOL)            # weekdays that have closed since the last data
if ago >= 3: end(2, "STOPPED", f"no new market data for {ago} weekdays (last session {day(T)}): the download job needs a look", day(T))
if max(cd) != T: end(3, "WAITING", f"futures data ends {day(T)}, share data ends {day(max(cd))}", day(T))

# 3 which session would these picks be for? NSE's ban file names it.
bs = pd.read_csv(P + "/fno/ban_sessions.csv", parse_dates=["date"]); nxt = bs.date[bs.date > T]; done = pd.read_csv(PICKS, dtype=str) if os.path.exists(PICKS) else pd.DataFrame(columns=PCOL)
if (done.signal_date == day(T)).any(): new = False; why = f"picks from {day(T)} are already logged (no new session: holiday, weekend or data not out yet)"
elif len(nxt) == 0: new = None; why = f"last session in the data is {day(T)} and the ban list for the session after it is not out yet"
else:
    E = nxt.min(); between = [day(d) for d in pd.bdate_range(T + pd.Timedelta(days=1), E - pd.Timedelta(days=1)) if day(d) not in HOL]
    if between: end(3, "WAITING", f"data ends {day(T)} but the ban list is for {day(E)}: {between[0]} is unexplained (its data or ban list is late, or a surprise holiday)", day(T))
    if (done.entry_date == day(E)).any(): end(2, "STOPPED", f"{day(E)} already has picks from another evening", day(T), day(E))
    limit = E.to_pydatetime().replace(hour=8, minute=55); new = clock() < limit
    if not new: why = f"too late: picks from {day(T)} were for {day(E)}; nothing is filled in afterwards. If a newer session has traded, its data is not in yet"

# 4 build with byte-identical copies of the backtest code, in a scratch tree, so no repo file changes
def build():
    t = W + "/tree"; shutil.rmtree(t, ignore_errors=True); top = t + "/tests/top2_fno_1223"; fo = t + "/tests/gemini_1216/data/fo"
    for d in (top, fo, t + "/data/raw", t + "/out"): os.makedirs(d)
    shutil.copytree(ROOT + "/0_rebuild", t + "/0_rebuild"); shutil.copy(ROOT + "/ca_parsed.pkl", t)
    for f in ("lib.py", "build.py", "picks.py"): shutil.copy(T2 + "/" + f, top)
    for y in range(2008, 2026): os.symlink(f"{ROOT}/tests/gemini_1216/data/fo/fo_{y}.parquet", f"{fo}/fo_{y}.parquet"); os.symlink(f"{ROOT}/data/raw/eqbe_{y}.parquet", f"{t}/data/raw/eqbe_{y}.parquet")
    fut.to_parquet(fo + "/fo_2026.parquet", index=False); eq.to_parquet(t + "/data/raw/eqbe_2026.parquet", index=False)   # may hold 2027 rows: lib.py reads files up to 2026 only
    m = sub([sys.executable, t + "/0_rebuild/build_master.py"]); o = t + "/out"
    sub([sys.executable, top + "/build.py"], OUT=o)
    sub([sys.executable, top + "/picks.py"], OUT=o, TAG="paper", FROM="2026-10-01", HS="1", MODELS="G", FREQ="Q", START="2010-01-01"); return o
def settle(o):
    """price every logged pick whose entry session is in the data; results.csv is derived and rebuilt each time"""
    pk = pd.read_csv(PICKS, parse_dates=["signal_date", "entry_date"]) if os.path.exists(PICKS) else None
    if pk is None: return "no picks yet", "RUNNING"
    sys.path.insert(0, HERE); import settle as S
    return S.run(pk, rd(o + "/out1_0.parquet"), rd(P + "/fno/fills.parquet") if os.path.exists(P + "/fno/fills.parquet") else None, LOG, sorted(fd))
if new is None: end(3, "WAITING", why, day(T))
if new is False:                                                                  # cheap exits: past picks are priced by the next run that has a new session
    ok = (done.signal_date == day(T)).any(); end(0 if ok else 4, "NOTHING NEW" if ok else "MISSED", why, day(T))
if not os.path.exists(LOG + "/start.txt"): open(LOG + "/start.txt", "w").write(day(E) + "\n")          # missed sessions are counted from here
o = build(); p = rd(o + "/p_paper.parquet"); cnt = p.groupby("DATE").size(); p = p[p.DATE == T].copy(); before = cnt[cnt.index < T].tail(5).median()
if len(p) < .97 * before: end(2, "STOPPED", f"only {len(p)} stocks were scored for {day(T)}, usually {before:.0f}: data is incomplete", day(T))
ft = rd(o + "/feat.parquet"); ft = ft[ft.DATE == T][["SYMBOL", "r1raw", "n1", "oi1"]]
if ft.n1.isna().all() or ft.oi1.isna().mean() > .1: end(2, "STOPPED", "index or open-interest inputs are missing", day(T))
try: txt, state = settle(o)                                                       # past picks are priced first, because a stop rule may end the test
except Exception as x: txt, state = f"PRICING FAILED, picks go on: {type(x).__name__} {x}", "RUNNING"
print(txt); broken = " | past picks could not be priced" if txt.startswith("PRICING") else ""
if state == "STOPPED": end(2, "TEST STOPPED", "a stop rule was met, see SUMMARY.md; no new picks", day(T))
if state == "LAST PRICES" or (E > pd.Timestamp("2027-02-05") and state == "RUNNING"): end(3, "WAITING", "picks are over; the verdict waits for the last one-minute prices", day(T))
if state == "OVER": end(0, "TEST OVER", "the verdict is in SUMMARY.md; no more runs are needed", day(T))
B = pd.read_csv(P + "/fno/ban.csv", parse_dates=["date"]); ban = set(B.symbol[B.date == E])
p["score"] = (p.G - .5).abs(); p = p.sort_values(["score", "SYMBOL"], ascending=[False, True]).reset_index(drop=True); p["side"] = np.where(p.G >= .5, "BUY", "SELL"); p["banned"] = p.SYMBOL.isin(ban)
ok = p[~p.banned].reset_index(drop=True); top = ok.head(2); skipped = " ".join(p[(p.banned) & (p.score >= top.score.min())].SYMBOL)
c = fut[(fut.DATE == T) & (fut.INSTR == "FUTSTK") & (fut.EXPIRY > E)].sort_values("EXPIRY").drop_duplicates("SYMBOL").set_index("SYMBOL"); r1 = ft.set_index("SYMBOL").r1raw
if clock() >= limit: end(4, "MISSED", f"the run finished after 08:55 on {day(E)}, picks not logged", day(T), day(E))
code = hashlib.sha256((sh(HERE + "/evening.py") + sh(HERE + "/frozen_sha256.txt")).encode()).hexdigest()[:10]; stamp = clock().strftime("%Y-%m-%d %H:%M")
p[["SYMBOL", "G", "score", "side", "banned"]].assign(entry_date=day(E)).to_csv(f"{LOG}/ranks/{day(T)}.csv", index=False, float_format="%.6f")
add(PICKS, PCOL, [[stamp, day(T), day(E), i + 1, x.SYMBOL, x.side, f"{x.G:.6f}", f"{x.score:.6f}", *((day(c.EXPIRY[x.SYMBOL]), int(c.LOT[x.SYMBOL]), c.CLOSE[x.SYMBOL]) if x.SYMBOL in c.index else ("", "", "")), skipped,
    "no contract after the entry day: cannot be traded" if x.SYMBOL not in c.index else "check for a split or demerger" if abs(r1[x.SYMBOL]) > .2 else "", commit, code] for i, x in enumerate(top.itertuples())])
end(0, "LOGGED", " and ".join(f"{x.side} {x.SYMBOL}" for x in top.itertuples()) + f" for {day(E)}" + broken, day(T), day(E))

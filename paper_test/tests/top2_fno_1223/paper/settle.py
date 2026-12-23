"""Prices logged picks against real prices and writes results.csv, fills_top20.csv and SUMMARY.md. Reads only logs and data; no tuning."""
import os, sys, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from evalu import fut_cost, tstat
from scipy.stats import t as student
SPREAD = 2e-4; NEED, MIN, LAST = 20, 15, pd.Timestamp("2027-02-05")
def side_cost(d, f):
    """d has DATE (entry session), SYMBOL, EXPIRY, dir. Adds the gaps that hurt us: entry B (m1), entry C (9:16), exit (x5)."""
    x = d.merge(f[f.fit].drop(columns=["fit"]), on=["DATE", "SYMBOL", "EXPIRY"], how="left")
    x["inB"] = x.dir * x.m1; x["inC"] = x.dir * x.o916; x["out"] = -x.dir * x.x5; x["side"] = (x.inB + x["out"]) / 2 + SPREAD; x["sideC"] = (x.inC + x["out"]) / 2 + SPREAD
    return x
def verdict(n, share, share2, t20, up, t2):
    if n < MIN or not share >= .8 or not share2 >= .8 or not np.isfinite(t20) or not np.isfinite(t2): return "NO ANSWER"
    if t20 >= .001 or t2 >= .0013: return "FAILS"
    return "HOLDS" if t20 <= .0005 and up < .001 and t2 < .001 else "DOUBTFUL"
def run(pk, out, fills, LOG, sessions):
    """returns the summary text and the state: RUNNING, LAST PRICES (picks are over, one-minute prices still coming), OVER or STOPPED"""
    pk = pk.copy(); pk["dir"] = np.where(pk.side == "BUY", 1, -1); pk["expiry"] = pd.to_datetime(pk.expiry)
    o = out[["DATE", "SYMBOL", "edate", "EXPIRY", "fo", "fx", "ret"]].rename(columns={"DATE": "signal_date", "SYMBOL": "symbol", "edate": "traded_date", "EXPIRY": "used_expiry"})
    r = pk.merge(o, on=["signal_date", "symbol"], how="left"); S = pd.DatetimeIndex(sessions); last = S.max()
    late = pd.to_datetime(r.logged_ist) >= r.entry_date + pd.Timedelta(hours=8, minutes=55)
    r["state"] = np.select([late, r.entry_date > last, ~r.entry_date.isin(S), r.ret.isna(), r.traded_date.ne(r.entry_date)], ["logged too late", "waiting", "no session that day", "did not trade", "date mismatch"], "priced")
    k = r.state == "priced"; r["gross"] = np.where(k, r.dir * r.ret, np.nan); r["right"] = np.where(k, (r.gross > 0).astype(float), np.nan)
    for nm, s in (("net_0.05", 5e-4), ("net_0.10", 1e-3)): r[nm] = np.where(k, r.gross - fut_cost(r.entry_date, r.entry_date, r.dir.to_numpy(), r.ret.fillna(0).to_numpy(), s), np.nan)
    ent = sorted(r.entry_date[k].unique()); used = ent[:NEED]; used = [e for e in used if e <= LAST]; msg = []; over = len(used) >= NEED or last >= LAST
    # sessions between the first entry and the last data day with no pick logged beforehand
    st = LOG + "/start.txt"; first = pd.Timestamp(open(st).read().strip()) if os.path.exists(st) else r.entry_date.min() if len(r) else S.max()
    miss = [d for d in S if first <= d <= min(last, LAST) and d not in set(r.entry_date[r.state != "logged too late"])]; miss = [d for d in miss if len(used) < NEED or d <= used[-1]]; state = "OVER" if over else "RUNNING"
    if fills is not None and len(fills) and ent:
        f = fills.copy(); f["DATE"] = pd.to_datetime(f.DATE); f["EXPIRY"] = pd.to_datetime(f.EXPIRY)
        a = side_cost(r[k].rename(columns={"entry_date": "DATE", "symbol": "SYMBOL"}).assign(EXPIRY=lambda z: z.used_expiry)[["DATE", "SYMBOL", "EXPIRY", "dir"]], f)
        r = r.merge(a[["DATE", "SYMBOL", "inB", "inC", "out", "side"]].rename(columns={"DATE": "entry_date", "SYMBOL": "symbol", "inB": "entry_gap", "inC": "entry_gap_916", "out": "exit_gap", "side": "cost_side"}), on=["entry_date", "symbol"], how="left")
        r["net_measured"] = r.gross - fut_cost(r.entry_date, r.entry_date, r.dir.to_numpy(), r.ret.fillna(0).to_numpy(), r.cost_side)
        L = []
        for sg, e in r.loc[k, ["signal_date", "entry_date"]].drop_duplicates().itertuples(index=False):
            g = pd.read_csv(f"{LOG}/ranks/{sg.date()}.csv"); g = g[~g.banned].head(20); L.append(pd.DataFrame({"signal_date": sg, "SYMBOL": g.SYMBOL, "dir": np.where(g.side == "BUY", 1, -1)}))
        q = pd.concat(L).merge(o.rename(columns={"symbol": "SYMBOL", "traded_date": "DATE", "used_expiry": "EXPIRY"})[["signal_date", "SYMBOL", "DATE", "EXPIRY"]], on=["signal_date", "SYMBOL"], how="left")
        q = side_cost(q, f); q.to_csv(LOG + "/fills_top20.csv", index=False, float_format="%.6f")
        u = q[q.DATE.isin(used)]; z = u[u.side.notna()]; t2 = r.loc[r.entry_date.isin(used), "cost_side"].mean(); share = len(z) / max(1, 20 * len(used)); n = z.DATE.nunique(); share2 = r.loc[r.entry_date.isin(used), "cost_side"].notna().sum() / max(1, 2 * len(used))
        if n >= 2: mu, t = tstat(z.side, z.DATE, 0); up = mu + student.ppf(.975, n - 1) * np.sqrt(n / (n - 1)) * abs(mu / t) if t else np.nan
        else: mu = z.side.mean(); up = np.nan
        if over and f.DATE.max() < used[-1] and last <= used[-1] + pd.Timedelta(days=7): over, state = False, "LAST PRICES"
        msg += [f"Cost per side incl. 0.02% spread, top 20: {mu:.3%} (upper limit {up:.3%}, {len(z)} trades, {share:.0%} priced); top two: {t2:.3%} ({share2:.0%} priced)",
                f"Someone a minute late (9:16): {z.sideC.mean():.3%}", f"VERDICT: {verdict(len(used), share, share2, mu, up, t2)}" if over else "Verdict: not read before the end"]
        gone = [e for e in ent if e not in set(f.DATE[f.fit])]
    else: msg += ["One-minute prices: none yet"]; gone = ent
    stop = ["more than 5 sessions missed"] if len(miss) > 5 else []; stop += ["no futures prices for 3 sessions in a row"] if len(ent) >= 3 and all(e in gone for e in ent[-3:]) and state == "RUNNING" else []
    if stop: state = "STOPPED"; msg.append("STOPPED BY RULE: " + "; ".join(stop) + ". No more picks, no verdict")
    r["contract_note"] = np.where((r.state == "priced") & (r.expiry != r.used_expiry), "priced on another expiry than logged", "")
    if (r.contract_note != "").any(): msg.append(f"{(r.contract_note != '').sum()} picks were priced on another expiry than logged")
    r.drop(columns=["DATE"], errors="ignore").to_csv(LOG + "/results.csv", index=False, float_format="%.6f")
    x = r[r.entry_date.isin(used) & (r.state == "priced")]
    head = [f"Counted sessions: {len(used)} of {NEED}; missed: {len(miss)}" + (" (" + ", ".join(str(d.date()) for d in miss) + ")" if miss else ""),
            f"For the record only, far too few to judge: {len(x)} trades, right {x.right.mean():.0%}, average after costs at 0.05% {x['net_0.05'].mean():.2%}, at 0.10% {x['net_0.10'].mean():.2%}" + (f", at measured prices {x.net_measured.mean():.2%}" if "net_measured" in x and x.net_measured.notna().any() else "") if len(x) else "No pick priced yet"]
    txt = "\n".join(["# Paper test: where it stands", f"Data through {last.date()}", ""] + ["- " + m for m in head + msg]) + "\n"; open(LOG + "/SUMMARY.md", "w").write(txt); return txt, state

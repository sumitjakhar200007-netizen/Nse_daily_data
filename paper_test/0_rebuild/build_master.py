"""Step 2 (2 Dec 2026): raw_eqbe.pkl -> data/master_adj.pkl in the old schema.
Split/bonus factors come from two sources, never double-counted on the same row:
 (a) the append_day.py rule: PrevClose / previous Close outside [0.9, 1.1] (NSE already adjusted PrevClose on the ex-date);
 (b) ca_parsed.pkl (NSE corporate-action feed, parsed split/bonus factor f) where the raw open/close jump at the first
     trading row on or after the ex-date is consistent with f (within a factor of 1.4), or f >= 0.8 (too shallow to test).
Each row's factor = product of the factors on all LATER rows of the symbol. The 8 Nov 2026 Muhurat session is dropped.
14 Dec 2026 data fix (two ways rule (a) made fake split factors; verified against NSE bhavcopy):
 (1) NSE's PrevClose on 9 Nov 2026 is the Muhurat close, but rule (a) compared it with the 6 Nov close. 8 stocks that moved
     more than 10% in the Muhurat hour (FINCABLES, TRANSWORLD, NTCIND, BANCOINDIA, GATECHDVR, SEIL, ADDIND, RRKABEL) got a
     factor of 1.10-1.20 on their whole history. Now the session after a dropped session is compared with the dropped close.
 (2) Bad PrevClose values in NSE files (57 rows on 13 Jun 2008, and 9 more: 2008, SFCL 2015, TVVISION 2023) made factors
     where the price did not move. Rule (a) now needs the market to confirm: the raw open or close jump must sit nearer the
     factor than 1 (in log terms). A real event it rejects can still come from the feed (b) or the phantom-gap rule (c).
     The rejected rows are written to 0_rebuild/prevclose_rejected.csv.
21 Dec 2026 fix (missing and wrong split/bonus factors, found via INFIBEAM's 1:1 bonus of Mar 2021):
 (d) 0_rebuild/ca_manual.csv is now a table of checked corrections that OVERRIDES (a)-(c) on its row, instead of being mixed
     into the feed (b). Reasons: the NSE feed lists events under a stock's current symbol only, so a renamed stock's older
     events (INFIBEAM -> CCAVENUE, AMIORG -> ACUTAAS, HEG -> HEGAM ...) were never applied; some feed rows carry no parsable
     factor; the snap to the dense NICE grid gave near-misses (2/19 for 1/10, 10/19 for 1/2); and a consolidation (factor
     above 1) could not be entered at all. A manual factor is applied only if the raw open or close jump at the first trading
     row on or after its ex-date is within a factor of 1.25 of it (same-day rows multiplied first); rejected rows are printed.
     Rows marked "approx" (demergers, rights) are estimates from prices: ex-date VWAP / cum close, or, where the ex-date
     closed at its price band (22 Dec 2026 review), the close of the first later session that did not close at its high or
     low (median of the next 10 closes if none) / cum close. They are checked within a factor of 2 instead, because a price
     band can hold the ex-date price that far from where the stock settled."""
import os, numpy as np, pandas as pd
H = os.path.dirname(os.path.abspath(__file__)); D = H + "/../data"
import glob
_pq = sorted(glob.glob(D + "/raw/eqbe_*.parquet"))
P = pd.concat([pd.read_parquet(f) for f in _pq], ignore_index=True) if _pq else pd.read_pickle(D + "/raw_eqbe.pkl")   # repo: per-year parquet; legacy: raw_eqbe.pkl
DROPPED = [pd.Timestamp("2026-11-08")]                   # sessions left out of the history (Muhurat 2026)
_dr = P[P.Date.isin(DROPPED)].sort_values(["Symbol", "Date", "Series"]).drop_duplicates(["Symbol", "Date"], keep="first")
P = P[~P.Date.isin(DROPPED)]
P = P.sort_values(["Symbol", "Date", "Series"]).drop_duplicates(["Symbol", "Date"], keep="first").reset_index(drop=True)
prev = P.groupby("Symbol").Close.shift(1); pdate = P.groupby("Symbol").Date.shift(1)
G = pd.DatetimeIndex(np.sort(P.Date.unique())); gprev = pd.Series(G[:-1], index=G[1:])
contig = pdate.eq(P.Date.map(gprev))                     # previous row is the previous market session (no suspension gap)
prev_r = prev.copy()                                     # fix (1): NSE's PrevClose after a dropped session is that session's close
for d in DROPPED:
    nxt = G[G > d]
    if len(nxt) == 0: continue
    dc = _dr[_dr.Date == d].set_index("Symbol").Close
    on = P.Date.eq(nxt[0]) & pdate.eq(P.Date.map(gprev)) & P.Symbol.isin(dc.index)
    prev_r[on] = P.Symbol[on].map(dc)
r = (P.PrevClose / prev_r).where(prev_r.notna() & (prev_r > 0) & (P.PrevClose > 0))
GAPDAYS = set()                                          # 2 Dec gap closed (30 Nov and 1 Dec fetched); keep the hook for future gaps
big = (r < 0.7) | (r > 1.43)
cand_a = contig & (((r < 0.9) | (r > 1.1)) & (~P.Date.isin(GAPDAYS) | big))
_jo = np.log(P.Open / prev_r); _jc = np.log(P.Close / prev_r); _lr = np.log(r)   # fix (2): the price must confirm the factor
confirm = np.minimum(np.abs(_jo - _lr), np.abs(_jc - _lr)) < np.minimum(np.abs(_jo), np.abs(_jc))
pd.DataFrame({"symbol": P.Symbol, "date": P.Date, "prevclose": P.PrevClose, "prev_close_row": prev_r, "open": P.Open,
              "close": P.Close, "r": r})[cand_a & ~confirm].to_csv(H + "/prevclose_rejected.csv", index=False)
fa = pd.Series(np.where(cand_a & confirm, r, 1.0), index=P.index)
ca = pd.read_pickle(H + "/../ca_parsed.pkl"); ca = ca[ca.f_parsed.notna() & (ca.f_parsed > 0) & (ca.f_parsed < 1)]
ca = ca[["symbol", "ex", "subject", "f_parsed"]].assign(ex=pd.to_datetime(ca.ex))
_mf = H + "/ca_manual.csv"                               # checked corrections; applied in step (d) below, after the feed
ca = ca.drop_duplicates(["symbol", "ex", "subject"]).groupby(["symbol", "ex"], as_index=False).f_parsed.prod()   # same-day bonus + split -> one combined factor
idx = P.reset_index()[["index", "Symbol", "Date"]]
first = {}
for s, g in idx.groupby("Symbol"): first[s] = (g.Date.to_numpy(), g["index"].to_numpy())
NICE = np.array(sorted({a / b for b in range(2, 21) for a in range(1, b)} | {1 / k for k in range(2, 101)}))
def snap(x, tol=0.10):
    if not np.isfinite(x) or x <= 0: return None
    k = np.abs(np.log(NICE / x)).argmin(); return float(NICE[k]) if abs(np.log(NICE[k] / x)) < np.log(1 + tol) else None
fb = pd.Series(1.0, index=P.index); used = rej = dup = snapped = 0
for e in ca.itertuples():
    if e.symbol not in first: continue
    ds, ix = first[e.symbol]; k = ds.searchsorted(np.datetime64(e.ex))
    if k == 0 or k >= len(ds): continue
    i = ix[k]; ip = ix[k - 1]
    if fa.iat[i] != 1.0: dup += 1; continue          # PrevClose already carried it
    f = float(e.f_parsed); j = P.Open.iat[i] / P.Close.iat[ip]; jc = P.Close.iat[i] / P.Close.iat[ip]
    if f >= 0.8 or min(abs(np.log(j / f)), abs(np.log(jc / f))) < np.log(1.15): fb.iat[i] = f; used += 1
    else:                                            # feed confirms an event but its parsed factor is partial (bonus + split in one line)
        sj = snap(j)
        if sj is not None and sj < 0.9: fb.iat[i] = sj; used += 1; snapped += 1
        elif min(abs(np.log(j / f)), abs(np.log(jc / f))) < np.log(1.4): fb.iat[i] = f; used += 1
        else: rej += 1
# (d) checked corrections from ca_manual.csv override (a) and (b) on their row, and block (c) there (see docstring).
fm = pd.Series(1.0, index=P.index); mrej = []
if os.path.exists(_mf):
    _m = pd.read_csv(_mf, parse_dates=["ex"]); grp = {}
    for e in _m.itertuples():
        if e.symbol not in first: mrej.append((e.symbol, e.ex.date(), "symbol not in data")); continue
        ds, ix = first[e.symbol]; k = ds.searchsorted(np.datetime64(e.ex))
        if k == 0 or k >= len(ds): mrej.append((e.symbol, e.ex.date(), "no trading row before and after")); continue
        g = grp.setdefault(ix[k], [ix[k - 1], 1.0, [], 1.25]); g[1] *= float(e.factor); g[2].append((e.symbol, e.ex.date()))
        if "approx" in str(e.source): g[3] = 2.0
    for i, (ip, f, who, tol) in grp.items():
        j = P.Open.iat[i] / P.Close.iat[ip]; jc = P.Close.iat[i] / P.Close.iat[ip]
        if f > 0 and min(abs(np.log(j / f)), abs(np.log(jc / f))) < np.log(tol): fm.iat[i] = f; fa.iat[i] = 1.0; fb.iat[i] = 1.0
        else: mrej += [w + ("price jump %.3f/%.3f does not fit %.4f" % (j, jc, f),) for w in who]
    if mrej: print("MANUAL CORRECTIONS REJECTED:", mrej)
# (c) phantom gaps: a split/bonus-sized overnight drop that neither PrevClose nor the feed carried (25 Nov fix, re-implemented).
#     Contiguous rows only; open AND close jump both snap within 6% to the same nice fraction <= 0.6 (shallow 2/3, 3/4 excluded:
#     too often real crashes); that day's turnover < 2x the symbol's 20-day median (a real crash trades heavily); at most 2 such
#     symbols on the date (23 Mar 2020 style market-wide days are excluded).
TVm = P.groupby("Symbol").TradedValue.transform(lambda v: v.shift(1).rolling(20, min_periods=10).median())
jo = P.Open / prev; jcl = P.Close / prev
cand = contig & (fa == 1.0) & (fb == 1.0) & (fm == 1.0) & (jo < 0.62) & (jcl < 0.62) & (P.TradedValue < 2 * TVm)
cix = np.flatnonzero(cand.to_numpy()); hits = []
for i in cix:
    a, b = snap(jo.iat[i], 0.06), snap(jcl.iat[i], 0.06)
    if a is not None and a == b and a <= 0.6: hits.append((i, a))
H_ = pd.DataFrame(hits, columns=["i", "f"]); H_["date"] = P.Date.to_numpy()[H_.i]
H_ = H_[H_.groupby("date").i.transform("size") <= 2]
fc = pd.Series(1.0, index=P.index); fc.iloc[H_.i.to_numpy()] = H_.f.to_numpy()
pd.DataFrame({"symbol": P.Symbol.to_numpy()[H_.i], "date": H_.date, "factor": H_.f}).to_csv(H + "/phantom_gaps_applied.csv", index=False)
P["f"] = fa * fb * fc * fm
P["adj"] = P.groupby("Symbol")["f"].transform(lambda s: s[::-1].cumprod()[::-1].shift(-1).fillna(1.0))
m = pd.DataFrame({"DATE": P.Date, "SYMBOL": P.Symbol, "SERIES": P.Series, "ISIN": P.ISIN.astype(str),
    "AOPEN": P.Open * P.adj, "AHIGH": P.High * P.adj, "ALOW": P.Low * P.adj, "ACLOSE": P.Close * P.adj,
    "AVOL": P.Volume / P.adj, "TOTTRDVAL": P.TradedValue, "adj": P.adj, "OPEN": P.Open, "CLOSE": P.Close})
m.to_pickle(D + "/master_adj.pkl")
print("rows", len(m), "syms", m.SYMBOL.nunique(), "| PrevClose breaks", int((fa != 1).sum()), "rejected", int((cand_a & ~confirm).sum()), "| feed CAs applied", used, "rejected", rej, "already-carried", dup, "snapped", snapped, "| phantom gaps", len(H_), "| manual applied", int((fm != 1).sum()), "rejected", len(mrej), "| through", m.DATE.max().date())

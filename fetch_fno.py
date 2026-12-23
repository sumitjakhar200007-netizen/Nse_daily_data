"""Saves public market data for every NSE future (never a subset):
  fno/fut.parquet        end-of-day futures rows from NSE's F&O bhavcopy, from FIRST on
  fno/ban.csv            F&O ban list: date (the session it applies to), symbol      ;  fno/ban_sessions.csv: date, banned
  fno/fills.parquet      per contract and session: how far early and late one-minute prices sat from the official open / close
  fno/LAST.json          last session of each file and the time of the run
Each part fails on its own: a bad candle source never stops the end-of-day rows. Exit code is 0 unless the end-of-day part broke.
Run: python3 fetch_fno.py            env FNO_DIR (default fno), FILLS_FROM (default 2026-11-25)"""
import os, sys, io, re, json, time, zipfile, datetime as dt
import pandas as pd
D = os.environ.get("FNO_DIR", "fno"); FIRST = dt.date(2026, 12, 16); FILLS_FROM = dt.date.fromisoformat(os.environ.get("FILLS_FROM", "2026-11-25"))
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36", "Accept": "*/*",
     "Accept-Language": "en-US,en;q=0.9", "Referer": "https://www.nseindia.com/all-reports-derivatives"}
BHAV = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{:%Y%m%d}_F_0000.csv.zip"
BANURL = ["https://nsearchives.nseindia.com/content/fo/fo_secban.csv", "https://nsearchives.nseindia.com/archives/fo/sec_ban/fo_secban_{:%d%m%Y}.csv"]
HIST = "https://api.upstox.com/v3/historical-candle/NSE_FO%7C{}/minutes/1/{}/{}"        # to, from
INTRA = "https://api.upstox.com/v3/historical-candle/intraday/NSE_FO%7C{}/minutes/1"
COLS = ["DATE", "INSTR", "SYMBOL", "EXPIRY", "STRIKE", "OPT", "OPEN", "HIGH", "LOW", "CLOSE", "SETTLE", "VOL", "OI", "LOT", "FMT", "TOKEN"]

def http():
    import requests
    s = requests.Session(); s.headers.update(H)
    try: s.get("https://www.nseindia.com", timeout=20)
    except Exception: pass
    return s
def get(s, url, tries=4):
    """content, None when the server says there is no such file, 'ERR' when it could not be read"""
    for k in range(tries):
        try: r = s.get(url, timeout=60)
        except Exception: time.sleep(3 * (k + 1)); continue
        if r.status_code == 200: return r.content
        if r.status_code == 404: return None
        time.sleep(3 * (k + 1))
    return "ERR"

def parse_bhav(csv, day):
    d = pd.read_csv(io.BytesIO(csv), low_memory=False); d = d[d.FinInstrmTp.isin(["IDF", "STF"])]
    o = pd.DataFrame({"DATE": pd.Timestamp(day), "INSTR": d.FinInstrmTp.map({"IDF": "FUTIDX", "STF": "FUTSTK"}), "SYMBOL": d.TckrSymb.str.strip(),
        "EXPIRY": pd.to_datetime(d.XpryDt), "STRIKE": 0.0, "OPT": "XX", "OPEN": d.OpnPric, "HIGH": d.HghPric, "LOW": d.LwPric, "CLOSE": d.ClsPric,
        "SETTLE": d.SttlmPric, "VOL": d.TtlTradgVol.astype(float), "OI": d.OpnIntrst.astype(float), "LOT": d.NewBrdLotQty.astype(float),
        "FMT": "udiff_qty", "TOKEN": d.FinInstrmId.astype("int64")})
    if "TradDt" in d and len(d): assert pd.to_datetime(d.TradDt).nunique() == 1 and pd.to_datetime(d.TradDt.iloc[0]).date() == day, "file is for another day"
    assert len(o) > 300 and o.INSTR.nunique() == 2 and (o[(o.SYMBOL == "NIFTY") & (o.INSTR == "FUTIDX")].CLOSE > 0).all(), "file looks incomplete"
    return o[COLS].reset_index(drop=True)
def parse_ban(txt):
    L = [x.strip() for x in txt.replace("\r", "").split("\n") if x.strip()]
    m = re.search(r"Trade Date\s+(\d{2}-[A-Z]{3}-\d{4})", L[0], re.I); assert m, "ban file header not understood: %r" % L[0][:80]
    S = [m2.group(1).upper() for m2 in (re.match(r"\d+\s*,\s*([^,\s]+)", x) for x in L[1:]) if m2]
    if len(L) > 1 and not S: assert "NIL" in txt.upper(), "ban file rows not understood"
    return dt.datetime.strptime(m.group(1).title(), "%d-%b-%Y").date(), S

def gaps(c, row):
    """c: candles [ts,o,h,l,c,v,oi] of ONE session. Returns gaps from the official open and close, or None if they do not fit the official range."""
    c = sorted((x for x in c if str(x[0])[:10] == str(row.DATE.date())), key=lambda x: x[0])
    c = [x for x in c if "09:15" <= x[0][11:16] <= "15:39" and x[5] > 0]
    if len(c) < 2: return None
    hi, lo = max(x[2] for x in c), min(x[3] for x in c)
    a = c[0]; late = next((x for x in c if x[0][11:16] >= "09:16"), None); e5 = c[-5:]
    # complete candles of the right contract show the official high and low of the day (the opening price may come from the auction, outside the candles)
    near_ = lambda p, q: abs(p / q - 1) < 5e-4
    fit = bool(near_(max(hi, row.OPEN), row.HIGH) and near_(min(lo, row.OPEN), row.LOW) and a[0][11:16] == "09:15" and late and late[0][11:16] <= "09:20" and c[-1][0][11:16] >= "15:30")
    return dict(DATE=row.DATE, SYMBOL=row.SYMBOL, EXPIRY=row.EXPIRY, first=a[0][11:16], last=c[-1][0][11:16], bars=len(c), vol1=a[5], fit=fit,
        bar_open=a[1] / row.OPEN - 1, m1=(a[1] + a[2] + a[3] + a[4]) / 4 / row.OPEN - 1, h1=a[2] / row.OPEN - 1, l1=a[3] / row.OPEN - 1,
        o916=late[1] / row.OPEN - 1 if late else None, t916=late[0][11:16] if late else None,
        x5=sum(x[4] for x in e5) / len(e5) / row.CLOSE - 1, xlast=c[-1][4] / row.CLOSE - 1)
def near(fut):
    """one contract per stock and session: nearest expiry after that day with a real open"""
    s = fut[(fut.INSTR == "FUTSTK") & (fut.VOL > 0) & (fut.OPEN > 0) & (fut.EXPIRY > fut.DATE)]
    return s.sort_values("EXPIRY").drop_duplicates(["DATE", "SYMBOL"])

def save(df, path):
    df.to_parquet(path + ".tmp", compression="zstd", index=False); os.replace(path + ".tmp", path)
def main():
    os.makedirs(D, exist_ok=True); now = dt.datetime.now(IST); today = now.date(); s = http(); note = []; rc = 0
    # 1 end-of-day futures (go back to FILLS_FROM once, so past fills can be measured; sessions before FIRST are kept in the same file)
    F = D + "/fut.parquet"; old = pd.read_parquet(F) if os.path.exists(F) else None
    have = set(old.DATE.dt.date) if old is not None else set(); d = min(FIRST, FILLS_FROM) if not have else max(have) - dt.timedelta(days=7); new = []
    while d <= today:
        if d not in have and d.weekday() < 5:
            b = get(s, BHAV.format(d))
            if isinstance(b, str): note.append(f"bhavcopy {d}: could not be read"); rc = 1; break        # never leave a hole
            if b:
                try:
                    z = zipfile.ZipFile(io.BytesIO(b)); x = parse_bhav(z.read(z.namelist()[0]), d)
                    pr = new[-1] if new else old[old.DATE == old.DATE.max()] if old is not None else None; ns = lambda t: t[t.INSTR == "FUTSTK"].SYMBOL.nunique()
                    assert pr is None or ns(x) >= .95 * ns(pr), f"only {ns(x)} stocks, {ns(pr)} the session before"; new.append(x)
                except Exception as e: note.append(f"bhavcopy {d}: {type(e).__name__} {e}"); rc = 1; break
            time.sleep(.4)
        d += dt.timedelta(days=1)
    fut = pd.concat([x for x in [old, *new] if x is not None], ignore_index=True) if (old is not None or new) else None
    if fut is None: print("no futures rows yet", note); return 1
    fut = fut.drop_duplicates(["DATE", "INSTR", "SYMBOL", "EXPIRY"], keep="last").sort_values(["DATE", "INSTR", "SYMBOL", "EXPIRY"]).reset_index(drop=True)
    if new: save(fut, F)
    # 2 ban list: the 'current' file carries the session it applies to; the dated files fill any gap
    BF, SF = D + "/ban.csv", D + "/ban_sessions.csv"
    ban = pd.read_csv(BF, dtype=str) if os.path.exists(BF) else pd.DataFrame(columns=["date", "symbol"]); ses = pd.read_csv(SF, dtype=str) if os.path.exists(SF) else pd.DataFrame(columns=["date", "banned"])
    got = {}
    for u in [BANURL[0]] + [BANURL[1].format(today + dt.timedelta(days=k)) for k in range(-7, 6)]:
        b = get(s, u, 2)
        if isinstance(b, bytes) and b.lstrip().startswith(b"Securities"):
            try: day, S = parse_ban(b.decode("utf-8", "replace")); got[str(day)] = S
            except Exception as e: note.append(f"ban list: {e}")
    if got:
        ban = pd.concat([ban[~ban.date.isin(got)], pd.DataFrame([(k, x) for k, v in got.items() for x in v], columns=["date", "symbol"])]).sort_values(["date", "symbol"])
        ses = pd.concat([ses[~ses.date.isin(got)], pd.DataFrame([(k, str(len(v))) for k, v in got.items()], columns=["date", "banned"])]).sort_values("date")
        ban.to_csv(BF, index=False); ses.to_csv(SF, index=False)
    else: note.append("ban list: nothing readable")
    # 3 one-minute gaps
    P = D + "/fills.parquet"; fo = pd.read_parquet(P) if os.path.exists(P) else None
    try:
        q = near(fut[fut.DATE >= pd.Timestamp(FILLS_FROM)]); q = q[(q.DATE >= pd.Timestamp(today - dt.timedelta(days=30))) & (q.EXPIRY >= pd.Timestamp(today))]   # an expired contract can no longer be asked for
        if fo is not None: done = set(zip(fo.DATE[fo.fit], fo.SYMBOL[fo.fit])); q = q[[k not in done for k in zip(q.DATE, q.SYMBOL)]]
        out, bad, run = [], 0, 0
        for tok, g in sorted(q.groupby("TOKEN"), key=lambda z: (z[1].DATE.max(), len(z[1])), reverse=True):     # newest session first
            if run >= 15: note.append("one-minute source refused 15 contracts in a row, stopped"); break
            C = []; a, b = g.DATE.min().date(), g.DATE.max().date()
            urls = [HIST.format(tok, b, a)] + ([INTRA.format(tok)] if b == today else [])
            for u in urls:
                r = get(s, u, 2)
                if isinstance(r, bytes):
                    try: C += json.loads(r)["data"]["candles"]
                    except Exception: pass
                time.sleep(.12)
            C = list({x[0]: x for x in C}.values()); k = 0
            for row in g.itertuples():
                try: z = gaps(C, row)
                except Exception: z = None                                      # one malformed answer must not lose the other contracts
                if z: out.append(z); k += 1
                else: bad += 1
            run = 0 if k else run + 1
        if out: save(pd.concat([x for x in [fo, pd.DataFrame(out)] if x is not None], ignore_index=True).drop_duplicates(["DATE", "SYMBOL"], keep="last").sort_values(["DATE", "SYMBOL"]), P)
        note.append(f"one-minute prices: {len(out)} added, {sum(not x['fit'] for x in out)} incomplete (asked again next time), {bad} missing")
    except Exception as e: note.append(f"one-minute prices: {type(e).__name__} {e}")
    fl = pd.read_parquet(P) if os.path.exists(P) else None
    L = dict(run=now.strftime("%Y-%m-%d %H:%M IST"), futures=str(fut.DATE.max().date()), ban=str(ses.date.max()) if len(ses) else None, fills=str(fl.DATE.max().date()) if fl is not None else None, notes=note)
    json.dump(L, open(D + "/LAST.json", "w"), indent=1); print(json.dumps(L, indent=1)); return rc
if __name__ == "__main__": sys.exit(main())

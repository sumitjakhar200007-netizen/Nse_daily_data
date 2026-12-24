"""Public market data only: 5-minute NSE cash candles from Upstox's open historical-candle address, one month per request, one request at a time.
stocks.csv: ISIN list. Run: python3 candles/fetch_candles.py [probe]. Env FIRST (default 2022-01), SHARD "i/n". Output: out/*.parquet (ISIN, ts, o, h, l, c, v), out/log.json"""
import os, sys, time, json, datetime as dt, requests, pandas as pd
URL = "https://api.upstox.com/v3/historical-candle/NSE_EQ%7C{}/minutes/5/{}/{}"          # to, from
GAP = .92                                                                              # seconds between requests: under 2,000 in 30 minutes
s = requests.Session(); s.headers.update({"Accept": "application/json", "User-Agent": "Mozilla/5.0"}); last = [0.]; codes = {}
def get(isin, a, b):
    for k in range(4):
        time.sleep(max(0, last[0] + GAP - time.time())); last[0] = time.time()
        try: r = s.get(URL.format(isin, b, a), timeout=60)
        except Exception as e: codes["err"] = codes.get("err", 0) + 1; time.sleep(5 * (k + 1)); continue
        codes[r.status_code] = codes.get(r.status_code, 0) + 1
        if r.status_code == 200: return r.json()["data"]["candles"]
        if r.status_code == 429: time.sleep(int(r.headers.get("Retry-After", 60 * (k + 1)))); continue
        if r.status_code in (400, 404): return r.text[:300]
        time.sleep(5 * (k + 1))
    return "gave up"
def months(first):
    d = dt.date.fromisoformat(first + "-01"); t = dt.date.today()
    while d <= t: n = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1); yield d, min(n - dt.timedelta(days=1), t); d = n
def frame(isin, c): return pd.DataFrame([[isin, *x[:6]] for x in c], columns=["ISIN", "ts", "o", "h", "l", "c", "v"])
os.makedirs("out", exist_ok=True)
if sys.argv[1:] == ["probe"]:
    F = []
    for a, b in [("2026-12-01", "2026-12-24"), ("2026-06-01", "2026-06-30"), ("2024-10-14", "2024-11-08"), ("2022-01-01", "2022-01-31"), ("2021-12-01", "2021-12-31"), ("2024-01-01", "2024-03-31")]:
        c = get("INE002A01018", a, b); print(a, b, len(c) if isinstance(c, list) else c, c[:1] if isinstance(c, list) else "")
        if isinstance(c, list) and c: F.append(frame("INE002A01018", c))
    x = pd.concat(F).drop_duplicates("ts"); x["day"] = x.ts.str[:10]; x.to_parquet("out/probe.parquet", index=False)
    print(x.sort_values("ts").groupby("day").agg(n=("ts", "size"), first=("ts", "first"), last=("ts", "last"), o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"), v=("v", "sum")).to_string()); print(codes); sys.exit()

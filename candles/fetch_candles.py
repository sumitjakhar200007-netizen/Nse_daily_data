"""Public market data only: 5-minute NSE cash candles from Upstox's open historical-candle address, one month per request, one request at a time.
stocks.csv: ISIN list, optionally "ISIN,first month,last month". Run: python3 candles/fetch_candles.py [probe]. Env FIRST (default 2022-01), SHARD "i/n". Output: out/*.parquet (ISIN, ts, o, h, l, c, v), out/log.json"""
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
# full run: newest month first, stop after 3 empty months in a row; 25 stocks a file, pushed as each file is finished
import subprocess
D = "data"; T0 = time.time(); rows = [x.strip().split(",") for x in open("candles/stocks.csv").read().split()[1:]]; ids = [r[0] for r in rows]; span = {r[0]: r[1:] for r in rows if len(r) == 3}; log = {}
def pack(x):
    p = lambda k: (pd.to_numeric(x[k]) * 100).round().astype("int32"); o, h, l, c = p("o"), p("h"), p("l"), p("c")
    return pd.DataFrame({"ISIN": x.ISIN.astype("category"), "t": (pd.to_datetime(x.ts.str[:16]).astype("datetime64[s]").astype("int64") // 60).astype("int32"), "o": o, "c": c, "hx": h - o.where(o > c, c), "lx": o.where(o < c, c) - l})   # paise; hx = high above the body, lx = low below it; t = IST minutes since 1970
def push(msg):
    for k in range(4):
        if subprocess.run(f'cd {D} && git add -A && (git diff --cached --quiet || git commit -qm "{msg}") && git push -q origin HEAD:stock-candles-data', shell=True).returncode == 0: return
        time.sleep(10)
    sys.exit("PUSH FAILED")
for n in range(0, len(ids), 25):
    f = f"{D}/c{n // 25:02d}.parquet"
    if os.path.exists(f): continue
    if time.time() - T0 > 325 * 60: print("time is up, run again"); break
    P = []
    for i in ids[n:n + 25]:
        F, empty, bad = [], 0, []
        f0, l0 = span.get(i, [os.environ.get("FIRST", "2022-01"), "9999-12"])
        for a, b in reversed([m for m in months(f0) if m[0].isoformat()[:7] <= l0]):
            c = get(i, a.isoformat(), b.isoformat())
            if isinstance(c, str):
                bad.append([a.isoformat(), c[:120]])
                if len(bad) >= 3 and not F: break
                continue
            empty = 0 if c else empty + 1
            if c: F.append(frame(i, c))
            elif empty >= 3: break
        log[i] = dict(months=len(F), bad=bad)
        if F: P.append(pd.concat(F).drop_duplicates("ts").sort_values("ts"))
    if P:
        x = pack(pd.concat(P, ignore_index=True)); x.to_parquet(f, compression="zstd", compression_level=15, index=False, use_dictionary=["ISIN"], column_encoding={k: "DELTA_BINARY_PACKED" for k in ("t", "o", "c", "hx", "lx")})
    json.dump(dict(codes={str(k): v for k, v in codes.items()}, minutes=round((time.time() - T0) / 60), stocks=log), open(f"{D}/log_{n // 25:02d}.json", "w"), indent=0)
    push(f"5-minute candles, part {n // 25}"); print(n + 25, "stocks", round((time.time() - T0) / 60), "min", codes, flush=True)

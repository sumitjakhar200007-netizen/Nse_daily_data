"""Public market data only: the opening and closing minutes of 5-minute NSE cash candles, with volume, one ISIN and month per request, one request at a time.
close_list.csv: header, then "ISIN,other ISIN of the same share,YYYY-MM" (the other one is tried only if the first has nothing for that month).
Output on the data branch: tNNN.parquet = bars starting up to 09:25 or from 14:50 (ISIN = first column, t = IST minutes since 1970, prices in paise, v = shares),
sNNN.parquet = one row a day (first and last bar, bars, open, high, low, close, volume), tlog_NNN.json. Finished parts are skipped, so it can be run again."""
import os, sys, json, time, datetime as dt, pandas as pd
sys.argv = sys.argv[:1]; src = open("candles/fetch_candles.py").read().split("os.makedirs")[0]; exec(src)      # same address, pace and retries as the first download
import subprocess
D = "data"; T0 = time.time(); N = 400; rows = [x.split(",") for x in open("candles/close_list.csv").read().split()[1:]]
def push(msg):
    for k in range(4):
        if subprocess.run(f'cd {D} && git add -A && (git diff --cached --quiet || git commit -qm "{msg}") && git push -q origin HEAD:stock-candles-data', shell=True).returncode == 0: return
        time.sleep(10)
    sys.exit("PUSH FAILED")
for n in range(0, len(rows), N):
    k = n // N; f = f"{D}/t{k:03d}.parquet"
    if os.path.exists(f): continue
    if time.time() - T0 > 315 * 60: print("time is up, run again"); break
    B, S, log = [], [], []
    for i, j, m in rows[n:n + N]:
        a = dt.date.fromisoformat(m + "-01"); b = min((a.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1), dt.date.today()); why = []
        for q in dict.fromkeys([i, j]):
            c = get(q, a.isoformat(), b.isoformat())
            if isinstance(c, list) and c: break
            why.append([q, c[:100] if isinstance(c, str) else "empty"]); c = None
        if why: log.append([i, m, why, bool(c)])
        if not c: continue
        x = pd.DataFrame([[*r[:6]] for r in c], columns=["ts", "o", "h", "l", "c", "v"]).drop_duplicates("ts"); s_ = pd.to_datetime(x.ts.str[:16]); x["t"] = (s_.astype("datetime64[s]").astype("int64") // 60).astype("int32")
        for p in "ohlc": x[p] = (pd.to_numeric(x[p]) * 100).round().astype("int32")
        x["v"] = pd.to_numeric(x.v).astype("int64"); x.insert(0, "ISIN", i); x = x.sort_values("t"); g = x.groupby(x.t // 1440)
        S.append(pd.DataFrame({"ISIN": i, "first": g.t.first(), "last": g.t.last(), "n": g.t.size().astype("int16"), "o": g.o.first(), "h": g.h.max(), "l": g.l.min(), "c": g.c.last(), "v": g.v.sum()}).reset_index(drop=True))
        z = x.t % 1440; B.append(x[(z <= 565) | (z >= 890)].drop(columns="ts"))
    if B:
        pd.concat(S, ignore_index=True).to_parquet(f"{D}/s{k:03d}.parquet", compression="zstd", index=False); pd.concat(B, ignore_index=True).to_parquet(f, compression="zstd", index=False)
    json.dump(dict(codes={str(q): v for q, v in codes.items()}, minutes=round((time.time() - T0) / 60), asked=min(N, len(rows) - n), notes=log), open(f"{D}/tlog_{k:03d}.json", "w"), indent=0)
    push(f"Opening and closing 5-minute bars, part {k}"); print(n + N, "of", len(rows), round((time.time() - T0) / 60), "min", codes, flush=True)

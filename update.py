"""Append missing NSE sessions (EQ/BE) to eqbe_2026.parquet. Bootstraps from 2026-01-01 if the file is absent.
Run: python3 update.py   (needs requests, pandas, pyarrow; must run where nseindia.com is reachable, e.g. GitHub Actions)"""
import os, sys, datetime as dt, subprocess, pandas as pd
F = "eqbe_2026.parquet"; cols = ["Date", "Symbol", "Series", "ISIN", "Open", "High", "Low", "Close", "PrevClose", "Volume", "TradedValue"]
today = (dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)).date()
old = pd.read_parquet(F) if os.path.exists(F) else None
start = (old.Date.max().date() + dt.timedelta(days=1)) if old is not None else dt.date(2026, 1, 1)
if start > today: print("up to date:", old.Date.max().date()); sys.exit(0)
env = dict(os.environ, BHAV_CSV="/tmp/new.csv")
if os.path.exists("/tmp/new.csv"): os.remove("/tmp/new.csv")
subprocess.run([sys.executable, "fetch_bhav.py", str(start), str(today)], env=env, check=True)
if not os.path.exists("/tmp/new.csv"): print("no new session (holiday or not yet published)"); sys.exit(0)
new = pd.read_csv("/tmp/new.csv", usecols=cols, parse_dates=["Date"], low_memory=False); new = new[new.Series.isin(["EQ", "BE"])]; new["ISIN"] = new.ISIN.astype(str)
P = pd.concat([x for x in (old, new) if x is not None], ignore_index=True).drop_duplicates(["Date", "Symbol", "Series"], keep="last").sort_values(["Symbol", "Date"])
P.to_parquet(F, compression="zstd", index=False)
open("LAST_SESSION.txt", "w").write(str(P.Date.max().date()) + "\n")
print("eqbe_2026: %d rows, last session %s (was %s)" % (len(P), P.Date.max().date(), old.Date.max().date() if old is not None else "none"))

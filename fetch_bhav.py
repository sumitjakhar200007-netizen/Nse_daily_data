#!/usr/bin/env python3
"""Download NSE cash-market bhavcopy (UDiFF format) and write it in our project CSV layout.
Run on YOUR computer (the cloud workspace cannot reach nseindia.com). Needs: pip install requests pandas
Usage:
  python fetch_bhav.py                    # latest weekday not yet in bhav_2026.csv (after ~6:30 pm IST)
  python fetch_bhav.py 2026-11-20         # one date
  python fetch_bhav.py 2026-11-17 2026-11-20   # date range
Output: bhav_2026.csv (appended, de-duplicated by Date+Symbol+Series).
Drive: in Colab it saves to My Drive/Share Market/bhav_2026.csv automatically. On a computer, set BHAV_CSV to a path inside your
'Google Drive for desktop' folder, e.g.  BHAV_CSV="G:/My Drive/Share Market/bhav_2026.csv" python fetch_bhav.py
Columns: Date,Symbol,Series,ISIN,Open,High,Low,Close,PrevClose,Volume,TradedValue,Trades,SourceFormat,is_equity,is_sme
"""
import sys, io, time, zipfile, datetime as dt, os
import requests, pandas as pd

def _out_path():
    p = os.environ.get("BHAV_CSV")            # explicit path wins (e.g. a Google Drive for desktop folder)
    if p: return p
    try:                                      # Google Colab: mount Drive and keep the CSV in My Drive/Share Market/
        from google.colab import drive; drive.mount("/content/drive")
        d = "/content/drive/MyDrive/Share Market"; os.makedirs(d, exist_ok=True); return d + "/bhav_2026.csv"
    except ImportError:
        return "bhav_2026.csv"
OUT = _out_path()
URL = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{d}_F_0000.csv.zip"
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
       "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9", "Referer": "https://www.nseindia.com/all-reports"}
EQ = {"EQ", "BE", "BZ", "SM", "ST", "BL", "IL"}; SME = {"SM", "ST"}

def fetch(day):
    s = requests.Session(); s.headers.update(HDR)
    try: s.get("https://www.nseindia.com", timeout=15)          # cookie warm-up
    except Exception: pass
    for k in range(4):
        r = s.get(URL.format(d=day.strftime("%Y%m%d")), timeout=60)
        if r.status_code == 200 and r.content[:2] == b"PK":
            z = zipfile.ZipFile(io.BytesIO(r.content)); return pd.read_csv(z.open(z.namelist()[0]))
        if r.status_code == 404: return None                     # holiday / not published yet
        time.sleep(3 * (k + 1))
    raise RuntimeError("download failed %s (HTTP %s)" % (day, r.status_code))

def convert(raw, day):
    d = raw[raw["FinInstrmTp"].isin(["STK", "ETF"]) | raw["SctySrs"].notna()] if "FinInstrmTp" in raw else raw
    o = pd.DataFrame({"Date": day.strftime("%Y-%m-%d"), "Symbol": d["TckrSymb"], "Series": d["SctySrs"], "ISIN": d["ISIN"],
        "Open": d["OpnPric"], "High": d["HghPric"], "Low": d["LwPric"], "Close": d["ClsPric"], "PrevClose": d["PrvsClsgPric"],
        "Volume": d["TtlTradgVol"], "TradedValue": d["TtlTrfVal"], "Trades": d["TtlNbOfTxsExctd"], "SourceFormat": 3})
    o["is_equity"] = o.Series.isin(EQ); o["is_sme"] = o.Series.isin(SME)
    return o

def main(a):
    old = pd.read_csv(OUT) if os.path.exists(OUT) else None
    if len(a) == 0:
        last = pd.Timestamp(old.Date.max()).date() if old is not None else dt.date.today() - dt.timedelta(days=5)
        days = [last + dt.timedelta(n) for n in range(1, (dt.date.today() - last).days + 1)]
    else:
        s, e = dt.date.fromisoformat(a[0]), dt.date.fromisoformat(a[-1]); days = [s + dt.timedelta(n) for n in range((e - s).days + 1)]
    new = []
    for d in days:
        if d.weekday() >= 5: continue
        raw = fetch(d)
        if raw is None: print(d, "no file (holiday or not yet published)"); continue
        c = convert(raw, d); new.append(c); print(d, len(c), "rows")
    if not new: print("nothing new"); return
    df = pd.concat(([old] if old is not None else []) + new, ignore_index=True)
    df = df.drop_duplicates(["Date", "Symbol", "Series"], keep="last").sort_values(["Date", "Symbol"])
    df.to_csv(OUT, index=False); print("wrote", OUT, len(df), "rows, last date", df.Date.max())

if __name__ == "__main__": main(sys.argv[1:])

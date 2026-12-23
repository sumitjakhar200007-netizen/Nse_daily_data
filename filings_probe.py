#!/usr/bin/env python3
"""Checks which dated results filings NSE and BSE still serve publicly for a few listed and delisted companies. A handful of requests, paced; market data only."""
import argparse, datetime as dt, json, os, re, sys, time

try:
    import requests
except ImportError:
    sys.exit("needs: pip install requests")

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
PAUSE = 1.5  # seconds between requests: a handful of calls, never a crawl

COMPANIES = [  # (label, role, nse_symbol, bse_code, listed-window start, end) - window = fiscal years to look in
    ("Infosys", "control", "INFY", "500209", dt.date(2017, 4, 1), dt.date(2019, 3, 31)),
    ("Kriti Industries", "control-microcap", "KRITI", "526423", dt.date(2017, 4, 1), dt.date(2019, 3, 31)),
    ("Mindtree", "delisted", "MINDTREE", "532819", dt.date(2017, 4, 1), dt.date(2022, 3, 31)),
    ("Hexaware (old listing)", "delisted", "HEXAWARE", "532129", dt.date(2016, 4, 1), dt.date(2019, 12, 31)),
]
OLD_CUTOFF = dt.date(2018, 4, 1)

BSE_ANN = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
BSE_ATT = ["https://www.bseindia.com/xml-data/corpfiling/AttachHis/{}", "https://www.bseindia.com/xml-data/corpfiling/AttachLive/{}"]
NSE_HOME = "https://www.nseindia.com"
NSE_RES = "https://www.nseindia.com/api/corporates-financial-results"
NSE_ANN = "https://www.nseindia.com/api/corporate-announcements"

DATE_PATTERNS = [  # (regex, strptime format) for the date strings these APIs are known or likely to use
    (r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", "%Y-%m-%dT%H:%M"),
    (r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", "%Y-%m-%d %H:%M"),
    (r"\d{2}-[A-Za-z]{3}-\d{4} \d{2}:\d{2}", "%d-%b-%Y %H:%M"),
    (r"\d{2}-\d{2}-\d{4} \d{2}:\d{2}", "%d-%m-%Y %H:%M"),
    (r"\d{4}-\d{2}-\d{2}", "%Y-%m-%d"),
    (r"\d{2}-[A-Za-z]{3}-\d{4}", "%d-%b-%Y"),
    (r"\d{2}-\d{2}-\d{4}", "%d-%m-%Y"),
]


def parse_date(v):
    """Return (date, has_time) for the first date found in a string value, else (None, False)."""
    if not isinstance(v, str):
        return None, False
    for rx, fmt in DATE_PATTERNS:
        m = re.search(rx, v)
        if m:
            try:
                d = dt.datetime.strptime(m.group(0), fmt)
                return d.date(), ("%H" in fmt)
            except ValueError:
                continue
    return None, False


def date_fields(row):
    """All (key, raw, date, has_time) in a row that look like dates."""
    out = []
    for k, v in row.items():
        d, t = parse_date(v)
        if d:
            out.append((k, v, d, t))
    return out


class Log:
    def __init__(self):
        self.lines, self.calls = [], 0

    def add(self, s=""):
        print(s)
        self.lines.append(s)


def get(session, url, log, **kw):
    time.sleep(PAUSE)
    log.calls += 1
    try:
        r = session.get(url, timeout=30, **kw)
        return r, None
    except Exception as e:  # network refusal, DNS, timeout: reported, never fatal
        return None, "%s: %s" % (type(e).__name__, str(e)[:160])


def rows_of(js):
    """Pull the list of records out of the JSON shapes these endpoints use."""
    if isinstance(js, list):
        return [r for r in js if isinstance(r, dict)]
    if isinstance(js, dict):
        for k in ("Table", "data", "Data", "rows"):
            if isinstance(js.get(k), list):
                return [r for r in js[k] if isinstance(r, dict)]
    return []


def in_window(fields, lo, hi):
    return [f for f in fields if lo <= f[2] <= hi]


def try_doc(session, urls, log):
    """Download the first URL that works; return (url, status, bytes) or (None, msg, 0)."""
    last = "no url"
    for u in urls:
        r, err = get(session, u, log)
        if err:
            last = err
            continue
        if r.status_code == 200 and len(r.content) > 1024:
            return u, 200, len(r.content)
        last = "HTTP %s, %d bytes" % (r.status_code, len(r.content))
    return None, last, 0


def probe_bse(session, comp, log, out):
    label, role, _, code, lo, hi = comp
    res = {"exchange": "BSE", "company": label, "role": role, "code": code}
    if not code:
        res["status"] = "skipped (no verified BSE code)"
        return res
    params = {"pageno": 1, "strCat": "Result", "strPrevDate": lo.strftime("%Y%m%d"), "strScrip": code,
              "strSearch": "P", "strToDate": hi.strftime("%Y%m%d"), "strType": "C", "subcategory": "-1"}
    r, err = get(session, BSE_ANN, log, params=params)
    if err:
        res["status"] = "request failed: " + err
        return res
    res["http"] = r.status_code
    try:
        js = r.json()
    except ValueError:
        res["status"] = "not JSON (%d bytes): %s" % (len(r.content), r.text[:120].replace("\n", " "))
        return res
    rows = rows_of(js)
    res["rows"] = len(rows)
    res["keys"] = sorted(rows[0].keys()) if rows else (sorted(js.keys()) if isinstance(js, dict) else [])
    dated = [(row, in_window(date_fields(row), lo, hi)) for row in rows]
    dated = [(row, f) for row, f in dated if f]
    res["rows_in_window"] = len(dated)
    res["has_time"] = any(t for _, f in dated for (_, _, _, t) in f)
    if dated:
        row, f = dated[0]
        res["sample"] = {k: row.get(k) for k in list(row)[:12]}
        res["sample_dates"] = [(k, raw) for k, raw, _, _ in f]
        # attachment: try every row until one downloads; old ones live under AttachHis
        for row, f in dated[:5]:
            att = row.get("ATTACHMENTNAME") or row.get("AttachmentName") or ""
            if not att:
                continue
            url, st, n = try_doc(session, [b.format(att) for b in BSE_ATT], log)
            if url:
                res["doc"] = {"url": url, "bytes": n, "filed": str(min(x[2] for x in f))}
                break
            res["doc_error"] = st
    res["status"] = "ok"
    return res


def probe_nse(session, comp, log, out):
    label, role, sym, _, lo, hi = comp
    res = {"exchange": "NSE", "company": label, "role": role, "code": sym}
    calls = [
        ("results", NSE_RES, {"index": "equities", "symbol": sym, "period": "Quarterly"}),
        ("announcements", NSE_ANN, {"index": "equities", "symbol": sym,
                                    "from_date": lo.strftime("%d-%m-%Y"), "to_date": hi.strftime("%d-%m-%Y")}),
    ]
    for name, url, params in calls:
        sub = {}
        r, err = get(session, url, log, params=params)
        if err:
            sub["status"] = "request failed: " + err
            res[name] = sub
            continue
        sub["http"] = r.status_code
        try:
            js = r.json()
        except ValueError:
            sub["status"] = "not JSON (%d bytes): %s" % (len(r.content), r.text[:120].replace("\n", " "))
            res[name] = sub
            continue
        rows = rows_of(js)
        if name == "announcements":  # keep only results-type announcements
            rows = [x for x in rows if re.search(r"result", json.dumps(x), re.I)]
        sub["rows"] = len(rows)
        sub["keys"] = sorted(rows[0].keys()) if rows else (sorted(js.keys()) if isinstance(js, dict) else [])
        dated = [(row, in_window(date_fields(row), lo, hi)) for row in rows]
        dated = [(row, f) for row, f in dated if f]
        sub["rows_in_window"] = len(dated)
        sub["has_time"] = any(t for _, f in dated for (_, _, _, t) in f)
        if dated:
            row, f = dated[0]
            sub["sample"] = {k: row.get(k) for k in list(row)[:12]}
            sub["sample_dates"] = [(k, raw) for k, raw, _, _ in f]
            for row, f in dated[:5]:
                links = [v for v in row.values() if isinstance(v, str) and v.startswith("http")
                         and re.search(r"\.(xml|pdf|zip|html?)(\?|$)", v, re.I)]
                if not links:
                    continue
                u, st, n = try_doc(session, links[:2], log)
                if u:
                    sub["doc"] = {"url": u, "bytes": n, "filed": str(min(x[2] for x in f))}
                    break
                sub["doc_error"] = st
        sub["status"] = "ok"
        res[name] = sub
    return res


def verdict(results):
    v = {}
    for ex in ("BSE", "NSE"):
        rs = [r for r in results if r["exchange"] == ex]
        def parts(r):
            return [r] if ex == "BSE" else [r.get("results", {}), r.get("announcements", {})]
        ctrl = [p for r in rs if r["role"] == "control" for p in parts(r)]
        if not any(p.get("rows_in_window", 0) > 0 for p in ctrl):
            v[ex] = "INCONCLUSIVE (live control returned no dated results rows: endpoint or access problem)"
            continue
        ok = []
        for r in rs:
            if r["role"] != "delisted":
                continue
            ps = parts(r)
            ok.append(any(p.get("rows_in_window", 0) > 0 for p in ps) and any(p.get("has_time") for p in ps)
                      and any(p.get("doc") for p in ps))
        v[ex] = "PASS" if ok and all(ok) else "FAIL"
    docs = [p["doc"] for r in results for p in ([r] + [r.get("results", {}), r.get("announcements", {})]) if p.get("doc")]
    old = [d for d in docs if dt.date.fromisoformat(d["filed"]) < OLD_CUTOFF]
    v["old_originals"] = ("PASS (%s)" % old[0]["url"]) if old else ("FAIL" if docs else "INCONCLUSIVE (no document downloaded at all)")
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "pit_probe_out"))
    ap.add_argument("--extra-bse", nargs="*", default=[], help="extra delisted BSE scrip codes")
    ap.add_argument("--extra-nse", nargs="*", default=[], help="extra delisted NSE symbols")
    a = ap.parse_args()
    comps = list(COMPANIES)
    for c in a.extra_bse:
        comps.append(("extra BSE " + c, "delisted", None, c, dt.date(2012, 4, 1), dt.date(2024, 3, 31)))
    for s in a.extra_nse:
        comps.append(("extra NSE " + s, "delisted", s, None, dt.date(2012, 4, 1), dt.date(2024, 3, 31)))

    log = Log()
    started = dt.datetime.now(dt.timezone.utc)
    log.add("# PIT probe %s UTC\n" % started.strftime("%Y-%m-%d %H:%M"))
    log.add("Field names are as returned by the exchanges.\n")

    bse = requests.Session()
    bse.headers.update({"User-Agent": UA, "Accept": "application/json, text/plain, */*",
                        "Referer": "https://www.bseindia.com/", "Origin": "https://www.bseindia.com"})
    nse = requests.Session()
    nse.headers.update({"User-Agent": UA, "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9",
                        "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-financial-results"})
    r, err = get(nse, NSE_HOME, log)  # cookie warm-up, as fetch_bhav.py does
    log.add("NSE warm-up: %s\n" % (err or "HTTP %s" % r.status_code))

    results = []
    for c in comps:
        if c[3]:
            results.append(probe_bse(bse, c, log, None))
        if c[2]:
            results.append(probe_nse(nse, c, log, None))

    log.add("## Per company\n")
    for res in results:
        log.add("### %s %s (%s, %s)\n" % (res["exchange"], res["company"], res["role"], res["code"]))
        log.add("```json\n" + json.dumps(res, indent=1, default=str)[:4000] + "\n```\n")
    v = verdict(results)
    log.add("## Verdict\n")
    for k, s in v.items():
        log.add("- **%s:** %s" % (k, s))
    log.add("\n%d requests, %.0f s." % (log.calls, (dt.datetime.now(dt.timezone.utc) - started).total_seconds()))

    os.makedirs(a.out_dir, exist_ok=True)
    path = os.path.join(a.out_dir, "probe_%s.md" % started.strftime("%Y%m%dT%H%M%SZ"))
    with open(path, "x", encoding="utf-8") as fh:  # "x": never overwrite an earlier probe's evidence
        fh.write("\n".join(log.lines) + "\n")
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as fh:
            fh.write("\n".join(log.lines) + "\n")
    print("\nwrote", path)


if __name__ == "__main__":
    main()

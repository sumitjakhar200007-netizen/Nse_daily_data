"""Checks how far back NSE's public results listing goes, and what the filings contain. Paced requests; market data only."""
import collections, datetime as dt, json, re, sys, time, requests
S = requests.Session(); S.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36", "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9", "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-financial-results"})
A = "https://www.nseindia.com/api/corporates-financial-results"; N = [0]
def get(u, **p):
    time.sleep(1.5); N[0] += 1
    try: return S.get(u, params=p or None, timeout=60)
    except Exception as e: print("ERR", type(e).__name__, str(e)[:100]); return None
def rows(**p):
    r = get(A, **p)
    if r is None: return []
    try: j = r.json()
    except ValueError: print("not json", r.status_code, r.text[:80].replace("\n", " ")); return []
    return j if isinstance(j, list) else j.get("data", []) or []
get("https://www.nseindia.com"); bc = lambda x: (x.get("broadCastDate") or x.get("filingDate") or "")
print("== A"); by = {}
for y in range(2010, 2027):
    for m, d in ((2, 28), (5, 31), (8, 31), (11, 30)):
        if (y, m) > (2026, 11): continue
        R = rows(index="equities", from_date="01-%02d-%d" % (m, y), to_date="%02d-%02d-%d" % (d, m, y), period="Quarterly"); by[y, m] = R
        print(y, m, "rows", len(R), "companies", len({x.get("symbol") for x in R}), "xml", sum(str(x.get("xbrl", "")).endswith(".xml") for x in R), "formats", dict(collections.Counter(x.get("format") for x in R)), "| first", bc(R[0]) if R else "", "| last", bc(R[-1]) if R else "")
print("== B")
PAT = {"sales": r"RevenueFromOperations|net_?sale|income_?from_?oper|Revenue", "profit": r"ProfitLossForPeriod|net_?pro|ProfitLoss|PAT", "capital": r"PaidUpValueOfEquityShareCapital|paid_?up|face_?val", "networth": r"EquityAttributableToOwners|OtherEquity|TotalEquity|ReserveExcluding|reserv|NetWorth"}
for y in range(2010, 2027):
    R = by.get((y, 5)) or []; R = [x for x in R if "31-Mar" in str(x.get("toDate"))] or R
    if not R: print(y, "no rows"); continue
    for x in (R[0], R[len(R) // 2], R[-1]):
        u = str(x.get("xbrl") or ""); how = "xml"; r = None
        if u.startswith("http") and u.endswith(".xml"): r = get(u)
        else:
            how = "detail"; r = get(A + "-data", index="equities", params=x.get("params"), seq_id=x.get("seqNumber"), industry=x.get("industry") or "-", frOldNewFlag=x.get("oldNewFlag") or "", ind=x.get("indAs") or "N", format=x.get("format") or "New")
        t = r.text if r is not None else ""
        print(y, x.get("symbol"), how, r.status_code if r is not None else None, len(t), {k: bool(re.search(p, t, re.I)) for k, p in PAT.items()}, bc(x), "|", x.get("resultDetailedDataLink"))
        if how == "detail": print("   ", re.sub(r"\s+", " ", t[:700]))
print("== C"); ok = 0
for s in sys.argv[1:]:
    R = rows(index="equities", symbol=s, period="Quarterly"); D = [bc(x) for x in R if re.search(r"\d\d:\d\d", bc(x))]; ok += bool(D)
    print(s, len(R), "timed", len(D), "| newest", D[0] if D else "", "| oldest", D[-1] if D else "")
print("C total", ok, "of", len(sys.argv) - 1, "| requests", N[0])

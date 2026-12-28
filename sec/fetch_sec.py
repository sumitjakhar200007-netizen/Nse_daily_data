"""One-off: SEC Financial Statement Data Sets, 2009Q1 on, kept as filed (point in time).
Keeps 10-K / 10-Q family filings and the tags below, whole-company rows only. Resumable."""
import io, json, os, re, subprocess, sys, time, zipfile, hashlib, warnings
import pandas as pd, requests

CONTACT = os.environ.get("SEC_CONTACT", "").strip()   # private repo setting; sent to the SEC only, never printed or saved
if "@" not in CONTACT: sys.exit("SEC_CONTACT is missing or not an email")
SEC_UA = {"User-Agent": "filings research " + CONTACT, "Accept-Encoding": "gzip, deflate"}
GEN_UA = {"User-Agent": "filings-research-client/1.0"}
OUT = "data/sec"; os.makedirs(OUT, exist_ok=True); os.makedirs("data/french", exist_ok=True)
TAGS = set("""EarningsPerShareDiluted EarningsPerShareBasic EarningsPerShareBasicAndDiluted
IncomeLossFromContinuingOperationsPerDilutedShare IncomeLossFromContinuingOperationsPerBasicShare
IncomeLossFromContinuingOperationsPerBasicAndDilutedShare NetIncomeLoss ProfitLoss
NetIncomeLossAvailableToCommonStockholdersBasic NetIncomeLossAvailableToCommonStockholdersDiluted
IncomeLossFromContinuingOperations Assets AssetsCurrent Liabilities LiabilitiesCurrent
LiabilitiesAndStockholdersEquity StockholdersEquity
StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest PreferredStockValue
LongTermDebt LongTermDebtNoncurrent LongTermDebtCurrent LongTermDebtAndCapitalLeaseObligations
LongTermDebtAndCapitalLeaseObligationsCurrent LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities
DebtCurrent DebtLongtermAndShorttermCombinedAmount DebtAndCapitalLeaseObligations ShortTermBorrowings
OtherShortTermBorrowings CommercialPaper LineOfCredit LinesOfCreditCurrent LongTermLineOfCredit
NotesPayable NotesPayableCurrent LongTermNotesPayable NotesPayableRelatedPartiesClassifiedCurrent
OtherNotesPayable OtherNotesPayableCurrent OtherLongTermNotesPayable NotesAndLoansPayable
NotesAndLoansPayableCurrent LongTermNotesAndLoans LoansPayable LoansPayableCurrent LongTermLoansPayable
SeniorNotes SeniorLongTermNotes SeniorNotesCurrent ConvertibleNotesPayable ConvertibleNotesPayableCurrent
ConvertibleLongTermNotesPayable ConvertibleDebt ConvertibleDebtCurrent ConvertibleDebtNoncurrent
SecuredDebt SecuredLongTermDebt SecuredDebtCurrent UnsecuredDebt UnsecuredLongTermDebt SubordinatedDebt
SubordinatedLongTermDebt LongTermLoansFromBank BankLoans OtherLongTermDebt OtherLongTermDebtNoncurrent
DebtInstrumentCarryingAmount JuniorSubordinatedNotes MediumtermNotes MediumtermNotesNoncurrent
CapitalLeaseObligations CapitalLeaseObligationsCurrent CapitalLeaseObligationsNoncurrent
FinanceLeaseLiability FinanceLeaseLiabilityCurrent FinanceLeaseLiabilityNoncurrent InterestExpense
CashAndCashEquivalentsAtCarryingValue Cash CashCashEquivalentsAndShortTermInvestments
CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents ShortTermInvestments MarketableSecuritiesCurrent
AvailableForSaleSecuritiesCurrent AvailableForSaleSecuritiesDebtSecuritiesCurrent MarketableSecurities
InventoryNet InventoryFinishedGoods Revenues SalesRevenueNet SalesRevenueGoodsNet SalesRevenueServicesNet
RevenueFromContractWithCustomerExcludingAssessedTax RevenueFromContractWithCustomerIncludingAssessedTax
RevenuesNetOfInterestExpense CommonStockDividendsPerShareDeclared CommonStockDividendsPerShareCashPaid
PaymentsOfDividends PaymentsOfDividendsCommonStock PaymentsOfOrdinaryDividends PaymentsForRepurchaseOfCommonStock
StockRepurchasedDuringPeriodShares EntityCommonStockSharesOutstanding EntityPublicFloat
CommonStockSharesOutstanding CommonStockSharesIssued WeightedAverageNumberOfDilutedSharesOutstanding
WeightedAverageNumberOfSharesOutstandingBasic WeightedAverageNumberOfShareOutstandingBasicAndDiluted
NetCashProvidedByUsedInOperatingActivities PaymentsToAcquirePropertyPlantAndEquipment
OperatingIncomeLoss IncomeTaxExpenseBenefit
StockholdersEquityNoteStockSplitConversionRatio1""".split())
SUB = ["adsh", "cik", "name", "sic", "countryba", "form", "period", "fy", "fp", "fye", "filed", "accepted",
       "prevrpt", "detail", "instance", "nciks"]

def get(url, tries=4):
    r = None
    for i in range(tries):
        try:
            r = requests.get(url, headers=SEC_UA if url.startswith("https://www.sec.gov/") else GEN_UA, timeout=300, allow_redirects=False)
            if r.status_code in (200, 403, 404): return r
        except requests.RequestException as e:
            print("retry", url, type(e).__name__, flush=True)
        time.sleep(10 * (i + 1))
    return r

def push(msg):
    g = lambda *a: subprocess.run(["git", "-C", "data", *a], check=True)
    g("add", "-A")
    if subprocess.run(["git", "-C", "data", "diff", "--cached", "--quiet"]).returncode:
        g("commit", "-q", "-m", msg); g("push", "-q", "origin", "sec-filings-data")

mf = "data/manifest.json"
man = json.load(open(mf)) if os.path.exists(mf) else {}
quarters = [f"{y}q{q}" for y in range(2009, 2027) for q in (1, 2, 3, 4)]
missing = []
for n, q in enumerate(quarters):
    if q in man: continue
    r = get(f"https://www.sec.gov/files/dera/data/financial-statement-data-sets/{q}.zip")
    code = None if r is None else r.status_code
    if code == 403:
        print("REFUSED 403", q, flush=True); push("partial"); sys.exit(3)
    if code != 200:
        print("missing", q, code, flush=True); missing.append(q); continue
    z = zipfile.ZipFile(io.BytesIO(r.content))
    sub = pd.read_csv(z.open("sub.txt"), sep="\t", dtype=str, quoting=3, encoding="utf-8", encoding_errors="replace")
    extra = [c for c in sub.columns if "float" in c.lower()]
    sub = sub[sub.form.fillna("").str.startswith("10-")][[c for c in SUB + extra if c in sub.columns]]
    ok = set(sub.adsh); parts = []; total = 0; cols = None
    # a row with too many fields is broken at the source: it is left out and counted, never guessed at
    bad = []; warnings.simplefilter("always"); warnings.showwarning = lambda m, *k, **w: bad.append(str(m))
    for ch in pd.read_csv(z.open("num.txt"), sep="\t", dtype=str, quoting=3, chunksize=1_000_000,
                          encoding="utf-8", encoding_errors="replace", on_bad_lines="warn"):
        cols = list(ch.columns); total += len(ch)
        m = ch.adsh.isin(ok) & ch.tag.isin(TAGS)
        for c in ("coreg", "segments"):
            if c in ch.columns: m &= ch[c].isna()
        parts.append(ch.loc[m, ["adsh", "tag", "ddate", "qtrs", "uom", "value"]])
    num = pd.concat(parts, ignore_index=True)
    lines = [x for b in bad for x in re.findall(r"line (\d+): expected (\d+) fields, saw (\d+)", b.replace("Skipping line", "line"))]
    if bad: print("BROKEN ROWS", q, len(bad), lines[:20], flush=True)
    if len(lines) > 100: sys.exit(f"{q}: too many broken rows ({len(lines)})")
    num["value"] = pd.to_numeric(num.value, errors="coerce")
    num = num.dropna(subset=["value"])
    for c in ("ddate", "qtrs"): num[c] = pd.to_numeric(num[c], errors="coerce").astype("Int32")
    num = num.sort_values(["tag", "adsh", "ddate", "qtrs"]).astype({"adsh": "category", "tag": "category", "uom": "category"})
    sub.to_parquet(f"{OUT}/sub_{q}.parquet", compression="zstd", index=False)
    num.to_parquet(f"{OUT}/num_{q}.parquet", compression="zstd", index=False)
    man[q] = {"zip_bytes": len(r.content), "zip_sha256": hashlib.sha256(r.content).hexdigest(),
              "num_rows_in": total, "num_rows_kept": len(num), "filings_kept": len(sub), "num_columns": cols, "broken_rows": lines}
    json.dump(man, open(mf, "w"), indent=1)
    print(q, man[q]["zip_bytes"], total, len(num), len(sub), flush=True)
    if n % 4 == 3: push(f"filings to {q}")
    time.sleep(1)

r = get("https://www.sec.gov/files/company_tickers_exchange.json")
if r is not None and r.status_code == 200: open("data/company_tickers_exchange.json", "wb").write(r.content)
F = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
for f in ["F-F_Research_Data_Factors_CSV.zip", "F-F_Research_Data_Factors_daily_CSV.zip",
          "Portfolios_Formed_on_E-P_CSV.zip", "Portfolios_Formed_on_ME_CSV.zip",
          "Portfolios_Formed_on_D-P_CSV.zip", "6_Portfolios_ME_EP_2x3_CSV.zip", "F-F_Momentum_Factor_CSV.zip"]:
    r = get(F + f); ok = r is not None and r.status_code == 200
    print(f, None if r is None else r.status_code, flush=True)
    if ok: open("data/french/" + f, "wb").write(r.content)
push("filings complete")
print("MISSING", missing)

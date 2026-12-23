# Nse_daily_data
Public archive of NSE cash-market bhavcopy rows (EQ and BE series) for 2026, as one Parquet file, `eqbe_2026.parquet`
(columns: Date, Symbol, Series, ISIN, Open, High, Low, Close, PrevClose, Volume, TradedValue). Source: NSE's public daily
bhavcopy (UDiFF) at nsearchives.nseindia.com. Updated each weekday evening (IST) by GitHub Actions; `LAST_SESSION.txt`
shows the latest session. Everything outside `paper_test/` is market data only, with no positions, orders or strategy. `fno/` holds
NSE futures prices. `paper_test/` is a separate one-month research paper test with no real orders. Not investment advice.

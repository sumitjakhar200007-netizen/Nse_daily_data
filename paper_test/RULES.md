# Paper test of the daily top two picks: rules, locked before the first pick

Locked 23 Dec 2026, evening IST, before any paper pick was made and before any one-minute futures price was seen.
No real order, no money. The model is not changed or re-tuned.

## The one question
The backtest needs an entry at the official 9:15 futures open and an exit at the official futures close, losing about 0.05% a
side. Break-even is about 0.10% to 0.13% a side. **What do those two fills really cost?**

This test does **not** decide whether the picks make money. 40 trades swing by about 2.1% each, so their average is only known
to about +-0.65% (95%), while the profit looked for is about 0.15%. Seeing 0.15% clearly takes about 750 trades (18 months) at
the least. Profit is printed for the record and never used as a pass.

## What is picked (the backtest's main version, "G either way, 1 day", unchanged)
Evening of session T: G model, retrained on the first session of each quarter exactly as in the backtest (so once on 1 Jan 2027),
score = |p - 0.5|, stocks on the F&O ban list for the entry session skipped, top two, buy if p >= 0.5, else sell.
Entry: next session's open. Exit: same session's close. Contract: nearest expiry after the entry day, one lot each.
`lib.py`, `build.py`, `picks.py` must match the hashes in `frozen_sha256.txt`; if not, the run stops.

## What counts as a pick
1. Written to `log/picks.csv` with the time, and pushed to GitHub, before 08:55 IST on the entry day (the futures opening
   auction takes orders from 09:00).
2. A session without a pick by then is **missed**. It is listed as missed and never filled in later.
3. A row already in `log/picks.csv` is never edited or deleted. Mistakes are explained in `log/notes.md`.

## Prices measured (every stock future, every session, not only the two picks)
All as a gap from the official open or close, signed so that plus = worse for us, using the model's own direction.
- Entry A: an order in the 9:00 to 9:07 futures auction gets the official open itself (gap 0 by definition). Our bars cannot show
  whether that order would really fill or push the price, so this is a note and not a result.
- **Entry B (used for the verdict): average of open, high, low, close of the 9:15 one-minute bar.** Someone buying as it opens.
- Entry C: open of the 9:16 bar. Someone a minute late.
- **Exit (used for the verdict): average close of the last five one-minute bars.** Someone selling in the last minutes.
- Cost per side = (entry gap + exit gap) / 2. One-minute bars do not show the buy-sell spread, so **0.02% is added** for it. That is
  my assumption, fixed now.

## Verdict, read once at the end
Main sample: the model's 20 highest-scoring stocks each session (about 400 trades), t-stat with day clusters. Check sample: the top two.
- **HOLDS**: top-20 cost <= 0.05% a side, and its 95% upper limit < 0.10%, and the top-two cost < 0.10%.
- **FAILS**: top-20 cost >= 0.10% a side, or the top-two cost >= 0.13%.
- **DOUBTFUL**: anything else. Treated as a fail for money.
- **NO ANSWER**: fewer than 15 counted sessions, or prices for less than 80% of the top-20 trades.

HOLDS does not mean trade it. It means the price assumption survived, and only a much longer paper record could show profit.

## When it ends
At the 20th counted entry session, or on **5 Feb 2027**, whichever comes first. It is not extended because of a result.
Stops early if: more than 5 sessions are missed; the frozen files change; or futures prices stop for 3 sessions in a row.

## Past days
If one-minute bars for contracts still listed can be downloaded back to late Nov 2026, the same measurement on those days is shown
separately, labelled "past days". It can give an early warning. The verdict uses only sessions with a pick logged beforehand.

## Amendment 1, 23 Dec 2026, 19:49 IST (before any pick and before any one-minute futures price was seen)
From a separate check of the scripts. Nothing about the model or the 0.05% / 0.10% / 0.13% lines changed.
- **Start:** the first entry session a run finds data for is written to `log/start.txt`. Every session from then on counts as picked or missed.
- **Time:** a pick stamped 08:55 or later is treated as missed. A run whose log did not reach GitHub leaves no log.
- **Wrong session:** no pick if a weekday between the data and the next ban list is not a known holiday (25 Dec, 26 Jan).
- **Incomplete data:** no pick if fewer than 97% of the usual number of stocks could be scored.
- **No later contract** (a stock leaving futures): the pick stays in the log as "did not trade", as in the backtest. It is not replaced.
- **One-minute prices** count only when they show that day's official high and low, start at 09:15 and run to 15:30 or later.
- **NO ANSWER** also when fewer than 80% of the top-two trades have prices. The 15-session minimum is on counted sessions.
- **95% limit** uses the t distribution with one value per session, so 20 sessions are not treated as 400 separate trades.
- **A stop rule means no verdict**, only the reason.
- **What HOLDS leaves out:** whether an opening-auction order really fills at the official open, any effect of our own order, and days
  so wild that prices are missing. The spread is assumed, not measured.
- The pricing script, cost script and price-adjustment files are now locked too (`frozen_sha256.txt`).

## Moved to this public repo, 24 Dec 2026 (before the first entry session)
Nothing about the test changed: same scripts (`frozen_sha256.txt`), same picks, same limits. The text above is the original apart from two pointers
to files that are not here. `log/` and `RULES.md` are now in `paper_test/`, the scripts in `paper_test/tests/top2_fno_1223/`.
The first two picks were logged on 23 Dec 2026 at 23:52 IST before the move and carried over with that time.

**The model, for a reader who has only this repo:** scikit-learn `HistGradientBoostingClassifier` (200 rounds, learning rate 0.05, 31 leaves, at least 500 rows
a leaf, L2 = 1, no early stopping, seed 0), trained on all stock futures days since 2010 whose exit was before the quarter began. Inputs are ratios known at
the close: returns over 1 to 252 days, volatility, distance from averages and highs, RSI, the day's candle, turnover, futures open interest and basis, and a few
Nifty and calendar values. Target: does the future rise from the next open to the next close. Code: `lib.py`, `build.py`, `picks.py`.

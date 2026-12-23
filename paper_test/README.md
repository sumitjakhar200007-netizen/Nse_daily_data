# Paper test: the daily top two picks (no orders, no money)
A one-month research test, from 24 Dec 2026 to about 21 Jan 2027 (5 Feb at the latest). Each evening a fixed model names the two F&O stocks it is most sure
about for the next session. The one question is **what it really costs to get in at the 9:15 open and out at the close**, not whether the picks make money:
40 trades are far too few to show that. **Not advice. Do not trade these.**

- `log/picks.csv`: every pick, with the time it was logged (before 08:55 IST on the day). Never edited afterwards.
- `log/runs.csv`: what each run did. `log/ranks/`: the whole list for each evening. `log/SUMMARY.md`: prices so far, and the verdict at the end.
- `RULES.md`: locked before the first pick, including the pass marks and the end date.
- `run.sh`: one run. `run.sh compare 2026-12-23` repeats a logged evening from the data and checks that it gives the same picks.
- `status.py`: one line on whether the test is healthy (`python3 paper_test/status.py`).
- Runs by itself through `.github/workflows/paper_test.yml`, after the day's data arrives. The price history sits in the branch `paper-test-data`.

Data: NSE's public daily files, the ban list and one-minute futures prices collected by this repo's other jobs.

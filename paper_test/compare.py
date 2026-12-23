"""Repeats a logged evening from the market data alone and compares it with the log. usage: compare.py WORK YYYY-MM-DD ; writes nothing to the log"""
import os, subprocess, sys, pandas as pd
W, D = sys.argv[1:3]; H = os.path.dirname(os.path.abspath(__file__)); L = H + "/log"
k = pd.read_csv(L + "/picks.csv", dtype=str); k = k[k.signal_date == D].reset_index(drop=True)
if not len(k): sys.exit(f"no logged picks from {D}")
r = subprocess.run([sys.executable, H + "/tests/top2_fno_1223/paper/evening.py", "--pub", H + "/..", "--work", W + "/w", "--log", W + "/log", "--cut", D, "--now", k.logged_ist[0]])
if r.returncode: sys.exit(f"DIFFERENT: the repeat ended with code {r.returncode}")
n = pd.read_csv(W + "/log/picks.csv", dtype=str); C = [c for c in k if c not in ("logged_ist", "data_commit")]
a, b = (pd.read_csv(f"{x}/ranks/{D}.csv").set_index("SYMBOL").sort_index() for x in (L, W + "/log"))
same = a.index.equals(b.index) and (a.side == b.side).all() and (a.banned == b.banned).all(); gap = (a.G - b.G).abs().max() if same else float("nan")
picks = k[C].drop(columns=["p", "score"]).fillna("").equals(n[C].drop(columns=["p", "score"]).fillna("")); ok = picks and same and gap <= 2e-6
print(n[["signal_date", "entry_date", "symbol", "side", "p"]].to_string(index=False)); print(f"stocks scored: logged {len(a)}, now {len(b)} | largest difference in p: {gap:.6f} | picks and contracts the same: {picks}")
print("SAME" if ok else "DIFFERENT"); sys.exit(0 if ok else 1)

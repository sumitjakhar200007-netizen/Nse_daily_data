import sys,os; sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import lib,pandas as pd,time
OUT=os.environ.get('OUT','/tmp/w/full'); T=os.environ.get('TRUNC'); T=pd.Timestamp(T) if T else None
os.makedirs(OUT,exist_ok=True); t0=time.time()
f=lib.load_fut(T); m=lib.load_cash(f[f.INSTR=='FUTSTK'].SYMBOL.unique(),T)
o=lib.features(f,m); o.to_parquet(OUT+'/feat.parquet')
for H in (1,5):
    for late in ((0,1) if T is None else (0,)):
        lib.outcomes(o,f,m,H,late).to_parquet(f'{OUT}/out{H}_{late}.parquet')
print('built',T,len(o),o.DATE.min(),o.DATE.max(),round(time.time()-t0))

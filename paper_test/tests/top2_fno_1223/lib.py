"""Data, inputs, labels. Everything at row (t, sym) uses rows dated <= t, except label columns (prefix y_/r_/x_)."""
import os, numpy as np, pandas as pd
R=os.path.abspath(os.path.join(os.path.dirname(__file__),'../..'))
FO=R+'/tests/gemini_1216/data/fo/fo_%d.parquet'
def load_fut(trunc=None,y0=2008):
    L=[]
    for y in range(y0,2027):
        f=pd.read_parquet(FO%y,columns=['DATE','INSTR','SYMBOL','EXPIRY','OPEN','HIGH','LOW','CLOSE','VOL','OI','LOT'],filters=[('INSTR','in',['FUTSTK','FUTIDX'])])
        L.append(f)
    f=pd.concat(L); f['DATE']=f.DATE.astype('datetime64[ns]'); f['EXPIRY']=f.EXPIRY.astype('datetime64[ns]')
    if trunc is not None: f=f[f.DATE<=trunc]
    f=f.drop_duplicates(['DATE','INSTR','SYMBOL','EXPIRY'],keep='last')
    return f[f.EXPIRY>=f.DATE].sort_values(['SYMBOL','DATE','EXPIRY']).reset_index(drop=True)
def load_cash(syms,trunc=None):
    m=pd.read_pickle(R+'/data/master_adj.pkl'); m['DATE']=m.DATE.astype('datetime64[ns]')
    m=m[m.SYMBOL.isin(syms)&(m.DATE>='2008-06-01')]
    if trunc is not None: m=m[m.DATE<=trunc]
    return m.sort_values(['SYMBOL','DATE']).drop_duplicates(['SYMBOL','DATE'],keep='last').reset_index(drop=True)
XS=['r1','r2','r3','r5','r10','r21','r63','r126','mom','v5','v21','v63','d20','d50','d200','hi','lo','rsi2','rsi14','gap','body','pos','rng','to1','to5','oi1','oi5','basis']
MK=['n1','n5','n21','n63','nv21','b50','bup','dte','wd']
def features(f,m):
    g=m.groupby('SYMBOL',sort=False); C=m.ACLOSE; o=pd.DataFrame({'DATE':m.DATE,'SYMBOL':m.SYMBOL,'ACLOSE':C,'adj':m.adj})
    lag=lambda s,k: s.groupby(m.SYMBOL,sort=False).shift(k)
    roll=lambda s,k,fn: getattr(s.groupby(m.SYMBOL,sort=False).rolling(k),fn)().reset_index(level=0,drop=True)
    for k in (1,2,3,5,10,21,63,126): o[f'r{k}']=C/lag(C,k)-1
    o['mom']=lag(C,21)/lag(C,252)-1
    lr=np.log(C/lag(C,1))
    for k in (5,21,63): o[f'v{k}']=roll(lr,k,'std')
    for k in (20,50,200): o[f'd{k}']=C/roll(C,k,'mean')-1
    o['hi']=C/roll(m.AHIGH,252,'max')-1; o['lo']=C/roll(m.ALOW,252,'min')-1
    d=C-lag(C,1); up=d.clip(lower=0); dn=-d.clip(upper=0)
    for k in (2,14):
        a=roll(up,k,'mean'); b=roll(dn,k,'mean'); o[f'rsi{k}']=np.where(a+b>1e-9,a/(a+b).where(a+b>1e-9),.5); o.loc[a.isna(),f'rsi{k}']=np.nan
    pc=lag(C,1); w=(m.AHIGH-m.ALOW)
    o['gap']=m.AOPEN/pc-1; o['body']=C/m.AOPEN-1; o['pos']=np.where(w>0,(C-m.ALOW)/w.where(w>0),.5)
    tr=np.maximum(m.AHIGH,pc)-np.minimum(m.ALOW,pc); o['rng']=tr/lag(roll(tr,14,'mean'),1)
    T=m.TOTTRDVAL; b=lag(roll(T,20,'mean'),1); o['to1']=T/b; o['to5']=roll(T,5,'mean')/b
    o['n_hist']=g.cumcount()
    s=f[f.INSTR=='FUTSTK']
    near=s[s.VOL>0].groupby(['SYMBOL','DATE'],as_index=False).first()[['SYMBOL','DATE','EXPIRY','CLOSE','LOT']].rename(columns={'CLOSE':'fclose'})
    oi=s.groupby(['SYMBOL','DATE'],as_index=False).OI.sum()
    adj=o[['SYMBOL','DATE','adj']]; oi=oi.merge(adj,on=['SYMBOL','DATE'],how='left').sort_values(['SYMBOL','DATE'])
    q=oi.OI/oi.adj; gq=lambda k:q/q.groupby(oi.SYMBOL).shift(k)-1
    oi['oi1']=gq(1).replace([np.inf,-np.inf],np.nan); oi['oi5']=gq(5).replace([np.inf,-np.inf],np.nan)
    o=o.merge(near,on=['SYMBOL','DATE'],how='inner').merge(oi[['SYMBOL','DATE','oi1','oi5']],on=['SYMBOL','DATE'],how='left')
    raw=m[['SYMBOL','DATE','CLOSE']]; o=o.merge(raw,on=['SYMBOL','DATE'])
    o['dte']=(o.EXPIRY-o.DATE).dt.days; o['basis']=(o.fclose/o.CLOSE-1)
    o=o[o.n_hist>=252].copy()
    n=f[(f.INSTR=='FUTIDX')&(f.SYMBOL=='NIFTY')].groupby('DATE',as_index=False).first().sort_values('DATE')
    n['e']=n.EXPIRY; c=n.CLOSE
    for k in (1,5,21,63): n[f'n{k}']=c/c.shift(k)-1
    n['nv21']=np.log(c/c.shift(1)).rolling(21).std()
    o=o.merge(n[['DATE','n1','n5','n21','n63','nv21']],on='DATE',how='left')
    o['b50']=(o.d50>0).groupby(o.DATE).transform('mean'); o['bup']=(o.r1>0).groupby(o.DATE).transform('mean'); o['wd']=o.DATE.dt.weekday
    o['v63raw']=o.v63; o['momraw']=o.mom; o['r5raw']=o.r5; o['r1raw']=o.r1
    o[XS]=o.groupby('DATE')[XS].rank(pct=True).astype('float32')
    o[XS]=o[XS]-.5
    return o.sort_values(['DATE','SYMBOL']).reset_index(drop=True)
def outcomes(o,f,m,H,late=0):
    """Entry open of session t+1+late, exit close of t+H+late, on the real future."""
    days=np.sort(f.DATE.unique()); ix={d:i for i,d in enumerate(days)}; t=o.DATE.map(ix).to_numpy()
    e=t+1+late; x=t+H+late; ok=x<len(days)
    r=o.loc[ok,['DATE','SYMBOL']].copy(); r['edate']=days[e[ok]]; r['xdate']=days[x[ok]]
    s=f[f.INSTR=='FUTSTK']
    a=r.merge(s[['SYMBOL','DATE','EXPIRY','OPEN','VOL','LOT']].rename(columns={'DATE':'edate','OPEN':'fo','VOL':'ev','LOT':'elot'}),on=['SYMBOL','edate'])
    a=a[(a.ev>0)&(a.fo>0)&((a.EXPIRY>=a.xdate) if H>1 else (a.EXPIRY>a.edate))]
    a=a.sort_values('EXPIRY').drop_duplicates(['DATE','SYMBOL'])
    a=a.merge(s[['SYMBOL','DATE','EXPIRY','CLOSE','VOL']].rename(columns={'DATE':'xdate','CLOSE':'fx','VOL':'xv'}),on=['SYMBOL','xdate','EXPIRY'],how='left')
    c=m[['SYMBOL','DATE','AOPEN','ACLOSE','adj']]
    a=a.merge(c[['SYMBOL','DATE','AOPEN','adj']].rename(columns={'DATE':'edate','AOPEN':'co','adj':'ae'}),on=['SYMBOL','edate'],how='left')
    a=a.merge(c[['SYMBOL','DATE','ACLOSE','adj']].rename(columns={'DATE':'xdate','ACLOSE':'cx','adj':'ax'}),on=['SYMBOL','xdate'],how='left')
    a['rc']=a.cx/a.co-1; a['rf']=a.fx*a.ax/(a.fo*a.ae)-1
    a['fix']=((a.rf-a.rc).abs()>.05)&a.rc.notna()
    a['ret']=np.where(a.fix|a.rf.isna(),a.rc,a.rf); a=a[a.ret.notna()]
    return a[['DATE','SYMBOL','edate','xdate','EXPIRY','fo','fx','elot','rc','rf','fix','ret']]

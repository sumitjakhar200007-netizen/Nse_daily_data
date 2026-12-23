"""Walk-forward confidence. env: OUT, SEED (drop 3% of training rows), START, FREQ (Q/M), SHUF, MODELS, QTRS (only from this date)"""
import sys,os; sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import numpy as np,pandas as pd,lib
from sklearn.ensemble import HistGradientBoostingClassifier as G
from sklearn.linear_model import LogisticRegression
E=os.environ; OUT=E.get('OUT','/tmp/w/full'); TAG=E.get('TAG','base'); START=pd.Timestamp(E.get('START','2010-01-01')); SEED=E.get('SEED'); FREQ=E.get('FREQ','Q')
SHUF=E.get('SHUF'); MODELS=E.get('MODELS','GL'); FROM=pd.Timestamp(E.get('FROM','2021-01-01')); HS=[int(x) for x in E.get('HS','1,5').split(',')]
F=lib.XS+lib.MK; o=pd.read_parquet(OUT+'/feat.parquet'); o=o[o.DATE>=START].reset_index(drop=True)
res=[]
for H in HS:
    y=pd.read_parquet(f'{OUT}/out{H}_0.parquet')[['DATE','SYMBOL','xdate','ret']]
    a=o.merge(y,on=['DATE','SYMBOL'],how='left'); a['y']=(a.ret>0).astype(int)
    if SHUF:
        rng=np.random.default_rng(int(SHUF)); k=a.ret.notna(); a.loc[k,'y']=rng.permutation(a.loc[k,'y'].to_numpy())
    X=a[F].astype('float32')
    starts=pd.date_range(FROM,a.DATE.max(),freq='QS' if FREQ=='Q' else 'MS')
    for i,q in enumerate(starts):
        nx=starts[i+1] if i+1<len(starts) else pd.Timestamp('2100-01-01')
        tr=((a.xdate<q)&a.ret.notna()).to_numpy(); te=((a.DATE>=q)&(a.DATE<nx)).to_numpy()
        assert a.xdate[tr].max()<q and a.DATE[tr].max()<q
        if SEED: tr=tr&(np.random.default_rng(int(SEED)*1000+i).random(len(tr))>.03)
        r=a.loc[te,['DATE','SYMBOL']].copy(); r['H']=H
        if 'G' in MODELS:
            m=G(max_iter=200,learning_rate=.05,max_leaf_nodes=31,min_samples_leaf=500,l2_regularization=1,early_stopping=False,random_state=0).fit(X[tr],a.y[tr]); r['G']=m.predict_proba(X[te])[:,1]
        if 'L' in MODELS:
            mu=X[tr].mean(); sd=X[tr].std(); med=X[tr].median(); z=lambda q:((q.fillna(med)-mu)/sd).clip(-6,6)
            m=LogisticRegression(C=.01,max_iter=5000,tol=1e-9).fit(z(X[tr]).astype('float64'),a.y[tr]); r['L']=m.predict_proba(z(X[te]).astype('float64'))[:,1]
        res.append(r)
    print(H,'done',flush=True)
pd.concat(res).to_parquet(f'{OUT}/p_{TAG}.parquet')

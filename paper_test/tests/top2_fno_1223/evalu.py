"""Hit rates and futures results for all 14 versions. usage: evalu.py OUT TAG1 TAG5 [late] ; prints a table and saves trades"""
import sys,os; sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import numpy as np,pandas as pd
LOTVAL=7e5
def fut_cost(ed,xd,direction,ret,slip,today=False,lot=LOTVAL):
    """round-trip cost as a share of entry value. The sale leg is the exit for longs and the entry for shorts."""
    sd=np.where(direction>0,xd,ed).astype('datetime64[ns]')
    stt=np.select([sd<np.datetime64('2023-04-01'),sd<np.datetime64('2024-10-01'),sd<np.datetime64('2026-04-01')],[1e-4,1.25e-4,2e-4],5e-4)
    if today: stt=np.full(len(sd),5e-4)
    xv=1+ret; sv=np.where(direction>0,xv,1.); bv=np.where(direction>0,1.,xv)
    txn=(1.83e-5+1e-6)*(1+xv); br=40/lot
    return stt*sv+2e-5*bv+txn+br+.18*(txn+br)+slip*(1+xv)
def tstat(x,day,lag):
    """mean and t with day clusters, Newey-West over `lag` days for overlapping holds"""
    s=pd.Series(np.asarray(x,float)).groupby(np.asarray(day)); S=s.sum(); n=s.size(); mu=S.sum()/n.sum(); u=(S-mu*n).to_numpy()
    v=(u**2).sum()
    for k in range(1,lag+1): v+=2*(1-k/(lag+1))*(u[k:]*u[:-k]).sum()
    return mu,mu/(np.sqrt(v)/n.sum())
def make_picks(OUT,t1,t5):
    o=pd.read_parquet(OUT+'/feat.parquet',columns=['DATE','SYMBOL','momraw','r5raw','r1raw','v63raw','fclose']); P=pd.concat([pd.read_parquet(f'{OUT}/p_{t1}.parquet').query('H==1'),pd.read_parquet(f'{OUT}/p_{t5}.parquet').query('H==5')])
    P=P.merge(o,on=['DATE','SYMBOL']); L=[]
    if os.environ.get('BAN','1')=='1':  # no new position in a stock on the ban list for the entry session (list published the evening before)
        B=pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)),'data/fno_ban_daily.csv'),parse_dates=['date']); ds=sorted(o.DATE.unique()); nx=dict(zip(ds,ds[1:])); S=pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)),'data/sessions.csv'),parse_dates=['date']).date; nx.setdefault(ds[-1],S[S>ds[-1]].min()); K=set(zip(B.date,B.symbol))
        P=P[[(nx.get(d),s) not in K for d,s in zip(P.DATE,P.SYMBOL)]]
    for H in (1,5):
        p=P[P.H==H]
        for M in [c for c in 'GL' if c in p]:
            for side in ('either','long'):
                q=p.assign(p=p[M],score=(p[M]-.5).abs() if side=='either' else p[M]); q['dir']=np.where((side=='long')|(q.p>=.5),1,-1); q['ver']=f'{M} {side} {H}d'; L.append(q)
        for M,s in (('MOM',p.momraw),('DIP',-p.r5raw),('HOT',p.r1raw)): L.append(p.assign(p=np.nan,score=s,dir=1,ver=f'{M} long {H}d'))
    q=pd.concat(L).sort_values(['ver','DATE','score','SYMBOL'],ascending=[True,True,False,True]).groupby(['ver','DATE']).head(2)
    return q[['ver','H','DATE','SYMBOL','dir','p','score','v63raw']].reset_index(drop=True)
def attach(q,OUT,late=0):
    Y=pd.concat([pd.read_parquet(f'{OUT}/out{H}_{late}.parquet').assign(H=H) for H in (1,5)]); Y=Y[Y.DATE>='2020-12-01']
    g=Y.groupby(['H','DATE']).ret; b=pd.DataFrame({'up':g.agg(lambda s:(s>0).mean()),'dn':g.agg(lambda s:(s<0).mean()),'mret':g.mean()}).reset_index()
    t=q.merge(Y,on=['H','DATE','SYMBOL'],how='left').merge(b,on=['H','DATE'],how='left'); t['miss']=t.ret.isna(); return t
def curve(t,OUT,slip,today):
    """daily marked return at 1x contract value: each pick set gets 1/H of capital, half per stock"""
    import lib
    return None
def summary(t,slip=5e-4):
    R=[]
    for v,a in t.groupby('ver',sort=False):
        H=a.H.iloc[0]; miss=a.miss.sum(); a=a[~a.miss]; g=a.dir*a.ret; hit=(g>0).astype(float); ch=np.where(a.dir>0,a.up,a.dn); lag=0 if H==1 else 5
        n=lambda s,td=False:(g-fut_cost(a.edate,a.xdate,a.dir.to_numpy(),a.ret.to_numpy(),s,td)).to_numpy()
        nb=n(slip); mu,tt=tstat(nb,a.DATE,lag); exc=g-a.dir*a.mret
        early=(a.DATE<'2024-01-01').to_numpy()
        R.append(dict(ver=v,n=len(a),miss=miss,long=(a.dir>0).mean(),hit=hit.mean(),chance=ch.mean(),up=a.up.mean(),t_ch=tstat(hit-ch,a.DATE,lag)[1],t50=tstat(hit-.5,a.DATE,lag)[1],hitnet=(nb>0).mean(),
          gross=g.mean()*1e4,t_g=tstat(g,a.DATE,lag)[1],net02=n(2e-4).mean()*1e4,net05=mu*1e4,t_net=tt,net10=n(1e-3).mean()*1e4,net_tod=n(slip,True).mean()*1e4,n2123=nb[early].mean()*1e4,n2426=nb[~early].mean()*1e4,worst=g.min(),vs_mkt=exc.mean()*1e4))
    return pd.DataFrame(R)
if __name__=='__main__':
    OUT,t1,t5=sys.argv[1:4]; late=int(sys.argv[4]) if len(sys.argv)>4 else 0
    q=make_picks(OUT,t1,t5); q=q[q.DATE>="2020-12-31"]; t=attach(q,OUT,late); B='' if os.environ.get('BAN','1')=='1' else '_noban'; t.to_parquet(f'{OUT}/trades_{t1}_{late}{B}.parquet')
    s=summary(t); pd.set_option('display.width',250); print(s.round(3).to_string()); s.to_csv(f'{OUT}/summary_{t1}_{late}{B}.csv',index=False)

"""Read-only retrospective diagnostic. Python 3, pandas and numpy.
Run python Investment_QQQ_Satellite_Audit.py /path/to/Investment
Requires local Git objects from PRs 344, 351, 352 and 435. No downloads.
Does not execute archived strategies. Outputs aggregates, never company returns.
Inputs are a partial US cap proxy, not the full index. Overlapping holding periods.
Returns are fractions (multiply by 100 for percentage points). No annual taxes.
"""
from pathlib import Path
from io import BytesIO
import subprocess
import sys
import numpy as np
import pandas as pd

REVS={344:'4d13a440d96f9e732d03ec1707507435f69275be',351:'0eceb6f135dd3bd08f35950997d36129bfe67f65',352:'e950496ecc7ba73532b4a4dce7bc578294ba9e8c',435:'8774dbd767b2a66b4709c05900cc435414816ddd'}
def read(n, path):
    raw=subprocess.check_output(['git','-C',sys.argv[1],'show',REVS[n]+':research/'+path])
    return pd.read_csv(BytesIO(raw),compression='gzip' if path.endswith('.gz') else None)

def audit(h,s,c,flags,reference):
    c=c[c.config=='PRICE_CONFIRMED'].set_index('date')
    s=s.copy()
    s['spy']=s.netReturn-s.netExcessContribution/s.weight
    g=s.groupby('date')
    assert not s.duplicated(['date','ticker']).any() and s.weight.gt(0).all()
    assert (g.spy.max()-g.spy.min()).abs().max()<1e-6
    assert (g.weight.sum()-1).abs().max()<1e-6
    assert np.allclose(g.netExcessContribution.sum(), c.passive.reindex(g.size().index),atol=1e-7,rtol=0)
    q=g.spy.median()+c.legacy-c.legacyVsQQQ
    s['rel']=s.netReturn-s.date.map(q)
    assert s.rel.notna().all()
    s['beat']=s.rel>0
    s['rank']=g.weight.rank(ascending=False,method='first')
    print('sessions, dates, rows, tickers',h,s.date.nunique(),len(s),s.ticker.nunique())
    print('beat QQQ, beat SPY, median excess, EW excess',g.beat.mean().mean(),
          (s.netReturn>s.spy).groupby(s.date).mean().mean(),g.rel.median().mean(),g.rel.mean().mean())
    rng=np.random.default_rng(20261220)
    out=[]
    for _,a in g:
        v=a.rel.to_numpy()
        ix=rng.integers(len(v),size=(11000,5))
        ix=ix[(np.diff(np.sort(ix),axis=1)>0).all(axis=1)][:10000]
        assert len(ix)==10000
        z=v[ix]
        out.append([(z.mean(1)>0).mean(),(z.mean(1)>.1).mean(),
                    ((z.mean(1)>0)&((z.sum(1)-z.max(1))<=0)).mean()])
    m=np.mean(out,axis=0)
    print('random 5 beat, beat by >10pp, fraction of wins lost replacing best with QQQ',m[0],m[1],m[2]/m[0])
    for k in [1,2,3,4,5,6,7,8,10,20]:
        a=s[s['rank']<=k]
        x=a.groupby('date').rel.mean()
        w=(a.weight*a.rel).groupby(a.date).sum()/a.groupby('date').weight.sum()
        print('K, EW, weighted, EW win, EW p10',k,x.mean(),w.mean(),(x>0).mean(),x.quantile(.1))
    t=s[s['rank']<=5]
    x=t.groupby('date').rel.mean()
    print('annual by decision year',x.groupby(x.index.str[:4]).mean().to_dict())
    z=flags.set_index('decision').reindex((pd.to_datetime(x.index).to_period('M')-1).astype(str)).set_axis(x.index)
    for k in z:
        print(k,x.groupby(z[k]).agg(['mean','size']).to_dict())
    for omitted in [[],['NVDA'],['AAPL'],['MSFT'],['NVDA','AAPL','MSFT']]:
        a=s[~s.ticker.isin(omitted)].sort_values('rank').groupby('date').head(5)
        y=a.groupby('date').rel.mean().sort_index()
        print('omit, overall, before 2020, since 2020',omitted,y.mean(),y[y.index<'2020'].mean(),y[y.index>='2020'].mean())
    if h==252:
        a=t[t.date.between('2023-04-14','2025-03-07')].copy()
        a['vs']=a.netReturn-a.spy
        print('352 matched dates',a.groupby(a.date.str[:4]).agg({'vs':'mean','spy':'mean','netReturn':'mean','date':'nunique'}),a.vs.mean())
        print('352 NVDA absent',sorted(set(a.date)-set(s[s.ticker=='NVDA'].date)))
        print('344 reference',reference.query("k==5 and horizon==252 and weighting=='equal_company'")[['signal_year','mean_excess','mean_spy_net_return','complete_cohorts']])

if __name__=='__main__':
    flags=read(435,'us_conditional_opportunity_v1/results/tables/states_flags_realtime.csv')
    ref=read(344,'us_topk_market_cap_v1/results/fixed-holding-performance.csv')
    for h in [126,252]:
        audit(h,read(352,f'kr_us_replica_filter_v1/results/US/full-contribution-{h}.csv.gz'),
              read(351,f'kr_us_exposure_preserving_v1/results/US/cohorts-{h}.csv.gz'),flags,ref)

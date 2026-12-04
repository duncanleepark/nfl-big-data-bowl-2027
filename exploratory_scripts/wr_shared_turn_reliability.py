"""Descriptive reliability gate for provisional shared turning features."""
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from wr_shared_turns import DATA,OUT

METRICS=['turn_duration_s','speed_retention_pct','exit_speed_mps']
def main():
    d=pd.read_csv(DATA/'wr_shared_turn_candidates.csv');rows=[];pairs=[]
    for scope in ['combine','nfl','nfl_rookie']:
        g=d[d.domain.eq('combine' if scope=='combine' else 'nfl')].copy()
        if scope=='nfl_rookie':g=g[g.season.eq(g.draft_year)]
        for player,p in g.groupby('nfl_id'):
            p=p.sort_values(['season','game_id','uid'])
            if scope=='combine':
                if len(p)<2:continue
                a,b=p.iloc[0],p.iloc[1]
            else:
                games=sorted(p.game_id.unique())
                if len(games)<2:continue
                a=p[p.game_id.isin(games[::2])];b=p[p.game_id.isin(games[1::2])]
                if min(len(a),len(b))<3:continue
                a=a[METRICS].median();b=b[METRICS].median()
            for m in METRICS:pairs.append(dict(scope=scope,nfl_id=player,metric=m,a=a[m],b=b[m]))
    pair=pd.DataFrame(pairs);pair.to_csv(DATA/'wr_shared_turn_reliability_pairs.csv',index=False)
    for (scope,m),p in pair.groupby(['scope','metric']):
        a,b=p.a.to_numpy(),p.b.to_numpy();rng=np.random.default_rng(20271201)
        rho=spearmanr(a,b).statistic if len(a)>2 else np.nan
        boot=[]
        for _ in range(2000 if len(a)>=5 else 0):
            ix=rng.integers(0,len(a),len(a))
            if len(np.unique(a[ix]))>1 and len(np.unique(b[ix]))>1:boot.append(spearmanr(a[ix],b[ix]).statistic)
        lo,hi=np.quantile(boot,[.025,.975]) if boot else (np.nan,np.nan)
        rows.append(dict(scope=scope,metric=m,players=len(p),rho=rho,low=lo,high=hi,
                         median_absolute_difference=np.median(abs(a-b))))
    result=pd.DataFrame(rows);result.to_csv(DATA/'wr_shared_turn_reliability.csv',index=False)
    c=set(d[d.domain.eq('combine')].nfl_id)
    for scope,g in [('all_regular',d[d.domain.eq('nfl')]),('rookie',d[d.domain.eq('nfl')&d.season.eq(d.draft_year)])]:
        counts=g[g.nfl_id.isin(c)].groupby('nfl_id').size()
        print(scope,'matched players',len(counts),'at least 5/10',counts.ge(5).sum(),counts.ge(10).sum())
    print(result.round(3).to_string(index=False))
if __name__=='__main__':main()

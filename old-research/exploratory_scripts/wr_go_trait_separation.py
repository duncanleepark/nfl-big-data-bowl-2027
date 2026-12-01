"""NFL GO movement and separation, with equal-receiver descriptive correlations."""
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from archive_paths import ROOT, SOURCE
from wr_breaking_route_metrics import KEY
from wr_combine_separation_correlations import rank_corr, paired_bootstrap, permutation_p

DATA = ROOT / 'data'
TRAITS = ['first_second_acceleration_mps2', 'maximum_velocity_mps']


def throw_times(routes):
    pieces = []
    for season, group in routes.groupby('season'):
        for chunk in pd.read_csv(SOURCE / f'game_tracking_{season}.csv',
                                 usecols=KEY + ['event','time'], chunksize=400000):
            events = chunk.loc[chunk.event.isin(['ball_snap','pass_forward'])]
            pieces.append(events.merge(group[KEY], on=KEY, validate='many_to_one'))
    events = pd.concat(pieces)
    events['time'] = pd.to_datetime(events.time,format='ISO8601')
    # Valid trait rows passed the extraction's unique snap and subsequent throw checks.
    snap = events.loc[events.event.eq('ball_snap')].set_index(KEY).time
    assert snap.index.is_unique
    throws = events.loc[events.event.eq('pass_forward')].set_index(KEY).time
    duration = (throws - snap).dt.total_seconds().dropna()
    duration = duration[duration.gt(0)]
    assert duration.index.is_unique
    return duration.rename('time_to_throw')


def main():
    go = pd.read_csv(DATA / 'wr_speed_transfer_go_routes.csv')
    pp = pd.read_csv(SOURCE / 'player_play.csv',usecols=KEY + ['route_ran','target',
        'separation_at_pass_forward','cushion','team_coverage_man_zone'])
    x = go.merge(pp,on=KEY,validate='one_to_one')
    assert len(x)==len(go) and x.route_ran.eq('GO').all()
    x = x.loc[x.maximum_velocity_mps.notna() & x.separation_at_pass_forward.ge(0)].copy()
    x = x.join(throw_times(x),on=KEY)
    assert x.time_to_throw.notna().all()
    print('coverage',x.team_coverage_man_zone.value_counts(dropna=False).to_dict(), flush=True)
    x=x.rename(columns={'separation_at_pass_forward':'separation','team_coverage_man_zone':'coverage'})
    summaries, models, players = [], [], []
    for i,trait in enumerate(TRAITS):
        observed = x.loc[np.isfinite(x[trait]) & np.isfinite(x.separation)].copy()
        receiver = observed.groupby('nfl_id').agg(n=(trait,'size'),movement=(trait,'median'),
                                                  separation=('separation','median'))
        players.append(receiver.assign(trait=trait).reset_index())
        for threshold in (10,20):
            sample=receiver.loc[receiver.n.ge(threshold)]
            a,b=sample.movement.to_numpy(),sample.separation.to_numpy()
            rng=np.random.default_rng(4981+i+threshold)
            lo,hi,_=paired_bootstrap(a,b,rng,5000)
            summaries.append(dict(trait=trait,minimum=threshold,players=len(sample),routes=sample.n.sum(),
                rho=rank_corr(a,b),low=lo,high=hi,p=permutation_p(a,b,rng,99999)))
            frame=observed.loc[observed.coverage.isin(['MAN_COVERAGE','ZONE_COVERAGE']) & np.isfinite(observed.cushion)].copy()
            frame=frame.loc[frame.groupby('nfl_id')[trait].transform('size').ge(threshold)].copy()
            frame['movement']=frame[trait]
            frame['player_mean']=frame.groupby('nfl_id').movement.transform('mean')
            frame['within_player']=frame.movement-frame.player_mean
            for formula in ['movement','player_mean + within_player']:
                fit=smf.ols('separation ~ '+formula+' + bs(time_to_throw, df=4) + bs(cushion, df=4) + C(coverage)',data=frame).fit(
                    cov_type='cluster',cov_kwds={'groups':frame.nfl_id},use_t=True)
                for term in formula.split(' + '):
                    ci=fit.conf_int().loc[term]
                    models.append(dict(trait=trait,minimum=threshold,term=term,players=frame.nfl_id.nunique(),
                        routes=len(frame),beta=fit.params[term],low=ci.iloc[0],high=ci.iloc[1],p=fit.pvalues[term]))
    for name,rows in [('correlations',summaries),('adjusted',models)]:
        table=pd.DataFrame(rows)
        table.to_csv(DATA/f'wr_go_separation_{name}.csv',index=False)
        print(table.round(4).to_string(index=False))
    pd.concat(players).to_csv(DATA/'wr_go_separation_receiver_medians.csv',index=False)


if __name__=='__main__':
    main()

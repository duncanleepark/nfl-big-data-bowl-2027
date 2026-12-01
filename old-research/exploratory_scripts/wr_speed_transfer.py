"""Compare supplied Combine scores with receiver-level NFL movement medians."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from archive_paths import ROOT, SOURCE, ACTIVE_DATA
from wr_breaking_route_metrics import KEY, extract_route, scan_tracks
from wr_combine_separation_correlations import rank_corr, paired_bootstrap, permutation_p

DATA = ROOT / 'data'
TRAITS = {'route_speed_score': 'maximum_velocity_mps',
          'burst_score': 'first_second_acceleration_mps2'}


def go_routes(scores):
    plays = pd.read_csv(SOURCE / 'player_play.csv', usecols=KEY + [
        'route_ran', 'play_direction', 'lined_up_position', 'play_nullified_by_penalty'])
    games = pd.read_csv(SOURCE / 'games.csv', usecols=['game_id', 'season', 'season_type'])
    routes = plays.loc[plays.route_ran.eq('GO') & plays.nfl_id.isin(scores.nfl_id)
                       & plays.lined_up_position.isin(['WR','SLOT_WR'])
                       & plays.play_nullified_by_penalty.eq('N')].merge(
        games.loc[games.season_type.eq('REG')], on='game_id',validate='many_to_one')
    if routes.duplicated(KEY).any():
        raise ValueError('Duplicate GO route')
    rows = []
    for subset, tracks in scan_tracks(routes):
        groups = dict(tuple(tracks.groupby(KEY)))
        empty = tracks.iloc[:0]
        for r in subset.itertuples():
            key = tuple(getattr(r,k) for k in KEY)
            metrics,_ = extract_route(groups.get(key,empty),r.play_direction)
            rows.append(dict(zip(KEY,key),season=r.season, **{
                k: metrics[k] for k in [*TRAITS.values(),'measurement_status','first_second_acceleration_status']}))
    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scores', type=Path, default=Path.home()/'Downloads/wr_combined_route_metrics.csv')
    scores = pd.read_csv(parser.parse_args().scores, usecols=['nfl_id','display_name','draft_year',*TRAITS])
    assert scores.nfl_id.is_unique
    go = go_routes(scores)
    go.to_csv(DATA/'wr_speed_transfer_go_routes.csv',index=False)
    pool = pd.read_csv(ACTIVE_DATA/'wr_breaking_route_metrics.csv',usecols=KEY+[
        *TRAITS.values(),'is_regular_nonnullified_wr_alignment'])
    pool = pool.loc[pool.is_regular_nonnullified_wr_alignment]
    results, audits = [], []
    for scope, routes in [('GO',go),('six_breaking_families',pool)]:
        for score, metric in TRAITS.items():
            agg = routes.groupby('nfl_id')[metric].agg(['count','median'])
            players = scores.merge(agg,on='nfl_id',how='left',validate='one_to_one')
            players['count'] = players['count'].fillna(0).astype(int)
            audits.append(players.assign(scope=scope,metric=metric,score=score))
            for minimum in (10,20):
                sample = players.loc[players['count'].ge(minimum) & players[score].notna()]
                x,y = sample[score].to_numpy(),sample['median'].to_numpy()
                rng = np.random.default_rng(4981+len(results))
                low,high,_ = paired_bootstrap(x,y,rng,5000)
                results.append(dict(scope=scope,score=score,metric=metric,min_routes=minimum,
                    receivers=len(sample),routes=sample['count'].sum(),rho=rank_corr(x,y),
                    ci_low=low,ci_high=high,permutation_p=permutation_p(x,y,rng,99999)))
    pd.concat(audits).to_csv(DATA/'wr_speed_transfer_players.csv',index=False)
    results = pd.DataFrame(results)
    results.to_csv(DATA/'wr_speed_transfer_results.csv',index=False)
    print(results.to_string(index=False))


if __name__=='__main__':
    main()

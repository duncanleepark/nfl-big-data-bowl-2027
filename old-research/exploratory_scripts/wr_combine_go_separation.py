"""Receiver-level Combine traits versus median separation on NFL GO routes."""
from pathlib import Path
import numpy as np
import pandas as pd
from statsmodels.stats.multitest import multipletests
from archive_paths import ROOT, SOURCE
from wr_breaking_route_metrics import KEY
from wr_combine_separation_correlations import rank_corr, paired_bootstrap, permutation_p

TRAITS = ['route_speed_score','go_drill_maximum_velocity_mps','burst_score','forty','ten_yd_split',
          'vertical','broad_jump','three_cone','short_shuttle','bench_reps','combine_height',
          'combine_weight','arm_length','wing_span','hand_size']


def main():
    roster = pd.read_csv(SOURCE/'combine_results.csv').query("combine_position == 'WR'")
    scores = pd.read_csv(Path.home()/'Downloads/wr_combined_route_metrics.csv')
    drills = pd.read_csv(Path.home()/'Downloads/wr_route_drills.csv').query("drill_name == 'GO_ROUTE_RIGHT'")
    keys = ['nfl_id','draft_year']
    roster = roster.merge(scores[keys+['route_speed_score','burst_score']], on=keys,how='left',validate='one_to_one')
    roster = roster.merge(drills[keys+['maximum_velocity_mps']].rename(columns={
        'maximum_velocity_mps':'go_drill_maximum_velocity_mps'}),on=keys,how='left',validate='one_to_one')
    plays = pd.read_csv(SOURCE/'player_play.csv',usecols=KEY+['route_ran','lined_up_position',
            'play_nullified_by_penalty','separation_at_pass_forward'])
    games = pd.read_csv(SOURCE/'games.csv',usecols=['game_id','season_type'])
    plays = plays.loc[plays.route_ran.eq('GO') & plays.lined_up_position.isin(['WR','SLOT_WR'])
        & plays.play_nullified_by_penalty.eq('N') & plays.nfl_id.isin(roster.nfl_id)
        & plays.separation_at_pass_forward.ge(0) & np.isfinite(plays.separation_at_pass_forward)
        & plays.game_id.isin(games.loc[games.season_type.eq('REG'),'game_id'])]
    assert not plays.duplicated(KEY).any()
    players = roster.join(plays.groupby('nfl_id').separation_at_pass_forward.agg(
        separation='median',routes='size'),on='nfl_id')
    players.to_csv(ROOT/'data/wr_combine_go_separation_players.csv',index=False)
    rows = []
    for threshold in [10,20]:
        for i,trait in enumerate(TRAITS):
            sample = players.loc[players.routes.ge(threshold) & np.isfinite(players[trait])]
            if trait not in ['route_speed_score','burst_score']:
                sample=sample.loc[sample[trait].gt(0)]
            x,y = sample[trait].to_numpy(),sample.separation.to_numpy()
            rng=np.random.default_rng(4981+100*threshold+i)
            lo,hi,_=paired_bootstrap(x,y,rng,5000)
            rows.append(dict(min_routes=threshold,trait=trait,players=len(sample),routes=int(sample.routes.sum()),
                rho=rank_corr(x,y),low=lo,high=hi,p=permutation_p(x,y,rng,99999)))
    results=pd.DataFrame(rows)
    for _,g in results.groupby('min_routes'):
        results.loc[g.index,'p_bh']=multipletests(g.p,method='fdr_bh')[1]
    results.to_csv(ROOT/'data/wr_combine_go_separation_results.csv',index=False)
    print(results.round(3).to_string(index=False))

if __name__=='__main__':
    main()

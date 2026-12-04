"""Compare draft pick and Combine movement scores using rookie receiving yards."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from statsmodels.stats.multitest import multipletests

from archive_paths import ROOT, SOURCE
from wr_combine_separation_correlations import SCORES

DATA = ROOT / 'data'


def load_cohort(args):
    cohort = pd.read_csv(DATA / 'wr_draft_value_players.csv',
                         usecols=['nfl_id', 'display_name', 'draft_year', 'draft_overall_pick', *SCORES])
    if args.players:
        ids = pd.read_parquet(args.players)
        totals = pd.read_parquet(args.receiving)
    else:
        import nflreadpy
        ids = nflreadpy.load_players().to_pandas()
        totals = nflreadpy.load_player_stats(sorted(cohort.draft_year.unique().astype(int).tolist()),
                                             summary_level='reg').to_pandas()
    ids = ids.dropna(subset=['nfl_id', 'gsis_id']).copy()
    ids['nfl_id'] = pd.to_numeric(ids.nfl_id, errors='coerce')
    ids = ids.loc[ids.nfl_id.isin(cohort.nfl_id)]
    cohort = cohort.merge(ids[['nfl_id', 'gsis_id', 'draft_year', 'draft_pick', 'rookie_season']],
                          on=['nfl_id', 'draft_year'], how='left', validate='one_to_one')
    if (cohort.gsis_id.isna().any() or not cohort.gsis_id.is_unique
            or not cohort.draft_pick.eq(cohort.draft_overall_pick).all()
            or not cohort.rookie_season.eq(cohort.draft_year).all()):
        raise ValueError('Unresolved player identity or rookie season')
    totals = totals.dropna(subset=['player_id'])[['season', 'player_id', 'receiving_yards']]
    cohort = cohort.merge(totals, left_on=['draft_year', 'gsis_id'], right_on=['season', 'player_id'],
                          how='left', validate='one_to_one', indicator='stats_match')
    missing = cohort.stats_match.eq('left_only')
    games = pd.read_csv(SOURCE / 'games.csv', usecols=['game_id', 'season', 'season_type'])
    plays = pd.read_csv(SOURCE / 'player_play.csv', usecols=['game_id', 'nfl_id', 'rec_yards'])
    check = plays.loc[plays.nfl_id.isin(cohort.loc[missing, 'nfl_id']) & plays.rec_yards.ne(0)
                      & plays.rec_yards.notna()].merge(
        games.loc[games.season_type.eq('REG')], on='game_id').merge(
        cohort[['nfl_id', 'draft_year']], on='nfl_id')
    if check.season.eq(check.draft_year).any():
        raise ValueError('Missing nflverse row conflicts with local rookie receiving records')
    cohort.loc[missing, 'receiving_yards'] = 0
    if not np.isfinite(cohort[['receiving_yards', *SCORES]]).all().all():
        raise ValueError('Missing outcome or score')
    return cohort


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--players', type=Path)
    parser.add_argument('--receiving', type=Path)
    args = parser.parse_args()
    if bool(args.players) != bool(args.receiving):
        parser.error('Provide both cached parquet paths or neither')
    cohort = load_cohort(args)
    cohort['log_pick'] = np.log(cohort.draft_overall_pick)
    # Signed transform handles the possibility of negative net receiving yards.
    cohort['outcome'] = np.sign(cohort.receiving_yards)*np.log1p(cohort.receiving_yards.abs())
    cohort[SCORES] = cohort[SCORES].astype(float)
    terms = {score: f'{score}_per10' for score in SCORES}
    for score, term in terms.items():
        cohort[term] = cohort[score]/10
    comparisons, associations = [], []
    for scope, sample, controls in [
        ('primary', cohort, 'log_pick'),
        ('class_adjusted', cohort, 'log_pick + C(draft_year)'),
        ('observed_stat_rows', cohort.loc[cohort.stats_match.eq('both')], 'log_pick'),
    ]:
        for name, added in [('draft_only', []), *[(s, [terms[s]]) for s in SCORES],
                            ('all_six', list(terms.values()))]:
            fit = smf.ols('outcome ~ ' + ' + '.join([controls, *added]), data=sample).fit(
                cov_type='HC3', use_t=True)
            errors = fit.resid/(1-fit.get_influence().hat_matrix_diag)
            predicted = sample.outcome-errors
            yards = np.maximum(0, np.sign(predicted)*np.expm1(np.abs(predicted)))
            comparisons.append(dict(scope=scope, model=name, n=len(sample),
                loo_log_rmse=np.sqrt(np.mean(errors**2)), loo_log_mae=np.mean(np.abs(errors)),
                loo_yard_mae=np.mean(np.abs(sample.receiving_yards-yards))))
            if scope == 'primary' and name in ['draft_only', 'all_six']:
                cohort[name+'_loo_yards'] = yards
                cohort[name+'_loo_gap_yards'] = sample.receiving_yards-yards
                cohort[name+'_loo_log_residual'] = errors
            if name in terms:
                lo, hi = fit.conf_int().loc[terms[name]]
                associations.append(dict(scope=scope, score=name, n=len(sample),
                    beta_per_10=fit.params[terms[name]], low=lo, high=hi, p=fit.pvalues[terms[name]]))
    estimates = pd.DataFrame(associations)
    estimates['p_bh'] = estimates.groupby('scope').p.transform(lambda p: multipletests(p, method='fdr_bh')[1])
    # Check whether the result depends on fitting the transformed outcome.
    for name, added in [('draft_only', []), *[(s, [terms[s]]) for s in SCORES],
                        ('all_six', list(terms.values()))]:
        formula = 'receiving_yards ~ ' + ' + '.join(['log_pick', *added])
        fit = smf.ols(formula, data=cohort).fit()
        errors = fit.resid / (1-fit.get_influence().hat_matrix_diag)
        predicted = np.maximum(0, cohort.receiving_yards-errors)
        errors = cohort.receiving_yards-predicted
        comparisons.append(dict(scope='fit_on_raw_yards', model=name, n=len(cohort),
            loo_yard_mae=np.mean(np.abs(errors)), loo_yard_rmse=np.sqrt(np.mean(errors**2))))
    validation = pd.DataFrame(comparisons)
    cohort.drop(columns=list(terms.values())).to_csv(DATA/'wr_rookie_draft_value_players.csv', index=False)
    validation.to_csv(DATA/'wr_rookie_draft_value_validation.csv', index=False)
    estimates.to_csv(DATA/'wr_rookie_draft_value_associations.csv', index=False)
    print(validation.round(3).to_string(index=False))
    print(estimates.query("scope == 'primary'").round(3).to_string(index=False))


if __name__ == '__main__':
    main()

"""Pilot: test whether six Combine scores add to a WR draft-pick baseline."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from statsmodels.stats.multitest import multipletests

from archive_paths import ROOT, SOURCE
from wr_combine_separation_correlations import SCORES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scores', type=Path,
                        default=Path.home()/'Downloads/wr_combined_route_metrics.csv')
    keys = ['nfl_id', 'draft_year']
    scores = pd.read_csv(parser.parse_args().scores, usecols=keys+SCORES)
    roster = pd.read_csv(SOURCE/'players.csv', usecols=keys+['display_name','draft_overall_pick'])
    career = pd.read_csv(SOURCE/'player_career_successes.csv',
                         usecols=['nfl_id','career_offensive_snaps','career_games_started'])
    players = scores.merge(roster, on=keys, validate='one_to_one').merge(
        career, on='nfl_id', how='left', validate='one_to_one')
    drafted = players.loc[players.draft_overall_pick.gt(0)].copy()
    sample = drafted.dropna(subset=SCORES+['career_offensive_snaps','career_games_started']).copy()
    sample['log_pick'] = np.log(sample.draft_overall_pick)
    for score in SCORES:
        sample[score+'_per10'] = sample[score]/10
    comparisons, associations = [], []
    for outcome in ['career_offensive_snaps','career_games_started']:
        sample['log_outcome'] = np.log1p(sample[outcome])
        baseline = 'log_outcome ~ log_pick + C(draft_year)'
        for label, terms in [('draft_only', []), *[(s,[s+'_per10']) for s in SCORES],
                             ('all_six', [s+'_per10' for s in SCORES])]:
            formula = ' + '.join([baseline, *terms])
            fit = smf.ols(formula, sample).fit(cov_type='HC3', use_t=True)
            # PRESS identity gives exactly the leave-one-receiver-out OLS errors.
            errors = fit.resid/(1-fit.get_influence().hat_matrix_diag)
            if label == 'draft_only':
                sample[outcome+'_loo_residual_log1p'] = errors
                sample[outcome+'_loo_expected'] = np.maximum(0,np.expm1(sample.log_outcome-errors))
            comparisons.append(dict(outcome=outcome, model=label, n=len(sample),
                loo_rmse=np.sqrt(np.mean(errors**2)), loo_mae=np.mean(np.abs(errors))))
            if label in SCORES:
                term = terms[0]
                low, high = fit.conf_int().loc[term]
                associations.append(dict(outcome=outcome, score=label, n=len(sample),
                    beta_per_10_points=fit.params[term], ci_low=low, ci_high=high, p=fit.pvalues[term]))
    results = pd.DataFrame(associations)
    results['p_bh'] = results.groupby('outcome').p.transform(lambda p: multipletests(p, method='fdr_bh')[1])
    cv = pd.DataFrame(comparisons)
    data = ROOT/'data'
    results.to_csv(data/'wr_draft_value_associations.csv', index=False)
    cv.to_csv(data/'wr_draft_value_validation.csv', index=False)
    sample.drop(columns=['log_outcome', *(s+'_per10' for s in SCORES)]).to_csv(
        data/'wr_draft_value_players.csv', index=False)
    print(f'Drafted: {len(drafted)}. Complete sample: {len(sample)}.')
    print(results.round(3).to_string(index=False))
    print(cv.round(3).to_string(index=False))


if __name__ == '__main__':
    main()

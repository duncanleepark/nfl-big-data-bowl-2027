"""Exploratory class holdout of NFL cut speed on the filtered pilot."""

import argparse
import numpy as np
import pandas as pd

from wr_breaking_route_metrics import ROOT

DATA = ROOT / 'data'
OUTCOMES = {
    'retention': ('speed_retention_pct', 'wr_shared_turn_transfer_pilot.csv', 'improvement_pp'),
    'exit-speed': ('exit_speed_mps', 'wr_shared_turn_exit_speed_transfer.csv', 'improvement_mps'),
}
BASE = ['entry_speed_mps', 'signed_angle_deg']


def predict(train, test, columns, target):
    # Equal total training weight per receiver, even when route counts differ.
    weights = 1 / train.groupby('nfl_id').nfl_id.transform('size').to_numpy()
    x = train[columns].to_numpy()
    mean = np.average(x, weights=weights, axis=0)
    scale = np.sqrt(np.average((x - mean) ** 2, weights=weights, axis=0))
    scale[scale == 0] = 1
    design = np.c_[np.ones(len(x)), (x - mean) / scale]
    # A fixed modest ridge penalty avoids choosing settings on the test classes.
    penalty = np.diag([0., *([1.] * len(columns))])
    coef = np.linalg.solve(design.T @ (weights[:, None] * design) + penalty,
                           design.T @ (weights * train[target].to_numpy()))
    return np.c_[np.ones(len(test)), (test[columns].to_numpy() - mean) / scale] @ coef


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--outcome', choices=OUTCOMES, default='retention')
    target, filename, improvement = OUTCOMES[parser.parse_args().outcome]
    data = pd.read_csv(DATA / 'wr_shared_turn_candidates.csv')
    combine = data.loc[data.domain.eq('combine')].dropna(subset=[target]).groupby('nfl_id').agg(
        combine_measurement=(target, 'median'), combine_reps=(target, 'size'))
    matched = data.loc[data.domain.eq('nfl')].dropna(subset=[target, *BASE]).join(
        combine, on='nfl_id', how='inner')
    rows = []
    for scope in ['all_regular', 'rookie']:
        nfl = matched
        if scope == 'rookie':
            nfl = nfl.loc[nfl.season.eq(nfl.draft_year)]
        for year in sorted(nfl.draft_year.unique()):
            train = nfl.loc[nfl.draft_year.ne(year)]
            test = nfl.loc[nfl.draft_year.eq(year)].copy()
            assert not set(train.nfl_id).intersection(test.nfl_id)
            test['baseline_error'] = abs(test[target] - predict(train, test, BASE, target))
            test['tracking_error'] = abs(test[target] - predict(
                train, test, BASE + ['combine_measurement'], target))
            players = test.groupby('nfl_id')[['baseline_error', 'tracking_error']].mean()
            rows.append(dict(scope=scope, draft_year=year, players=len(players),
                             one_combine_rep=test.loc[test.combine_reps.eq(1), 'nfl_id'].nunique(),
                             routes=len(test), baseline_mae=players.baseline_error.mean(),
                             tracking_mae=players.tracking_error.mean()))
    results = pd.DataFrame(rows)
    results[improvement] = results.baseline_mae - results.tracking_mae
    results.to_csv(DATA / filename, index=False)
    print(results.round(3).to_string(index=False))


if __name__ == '__main__':
    main()

"""Benchmark raw Combine GO speed against the official 40 on held-out classes.

Primary: median snap-to-throw maximum speed on >=10 regular-season NFL GO
routes, all available seasons. Sensitivities: >=20 routes, rookie only, a fixed
2.5-second window, body size and observed time available before the throw.
These are exploratory comparisons, not a prospective or causal evaluation.
"""

import argparse

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from wr_breaking_route_metrics import KEY, ROOT, SOURCE, YD_TO_M, scan_tracks, smooth_speed

DATA = ROOT / 'data'
FIGURES = ROOT / 'figures'
PREFIX = 'wr_go_speed_benchmark'
FIXED_SECONDS = 2.5
TARGETS = ['maximum_velocity_mps', 'fixed_2_5s_maximum_velocity_mps']
COMBINE = 'combine_go_maximum_velocity_mps'
SEED = 20261201


def save(frame, suffix):
    frame.to_csv(DATA / f'{PREFIX}_{suffix}.csv', index=False)


def speed_features(track, nfl=False):
    """Use only unique, finite, regular 10 Hz samples within the event window."""
    if track.empty:
        return dict(status='missing_tracking'), None
    g = track.copy()
    g['time'] = pd.to_datetime(g.time, format='ISO8601', errors='coerce')
    if g.time.isna().any():
        return dict(status='invalid_timestamps'), None
    g = g.sort_values('time')
    if nfl:
        snap = g.loc[g.event.eq('ball_snap'), 'time']
        throw = g.loc[g.event.eq('pass_forward'), 'time']
        if len(snap) != 1 or len(throw) != 1:
            return dict(status='nonunique_or_missing_snap_throw'), None
        if throw.iloc[0] <= snap.iloc[0]:
            return dict(status='throw_not_after_snap'), None
        g = g.loc[g.time.between(snap.iloc[0], throw.iloc[0])]
    if len(g) < 3:
        return dict(status='too_few_samples'), None
    t = (g.time - g.time.iloc[0]).dt.total_seconds().to_numpy()
    if not np.allclose(np.diff(t), .1, atol=1e-6, rtol=0):
        return dict(status='irregular_or_duplicate_timestamps'), None
    values = g[['x', 'y', 's']].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values[:, 2] < 0).any():
        return dict(status='invalid_tracking_values'), None
    xy = values[:, :2] * YD_TO_M
    raw = values[:, 2] * YD_TO_M
    speed = smooth_speed(raw)
    moving = raw[1:] > 2 * YD_TO_M
    ratios = np.linalg.norm(np.diff(xy, axis=0), axis=1) / np.diff(t)
    ratio = np.median(ratios[moving] / raw[1:][moving]) if moving.any() else np.nan
    peak = int(np.argmax(speed))
    fixed = np.nan
    if t[-1] >= FIXED_SECONDS - 1e-8:
        # Smooth again inside the fixed window: do not borrow later samples.
        fixed = float(smooth_speed(raw[t <= FIXED_SECONDS + 1e-8]).max())
    result = dict(status='observed', maximum_velocity_mps=float(speed[peak]),
                  fixed_2_5s_maximum_velocity_mps=fixed, duration_s=float(t[-1]),
                  speed_at_start_mps=float(speed[0]), peak_time_s=float(t[peak]),
                  peak_at_window_edge=bool(peak in [0, len(t) - 1]),
                  coordinate_speed_ratio=float(ratio),
                  displacement_to_peak_m=float(np.linalg.norm(xy[peak] - xy[0])),
                  window_start=str(g.time.iloc[0]), window_end=str(g.time.iloc[-1]))
    return result, (t, xy - xy[0], speed)


def extract(roster):
    c = pd.read_csv(SOURCE / 'combine_tracking.csv')
    c = c.loc[c.nfl_id.isin(roster.nfl_id) & c.entity_type.eq('PLAYER')
              & c.drill_name.eq('GO_ROUTE_RIGHT')]
    ckeys = ['nfl_id', 'draft_year', 'event_id', 'attempt']
    attempts, examples = [], []
    for key, g in c.groupby(ckeys, sort=True):
        result, trace = speed_features(g)
        attempts.append(dict(zip(ckeys, key)) | result)
        if trace is not None and sum(x[0] == ('combine', key[1]) for x in examples) < 2:
            examples.append((('combine', key[1]), str(key[0]), trace))
    attempts = pd.DataFrame(attempts)
    save(attempts, 'combine_attempts')
    players = attempts.loc[attempts.status.eq('observed')].groupby('nfl_id').agg(
        combine_go_maximum_velocity_mps=('maximum_velocity_mps', 'median'),
        combine_reps=('maximum_velocity_mps', 'size'))
    pp = pd.read_csv(SOURCE / 'player_play.csv', usecols=KEY + [
        'route_ran', 'lined_up_position', 'play_nullified_by_penalty'])
    games = pd.read_csv(SOURCE / 'games.csv', usecols=['game_id', 'season', 'season_type'])
    routes = pp.loc[pp.nfl_id.isin(roster.nfl_id) & pp.route_ran.eq('GO')
                    & pp.lined_up_position.isin(['WR', 'SLOT_WR'])
                    & pp.play_nullified_by_penalty.eq('N')].merge(
        games.loc[games.season_type.eq('REG')], on='game_id', validate='many_to_one')
    if routes.duplicated(KEY).any():
        raise ValueError('Duplicate NFL receiver-route keys')
    rows = []
    for subset, tracks in scan_tracks(routes):
        groups = dict(tuple(tracks.groupby(KEY)))
        for row in subset.sort_values(KEY).itertuples():
            key = tuple(getattr(row, k) for k in KEY)
            result, trace = speed_features(groups.get(key, tracks.iloc[:0]), nfl=True)
            rows.append(dict(zip(KEY, key)) | dict(season=row.season) | result)
            if trace is not None and sum(x[0] == ('nfl', row.season) for x in examples) < 2:
                examples.append((('nfl', row.season), ':'.join(map(str, key)), trace))
    routes = pd.DataFrame(rows).merge(roster[['nfl_id', 'draft_year']], on='nfl_id', validate='many_to_one')
    save(routes, 'routes')
    # Examples are fixed by year and key order, independently of outcome values.
    fig, axes = plt.subplots(6, 4, figsize=(16, 18), layout='constrained')
    for (domain_year, label, trace), (path, curve) in zip(examples, axes.reshape(-1, 2)):
        t, xy, speed = trace
        path.plot(*xy.T, '.-', ms=2)
        path.set_aspect('equal', adjustable='datalim')
        path.set_title(f'{domain_year[0]} {domain_year[1]}: {label}', fontsize=8)
        for i in range(0, len(t), 10):
            path.annotate(f'{t[i]:.0f}s', xy[i], fontsize=7)
        curve.plot(t, speed)
        curve.set(xlabel='Seconds from window start', ylabel='Speed (m/s)')
    for pair in axes.reshape(-1, 2)[len(examples):]:
        for ax in pair:
            ax.axis('off')
    fig.savefig(FIGURES / f'{PREFIX}_examples.png', dpi=120)
    plt.close(fig)
    return attempts, players, routes


def predict(train, test, columns, target):
    """Fixed ridge=1, unpenalized intercept, training-only standardization."""
    x = train[columns].to_numpy(dtype=float)
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale == 0] = 1
    design = np.c_[np.ones(len(train)), (x - mean) / scale]
    penalty = np.diag([0., *([1.] * len(columns))])
    coef = np.linalg.solve(design.T @ design + penalty, design.T @ train[target].to_numpy())
    return np.c_[np.ones(len(test)), (test[columns].to_numpy(dtype=float) - mean) / scale] @ coef


def paired_interval(frame, column, bootstrap):
    """Stratified player bootstrap of fixed OOF errors; does not refit models."""
    rng = np.random.default_rng(SEED)
    groups = [g[column].to_numpy() for _, g in frame.groupby('draft_year')]
    values = [np.concatenate([g[rng.integers(0, len(g), len(g))] for g in groups]).mean()
              for _ in range(bootstrap)]
    return np.quantile(values, [.025, .975])


def icc_absolute(a, b):
    """Two-way absolute-agreement single-measure ICC(A,1), two measurements."""
    x = np.column_stack([a, b])
    n, k = x.shape
    if n < 3:
        return np.nan
    mean = x.mean()
    row = k * np.square(x.mean(axis=1) - mean).sum() / (n - 1)
    col = n * np.square(x.mean(axis=0) - mean).sum() / (k - 1)
    err = np.square(x - x.mean(axis=1)[:, None] - x.mean(axis=0) + mean).sum() / ((n - 1) * (k - 1))
    denominator = row + (k - 1) * err + k * (col - err) / n
    return (row - err) / denominator if denominator else np.nan


def pair_statistics(a, b, bootstrap):
    a, b = np.asarray(a), np.asarray(b)
    result = dict(players=len(a), rho=np.nan, rho_low=np.nan, rho_high=np.nan,
                  icc_absolute=np.nan, icc_low=np.nan, icc_high=np.nan,
                  median_absolute_difference_mps=np.median(abs(a-b)) if len(a) else np.nan)
    if len(a) < 3 or np.unique(a).size < 2 or np.unique(b).size < 2:
        return result
    rng = np.random.default_rng(SEED)
    samples = rng.integers(0, len(a), size=(bootstrap, len(a)))
    correlations, iccs = [], []
    for ix in samples:
        if np.unique(a[ix]).size > 1 and np.unique(b[ix]).size > 1:
            correlations.append(spearmanr(a[ix], b[ix]).statistic)
            iccs.append(icc_absolute(a[ix], b[ix]))
    low, high = np.quantile(correlations, [.025, .975])
    ilow, ihigh = np.nanquantile(iccs, [.025, .975])
    return result | dict(rho=spearmanr(a, b).statistic, rho_low=low, rho_high=high,
                         icc_absolute=icc_absolute(a, b), icc_low=ilow, icc_high=ihigh)


def reliability(attempts, routes, bootstrap):
    pairs = []
    for player, g in attempts.loc[attempts.status.eq('observed')].groupby('nfl_id'):
        g = g.sort_values(['window_start', 'event_id', 'attempt'])
        if len(g) >= 2:
            pairs.append(dict(scope='combine', target='maximum_velocity_mps', nfl_id=player,
                              a=g.iloc[0].maximum_velocity_mps, b=g.iloc[1].maximum_velocity_mps))
    for scope in ['all_regular', 'rookie']:
        r = routes if scope == 'all_regular' else routes.loc[routes.season.eq(routes.draft_year)]
        for target in TARGETS:
            for player, g in r.dropna(subset=[target]).groupby('nfl_id'):
                games = sorted(g.game_id.unique())
                a = g.loc[g.game_id.isin(games[::2]), target]
                b = g.loc[g.game_id.isin(games[1::2]), target]
                if min(len(a), len(b)) >= 5:
                    pairs.append(dict(scope=scope, target=target, nfl_id=player,
                                      a=a.median(), b=b.median(), routes_a=len(a), routes_b=len(b)))
    pairs = pd.DataFrame(pairs)
    save(pairs, 'reliability_pairs')
    summary = [dict(scope=scope, target=target) | pair_statistics(g.a, g.b, bootstrap)
               for (scope, target), g in pairs.groupby(['scope', 'target'])]
    result = pd.DataFrame(summary)
    save(result, 'reliability')
    return result


def benchmark(roster, combine, routes, bootstrap):
    audits, folds, predictions, comparisons, correlations = [], [], [], [], []
    for scope in ['all_regular', 'rookie']:
        r = routes if scope == 'all_regular' else routes.loc[routes.season.eq(routes.draft_year)]
        for target in TARGETS:
            observed = r.dropna(subset=[target])
            agg = observed.groupby('nfl_id').agg(
                nfl_speed_mps=(target, 'median'), routes=(target, 'size'),
                median_time_to_throw_s=('duration_s', 'median'))
            players = roster.merge(combine, on='nfl_id', how='left', validate='one_to_one').merge(
                agg, on='nfl_id', how='left', validate='one_to_one')
            # All compared models, including size sensitivity, use this common sample.
            complete = players[['forty', COMBINE, 'combine_height', 'combine_weight']].gt(0).all(axis=1)
            for minimum in [10, 20]:
                players['eligible'] = complete & players.routes.ge(minimum)
                labels = dict(scope=scope, target=target, min_routes=minimum)
                audits.append(players.assign(**labels).copy())
                sample = players.loc[players.eligible].copy()
                if len(sample) < 10:
                    continue
                for trait in ['forty', COMBINE]:
                    stats = pair_statistics(sample[trait], sample.nfl_speed_mps, bootstrap)
                    # ICC and paired differences between unlike units are meaningless here.
                    correlations.append(labels | dict(trait=trait, players=len(sample), rho=stats['rho'],
                        low=stats['rho_low'], high=stats['rho_high']))
                models = {
                    'mean': [], 'forty': ['forty'], 'forty_go': ['forty', COMBINE],
                    'forty_size': ['forty', 'combine_height', 'combine_weight'],
                    'forty_size_go': ['forty', 'combine_height', 'combine_weight', COMBINE],
                    'forty_time': ['forty', 'median_time_to_throw_s'],
                    'forty_time_go': ['forty', 'median_time_to_throw_s', COMBINE],
                }
                oof = []
                for year in sorted(sample.draft_year.unique()):
                    train = sample.loc[sample.draft_year.ne(year)]
                    test = sample.loc[sample.draft_year.eq(year)].copy()
                    if len(train) < 5:
                        continue
                    assert not set(train.nfl_id).intersection(test.nfl_id)
                    for model, columns in models.items():
                        predicted = predict(train, test, columns, 'nfl_speed_mps')
                        test[f'{model}_error'] = abs(test.nfl_speed_mps - predicted)
                        folds.append(labels | dict(model=model, held_out_class=year, players=len(test),
                            train_players=len(train), mae_mps=float(test[f'{model}_error'].mean()),
                            rmse_mps=float(np.sqrt(np.mean((test.nfl_speed_mps - predicted) ** 2)))))
                        predictions.extend(labels | dict(model=model, held_out_class=year, nfl_id=row.nfl_id,
                            observed_mps=row.nfl_speed_mps, predicted_mps=float(pred), routes=row.routes)
                            for row, pred in zip(test.itertuples(), predicted))
                    oof.append(test)
                if not oof:
                    continue
                oof = pd.concat(oof)
                for baseline in ['forty', 'forty_size', 'forty_time']:
                    augmented = baseline + '_go'
                    oof['improvement'] = oof[f'{baseline}_error'] - oof[f'{augmented}_error']
                    low, high = paired_interval(oof, 'improvement', bootstrap)
                    comparisons.append(labels | dict(baseline=baseline, augmented=augmented,
                        players=len(oof), routes=int(oof.routes.sum()),
                        baseline_mae_mps=oof[f'{baseline}_error'].mean(),
                        tracking_mae_mps=oof[f'{augmented}_error'].mean(),
                        improvement_mps=oof.improvement.mean(), low=low, high=high))
    predicted = pd.DataFrame(predictions)
    assert not predicted.duplicated(['scope', 'target', 'min_routes', 'model', 'nfl_id']).any()
    for suffix, rows in [('folds', folds), ('predictions', predictions),
                         ('comparisons', comparisons), ('correlations', correlations)]:
        save(pd.DataFrame(rows), suffix)
    save(pd.concat(audits, ignore_index=True), 'players')
    return pd.DataFrame(comparisons), pd.DataFrame(folds), pd.DataFrame(correlations)


def plot_results(comparisons, folds, rel):
    primary = comparisons.loc[comparisons.scope.eq('all_regular')
                              & comparisons.target.eq(TARGETS[0]) & comparisons.min_routes.eq(10)]
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.5), layout='constrained')
    labels = {'forty': '40 only', 'forty_size': '40 + body size', 'forty_time': '40 + observed throw time'}
    for y, row in enumerate(primary.itertuples()):
        axes[0].plot([row.low, row.high], [y, y], color='tab:blue')
        axes[0].plot(row.improvement_mps, y, 'o', color='tab:blue')
    axes[0].axvline(0, color='gray', ls='--')
    axes[0].set(yticks=range(len(primary)), yticklabels=[labels[x] for x in primary.baseline],
                xlabel='MAE improvement from GO tracking (m/s)', title='Primary: added predictive value')
    f = folds.loc[folds.scope.eq('all_regular') & folds.target.eq(TARGETS[0]) & folds.min_routes.eq(10)]
    table = f.pivot(index='held_out_class', columns='model', values='mae_mps')
    x = np.arange(len(table))
    axes[1].bar(x-.18, table.forty, width=.36, label='40 only')
    axes[1].bar(x+.18, table.forty_go, width=.36, label='40 + GO tracking')
    axes[1].set(xticks=x, xticklabels=table.index, ylabel='Player-level MAE (m/s)',
                xlabel='Held-out draft class', title='Primary: performance by class')
    axes[1].legend(fontsize=8)
    nfl = rel.loc[rel.scope.isin(['all_regular', 'rookie'])]
    for y, row in enumerate(nfl.itertuples()):
        axes[2].plot([row.rho_low, row.rho_high], [y, y], color='tab:green')
        axes[2].plot(row.rho, y, 'o', color='tab:green')
    names = [f'{r.scope}: {"to throw" if r.target == TARGETS[0] else "2.5 s"} (n={r.players})'
             for r in nfl.itertuples()]
    axes[2].set(yticks=range(len(nfl)), yticklabels=names, xlim=(-1, 1),
                xlabel='Spearman correlation between game halves', title='NFL measurement stability')
    axes[2].axvline(0, color='gray', ls='--')
    fig.suptitle('Exploratory GO-speed benchmark; positive improvement favors tracking', fontsize=12)
    fig.savefig(FIGURES / f'{PREFIX}.png', dpi=160)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reuse-extraction', action='store_true')
    parser.add_argument('--bootstrap', type=int, default=2000)
    args = parser.parse_args()
    roster = pd.read_csv(SOURCE / 'combine_results.csv').query("combine_position == 'WR'")
    names = pd.read_csv(SOURCE / 'players.csv', usecols=['nfl_id', 'display_name'])
    roster = roster.merge(names, on='nfl_id', validate='one_to_one')
    if args.reuse_extraction:
        attempts = pd.read_csv(DATA / f'{PREFIX}_combine_attempts.csv')
        routes = pd.read_csv(DATA / f'{PREFIX}_routes.csv')
        combine = attempts.loc[attempts.status.eq('observed')].groupby('nfl_id').agg(
            combine_go_maximum_velocity_mps=('maximum_velocity_mps', 'median'),
            combine_reps=('maximum_velocity_mps', 'size'))
    else:
        attempts, combine, routes = extract(roster)
    rel = reliability(attempts, routes, args.bootstrap)
    comparisons, folds, correlations = benchmark(roster, combine, routes, args.bootstrap)
    plot_results(comparisons, folds, rel)
    primary = comparisons.loc[comparisons.scope.eq('all_regular')
                              & comparisons.target.eq(TARGETS[0]) & comparisons.min_routes.eq(10)]
    primary_folds = folds.loc[folds.scope.eq('all_regular') & folds.target.eq(TARGETS[0])
                              & folds.min_routes.eq(10)]
    primary_players = pd.read_csv(DATA / f'{PREFIX}_players.csv')
    primary_players = primary_players.loc[primary_players.scope.eq('all_regular')
        & primary_players.target.eq(TARGETS[0]) & primary_players.min_routes.eq(10)
        & primary_players.eligible]
    quality = []
    for domain, frame in [('Combine', attempts), ('NFL', routes)]:
        valid = frame.loc[frame.status.eq('observed')]
        quality.append(f'{domain}: median coordinate/speed ratio={valid.coordinate_speed_ratio.median():.3f}; '
            f'median peak time={valid.peak_time_s.median():.2f}s; '
            f'median displacement to peak={valid.displacement_to_peak_m.median():.2f}m; '
            f'peak at window edge={valid.peak_at_window_edge.mean():.1%}; '
            f'already moving >=1 m/s at window start={valid.speed_at_start_mps.ge(1).mean():.1%}')
    lines = [__doc__, '', 'Units: source yards/s converted to m/s with 0.9144.',
        'Speed: centered three-sample mean, truncated at measurement-window boundaries.',
        'Combine feature: median recording maximum, GO_ROUTE_RIGHT only; no partner scores.',
        'NFL: REG, non-nullified GO, WR/SLOT_WR, targets and non-targets; no separation filter.',
        'Fixed-window sensitivity: maximum from snap through 2.5 s, only if fully observed.',
        'One observation per receiver; median route maxima; no route-count weighting.',
        'All models use the same players with positive 40, GO speed, height and weight.',
        'Evaluation: leave one draft class out; fixed ridge=1; training-only standardization.',
        'Positive improvement = baseline MAE minus augmented MAE; higher is better.',
        f'Intervals: {args.bootstrap:,} player bootstraps within draft class of fixed OOF errors.',
        'These intervals condition on fitted models and omit training-set uncertainty.',
        'Time-to-throw models use observed NFL context and are diagnostic, not scouting models.',
        'Rookie-only analysis reduces unequal exposure; season completeness is unverified.',
        'All-season outcomes overlap calendar years across draft classes; not a historical backtest.',
        'Sensitivity analyses are not independent replications or alternative primary tests.',
        'Windows, units and path labels have tracking diagnostics, not independent film validation.',
        'Reliability: NFL alternating chronological games, >=5 routes in each half.',
        'NFL game-half medians compare sets of routes; ICC is not single-route repeatability.',
        'Combine: first two valid chronological attempts; very few repeats.',
        '', f'Combine recordings: {len(attempts)}, players: {attempts.nfl_id.nunique()}',
        'Combine statuses: ' + str(attempts.status.value_counts().to_dict()),
        f'NFL routes: {len(routes)}, players: {routes.nfl_id.nunique()}',
        'NFL statuses: ' + str(routes.status.value_counts().to_dict()),
        '', 'PRIMARY RESULT', primary.round(4).to_string(index=False),
        'Primary players by draft class: ' + str(primary_players.draft_year.value_counts().sort_index().to_dict()),
        'Primary players by Combine rep count: ' + str(primary_players.combine_reps.value_counts().sort_index().to_dict()),
        '', 'INTERPRETATION',
        'Raw GO speed is associated with NFL GO speed, but the primary added-value comparison does not improve.',
        'Rookie-only gains are suggestive; all comparison intervals include zero, including fixed-window and size/time controls.',
        'There is no established incremental predictive value beyond the official 40 in this benchmark.',
        'Combine peaks occur later and farther into the run than NFL pre-throw peaks; these are realized speeds, not matched maximum capacities.',
        'The fixed-window sensitivity limits NFL opportunity; it still uses full-recording Combine maximum speed.',
        'NFL paths retain the source GO label, including rounded paths, motion and adjustments; no geometric screen is applied.',
        'Only seven Combine repeat pairs exist, so reliability of the Combine trait remains uncertain.',
        'This benchmark does not test separation, receiving production, or whether all Combine tracking is uninformative.',
        '', 'TRACKING QUALITY DIAGNOSTICS', *quality,
        '', 'PRIMARY FOLDS', primary_folds.round(4).to_string(index=False),
        '', 'COMPARISONS', comparisons.round(4).to_string(index=False),
        '', 'RELIABILITY', rel.round(4).to_string(index=False),
        '', 'CORRELATIONS (common model samples)', correlations.round(4).to_string(index=False)]
    summary = '\n'.join(lines) + '\n'
    (FIGURES / f'{PREFIX}_summary.txt').write_text(summary)
    print(summary, flush=True)


if __name__ == '__main__':
    main()

"""Pool NFL GO observations across games and test Combine GO added value.

Every held-out class gets training-only context adjustment, variance components,
trait standardization and measurement-error meta-regression. Observed held-out
game means supply evaluation targets, never receiver-specific predictions.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

from wr_variance_diagnostic import VarianceModel, resample_players


ROOT = Path(__file__).resolve().parents[1]
DATA, FIGURES = ROOT / 'data', ROOT / 'figures'
PREFIX = 'wr_go_pooled'
KEY = ['game_id', 'play_id', 'nfl_id']
BASE = ['forty', 'combine_height', 'combine_weight']
GO = 'combine_go_speed_mps'
MODELS = {'mean': [], 'baseline': BASE, 'augmented': BASE + [GO]}
SEED = 20261203


@dataclass
class Scenario:
    name: str
    label: str
    target: str
    frame: pd.DataFrame
    fixed_window: bool = False


def load_data():
    routes = pd.read_csv(DATA / 'wr_go_speed_benchmark_routes.csv')
    context = ['cushion', 'team_coverage_man_zone', 'lined_up_position',
               'in_motion_at_ball_snap']
    pp = pd.read_csv(ROOT / 'nfl-big-data-bowl-2027' / 'player_play.csv', usecols=KEY + context)
    if pp.duplicated(KEY).any():
        raise ValueError('Duplicate player-play keys')
    routes = routes.loc[routes.status.eq('observed')].merge(pp, on=KEY, validate='one_to_one')
    roster = pd.read_csv(ROOT / 'nfl-big-data-bowl-2027' / 'combine_results.csv')
    roster = roster.loc[roster.combine_position.eq('WR')]
    attempts = pd.read_csv(DATA / 'wr_go_speed_benchmark_combine_attempts.csv')
    go = attempts.loc[attempts.status.eq('observed')].groupby('nfl_id').agg(
        combine_go_speed_mps=('maximum_velocity_mps', 'median'),
        combine_reps=('maximum_velocity_mps', 'size'))
    roster = roster.merge(go, on='nfl_id', how='left', validate='one_to_one')
    names = pd.read_csv(ROOT / 'nfl-big-data-bowl-2027' / 'players.csv',
                        usecols=['nfl_id', 'display_name'])
    roster = roster.merge(names, on='nfl_id', how='left', validate='one_to_one')
    common = roster.loc[roster[BASE + [GO]].gt(0).all(axis=1)]
    raw_counts = routes.groupby('nfl_id').size()
    routes = routes.dropna(subset=context)
    if not routes.team_coverage_man_zone.isin(['MAN_COVERAGE', 'ZONE_COVERAGE']).all():
        raise ValueError('Unexpected coverage category')
    routes['is_man'] = routes.team_coverage_man_zone.eq('MAN_COVERAGE').astype(float)
    routes['is_slot'] = routes.lined_up_position.eq('SLOT_WR').astype(float)
    routes['motion'] = routes.in_motion_at_ball_snap.astype(bool).astype(float)
    routes['duration_squared'] = routes.duration_s ** 2
    routes = routes.merge(common.drop(columns='draft_year'), on='nfl_id',
                          how='inner', validate='many_to_one')
    routes['cluster'] = routes.nfl_id
    if routes.duplicated(KEY).any():
        raise ValueError('Duplicate receiver-route')
    needed = ['maximum_velocity_mps', 'speed_at_start_mps', 'cushion', *BASE, GO]
    if not np.isfinite(routes[needed].to_numpy(float)).all():
        raise ValueError('Nonfinite values in primary sample')
    prior = pd.read_csv(DATA / 'wr_go_speed_benchmark_players.csv')
    original = prior.loc[prior.scope.eq('all_regular') & prior.target.eq('maximum_velocity_mps')
                         & prior.min_routes.eq(10) & prior.eligible, 'nfl_id']
    scenarios = [
        Scenario('primary', 'All regular-season GO', 'maximum_velocity_mps', routes),
        Scenario('rookie', 'Rookie-season GO', 'maximum_velocity_mps',
                 routes.loc[routes.season.eq(routes.draft_year)].copy()),
        Scenario('fixed_2_5s', 'GO maximum through 2.5 s', 'fixed_2_5s_maximum_velocity_mps',
                 routes.dropna(subset=['fixed_2_5s_maximum_velocity_mps']).copy(), True),
        Scenario('original57', 'Original 57-player cohort', 'maximum_velocity_mps',
                 routes.loc[routes.nfl_id.isin(original)].copy()),
    ]
    coverage = roster[['nfl_id', 'display_name', 'draft_year', *BASE, GO, 'combine_reps']].copy()
    coverage['complete_combine'] = coverage[BASE + [GO]].gt(0).all(axis=1)
    coverage['observed_go_routes_before_context'] = coverage.nfl_id.map(raw_counts).fillna(0).astype(int)
    return scenarios, coverage


class Design:
    """Fit numerical preprocessing on training data only; all terms prespecified."""

    def __init__(self, frame, numeric, binary=()):
        self.numeric, self.binary = list(numeric), list(binary)
        self.means = frame[self.numeric].mean().to_numpy(float)
        self.scales = frame[self.numeric].std(ddof=0).to_numpy(float)
        self.scales = np.where(self.scales == 0, 1., self.scales)
        self.names = ['Intercept', *self.numeric, *self.binary]

    def transform(self, frame):
        numeric = (frame[self.numeric].to_numpy(float) - self.means) / self.scales
        binary = frame[self.binary].to_numpy(float)
        return np.column_stack([np.ones(len(frame)), numeric, binary])


def context_design(frame, fixed_window):
    # A linear season term permits explicit extrapolation when earliest-class
    # holdout has no training routes from 2023. Such rows are flagged in audits.
    numeric = ['speed_at_start_mps', 'cushion', 'season']
    if not fixed_window:
        numeric = ['duration_s', 'duration_squared', *numeric]
    return Design(frame, numeric, ['is_man', 'is_slot', 'motion'])


def fit_context(frame, target, fixed_window):
    design = context_design(frame, fixed_window)
    x = design.transform(frame)
    model = VarianceModel(frame[target], x, frame.cluster, frame.game_id, True)
    fit = model.fit()
    beta = np.zeros(x.shape[1])
    beta[model.columns] = fit['beta']
    return design, beta, fit, model


def adjusted_values(frame, target, design, beta):
    # Retain the common reference-context intercept in absolute speed units.
    return frame[target].to_numpy() - (design.transform(frame) @ beta - beta[0])


def player_measurements(frame, values, game_variance, residual_variance):
    """GLS sufficient statistics for a player's level, before any shrinkage.

    Given variance components, each game mean has variance vg + ve/n_game.
    This preserves measurement precision without regressing on pre-shrunk BLUPs.
    """
    data = frame.assign(adjusted=values)
    games = data.groupby(['cluster', 'game_id'], sort=True).agg(
        observed=('adjusted', 'mean'), routes=('adjusted', 'size')).reset_index()
    games['variance'] = game_variance + residual_variance / games.routes
    games['precision'] = 1 / games.variance
    games['weighted'] = games.observed * games.precision
    players = games.groupby('cluster').agg(
        weighted=('weighted', 'sum'), precision=('precision', 'sum'),
        evaluation_target=('observed', 'mean'), routes=('routes', 'sum'),
        games=('game_id', 'size')).reset_index()
    players['measurement'] = players.weighted / players.precision
    players['sampling_variance'] = 1 / players.precision
    metadata = frame.groupby('cluster', sort=True).first().reset_index()
    columns = ['cluster', 'nfl_id', 'draft_year', 'display_name', 'combine_reps', *BASE, GO]
    players = players.merge(metadata[columns], on='cluster', validate='one_to_one')
    return players, games


def fit_measurement_regression(y, variance, x):
    """REML random-effects meta-regression, known within-player sampling variance."""
    y, variance, x = np.asarray(y, float), np.asarray(variance, float), np.asarray(x, float)
    if np.any(variance <= 0) or np.linalg.matrix_rank(x) != x.shape[1]:
        raise ValueError('Positive sampling variances and full rank are required')
    n, p = x.shape
    if n <= p:
        raise ValueError('Insufficient training players')

    def evaluate(tau, details=False):
        total = variance + tau
        weights = 1 / total
        xx = x.T @ (weights[:, None] * x)
        xy = x.T @ (weights * y)
        beta = np.linalg.solve(xx, xy)
        residual = y - x @ beta
        objective = np.log(total).sum() + np.linalg.slogdet(xx)[1] + np.sum(weights * residual ** 2)
        return (objective, beta) if details else objective

    upper = max(float(np.var(y)), float(variance.max()), 1e-4) * 100
    optimum = minimize_scalar(evaluate, bounds=(0., upper), method='bounded',
                              options={'xatol': 1e-10})
    if not optimum.success:
        raise RuntimeError('Measurement-regression optimizer failed')
    tau = float(optimum.x) if optimum.fun < evaluate(0.) - 1e-8 else 0.
    _, beta = evaluate(tau, True)
    if tau > upper * .99:
        raise RuntimeError('Measurement regression reached variance upper bound')
    return beta, tau


def evaluate_scenario(scenario, frame=None, save_details=False):
    frame = scenario.frame if frame is None else frame
    rows, fold_rows, coef_rows, game_rows = [], [], [], []
    for year in sorted(frame.draft_year.unique()):
        train = frame.loc[frame.draft_year.ne(year)].copy()
        test = frame.loc[frame.draft_year.eq(year)].copy()
        if set(train.nfl_id).intersection(test.nfl_id):
            raise AssertionError('Receiver leakage across classes')
        design, beta, variance, _ = fit_context(train, scenario.target, scenario.fixed_window)
        train_players, _ = player_measurements(train, adjusted_values(train, scenario.target, design, beta),
                                               variance['game_variance'], variance['residual_variance'])
        test_players, test_games = player_measurements(test,
            adjusted_values(test, scenario.target, design, beta),
            variance['game_variance'], variance['residual_variance'])
        prediction = test_players[['cluster', 'nfl_id', 'draft_year', 'display_name', 'routes',
                                   'games', 'evaluation_target', 'sampling_variance']].copy()
        prediction['scenario'], prediction['held_out_class'] = scenario.name, year
        for name, traits in MODELS.items():
            trait_design = Design(train_players, traits)
            coefficient, tau = fit_measurement_regression(train_players.measurement,
                train_players.sampling_variance, trait_design.transform(train_players))
            predicted = trait_design.transform(test_players) @ coefficient
            prediction[f'{name}_prediction'] = predicted
            prediction[f'{name}_error'] = np.abs(predicted - test_players.evaluation_target)
            prediction[f'{name}_squared_error'] = (predicted - test_players.evaluation_target) ** 2
            fold_rows.append(dict(scenario=scenario.name, held_out_class=year, model=name,
                players=len(test_players), train_players=len(train_players),
                routes=len(test), mae_mps=prediction[f'{name}_error'].mean(),
                rmse_mps=np.sqrt(prediction[f'{name}_squared_error'].mean()),
                remaining_player_variance=tau,
                context_player_variance=variance['player_variance'],
                context_game_variance=variance['game_variance'],
                context_residual_variance=variance['residual_variance'],
                season_extrapolation_routes=int((~test.season.between(train.season.min(), train.season.max())).sum())))
            if save_details:
                for term, value in zip(trait_design.names, coefficient):
                    coef_rows.append(dict(scenario=scenario.name, held_out_class=year,
                                          model=name, term=term, coefficient=value))
        prediction['improvement_mps'] = prediction.baseline_error - prediction.augmented_error
        rows.append(prediction)
        if save_details:
            test_games['scenario'], test_games['held_out_class'] = scenario.name, year
            game_rows.append(test_games)
            for term, value in zip(design.names, beta):
                coef_rows.append(dict(scenario=scenario.name, held_out_class=year,
                                      model='context', term=term, coefficient=value))
    predicted = pd.concat(rows, ignore_index=True)
    if predicted.cluster.duplicated().any():
        raise AssertionError('Each receiver must be evaluated exactly once')
    summary = dict(scenario=scenario.name, label=scenario.label, players=len(predicted),
        routes=int(predicted.routes.sum()), games=int(predicted.games.sum()),
        mean_mae_mps=predicted.mean_error.mean(), baseline_mae_mps=predicted.baseline_error.mean(),
        augmented_mae_mps=predicted.augmented_error.mean(),
        improvement_mps=predicted.improvement_mps.mean(),
        baseline_rmse_mps=np.sqrt(predicted.baseline_squared_error.mean()),
        augmented_rmse_mps=np.sqrt(predicted.augmented_squared_error.mean()),
        improved_players=int(predicted.improvement_mps.gt(0).sum()))
    return summary, predicted, pd.DataFrame(fold_rows), pd.DataFrame(coef_rows), game_rows


def bootstrap_pipeline(scenario, repetitions):
    rng = np.random.default_rng(SEED)
    frame = scenario.frame.reset_index(drop=True)
    rows, failures = [], []
    for rep in range(repetitions):
        ix, groups = resample_players(frame, rng)
        sampled = frame.iloc[ix].copy().reset_index(drop=True)
        sampled['cluster'] = groups
        try:
            summary, _, _, _, _ = evaluate_scenario(scenario, sampled)
            rows.append(dict(replicate=rep, **summary))
        except (ValueError, RuntimeError, np.linalg.LinAlgError) as error:
            failures.append(dict(scenario=scenario.name, replicate=rep, reason=str(error)))
        if (rep + 1) % 100 == 0:
            print(f'  {scenario.name}: {rep + 1}/{repetitions} full-pipeline bootstraps', flush=True)
    return pd.DataFrame(rows), failures


def receiver_summaries(scenario):
    frame = scenario.frame
    design, beta, variance, model = fit_context(frame, scenario.target, scenario.fixed_window)
    values = adjusted_values(frame, scenario.target, design, beta)
    players, games = player_measurements(frame, values, variance['game_variance'], variance['residual_variance'])
    u = variance['player_variance']
    reliability = u / (u + players.sampling_variance)
    players['shrinkage_reliability'] = reliability
    players['pooled_speed_mps'] = beta[0] + reliability * (players.measurement - beta[0])
    players['measurement_se_mps'] = np.sqrt(players.sampling_variance)

    # Prediction-error variance for beta_reference + u_player includes estimated
    # fixed effects (Henderson identity), conditional on fitted variance components.
    x = design.transform(frame)[:, model.columns]
    ve, vg = variance['residual_variance'], variance['game_variance']
    sums = np.zeros((len(model.count), x.shape[1]))
    np.add.at(sums, model.game, x)
    denominators = ve + vg * model.count
    player_x = np.zeros((model.n_players, x.shape[1]))
    np.add.at(player_x, model.game_player, sums / denominators[:, None])
    precision = np.bincount(model.game_player, weights=model.count / denominators)
    player_weight = u / (1 + u * precision)
    # X' W^-1 X, then remove the receiver random-intercept contribution.
    within = x.T @ x / ve - sums.T @ ((vg / (ve * denominators))[:, None] * sums)
    xx = within - player_x.T @ (player_weight[:, None] * player_x)
    cov_beta = np.linalg.inv(xx)
    reference = np.zeros(x.shape[1])
    reference[np.flatnonzero(model.columns == 0)[0]] = 1
    adjustment = reference - player_weight[:, None] * player_x
    prediction_variance = u / (1 + u * precision)
    prediction_variance += np.einsum('ij,jk,ik->i', adjustment, cov_beta, adjustment)
    # Factorization order differs from sorted groupby order; map explicitly.
    cluster_order = pd.unique(frame.cluster)
    error_variance = dict(zip(cluster_order, prediction_variance))
    players['pooled_se_mps'] = np.sqrt(players.cluster.map(error_variance))
    players['pooled_low_mps'] = players.pooled_speed_mps - 1.96 * players.pooled_se_mps
    players['pooled_high_mps'] = players.pooled_speed_mps + 1.96 * players.pooled_se_mps
    players['scenario'] = scenario.name
    players['reference_speed_mps'] = beta[0]
    return players, games, variance


def influence_analysis(scenario):
    rows = []
    metadata = scenario.frame.groupby('nfl_id').first()
    for player, row in metadata.iterrows():
        summary, _, _, _, _ = evaluate_scenario(scenario,
            scenario.frame.loc[scenario.frame.nfl_id.ne(player)])
        rows.append(dict(removed_nfl_id=player, removed_name=row.display_name,
                         **summary))
    return pd.DataFrame(rows)


def plot_results(summary, folds, players):
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.8), layout='constrained')
    for i, row in enumerate(summary.itertuples()):
        axes[0].plot([row.low, row.high], [i, i], color='#4c78a8', lw=2)
        axes[0].plot(row.improvement_mps, i, 'o', color='#234c70')
    axes[0].axvline(0, color='gray', ls='--')
    axes[0].set(yticks=range(len(summary)), yticklabels=summary.label,
                xlabel='Baseline MAE minus augmented MAE (m/s)', title='Added value of Combine GO speed')
    axes[0].invert_yaxis()
    primary = folds.loc[folds.scenario.eq('primary')]
    table = primary.pivot(index='held_out_class', columns='model', values='mae_mps')
    positions = np.arange(len(table))
    axes[1].bar(positions - .18, table.baseline, width=.36, label='40 + size', color='#7a9dbb')
    axes[1].bar(positions + .18, table.augmented, width=.36, label='40 + size + GO', color='#e8a146')
    axes[1].set(xticks=positions, xticklabels=table.index, ylabel='Equal-receiver MAE (m/s)',
                xlabel='Held-out draft class', title='Primary: results by class')
    axes[1].legend(fontsize=8)
    scatter = axes[2].scatter(players.games, players.shrinkage_reliability, c=players.routes,
                             cmap='viridis', s=35, alpha=.85)
    fig.colorbar(scatter, ax=axes[2], label='NFL routes', fraction=.05, pad=.02)
    axes[2].set(xlabel='Distinct games observed', ylabel='Conditional shrinkage reliability',
                ylim=(0, 1), title='NFL evidence available per receiver')
    fig.suptitle('Pooled GO-speed analysis: exploratory class holdouts', fontsize=13)
    fig.savefig(FIGURES / f'{PREFIX}.png', dpi=160)
    plt.close(fig)

    p = players.sort_values('display_name').reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(9, max(9, .23 * len(p) + 1.8)), layout='constrained')
    for i, row in enumerate(p.itertuples()):
        ax.plot([row.pooled_low_mps, row.pooled_high_mps], [i, i], color='#a4b6c7', lw=1.5)
        ax.plot(row.pooled_speed_mps, i, 'o', color='#285575', ms=3)
    ax.axvline(p.reference_speed_mps.iloc[0], color='gray', ls='--')
    ax.set(yticks=range(len(p)), yticklabels=[f'{r.display_name} ({r.games} games, {r.routes} routes)'
           for r in p.itertuples()], xlabel='Pooled mean route maximum at reference context (m/s)',
           title='NFL movement estimates and approximate 95% prediction-error intervals\nAlphabetical order; descriptive, not talent rankings')
    ax.tick_params(axis='y', labelsize=8)
    ax.invert_yaxis()
    fig.savefig(FIGURES / f'{PREFIX}_receivers.png', dpi=160)
    plt.close(fig)


def write_report(summary, folds, players, coverage, influence, failures, bootstrap):
    primary = summary.loc[summary.scenario.eq('primary')].iloc[0]
    f = folds.loc[folds.scenario.eq('primary')]
    by_class = f.pivot(index='held_out_class', columns='model', values='mae_mps')
    fold_improvement = by_class.baseline - by_class.augmented
    uncertain = summary.loc[summary.low.le(0) & summary.high.ge(0)]
    lines = [
        'POOLED NFL GO-SPEED ANALYSIS', '',
        f'Primary: {primary.players} receivers, {primary.routes} routes, {primary.games} receiver-games.',
        f'Baseline MAE: {primary.baseline_mae_mps:.4f} m/s; with Combine GO: {primary.augmented_mae_mps:.4f} m/s.',
        f'Improvement: {primary.improvement_mps:+.4f} m/s; full-pipeline 95% bootstrap interval [{primary.low:+.4f}, {primary.high:+.4f}].',
        'Positive improvement favors adding tracking. Each receiver has equal evaluation weight.', '',
        'READOUT',
        f'Tracking improves MAE in {int(fold_improvement.gt(0).sum())} of {len(fold_improvement)} primary class holdouts.',
        f'{len(uncertain)} of {len(summary)} comparison intervals include zero.',
        'The current analysis does not establish incremental predictive value for full-',
        'recording Combine GO maximum speed beyond official 40 and body size.',
        'NFL pooling produces useful precision estimates, but this alone is not evidence',
        'that Combine GO tracking improves scouting predictions. Keep the pooled NFL',
        'estimates as a movement benchmark and treat this added-value result as uncertain.',
        'An eventual matched early-acceleration/segment analysis would test a different',
        'measurement, requiring its own definition and validation before outcome testing.', '',
        'METHOD',
        'Source: unchanged observed NFL GO exports, REG/non-nullified WR/slot. Keep complete',
        'cushion, coverage, alignment and motion context. All models use identical receivers',
        'with positive official 40, height, weight and median raw Combine GO maximum speed.',
        'Primary includes >=1 complete NFL route, replacing a hard exposure cutoff with',
        'measurement precision. Original57 sensitivity preserves the previous primary cohort.',
        'Rookie-only and fixed 2.5-second NFL-window analyses are prespecified sensitivities.',
        'The latter excludes early throws, but still uses full-recording Combine maxima.', '',
        'Within each leave-one-draft-class-out fold:',
        '1. Fit NFL context plus random receiver and nested receiver-game intercepts using',
        '   training receivers only, by Gaussian REML. Numerical scaling uses training data.',
        '   Context: duration + duration squared (except fixed window), speed at snap, cushion,',
        '   linear NFL season, man/zone, WR/slot and motion. Linear season replaces categorical',
        '   season to permit explicit extrapolation to 2023 when that class is held out.',
        '   Extrapolated rows are counted below. No cohort intercept or outcome-selected terms.',
        '2. Remove fixed context deviations, keeping the training reference-context intercept.',
        '   Identical adjustment is used for baseline and augmented models.',
        '3. Form unshrunk GLS receiver-level sufficient statistics, with measurement variance',
        '   derived from the training game and route variances and actual route/game counts.',
        '   Fit a REML random-effects measurement-error meta-regression: receiver variance',
        '   plus that known sampling variance. This carries unequal NFL precision into fitting',
        '   without using pre-shrunk BLUPs as ground truth. No ridge or tuned hyperparameters.',
        '   Baseline traits: official 40, height, weight; augmented adds raw Combine GO speed.',
        '   Exported trait coefficients express speed change per training-sample SD.',
        '   A mean-only hierarchical model supplies a diagnostic no-trait comparator.',
        '4. Predict held-out receivers using their Combine traits only. No held-out player',
        '   or game random effect is estimated for their prediction. Their NFL routes supply',
        '   only evaluation outcomes: mean adjusted speed per game, then mean across games.',
        '   Each game has equal weight within receiver; each receiver has equal final weight.',
        '   Evaluation targets are unshrunk, identical across models, and remain noisy.', '',
        f'Uncertainty: {bootstrap} receiver-cluster bootstrap samples, stratified by draft class,',
        'seed 20261203. Resample entire histories; duplicate draws become distinct clusters.',
        'Every bootstrap refits context, variance components, trait scaling, measurement-error',
        'regression and all class holdouts. Intervals are 2.5/97.5 percentiles of paired MAE',
        'differences. Failed replicates are logged, not silently replaced. Classes themselves',
        'are not resampled; only three classes exist. Shared team/QB dependence is not modeled.', '',
        'DESCRIPTIVE NFL RECEIVER ESTIMATES',
        'Fit the context-only mixed model to the full primary sample, without Combine traits.',
        'Export empirical-Bayes receiver estimates at common reference context, shrinkage',
        'reliability, route/game counts and approximate 95% prediction-error intervals.',
        'Intervals include fixed-effect estimation uncertainty, conditional on fitted variance',
        'components, and omit variance-component/context-specification uncertainty. They are',
        'descriptive and are never used as held-out ground truth or prediction inputs.',
        f'Median routes/games: {players.routes.median():.1f}/{players.games.median():.1f}.',
        f'Median conditional reliability: {players.shrinkage_reliability.median():.3f}.',
        f'Median 95% interval width: {(players.pooled_high_mps-players.pooled_low_mps).median():.3f} m/s.', '',
        'COMPARISONS', summary.round(4).to_string(index=False), '',
        'PRIMARY FOLDS', f.round(4).to_string(index=False), '',
        'INFLUENCE: FULL PRIMARY PIPELINE REFIT AFTER REMOVING EACH RECEIVER',
        f'Leave-one-receiver-out improvement range: {influence.improvement_mps.min():+.4f} to {influence.improvement_mps.max():+.4f} m/s.',
        influence.sort_values('improvement_mps')[['removed_name','improvement_mps']].head(5).round(4).to_string(index=False),
        influence.sort_values('improvement_mps')[['removed_name','improvement_mps']].tail(5).round(4).to_string(index=False), '',
        'SAMPLE COVERAGE', coverage.to_string(index=False), '',
        f'BOOTSTRAP FAILURE COUNT: {len(failures)}', '',
        'INTERPRETATION LIMITS',
        'These are exploratory class holdouts, not prospective validation: all classes have',
        'already been inspected and NFL calendar years overlap across classes. Context uses',
        'observed NFL circumstances; the target is context-adjusted movement, not an absolute',
        'Combine-only forecast of future realized NFL speed. Receiver effects may contain',
        'persistent team/QB, coaching and role effects. Tracking and route labels are not',
        f'independently film-validated. {int(players.combine_reps.eq(1).sum())} primary receivers have only one Combine GO rep;',
        'the analysis models NFL measurement uncertainty, not unknown Combine trait error.',
        'It does not test separation, receiving production or causal effects.',
        'The old median benchmark uses a different target and aggregation. Absolute MAEs',
        'cannot be compared across those studies to claim an improvement in prediction.',
        'Interpret baseline versus augmented within each row on the identical target/sample.',
        'Methods reference: https://www.statsmodels.org/stable/mixed_linear.html', '',
        'REPRODUCE',
        f'MPLCONFIGDIR=/tmp/wr-go-pooled-mpl .venv/bin/python exploratory_scripts/{Path(__file__).name} --bootstrap {bootstrap}',
    ]
    (FIGURES / f'{PREFIX}_summary.txt').write_text('\n'.join(lines) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bootstrap', type=int, default=1000)
    args = parser.parse_args()
    if args.bootstrap < 1:
        parser.error('--bootstrap must be positive')
    scenarios, coverage = load_data()
    summaries, predictions, folds, coefficients, bootstraps, failures, game_rows = [], [], [], [], [], [], []
    for scenario in scenarios:
        result, predicted, fold, coef, games = evaluate_scenario(scenario, save_details=True)
        boot, failed = bootstrap_pipeline(scenario, args.bootstrap)
        failures.extend(failed)
        if len(boot) < .95 * args.bootstrap:
            raise RuntimeError('Too many failed bootstrap fits')
        result['low'], result['high'] = np.quantile(boot.improvement_mps, [.025, .975])
        result['bootstrap_successful'], result['bootstrap_failed'] = len(boot), len(failed)
        summaries.append(result)
        predictions.append(predicted)
        folds.append(fold)
        coefficients.append(coef)
        bootstraps.append(boot)
        game_rows.extend(games)
        print(pd.DataFrame([result]).round(4).to_string(index=False), flush=True)
    summary, fold = pd.DataFrame(summaries), pd.concat(folds, ignore_index=True)
    players, _, _ = receiver_summaries(scenarios[0])
    influence = influence_analysis(scenarios[0])
    for scenario in scenarios:
        counts = scenario.frame.groupby('nfl_id').agg(routes=('play_id', 'size'), games=('game_id','nunique'))
        coverage[f'{scenario.name}_routes'] = coverage.nfl_id.map(counts.routes).fillna(0).astype(int)
        coverage[f'{scenario.name}_games'] = coverage.nfl_id.map(counts.games).fillna(0).astype(int)
    outputs = {'comparisons': summary, 'folds': fold, 'predictions': pd.concat(predictions),
               'coefficients': pd.concat(coefficients), 'bootstrap': pd.concat(bootstraps),
               'receivers': players, 'coverage': coverage, 'influence': influence,
               'evaluation_games': pd.concat(game_rows),
               'bootstrap_failures': pd.DataFrame(failures, columns=['scenario','replicate','reason'])}
    for suffix, output in outputs.items():
        output.to_csv(DATA / f'{PREFIX}_{suffix}.csv', index=False)
    plot_results(summary, fold, players)
    write_report(summary, fold, players, coverage, influence, failures, args.bootstrap)


if __name__ == '__main__':
    main()

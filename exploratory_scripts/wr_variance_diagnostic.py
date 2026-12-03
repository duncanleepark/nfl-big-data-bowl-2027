"""Exploratory REML variance decomposition of existing NFL movement exports.

No movement definitions or original exports are changed. Context associations
are descriptive; unexplained variation is not an estimate of sensor noise.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.linalg import qr
from scipy.optimize import minimize, minimize_scalar


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
FIGURES = ROOT / 'figures'
PREFIX = 'wr_variance_diagnostic'
SEED = 20261203
KEY = ['game_id', 'play_id', 'nfl_id']


class VarianceModel:
    """Exact profiled Gaussian REML for player and nested player-game intercepts.

    V / residual_variance = I + a Z_game Z_game' + b Z_player Z_player'.
    Nested Woodbury identities reduce likelihood evaluation to small matrices.
    Explicit zero-component fits allow an optimum on either variance boundary.
    """

    def __init__(self, y, x, player, game, nested_game=False):
        y, x = np.asarray(y, float), np.asarray(x, float)
        if not np.isfinite(y).all() or not np.isfinite(x).all():
            raise ValueError('Model inputs must be finite')
        _, r, pivot = qr(x, mode='economic', pivoting=True)
        rank = np.linalg.matrix_rank(r)
        self.columns = np.sort(pivot[:rank])
        self.x = x[:, self.columns]
        self.y_mean, self.y_scale = y.mean(), y.std()
        if self.y_scale <= 0 or len(y) <= rank:
            raise ValueError('Insufficient nonconstant observations')
        self.player, players = pd.factorize(player)
        self.n_players = len(players)
        pg = pd.MultiIndex.from_arrays([self.player, np.asarray(game)])
        self.game, games = pd.factorize(pg)
        self.game_player = np.asarray(games.get_level_values(0), int)
        self.count = np.bincount(self.game).astype(float)
        self.nested_game = nested_game
        self.n, self.p = self.x.shape
        self.df = self.n - self.p
        h = np.column_stack([self.x, (y - self.y_mean) / self.y_scale])
        self.cross = h.T @ h
        self.sums = np.zeros((len(games), h.shape[1]))
        np.add.at(self.sums, self.game, h)

    def evaluate(self, a, b, details=False):
        denom = 1 + a * self.count
        game_weight = a / denom
        player_sums = np.zeros((self.n_players, self.p + 1))
        np.add.at(player_sums, self.game_player, self.sums / denom[:, None])
        effective_n = np.bincount(self.game_player, weights=self.count / denom,
                                  minlength=self.n_players)
        player_weight = b / (1 + b * effective_n)
        cross = (self.cross - self.sums.T @ (game_weight[:, None] * self.sums)
                 - player_sums.T @ (player_weight[:, None] * player_sums))
        xx, xy, yy = cross[:-1, :-1], cross[:-1, -1], cross[-1, -1]
        sign, logdet_x = np.linalg.slogdet(xx)
        if sign <= 0:
            return np.inf
        beta = np.linalg.solve(xx, xy)
        residual_ss = yy - xy @ beta
        if residual_ss <= 0:
            return np.inf
        variance = residual_ss / self.df
        objective = (np.log(denom).sum() + np.log1p(b * effective_n).sum()
                     + logdet_x + self.df * np.log(variance))
        if not details:
            return float(objective)
        beta = beta * self.y_scale
        intercept = np.flatnonzero(self.columns == 0)
        if len(intercept):
            beta[intercept[0]] += self.y_mean
        residual_var = variance * self.y_scale ** 2
        player_var, game_var = b * residual_var, a * residual_var
        context_var = float(np.var(self.x @ beta, ddof=1))
        total = context_var + player_var + game_var + residual_var
        conditional_total = player_var + game_var + residual_var
        return dict(objective=float(objective), player_variance=player_var,
                    game_variance=game_var, residual_variance=residual_var,
                    context_variance=context_var, total_model_variance=total,
                    context_share=context_var / total, player_share=player_var / total,
                    game_share=game_var / total, residual_share=residual_var / total,
                    conditional_player_icc=player_var / conditional_total,
                    player_sd=np.sqrt(player_var), game_sd=np.sqrt(game_var),
                    residual_sd=np.sqrt(residual_var), beta=beta,
                    player_boundary=bool(b == 0), game_boundary=bool(a == 0),
                    optimizer_upper_boundary=bool(max(a, b) > np.exp(11.9)))

    def fit(self):
        candidates = [(self.evaluate(0, 0), 0., 0.)]
        for component in (['player', 'game'] if self.nested_game else ['player']):
            def objective(z):
                return self.evaluate(np.exp(z) if component == 'game' else 0,
                                     np.exp(z) if component == 'player' else 0)
            fit = minimize_scalar(objective, bounds=(-18, 12), method='bounded',
                                  options={'xatol': 1e-7})
            if fit.success and np.isfinite(fit.fun):
                a, b = (np.exp(fit.x), 0.) if component == 'game' else (0., np.exp(fit.x))
                candidates.append((fit.fun, a, b))
        if self.nested_game:
            for start in [(-2., -2.), (-1., -4.)]:
                fit = minimize(lambda z: self.evaluate(*np.exp(z)), start,
                               method='L-BFGS-B', bounds=[(-18, 12)] * 2,
                               options={'ftol': 1e-11, 'gtol': 1e-6, 'maxiter': 150})
                if fit.success and np.isfinite(fit.fun):
                    candidates.append((fit.fun, *np.exp(fit.x)))
        # Prefer exact boundaries when log-variance fits differ only numerically.
        best = min(candidates, key=lambda z: z[0])
        near = [c for c in candidates if c[0] <= best[0] + 1e-7]
        _, a, b = min(near, key=lambda z: (z[1] > 0) + (z[2] > 0))
        result = self.evaluate(a, b, details=True)
        if not isinstance(result, dict) or result['optimizer_upper_boundary']:
            raise RuntimeError('Variance optimizer failed or reached its upper bound')
        return result


@dataclass
class Specification:
    name: str
    label: str
    frame: pd.DataFrame
    target: str
    numeric: list
    categorical: list
    nested_game: bool
    units: str
    sensitivity: bool = False


def load_specifications():
    context = ['lined_up_position', 'team_coverage_man_zone',
               'in_motion_at_ball_snap', 'cushion']
    pp = pd.read_csv(ROOT / 'nfl-big-data-bowl-2027' / 'player_play.csv',
                     usecols=KEY + context)
    if pp.duplicated(KEY).any():
        raise ValueError('Duplicate player-play keys')
    go = pd.read_csv(DATA / 'wr_go_speed_benchmark_routes.csv')
    go = go.loc[go.status.eq('observed')].merge(pp, on=KEY, validate='one_to_one')
    go['duration_squared'] = go.duration_s ** 2
    shared = pd.read_csv(DATA / 'wr_shared_turn_candidates.csv')
    shared = shared.loc[shared.domain.eq('nfl')].copy()
    parsed = shared.uid.str.split(':', expand=True)
    shared['play_id'] = parsed[2].astype(int)
    if not (parsed[1].astype(int) == shared.game_id).all():
        raise ValueError('Shared-turn UID disagrees with game ID')
    shared = shared.merge(pp, on=KEY, validate='one_to_one')
    if shared.duplicated(KEY).any():
        raise ValueError('Expected one selected turn per receiver-route')
    shared['entry_speed_squared'] = shared.entry_speed_mps ** 2
    shared['log_speed_retention'] = np.log(shared.speed_retention_pct / 100)
    go_categories = ['season', *context[:3]]
    turn_categories = ['season', 'team_coverage_man_zone', 'lined_up_position']
    go_numeric = ['duration_s', 'duration_squared', 'speed_at_start_mps', 'cushion']
    turn_numeric = ['entry_speed_mps', 'entry_speed_squared', 'signed_angle_deg', 'cushion']
    counts = go.groupby('nfl_id').nfl_id.transform('size')
    specs = [
        Specification('go_max', 'GO maximum speed', go, 'maximum_velocity_mps',
                      go_numeric, go_categories, True, 'm/s'),
        Specification('go_fixed', 'GO maximum through 2.5 s', go,
                      'fixed_2_5s_maximum_velocity_mps', ['speed_at_start_mps', 'cushion'],
                      go_categories, True, 'm/s'),
        Specification('go_rookie', 'GO maximum, rookie only',
                      go.loc[go.season.eq(go.draft_year)], 'maximum_velocity_mps',
                      go_numeric, go_categories, True, 'm/s', True),
        Specification('go_ge10', 'GO maximum, >=10 valid routes', go.loc[counts.ge(10)],
                      'maximum_velocity_mps', go_numeric, go_categories, True, 'm/s', True),
    ]
    for name, target, label, units, sensitivity in [
        ('turn_exit', 'exit_speed_mps', 'Turn exit speed', 'm/s', False),
        ('turn_duration', 'turn_duration_s', 'Turn duration', 'seconds', False),
        ('turn_retention', 'speed_retention_pct', 'Turn speed retention', 'percentage points', False),
        ('turn_log_retention', 'log_speed_retention', 'Turn log speed retention', 'log ratio', True),
    ]:
        specs.append(Specification(name, label, shared, target, turn_numeric,
                                   turn_categories, False, units, sensitivity))
    return specs


def prepare(spec):
    required = [spec.target, *spec.numeric, *spec.categorical, 'nfl_id', 'game_id']
    frame = spec.frame.dropna(subset=required).copy().reset_index(drop=True)
    if not np.isfinite(frame[[spec.target, *spec.numeric]].to_numpy(float)).all():
        raise ValueError('Nonfinite numerical values')
    columns = {'Intercept': np.ones(len(frame))}
    for col in spec.numeric:
        values = frame[col].to_numpy(float)
        if values.std() > 0:
            columns[col] = (values - values.mean()) / values.std()
    for col in spec.categorical:
        levels = sorted(frame[col].astype(str).unique())
        for level in levels[1:]:
            columns[f'{col}={level}'] = frame[col].astype(str).eq(level).to_numpy(float)
    names = list(columns)
    x = np.column_stack(list(columns.values()))
    count = frame.groupby('nfl_id').size()
    pg = frame.groupby(['nfl_id', 'game_id']).size()
    audit = dict(specification=spec.name, input_routes=len(spec.frame), routes=len(frame),
                 context_or_target_excluded=len(spec.frame) - len(frame), players=len(count),
                 singleton_players=int(count.eq(1).sum()), median_routes=float(count.median()),
                 min_routes=int(count.min()), max_routes=int(count.max()),
                 players_ge5=int(count.ge(5).sum()), players_ge10=int(count.ge(10).sum()),
                 player_games=len(pg), multi_route_player_games=int(pg.ge(2).sum()),
                 fixed_columns=len(names), nested_game=spec.nested_game,
                 numeric_context=', '.join(spec.numeric),
                 categorical_context=', '.join(spec.categorical))
    return frame, x, names, audit


def resample_players(frame, rng):
    """Stratified cluster resampling; duplicated receivers become distinct groups."""
    ids = frame[['nfl_id', 'draft_year']].drop_duplicates()
    indices = frame.groupby('nfl_id').indices
    rows, groups = [], []
    next_group = 0
    for _, stratum in ids.groupby('draft_year'):
        sample = rng.choice(stratum.nfl_id.to_numpy(), len(stratum), replace=True)
        for player in sample:
            ix = indices[player]
            rows.extend(ix)
            groups.extend([next_group] * len(ix))
            next_group += 1
    return np.asarray(rows, int), np.asarray(groups, int)


def run_spec(spec, bootstrap):
    frame, x, names, audit = prepare(spec)
    y = frame[spec.target].to_numpy()
    player, game = frame.nfl_id.to_numpy(), frame.game_id.to_numpy()
    rng = np.random.default_rng(SEED)
    models, results, coefficients, boot_rows = {}, [], [], []
    for adjustment, design in [('unadjusted', x[:, :1]), ('context_adjusted', x)]:
        model = VarianceModel(y, design, player, game, spec.nested_game)
        fit = model.fit()
        models[adjustment] = design
        results.append(dict(specification=spec.name, label=spec.label, adjustment=adjustment,
                            routes=len(frame), players=audit['players'], units=spec.units,
                            sensitivity=spec.sensitivity, fixed_rank=model.p,
                            nested_game=spec.nested_game,
                            **{k: v for k, v in fit.items() if k != 'beta'}))
        for col, coefficient in zip(model.columns, fit['beta']):
            coefficients.append(dict(specification=spec.name, adjustment=adjustment,
                                     term=names[col], coefficient=coefficient))
    failures = 0
    for rep in range(bootstrap):
        ix, sampled_player = resample_players(frame, rng)
        for adjustment, design in models.items():
            try:
                fit = VarianceModel(y[ix], design[ix], sampled_player, game[ix],
                                    spec.nested_game).fit()
                boot_rows.append(dict(specification=spec.name, replicate=rep,
                                      adjustment=adjustment,
                                      **{k: v for k, v in fit.items() if k != 'beta'}))
            except (ValueError, RuntimeError, np.linalg.LinAlgError):
                failures += 1
        if (rep + 1) % 100 == 0:
            print(f'  {spec.name}: {rep + 1}/{bootstrap} bootstraps', flush=True)
    audit['bootstrap_fit_failures'] = failures
    audit['bootstrap_requested_per_model'] = bootstrap
    boot = pd.DataFrame(boot_rows)
    for row in results:
        sample = boot.loc[boot.adjustment.eq(row['adjustment'])] if len(boot) else boot
        row['bootstrap_successful'] = len(sample)
        for metric in ['conditional_player_icc', 'player_share', 'context_share',
                       'game_share', 'residual_share', 'player_sd', 'residual_sd']:
            low, high = (np.quantile(sample[metric], [.025, .975])
                         if len(sample) else [np.nan, np.nan])
            row[f'{metric}_low'], row[f'{metric}_high'] = low, high
        row['bootstrap_player_boundary_fraction'] = (sample.player_boundary.mean()
                                                     if len(sample) else np.nan)
    print(f'{spec.name}: {audit["routes"]} routes, {audit["players"]} players, '
          f'adjusted ICC={results[1]["conditional_player_icc"]:.3f}', flush=True)
    return results, audit, coefficients, boot_rows


def plot_results(results):
    display = results.loc[results.adjustment.eq('context_adjusted') & ~results.sensitivity]
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(13, 5.5), layout='constrained',
                                 gridspec_kw={'width_ratios': [1.6, 1]})
    position = np.arange(len(display))
    left = np.zeros(len(display))
    colors = ['#4c78a8', '#f2a541', '#80b1a2', '#c6c8cc']
    for component, label, color in zip(
            ['context_share', 'player_share', 'game_share', 'residual_share'],
            ['Measured context', 'Receiver', 'Receiver-game', 'Remaining'], colors):
        values = display[component].to_numpy() * 100
        ax.barh(position, values, left=left, color=color, label=label)
        for i, (value, start) in enumerate(zip(values, left)):
            if value >= 7:
                ax.text(start + value / 2, i, f'{value:.0f}%', ha='center', va='center', fontsize=9)
        left += values
    ax.set(yticks=position, yticklabels=display.label, xlim=(0, 100),
           xlabel='Share of model-implied variance (%)')
    ax.invert_yaxis()
    ax.legend(loc='upper center', bbox_to_anchor=(.5, -.15), ncols=2, frameon=False)
    ax.set_title('Context-adjusted variance components', loc='left')
    for i, row in enumerate(display.itertuples()):
        value, low, high = [100 * v for v in [row.conditional_player_icc,
                           row.conditional_player_icc_low, row.conditional_player_icc_high]]
        bx.plot([low, high], [i, i], color=colors[1], lw=2)
        bx.plot(value, i, 'o', color='#805714')
    bx.set(yticks=position, yticklabels=[], xlim=(-1, 101),
           xlabel='Receiver share after measured context (%)')
    bx.invert_yaxis()
    bx.set_title('Conditional ICC and 95% bootstrap interval', loc='left', fontsize=11)
    fig.suptitle('NFL movement variance diagnostic: exploratory, selected samples', fontsize=14)
    fig.text(.01, .005, 'Turning: game differences remain in the remaining component; movement phases are provisional.',
             fontsize=8, color='#454545')
    fig.savefig(FIGURES / f'{PREFIX}.png', dpi=160)
    plt.close(fig)


def write_report(results, audit, bootstrap):
    columns = ['label', 'adjustment', 'routes', 'players', 'context_share', 'player_share',
               'game_share', 'residual_share', 'conditional_player_icc',
               'conditional_player_icc_low', 'conditional_player_icc_high']
    adjusted = results.loc[results.adjustment.eq('context_adjusted')].set_index('specification')
    go = adjusted.loc['go_max']
    duration = adjusted.loc['turn_duration']
    readout = [
        'READOUT',
        f'GO maximum speed: measured context {go.context_share:.1%}, receiver {go.player_share:.1%},',
        f'receiver-game {go.game_share:.1%}, remaining {go.residual_share:.1%} of model variance.',
        f'After measured context, route-level receiver ICC is {go.conditional_player_icc:.1%}',
        f'(95% bootstrap interval {go.conditional_player_icc_low:.1%} to {go.conditional_player_icc_high:.1%}).',
        'A small repeatable receiver component is detectable; route-to-route variation',
        'is much larger. Rookie-only and >=10-route estimates have similar magnitude.',
        'The fixed-window analysis still has a small receiver component.',
        f'Turn duration conditional ICC is {duration.conditional_player_icc:.1%}, but its interval',
        f'is {duration.conditional_player_icc_low:.1%} to {duration.conditional_player_icc_high:.1%}.',
        'All three primary turning ICC intervals reach zero. Do not order the turning',
        'metrics by their point estimates. Twenty turning receivers have one complete-',
        'case route, and the median is two. Raw/log retention differs materially and',
        'entry speed is also its denominator; a large context share is partly algebraic.',
        'Recommended next step: validate turn phases and collect more observations',
        'across games before making turning-based player rankings. For GO, estimate',
        'multi-game player summaries with uncertainty, then evaluate Combine added value',
        'separately. This diagnostic does not establish a scouting benefit.',
        '',
    ]
    lines = [
        'WR MOVEMENT VARIANCE DIAGNOSTIC',
        '',
        'Question: how much variation is associated with receivers, measured route',
        'context, receiver-game conditions, and remaining route-to-route variation?',
        '',
        *readout,
        'METHOD',
        'Gaussian restricted maximum likelihood, random receiver intercept. GO models',
        'also have nested receiver-game intercepts: 1,000+ multi-route receiver-games',
        'support separating game variation from remaining route variation. The turning',
        'pilot has only 16 multi-route receiver-games before context exclusions; its',
        'remaining component includes game variation. No movement definitions change.',
        'Random intercept model reference: https://www.statsmodels.org/stable/mixed_linear.html',
        '',
        'Unadjusted and adjusted models use exactly the same complete-case routes.',
        'All available NFL receivers in each export are eligible; no Combine/40 or',
        'separation availability filter. GO routes are REG/non-nullified WR/slot.',
        'Turning uses the existing selected shared local-turn NFL OUT pilot, including',
        'its geometry/phase/review exclusions. It is not the broad braking-led table.',
        'The >=10 GO sensitivity counts valid speed routes before context exclusions.',
        'Fixed 2.5 s excludes throws before 2.5 s; it is a selected opportunity sample.',
        'Rookie-only and >=10-route GO analyses are sensitivities, not replications.',
        '',
        'GO context: snap-to-throw duration and its square, speed at snap, cushion,',
        'season, man/zone, WR/slot, and motion. Fixed-window GO omits duration terms.',
        'Turn context: entry speed and its square, signed angle, cushion, season,',
        'man/zone, WR/slot. Numeric predictors are centered/scaled.',
        'Outcome components are reported in original units; numerical outcome scaling',
        'inside the optimizer is reversed. Categorical predictors use treatment coding.',
        'Constant/aliased terms drop.',
        'No outcome-driven thresholds or covariate selection. No NFL prediction test.',
        '',
        'PARTITION',
        'Fixed-context variance = sample variance of X beta over observed routes.',
        'Model total = fixed-context + receiver + receiver-game + residual variances.',
        'Each share divides its component by that model total (route-weighted context).',
        'The model total need not equal the empirical outcome variance. These are',
        'model-based descriptive shares, not a causal decomposition of observed data.',
        'Conditional receiver ICC = receiver / (receiver + receiver-game + residual),',
        'which removes fixed-context variance from its denominator. A raw ICC and a',
        'context-adjusted receiver share therefore have different denominators.',
        'Receiver-game is variation shared by one receiver within a game, not a global',
        'game or causal game effect. Receiver effects can contain team/QB, role, coaching',
        'and other unmeasured persistent context; they do not isolate innate ability.',
        'Remaining variation includes omitted context, true performance fluctuations,',
        'phase/detector errors and tracking noise. Those sources cannot be separated here.',
        'Entry-speed adjustment of retention partly conditions on its own denominator.',
        'Log retention is a prespecified scale sensitivity to large ratios at low entry',
        'speeds; it does not repair invalid movement phases or establish a better metric.',
        '',
        'UNCERTAINTY',
        f'{bootstrap} receiver-cluster bootstrap samples per model, stratified by draft',
        'class, random seed 20261203. Entire receiver histories travel together; duplicate',
        'draws become distinct clusters. Models refit in every bootstrap; 2.5/97.5',
        'percentiles reported. Boundary estimates and failed fits are exported.',
        'Intervals condition on existing metric definitions, selected sample and context',
        'specification. They omit phase-label uncertainty and dependence shared across',
        'different receivers through team/QB/game. Zero estimates are valid boundaries,',
        'not proof of no player differences. Sparse turning results require caution.',
        '',
        'RESULTS (shares and ICC on 0-1 scale)',
        results[columns].round(4).to_string(index=False),
        '',
        'SAMPLE AUDIT',
        audit.to_string(index=False),
        '',
        'SD AND BOUNDARY AUDIT',
        results[['label', 'adjustment', 'units', 'player_sd', 'game_sd', 'residual_sd',
                 'player_boundary', 'bootstrap_player_boundary_fraction',
                 'bootstrap_successful']].round(4).to_string(index=False),
        '',
        'INTERPRETATION LIMITS',
        'This diagnoses repeatable level differences conditional on modeled context.',
        'It does not assess talent rankings, causality, Combine repeatability, Combine',
        'transfer or incremental scouting value. Existing split correlations summarize',
        'game-half player medians; these ICCs describe individual routes and will differ.',
        'Repeated routes from one game do not supply independent games of evidence.',
        'A low individual-route ICC can coexist with a useful multi-game average.',
        '',
        'REPRODUCE',
        f'MPLCONFIGDIR=/tmp/wr-variance-mpl .venv/bin/python exploratory_scripts/{Path(__file__).name} --bootstrap {bootstrap}',
    ]
    (FIGURES / f'{PREFIX}_summary.txt').write_text('\n'.join(lines) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bootstrap', type=int, default=1000)
    args = parser.parse_args()
    if args.bootstrap < 0:
        parser.error('--bootstrap must be nonnegative')
    rows, audits, coefficients, boot = [], [], [], []
    for spec in load_specifications():
        result, audit, coef, samples = run_spec(spec, args.bootstrap)
        rows.extend(result)
        audits.append(audit)
        coefficients.extend(coef)
        boot.extend(samples)
    results, audit = pd.DataFrame(rows), pd.DataFrame(audits)
    for suffix, frame in [('summary', results), ('coverage', audit),
                          ('coefficients', pd.DataFrame(coefficients)),
                          ('bootstrap', pd.DataFrame(boot))]:
        frame.to_csv(DATA / f'{PREFIX}_{suffix}.csv', index=False)
    plot_results(results)
    write_report(results, audit, args.bootstrap)
    print(results[['label', 'adjustment', 'conditional_player_icc',
                   'context_share', 'player_share', 'game_share', 'residual_share']]
          .round(3).to_string(index=False))


if __name__ == '__main__':
    main()

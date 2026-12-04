"""Descriptive comparison of heading-v1 and braking-led-v2 NFL measurements.

Same-route comparisons isolate changed measurements from changed availability.
Same-route player medians isolate definition changes from route-selection changes.
No outcome models, significance tests, or claims of measurement validity are made.
"""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal
from scipy.stats import spearmanr

from wr_breaking_route_metrics import KEY, METRICS, REVISED_METRICS, ROOT, TURN_DEFINITION

DATA = ROOT / 'data'
FIGURES = ROOT / 'figures'
STEM = 'wr_turn_definition_comparison'
LABELS = {'entry_speed_mps': 'Entry speed', 'turn_duration_s': 'Turn duration',
          'speed_retention_pct': 'Speed retention'}
UNITS = {'entry_speed_mps': 'm/s', 'turn_duration_s': 'seconds',
         'speed_retention_pct': '%'}
DELTA_UNITS = {'entry_speed_mps': 'm/s', 'turn_duration_s': 'seconds',
               'speed_retention_pct': 'percentage points'}
SCOPES = ['all_available', 'regular_nonnullified_wr_slot']


def rho(a, b):
    return (float(spearmanr(a, b).statistic)
            if len(a) >= 3 and pd.Series(a).nunique() > 1
            and pd.Series(b).nunique() > 1 else np.nan)


def load_comparison():
    old = pd.read_csv(DATA / 'wr_breaking_route_metrics_heading_v1.csv', low_memory=False)
    new = pd.read_csv(DATA / 'wr_breaking_route_metrics.csv', low_memory=False)
    for frame in [old, new]:
        if frame.duplicated(KEY).any():
            raise ValueError('Duplicate receiver-route keys')
    old = old.sort_values(KEY).reset_index(drop=True)
    new = new.sort_values(KEY).reset_index(drop=True)
    assert_frame_equal(old[KEY], new[KEY])
    if not new.turn_definition.eq(TURN_DEFINITION).all():
        raise ValueError('Unexpected revised phase definition')
    changed = ['turn_start_s', *REVISED_METRICS]
    # This also verifies unchanged outcomes/context, beyond the 14 other features.
    unchanged = [column for column in old if column not in changed]
    assert_frame_equal(old[unchanged], new[unchanged], check_dtype=False,
                       check_exact=False, rtol=1e-12, atol=1e-12)
    for column in changed + ['turn_end_s']:
        np.testing.assert_allclose(old[column], new['heading_' + column],
                                   equal_nan=True, rtol=1e-12, atol=1e-12)
    context = KEY + ['display_name', 'draft_year', 'season', 'route_ran', 'cut_side',
        'cut_quality_flag', 'is_regular_nonnullified_wr_alignment',
        'has_observed_separation', 'visitor_team_abbr', 'home_team_abbr', 'quarter',
        'game_clock', 'down', 'yards_to_go', 'play_description', 'window_duration_s',
        'turn_definition', 'braking_onset_status', 'turn_phase_status',
        'entry_speed_status', 'speed_retention_status', 'braking_start_s',
        'braking_end_s', 'slowing_end_s']
    result = new[context].copy()
    for column in changed + ['turn_end_s']:
        result[column + '__old'] = old[column]
        result[column + '__revised'] = new[column]
        result[column + '__delta'] = new[column] - old[column]
        observed_old = np.isfinite(old[column])
        observed_new = np.isfinite(new[column])
        result[column + '__availability'] = np.select(
            [observed_old & observed_new, observed_old & ~observed_new,
             ~observed_old & observed_new], ['both', 'old_only', 'revised_only'],
            default='neither')
    return result


def summary_row(frame, metric, scope, grouping='overall', group='all'):
    old, new = frame[metric + '__old'], frame[metric + '__revised']
    both = np.isfinite(old) & np.isfinite(new)
    delta = new[both] - old[both]
    q = delta.quantile([.05, .25, .5, .75, .95])
    old_counts = frame.loc[old.notna()].groupby('nfl_id').size()
    new_counts = frame.loc[new.notna()].groupby('nfl_id').size()
    paired_counts = frame.loc[both].groupby('nfl_id').size()
    return dict(scope=scope, grouping=grouping, group=str(group), metric=metric,
        n_routes=len(frame), n_old=int(old.notna().sum()), n_revised=int(new.notna().sum()),
        n_paired=int(both.sum()), n_lost=int((old.notna() & new.isna()).sum()),
        n_gained=int((old.isna() & new.notna()).sum()),
        retained_pct_of_old=(100 * both.sum() / old.notna().sum() if old.notna().any() else np.nan),
        old_median_all_available=old.median(), revised_median_all_available=new.median(),
        old_median_same_routes=old[both].median(), revised_median_same_routes=new[both].median(),
        paired_delta_q05=q.loc[.05], paired_delta_q25=q.loc[.25],
        paired_delta_median=q.loc[.5], paired_delta_q75=q.loc[.75], paired_delta_q95=q.loc[.95],
        paired_delta_mean=delta.mean(), paired_mean_absolute_delta=delta.abs().mean(),
        n_increased=int((delta > 1e-8).sum()), n_decreased=int((delta < -1e-8).sum()),
        n_unchanged=int((delta.abs() <= 1e-8).sum()), paired_route_spearman=rho(old[both], new[both]),
        n_old_players_any=len(old_counts), n_revised_players_any=len(new_counts),
        n_old_players_ge10=int(old_counts.ge(10).sum()),
        n_revised_players_ge10=int(new_counts.ge(10).sum()),
        n_old_players_ge20=int(old_counts.ge(20).sum()),
        n_revised_players_ge20=int(new_counts.ge(20).sum()),
        n_paired_players_ge10=int(paired_counts.ge(10).sum()))


def player_comparisons(frame, scope):
    outputs, summaries = [], []
    keys = ['nfl_id', 'display_name', 'draft_year']
    for metric in REVISED_METRICS:
        o, n = metric + '__old', metric + '__revised'
        players = frame.groupby(keys).agg(
            old_n=(o, 'count'), revised_n=(n, 'count'),
            old_median_all_routes=(o, 'median'), revised_median_all_routes=(n, 'median'))
        both = frame[o].notna() & frame[n].notna()
        paired = frame.loc[both].groupby(keys).agg(
            paired_n=(n, 'size'), old_median_same_routes=(o, 'median'),
            revised_median_same_routes=(n, 'median'))
        players = players.join(paired).reset_index()
        players['paired_n'] = players.paired_n.fillna(0).astype(int)
        players['delta_medians_all_routes'] = players.revised_median_all_routes - players.old_median_all_routes
        players['delta_medians_same_routes'] = players.revised_median_same_routes - players.old_median_same_routes
        players['scope'], players['metric'] = scope, metric
        for minimum in [10, 20]:
            eligible = players.paired_n.ge(minimum)
            players[f'eligible_paired_{minimum}'] = eligible
            # Rank 1 means the largest numerical median for every metric. These
            # are measurement orderings, not talent rankings or performance scores.
            for version in ['old', 'revised']:
                players.loc[eligible, f'{version}_rank_same_routes_ge{minimum}'] = (
                    players.loc[eligible, f'{version}_median_same_routes'].rank(
                        ascending=False, method='average'))
            a = players.loc[eligible]
            shifts = a[f'revised_rank_same_routes_ge{minimum}'] - a[f'old_rank_same_routes_ge{minimum}']
            summaries.append(dict(scope=scope, metric=metric, min_paired_routes=minimum,
                n_players=len(a), same_route_player_spearman=rho(a.old_median_same_routes, a.revised_median_same_routes),
                median_old_player_median=a.old_median_same_routes.median(),
                median_revised_player_median=a.revised_median_same_routes.median(),
                median_paired_player_delta=a.delta_medians_same_routes.median(),
                median_absolute_rank_shift=shifts.abs().median(),
                max_absolute_rank_shift=shifts.abs().max()))
        outputs.append(players)
    return pd.concat(outputs, ignore_index=True), pd.DataFrame(summaries)


def onset_summary(frame, scope, grouping='overall', group='all'):
    delta = frame['turn_start_s__delta'].dropna()
    return dict(scope=scope, grouping=grouping, group=str(group), n_paired=len(delta),
        n_earlier=int(delta.lt(-1e-8).sum()), n_later=int(delta.gt(1e-8).sum()),
        n_same=int(delta.abs().le(1e-8).sum()), delta_median_s=delta.median(),
        delta_q05_s=delta.quantile(.05), delta_q25_s=delta.quantile(.25),
        delta_q75_s=delta.quantile(.75), delta_q95_s=delta.quantile(.95))


def loss_reasons(frame, scope):
    rows = []
    for metric, status in [('entry_speed_mps', 'entry_speed_status'),
                           ('turn_duration_s', 'turn_phase_status'),
                           ('speed_retention_pct', 'speed_retention_status')]:
        lost = frame.loc[frame[metric + '__availability'].eq('old_only')].copy()
        lost['reason'] = lost[status]
        no_onset = lost['turn_start_s__revised'].isna()
        lost.loc[no_onset, 'reason'] = lost.loc[no_onset, 'braking_onset_status']
        for reason, group in lost.groupby('reason'):
            rows.append(dict(scope=scope, metric=metric, reason=reason,
                             n_routes=len(group), n_players=group.nfl_id.nunique()))
    return pd.DataFrame(rows)


def plot_comparison(frame, summaries):
    fig, axes = plt.subplots(2, 3, figsize=(14, 8), layout='constrained')
    primary = summaries.loc[(summaries.scope == 'all_available') &
                            (summaries.grouping == 'overall')].set_index('metric')
    for column, metric in enumerate(REVISED_METRICS):
        paired = frame.loc[frame[metric + '__availability'].eq('both')]
        old, new = paired[metric + '__old'], paired[metric + '__revised']
        row = primary.loc[metric]
        ax = axes[0, column]
        bins = ax.hexbin(old, new, gridsize=40, bins='log', mincnt=1, cmap='Blues')
        limits = (min(0., old.min(), new.min()), max(old.max(), new.max()) * 1.03)
        ax.plot(limits, limits, '--', color='#a33b3b', lw=1)
        ax.set(xlim=limits, ylim=limits, xlabel=f'Original ({UNITS[metric]})',
               ylabel=f'Revised ({UNITS[metric]})',
               title=f'{LABELS[metric]} | {len(paired):,} paired routes\n'
                     f'Route rank correlation = {row.paired_route_spearman:.2f}')
        fig.colorbar(bins, ax=ax, shrink=.65, label='Routes per bin')
        ax = axes[1, column]
        delta = np.sort(new - old)
        ax.plot(delta, np.arange(1, len(delta) + 1) / len(delta), color='#236f65', lw=2)
        ax.axvline(0, color='.5', ls=':', lw=1)
        ax.axvline(np.median(delta), color='#a33b3b', ls='--', lw=1)
        ax.set_xscale('symlog', linthresh={'entry_speed_mps': .25,
                      'turn_duration_s': .25, 'speed_retention_pct': 5}[metric])
        ticks = {'entry_speed_mps': [-2, -1, -.25, 0, .25, 1, 5],
                 'turn_duration_s': [-5, -1, -.25, 0, .25, 1],
                 'speed_retention_pct': [-200, -50, -10, 0, 10, 30]}[metric]
        ax.set_xticks(ticks, [f'{tick:g}' for tick in ticks])
        ax.set(xlabel=f'Revised minus original ({DELTA_UNITS[metric]})',
               ylabel='Fraction of paired routes', ylim=(0, 1.02),
               title=f'Median paired change = {row.paired_delta_median:+.3f}\n'
                     f'Original coverage {int(row.n_old):,}; revised {int(row.n_revised):,}')
        ax.grid(alpha=.15)
    fig.suptitle('NFL WR measurements: original heading start versus braking-led start\n'
                 'Same receiver-routes in each panel; full ranges retained. Bottom axes use a symmetric log scale.',
                 fontsize=13)
    fig.savefig(FIGURES / f'{STEM}.png', dpi=150)
    plt.close(fig)


def write_report(routes, summary, player_summary, onsets, reasons):
    primary = summary.loc[(summary.scope == 'all_available') &
                           (summary.grouping == 'overall')].set_index('metric')
    onset = onsets.loc[(onsets.scope == 'all_available') &
                       (onsets.grouping == 'overall')].iloc[0]
    lines = ['# Original versus revised WR movement measurements', '',
        'Original: `data/wr_breaking_route_metrics_heading_v1.csv`.',
        'Revised: `data/wr_breaking_route_metrics.csv`.', '',
        '## Design', '',
        f'All {len(routes):,} receiver-route keys are identical. Revised definition: `{TURN_DEFINITION}`.',
        'Only turn start, entry speed, turn duration and speed retention change. All other original',
        'values, including directional exit, cut angle, braking-core metrics, separation and context,',
        'were checked against the archived export. Original heading_* audit fields match the archive.',
        'Same-route changes use only routes measured by both definitions, separately for each feature.',
        'A median paired change is the median of route-level differences, not the difference of medians.',
        'Primary scope includes all supplied seasons, game types and alignments. A REG, non-nullified,',
        'WR/slot sensitivity is exported separately. Missing values are never replaced by zero.', '',
        '## Measurement changes on the same routes', '',
        '| Feature | Paired routes | Original median | Revised median | Median paired change | Middle 50% of paired changes |',
        '| --- | ---: | ---: | ---: | ---: | --- |']
    for metric in REVISED_METRICS:
        r = primary.loc[metric]
        lines.append(f'| {LABELS[metric]} | {int(r.n_paired):,} | {r.old_median_same_routes:.3f} | '
                     f'{r.revised_median_same_routes:.3f} | {r.paired_delta_median:+.3f} | '
                     f'[{r.paired_delta_q25:+.3f}, {r.paired_delta_q75:+.3f}] |')
    lines += ['', 'Entry speed is in m/s, duration in seconds, and retention in percent.',
        'Retention changes are percentage points. Higher speed/longer time/lower retention follow',
        'from changed phase boundaries and denominators; these shifts do not establish better measurement.', '',
        '## Coverage and selection', '',
        '| Feature | Original routes | Revised routes | Lost routes | Original retained | Original players >=10 | Revised players >=10 |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for metric in REVISED_METRICS:
        r = primary.loc[metric]
        lines.append(f'| {LABELS[metric]} | {int(r.n_old):,} | {int(r.n_revised):,} | '
                     f'{int(r.n_lost):,} | {r.retained_pct_of_old:.1f}% | '
                     f'{int(r.n_old_players_ge10)} | {int(r.n_revised_players_ge10)} |')
    lines += ['', 'Player thresholds here count observed feature values, with no separation requirement.',
        'No revised-only measurements are gained. The retained sample is selected for an associated',
        'braking core and observed slowing onset; the existing heading detector is still required.',
        'These are coverage thresholds, not reliability guarantees.', '',
        '| Feature | Original median, all original routes | Original median, retained routes only | Revised median, same retained routes |',
        '| --- | ---: | ---: | ---: |']
    for metric in REVISED_METRICS:
        r = primary.loc[metric]
        lines.append(f'| {LABELS[metric]} | {r.old_median_all_available:.3f} | '
                     f'{r.old_median_same_routes:.3f} | {r.revised_median_same_routes:.3f} |')
    lines += ['', 'The first-to-second-column difference reflects route selection; the second-to-third',
        'reflects changed measurement on a fixed sample. These are descriptive median comparisons,',
        'not an additive causal decomposition.', '', 'Loss reasons among previously measured routes:', '',
        '| Feature | Reason | Routes |', '| --- | --- | ---: |']
    for r in reasons.loc[reasons.scope.eq('all_available')].itertuples():
        lines.append(f'| {LABELS[r.metric]} | {r.reason} | {r.n_routes:,} |')
    lines += ['', '## Start-time shifts', '',
        f'On {int(onset.n_paired):,} paired routes, the revised start is earlier on '
        f'{int(onset.n_earlier):,} ({100*onset.n_earlier/onset.n_paired:.1f}%), later on '
        f'{int(onset.n_later):,} ({100*onset.n_later/onset.n_paired:.1f}%), and unchanged on '
        f'{int(onset.n_same):,}.',
        f'Median revised-minus-original start = {onset.delta_median_s:+.3f} s; '
        f'middle 50% [{onset.delta_q25_s:+.3f}, {onset.delta_q75_s:+.3f}] s.',
        'Braking-led does not guarantee an earlier start: the unchanged association rule selects the',
        'largest eligible speed loss near the entire heading-based phase. On rounded or complex paths',
        'that slowing episode may start after heading departure. See the route/quality strata and',
        'individual route export before treating this as a uniform timing correction.', '',
        '## Player summaries on identical routes', '',
        'Each receiver median uses the same routes under both definitions; eligibility is recomputed',
        'for each feature. Each receiver contributes once. These are numerical measurement orderings,',
        'not talent rankings. Correlations are descriptive; there are no independence-based p-values.', '',
        '| Feature | Minimum paired routes | Players | Rank correlation of player medians | Median absolute rank movement |',
        '| --- | ---: | ---: | ---: | ---: |']
    for r in player_summary.loc[player_summary.scope.eq('all_available')].itertuples():
        lines.append(f'| {LABELS[r.metric]} | {r.min_paired_routes} | {r.n_players} | '
                     f'{r.same_route_player_spearman:.3f} | {r.median_absolute_rank_shift:.1f} |')
    lines += ['', 'Actual pooled old/new player medians are also exported; unlike the fixed-route',
        'comparison, those medians combine changes in the definition and available route mix.', '',
        '## Route-family coverage', '',
        '| Route | Original turn durations | Revised turn durations | Retained | Median paired duration change (s) |',
        '| --- | ---: | ---: | ---: | ---: |']
    route_rows = summary.loc[summary.scope.eq('all_available') &
        summary.grouping.eq('route_ran') & summary.metric.eq('turn_duration_s')]
    for r in route_rows.itertuples():
        lines.append(f'| {r.group} | {r.n_old} | {r.n_revised} | '
                     f'{r.retained_pct_of_old:.1f}% | {r.paired_delta_median:+.3f} |')
    lines += ['', '## Reviewed examples', '',
        '| Receiver | Original start | Revised start | Exit (same) | Original duration | Revised duration | Original retention | Revised retention |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    queue_path = FIGURES / 'wr_route_review/review_queue.csv'
    if queue_path.exists():
        queue = pd.read_csv(queue_path)
        examples = queue[KEY + ['review_example']].merge(routes, on=KEY, validate='one_to_one').sort_values('review_example')
    else:
        examples = routes.iloc[:0]
    for _, r in examples.iterrows():
        def value(column):
            return f'{r[column]:.3f}' if pd.notna(r[column]) else 'unavailable'
        fields = ['turn_start_s__old', 'turn_start_s__revised', 'turn_end_s__revised',
                  'turn_duration_s__old', 'turn_duration_s__revised',
                  'speed_retention_pct__old', 'speed_retention_pct__revised']
        lines.append('| ' + r.display_name + ' | ' + ' | '.join(value(c) for c in fields) + ' |')
    lines += ['', 'Puka remains unavailable under both definitions: this revision changes the start of',
        'an already measured directional phase and does not repair missing directional exits.', '',
        '## Outputs and interpretation', '',
        f'- `data/{STEM}_routes.csv`: all route keys, paired values/deltas, flags and film identifiers.',
        f'- `data/{STEM}_summary.csv`: coverage and same-route changes by scope, route, quality, season, class and side.',
        f'- `data/{STEM}_players.csv`: full-sample and fixed-route player medians, counts and measurement ranks.',
        f'- `data/{STEM}_player_summary.csv`: fixed-route player comparisons at 10/20 routes.',
        f'- `data/{STEM}_onsets.csv`: timing shifts overall and by route/quality/season.',
        f'- `data/{STEM}_loss_reasons.csv`: mutually exclusive missingness reasons for each affected feature.',
        f'- `figures/{STEM}.png`: paired values and full-range change distributions.', '',
        'The revision changes both the measurement and the population on which it is available.',
        'It is not yet a validated improvement and is not necessarily a drop-in replacement for',
        'Combine score comparisons. No Combine scores, separation tests or predictive models are rerun.',
        'Further validation should use fresh routes, including later-shifted and no-braking cases,',
        'rather than choosing definitions to improve an outcome association.', '',
        'Reproduce: `.venv/bin/python exploratory_scripts/compare_wr_turn_definitions.py`.', '']
    (FIGURES / f'{STEM}.md').write_text('\n'.join(lines))


def main():
    routes = load_comparison()
    summaries, players, player_summaries, onsets, reasons = [], [], [], [], []
    for scope in SCOPES:
        frame = (routes if scope == 'all_available' else
                 routes.loc[routes.is_regular_nonnullified_wr_alignment])
        for metric in REVISED_METRICS:
            summaries.append(summary_row(frame, metric, scope))
        onsets.append(onset_summary(frame, scope))
        for grouping in ['route_ran', 'cut_quality_flag', 'season', 'draft_year', 'cut_side']:
            for group, selected in frame.groupby(grouping, dropna=False):
                for metric in REVISED_METRICS:
                    summaries.append(summary_row(selected, metric, scope, grouping, group))
                onsets.append(onset_summary(selected, scope, grouping, group))
        player, player_summary = player_comparisons(frame, scope)
        players.append(player)
        player_summaries.append(player_summary)
        reasons.append(loss_reasons(frame, scope))
    summary = pd.DataFrame(summaries)
    player_summary = pd.concat(player_summaries, ignore_index=True)
    onset = pd.DataFrame(onsets)
    reason = pd.concat(reasons, ignore_index=True)
    for suffix, output in [('routes', routes), ('summary', summary),
                           ('players', pd.concat(players, ignore_index=True)),
                           ('player_summary', player_summary), ('onsets', onset),
                           ('loss_reasons', reason)]:
        output.to_csv(DATA / f'{STEM}_{suffix}.csv', index=False)
    plot_comparison(routes, summary)
    write_report(routes, summary, player_summary, onset, reason)
    print(summary.loc[summary.grouping.eq('overall'), [
        'scope', 'metric', 'n_old', 'n_revised', 'old_median_same_routes',
        'revised_median_same_routes', 'paired_delta_median']].to_string(index=False))
    print('\n' + player_summary.to_string(index=False))


if __name__ == '__main__':
    main()

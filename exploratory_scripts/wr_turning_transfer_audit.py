"""Audit measurement compatibility before modeling WR turning transfer.

Reads existing exports and raw Combine tracks; does not refit outcome models or
change previous metrics. The three drill candidates are selected for football
interpretability and coverage, not for an observed NFL association.

Run with MPLCONFIGDIR=/tmp/wr-mpl .venv/bin/python
    exploratory_scripts/wr_turning_transfer_audit.py
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from wr_breaking_route_metrics import (
    KEY, ROOT, SOURCE, YD_TO_M, heading_turn_metrics, smooth_speed,
    whole_route_metrics,
)
from wr_local_breaks import movements

DRILLS = ['SPEED_OUT_ROUTE_LEFT', 'DAGGER_ROUTE_LEFT', 'SLANT_ROUTE_LEFT']
PAIRINGS = dict(zip(DRILLS, ['OUT', 'IN', 'SLANT']))
METRICS = ['cut_angle_deg', 'entry_speed_mps', 'exit_speed_mps',
           'turn_duration_s', 'speed_retention_pct']
NFL_HEADING = {
    'cut_angle_deg': 'cut_angle_deg',
    'entry_speed_mps': 'heading_entry_speed_mps',
    'exit_speed_mps': 'exit_speed_mps',
    'turn_duration_s': 'heading_turn_duration_s',
    'speed_retention_pct': 'heading_speed_retention_pct',
}
PREFIX = ROOT / 'data' / 'wr_turning_transfer'


def save(frame, suffix):
    frame.to_csv(f'{PREFIX}_{suffix}.csv', index=False)


def coverage_row(frame, column, **labels):
    observed = frame.loc[np.isfinite(frame[column])]
    counts = observed.groupby('nfl_id').size()
    return dict(**labels, observations=len(observed), players=len(counts),
                players_ge5=int(counts.ge(5).sum()),
                players_ge10=int(counts.ge(10).sum()),
                players_ge20=int(counts.ge(20).sum()))


def audit_combine(partner):
    rows = []
    for drill, group in partner.groupby('drill_name'):
        row = dict(drill_name=drill, players=group.nfl_id.nunique(),
                   recorded_attempts=int(group.recorded_attempts.sum()),
                   players_with_repeated_recordings=int(group.recorded_attempts.ge(2).sum()))
        for metric in METRICS:
            values = group[metric].dropna()
            row[f'{metric}_players'] = len(values)
            row[f'{metric}_median'] = values.median()
            row[f'{metric}_q25'] = values.quantile(.25)
            row[f'{metric}_q75'] = values.quantile(.75)
        durations = group.turn_duration_s.dropna().round(6)
        row['most_common_duration_s'] = durations.mode().iloc[0] if len(durations) else np.nan
        row['most_common_duration_share'] = durations.value_counts(normalize=True).max()
        rows.append(row)
    save(pd.DataFrame(rows), 'combine_drills')


def audit_nfl(routes, events):
    rows = []
    contexts = routes[KEY + ['route_ran', 'is_rookie_season',
                             'is_regular_nonnullified_wr_alignment']]
    local = events.merge(contexts, on=KEY, validate='many_to_one')
    local['heading_duration_s'] = local.heading_end_s - local.heading_start_s
    for scope in ['regular', 'rookie_regular']:
        mask = routes.is_regular_nonnullified_wr_alignment.copy()
        if scope == 'rookie_regular':
            mask &= routes.is_rookie_season
        sample = routes.loc[mask]
        for route in ['ALL', 'IN', 'OUT', 'SLANT', 'POST', 'CORNER']:
            family = sample if route == 'ALL' else sample.loc[sample.route_ran.eq(route)]
            for side in ['both', 'left', 'right']:
                group = family if side == 'both' else family.loc[family.cut_side.eq(side)]
                group = group.loc[group.cut_quality_flag.eq('single_net_turn_candidate_unreviewed')]
                for phase, column in [('heading', 'heading_turn_duration_s'),
                                      ('braking_led', 'turn_duration_s')]:
                    rows.append(coverage_row(group, column, scope=scope, route=route,
                                             side=side, detector='whole_route', phase=phase))
        mask = local.is_regular_nonnullified_wr_alignment.copy()
        if scope == 'rookie_regular':
            mask &= local.is_rookie_season
        group = local.loc[mask]
        for phase, column in [('heading', 'heading_duration_s'),
                              ('braking_led', 'turn_duration_s')]:
            rows.append(coverage_row(group, column, scope=scope, route='ALL',
                                     side='both', detector='local_event', phase=phase))
    save(pd.DataFrame(rows), 'nfl_coverage')


def reextract_combine():
    roster = pd.read_csv(SOURCE / 'combine_results.csv')
    ids = set(roster.loc[roster.combine_position.eq('WR'), 'nfl_id'])
    tracks = pd.read_csv(SOURCE / 'combine_tracking.csv')
    tracks['drill_name'] = tracks.drill_name.replace({'SPEED_OUT_LEFT': 'SPEED_OUT_ROUTE_LEFT'})
    tracks = tracks.loc[tracks.nfl_id.isin(ids) & tracks.entity_type.eq('PLAYER')
                        & tracks.drill_name.isin(DRILLS)]
    keys = ['nfl_id', 'draft_year', 'drill_name', 'event_id', 'attempt']
    rows, examples = [], {}
    for key, group in tracks.groupby(keys, sort=True):
        group = group.sort_values('time')
        times = pd.to_datetime(group.time, format='ISO8601')
        t = (times - times.iloc[0]).dt.total_seconds().to_numpy()
        xy = group[['x', 'y']].to_numpy() * YD_TO_M
        raw_speed = group.s.to_numpy() * YD_TO_M
        valid = (len(t) >= 3 and np.isfinite(np.c_[t, xy, raw_speed]).all()
                 and np.allclose(np.diff(t), .1, atol=1e-6, rtol=0))
        row = dict(zip(keys, key)) | dict(first_timestamp=times.iloc[0], valid_track=valid)
        if valid:
            speed = smooth_speed(raw_speed)
            _, accel, onset = whole_route_metrics(t, speed)
            row |= heading_turn_metrics(t, xy, speed, accel, onset)
            events = movements(t, xy, speed)
            row |= dict(local_events=len(events),
                        local_left_events=sum(e['signed_angle_deg'] > 0 for e in events),
                        local_confirmed_events=sum(e['exit_confirmed'] for e in events))
            example_key = (key[2], key[1])
            # First player/event chronologically within ID order; independent of feature values.
            examples.setdefault(example_key, (key[0], t, xy - xy[0], events))
        rows.append(row)
    attempts = pd.DataFrame(rows)
    assert not attempts.duplicated(keys).any()
    assert len(attempts) == tracks[keys].drop_duplicates().shape[0]
    save(attempts, 'combine_attempts')
    return attempts, examples


def reproduction(partner, attempts):
    keys = ['nfl_id', 'draft_year', 'drill_name']
    observed = attempts.groupby(keys)[METRICS].median().reset_index()
    joined = partner.merge(observed, on=keys, how='inner',
                           suffixes=('_supplied', '_common'), validate='one_to_one')
    rows = []
    for drill, group in joined.groupby('drill_name'):
        for metric in METRICS:
            a, b = metric + '_supplied', metric + '_common'
            paired = group.dropna(subset=[a, b])
            rho = (spearmanr(paired[a], paired[b]).statistic
                   if len(paired) > 2 and paired[a].nunique() > 1 and paired[b].nunique() > 1
                   else np.nan)
            rows.append(dict(drill_name=drill, metric=metric,
                             supplied_players=int(group[a].notna().sum()),
                             common_players=int(group[b].notna().sum()),
                             paired_players=len(paired), rank_correlation=rho,
                             median_absolute_difference=(paired[a] - paired[b]).abs().median(),
                             median_supplied=paired[a].median(), median_common=paired[b].median()))
    save(pd.DataFrame(rows), 'reproduction')


def matched_coverage(partner, routes):
    rows = []
    for scope in ['regular', 'rookie_regular']:
        mask = routes.is_regular_nonnullified_wr_alignment.copy()
        if scope == 'rookie_regular':
            mask &= routes.is_rookie_season
        nfl = routes.loc[mask & routes.cut_quality_flag.eq('single_net_turn_candidate_unreviewed')]
        for drill, route in PAIRINGS.items():
            combine = partner.loc[partner.drill_name.eq(drill)]
            for side in ['both', 'left', 'right']:
                family = nfl.loc[nfl.route_ran.eq(route)]
                if side != 'both':
                    family = family.loc[family.cut_side.eq(side)]
                for metric, column in NFL_HEADING.items():
                    ids = set(combine.loc[combine[metric].notna(), 'nfl_id'])
                    paired = family.loc[family.nfl_id.isin(ids)]
                    rows.append(coverage_row(paired, column, scope=scope,
                        combine_drill=drill, nfl_route=route, side=side, metric=metric))
    save(pd.DataFrame(rows), 'matched_coverage')


def plot_examples(examples):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    names = pd.read_csv(SOURCE / 'players.csv').set_index('nfl_id').display_name
    fig, axes = plt.subplots(3, 3, figsize=(13, 12), layout='constrained')
    for row, drill in enumerate(DRILLS):
        for col, year in enumerate([2023, 2024, 2025]):
            player, t, xy, events = examples[(drill, year)]
            ax = axes[row, col]
            ax.plot(*xy.T, '.-', color='#999999', markersize=2)
            for index in range(0, len(t), 10):
                ax.annotate(f'{t[index]:.0f}s', xy[index], fontsize=8,
                            xytext=(3, 3), textcoords='offset points')
            for event in events:
                mask = (t >= event['heading_start_s']) & (t <= event['last_heading_change_s'])
                ax.plot(*xy[mask].T, linewidth=3,
                        color='#218c74' if event['signed_angle_deg'] > 0 else '#cf711f')
                if event['exit_confirmed']:
                    index = np.argmin(abs(t - event['heading_end_s']))
                    ax.plot(*xy[index], 'ko', markersize=4)
            ax.set_title(f'{drill}\n{names[player]} | {year}', fontsize=10)
            ax.set(xlabel='Source x displacement (m)', ylabel='Source y displacement (m)')
            ax.set_aspect('equal', adjustable='datalim')
    fig.suptitle('Raw Combine paths: direction comes from geometry\n'
                 'Local detector overlays are provisional; first ID/event examples, not outcome-selected', fontsize=13)
    fig.legend(handles=[Line2D([0], [0], color='#218c74', lw=3, label='Positive / left heading change'),
                        Line2D([0], [0], color='#cf711f', lw=3, label='Negative / right heading change'),
                        Line2D([0], [0], marker='o', color='black', linestyle='', label='Detector-confirmed exit')],
               loc='outside lower center', ncol=3, fontsize=10)
    fig.savefig(ROOT / 'figures' / 'wr_turning_transfer_audit.png', dpi=140)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--combine-drills', type=Path,
                        default=Path.home() / 'Downloads/wr_route_drills.csv')
    args = parser.parse_args()
    partner = pd.read_csv(args.combine_drills)
    partner.drill_name = partner.drill_name.replace({'SPEED_OUT_LEFT': 'SPEED_OUT_ROUTE_LEFT'})
    assert not partner.duplicated(['nfl_id', 'draft_year', 'drill_name']).any()
    routes = pd.read_csv(ROOT / 'data/wr_breaking_route_metrics.csv', low_memory=False)
    events = pd.read_csv(ROOT / 'data/wr_local_break_events.csv')
    assert not routes.duplicated(KEY).any()
    audit_combine(partner)
    audit_nfl(routes, events)
    attempts, examples = reextract_combine()
    reproduction(partner, attempts)
    matched_coverage(partner, routes)
    plot_examples(examples)
    print('Raw Combine attempts:', len(attempts), '| Players:', attempts.nfl_id.nunique())
    print(attempts.groupby('drill_name').agg(
        attempts=('nfl_id', 'size'), measured_heading_turns=('turn_duration_s', 'count')).to_string())
    print('Saved compatibility, coverage, attempt, reproduction tables and path gallery.')


if __name__ == '__main__':
    main()

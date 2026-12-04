"""Create a small, reproducible tracking-replay packet for manual WR review.

Examples are selected by route and automated measurement status, without using
separation or targets. This diagnostic packet is not a representative sample.
Existing metrics and quality flags are never changed by this script.
The primary braking-led onset uses the full slowing episode containing the
selected brake; the preserved heading-based phase is displayed separately.
Manual timing annotations are preserved by player/game/play when regenerated.
"""
from pathlib import Path
import argparse

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
import numpy as np
import pandas as pd

from wr_breaking_route_metrics import (ROOT, SOURCE, KEY, YD_TO_M, extract_route,
                                       braking_led_cut_onset)

OUT = ROOT / 'figures' / 'wr_route_review'


def select_examples(routes):
    pool = routes.loc[
        routes.is_regular_nonnullified_wr_alignment
        & routes.season.eq(2024) & routes.maximum_velocity_mps.notna()
        & routes.window_duration_s.between(1., 6.)
    ].sort_values(KEY)
    # Avoid repeating players in the original six-route gallery or this packet.
    used = {'Jalen Brooks', 'Kayshon Boutte', 'Jalen Coker',
            'Andrei Iosivas', 'Jayden Reed'}
    specifications = [
        ('OUT', 'single_net_turn_candidate_unreviewed', True),
        ('IN', 'single_net_turn_candidate_unreviewed', True),
        ('CORNER', 'single_net_turn_candidate_unreviewed', True),
        ('OUT', 'complex_or_reversing_path', True),
        ('IN', 'complex_or_reversing_path', True),
        ('SLANT', 'cut_unavailable', False),
    ]
    chosen = []
    for label, status, braking in specifications:
        eligible = pool.loc[pool.route_ran.eq(label)
                            & pool.cut_quality_flag.eq(status)
                            & ~pool.display_name.isin(used)]
        if braking:
            eligible = eligible.loc[eligible.braking_duration_s.notna()]
        else:
            eligible = eligible.loc[eligible.cut_measurement_status.eq(
                'no_sustained_exit_alignment')]
        if eligible.empty:
            raise ValueError(f'No example for {label}, {status}')
        # Fixed seed and stable key order make selection reproducible.
        row = eligible.sample(n=1, random_state=20271130 + len(chosen)).iloc[0]
        chosen.append(row)
        used.add(row.display_name)
    return pd.DataFrame(chosen).reset_index(drop=True)


def load_selected_tracks(examples):
    cache_path = OUT / 'review_tracking.csv'
    if cache_path.exists():
        cached = pd.read_csv(cache_path)
        found = examples[KEY].merge(cached[KEY].drop_duplicates(), on=KEY,
                                    how='left', indicator=True)
        if found._merge.eq('both').all():
            return cached.merge(examples[KEY], on=KEY, how='inner',
                                validate='many_to_one')
    pieces = []
    for chunk in pd.read_csv(SOURCE / 'game_tracking_2024.csv',
                             usecols=KEY + ['time', 'x', 'y', 's', 'event'],
                             chunksize=400_000):
        found = chunk.merge(examples[KEY], on=KEY, how='inner',
                            validate='many_to_one')
        if not found.empty:
            pieces.append(found)
    if not pieces:
        raise ValueError('No selected tracking found')
    tracks = pd.concat(pieces, ignore_index=True)
    tracks.to_csv(cache_path, index=False)
    return tracks


def draw_example(axes, row, trace, number):
    path, speed = axes
    t, s, xy = trace
    xy = xy / YD_TO_M
    path.plot(xy[:, 0], xy[:, 1], '.-', color='#b4bfcb', ms=3, lw=1.5,
              label='Snap-to-throw path')
    speed.plot(t, s, color='#275c91', lw=2, label='Smoothed speed')
    for start, end, color, label in [
        ('heading_turn_start_s', 'heading_turn_end_s', '#d6a900', 'Heading-based phase'),
        ('braking_led_turn_start_s', 'slowing_end_s', '#cf3345', 'Slowing for cut'),
    ]:
        a, b = row[start], row[end]
        if (start == 'braking_led_turn_start_s' and np.isfinite(a)
                and not np.isfinite(b)
                and row.braking_onset_status == 'observed_onset_slowing_continues_at_throw'):
            b = t[-1]
            label = 'Slowing continues to throw'
        if np.isfinite(a) and np.isfinite(b):
            mask = (t >= a) & (t <= b)
            path.plot(xy[mask, 0], xy[mask, 1], color=color, lw=4,
                      alpha=.8, label=label)
            speed.axvspan(a, b, color=color, alpha=.18, label=label)
            for boundary in [a, b]:
                point = [np.interp(boundary, t, xy[:, j]) for j in range(2)]
                path.scatter(*point, color=color, s=25, zorder=4)
    onset = row.get('braking_led_turn_start_s', np.nan)
    if np.isfinite(onset):
        point = [np.interp(onset, t, xy[:, j]) for j in range(2)]
        path.scatter(*point, color='#047857', marker='*', s=110, zorder=7,
                     label='Braking-led turn start')
        speed.axvline(onset, color='#047857', linestyle='--', lw=1.5,
                      label=f'Braking-led start: {onset:.2f} s')
    path.scatter(*xy[0], color='black', s=30, zorder=5, label='Snap')
    path.scatter(*xy[-1], color='crimson', marker='x', s=45, zorder=5,
                 label='Throw')
    path.set_aspect('equal', adjustable='datalim')
    path.set(xlabel='Downfield from snap (yards)',
             ylabel='Offense-relative left (yards)',
             title=f'{number}. {row.display_name} | {row.route_ran} | '
                   f'{row.visitor_team_abbr} at {row.home_team_abbr}\n'
                   f'{str(int(row.game_id))[:8]} | Q{int(row.quarter)} '
                   f'{row.game_clock} | {int(row.down)} & {int(row.yards_to_go)}')
    speed.set(xlabel='Seconds since snap', ylabel='Speed (m/s)',
              xlim=(t[0] - .05, t[-1] + .05), ylim=(0, max(s) * 1.15 + .2),
              title='Direction estimate: ' + row.cut_measurement_status.replace('_', ' ')
                    + '\n' + row.braking_onset_status.replace('_', ' '))
    for ax in axes:
        ax.grid(alpha=.15)
        ax.legend(fontsize=7, loc='best')
    return t, s, xy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--only', type=int, nargs='+', choices=range(1, 7),
                        help='Only rerender these animations; refresh both galleries and the queue.')
    parser.add_argument('--skip-animations', action='store_true',
                        help='Refresh galleries and queue while retaining existing animations.')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    routes = pd.read_csv(ROOT / 'data' / 'wr_breaking_route_metrics.csv',
                         low_memory=False)
    # Keep already-reviewed examples fixed when definitions or input metrics change.
    queue_path = OUT / 'review_queue.csv'
    if queue_path.exists():
        saved = pd.read_csv(queue_path).sort_values('review_example')
        examples = saved[['review_example', *KEY]].merge(
            routes, on=KEY, how='left', validate='one_to_one')
        if examples.display_name.isna().any():
            raise ValueError('An existing review example is absent from route inputs')
    else:
        examples = select_examples(routes)
    examples = examples.copy()
    tracks = load_selected_tracks(examples)
    groups = dict(tuple(tracks.groupby(KEY)))
    traces = []
    for i, row in examples.iterrows():
        group = groups[tuple(row[k] for k in KEY)]
        computed, trace = extract_route(group, row.play_direction)
        if trace is None:
            raise ValueError(f'Tracking unavailable for example {i + 1}')
        for field in ['turn_start_s', 'turn_end_s', 'braking_start_s', 'braking_end_s']:
            if not np.isclose(computed.get(field, np.nan), row[field], equal_nan=True):
                raise ValueError(f'Stale exported window: example {i + 1}, {field}')
        t, s, _ = trace
        preparation = braking_led_cut_onset(t, s, np.gradient(s, t),
            computed.get('braking_start_s', np.nan), computed.get('braking_end_s', np.nan))
        for field, value in preparation.items():
            examples.loc[i, field] = value
            row[field] = value
        traces.append(trace)
        stem = f'{i + 1:02d}_{int(row.game_id)}_{int(row.play_id)}_{int(row.nfl_id)}'
        examples.loc[i, 'review_example'] = i + 1
        examples.loc[i, 'animation'] = f'{stem}.gif'
        if args.skip_animations or (args.only and i + 1 not in args.only):
            continue
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), layout='constrained')
        t, s, xy = draw_example(axes, row, trace, i + 1)
        fig.suptitle('Tracking replay | 0.5x speed | Turn preparation starts with slowing',
                     fontsize=12)
        dot, = axes[0].plot([], [], 'o', color='#111827', ms=8, zorder=8)
        cursor = axes[1].axvline(0, color='#111827', lw=1.4)
        speed_dot, = axes[1].plot([], [], 'o', color='#111827', ms=5)
        clock = axes[1].text(.02, .96, '', transform=axes[1].transAxes,
                              va='top', fontsize=10)
        def update(frame):
            j = min(frame, len(t) - 1)
            dot.set_data([xy[j, 0]], [xy[j, 1]])
            cursor.set_xdata([t[j], t[j]])
            speed_dot.set_data([t[j]], [s[j]])
            clock.set_text(f'{t[j]:.1f} seconds since snap')
            return dot, cursor, speed_dot, clock
        animation = FuncAnimation(fig, update, frames=len(t) + 5, interval=200,
                                  blit=False, repeat=True)
        animation.save(OUT / f'{stem}.gif', writer=PillowWriter(fps=5), dpi=90)
        plt.close(fig)
        print(f'{i + 1}. {row.display_name}, {row.route_ran}: {stem}.gif', flush=True)

    for batch in range(2):
        fig, axes = plt.subplots(3, 2, figsize=(12, 12), layout='constrained')
        for j in range(3):
            i = batch * 3 + j
            draw_example(axes[j], examples.iloc[i], traces[i], i + 1)
        fig.suptitle('WR measurement review | Braking-led turn preparation\n'
                     'Green star = braking-led onset; yellow = heading-based phase.', fontsize=14)
        fig.savefig(OUT / f'examples_{batch * 3 + 1}_to_{batch * 3 + 3}.png', dpi=120)
        plt.close(fig)

    fields = ['review_example', 'display_name', *KEY, 'route_ran', 'season',
              'visitor_team_abbr', 'home_team_abbr', 'quarter', 'game_clock',
              'down', 'yards_to_go', 'play_description', 'cut_measurement_status',
              'cut_quality_flag', 'braking_measurement_status', 'turn_start_s',
              'turn_end_s', 'braking_start_s', 'braking_end_s',
              'heading_turn_start_s', 'heading_turn_end_s', 'turn_definition',
              'turn_phase_status',
              'braking_led_turn_start_s', 'slowing_end_s', 'braking_onset_status', 'animation']
    queue = examples[fields].copy()
    for field in ['manual_turn_verdict', 'manual_braking_verdict',
                  'manual_turn_start_s', 'manual_turn_end_s', 'review_notes']:
        queue[field] = ''
    if queue_path.exists():
        previous = pd.read_csv(queue_path, keep_default_na=False)
        if previous.duplicated(KEY).any():
            raise ValueError('Duplicate keys in existing manual review queue')
        previous = previous.set_index(KEY)
        review_fields = [c for c in queue if c.startswith('manual_') or c == 'review_notes']
        for i, row in queue.iterrows():
            key = tuple(row[k] for k in KEY)
            if key in previous.index:
                for field in review_fields:
                    if field in previous:
                        queue.at[i, field] = previous.loc[key, field]
    queue.to_csv(queue_path, index=False)
    print(queue[['review_example', 'display_name', 'route_ran', 'game_id',
                 'play_id', 'quarter', 'game_clock']].to_string(index=False))


if __name__ == '__main__':
    main()

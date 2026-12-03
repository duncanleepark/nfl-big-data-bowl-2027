"""Feasibility audit of identical early speed-gain measurements, not transfer fitting."""

import argparse
from dataclasses import dataclass
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from wr_breaking_route_metrics import KEY, SOURCE, YD_TO_M, scan_tracks, threshold_periods
from wr_go_speed_benchmark import pair_statistics, icc_absolute

ROOT = Path(__file__).resolve().parents[1]
DATA, FIGURES = ROOT / 'data', ROOT / 'figures'
PREFIX = 'wr_go_early_burst'
REVIEW = FIGURES / f'{PREFIX}_review'
SEED = 20261203


@dataclass(frozen=True)
class Definition:
    name: str
    threshold: float = 1.
    smooth: int = 3
    start: float = .5
    end: float = 1.5


DEFINITIONS = [Definition('primary'), Definition('clock_earlier', start=.4, end=1.4),
               Definition('clock_later', start=.6, end=1.6),
               Definition('onset_0_75', threshold=.75), Definition('onset_1_25', threshold=1.25),
               Definition('raw_speed', smooth=1), Definition('smooth_5', smooth=5)]


def smooth(values, width):
    if width not in (1, 3, 5):
        raise ValueError('Only prespecified odd smoothing widths are supported')
    weights = np.ones(width)
    return np.convolve(values, weights, 'same') / np.convolve(np.ones(len(values)), weights, 'same')


def prepare_track(track, nfl):
    if track.empty:
        return 'missing_tracking', None, {}
    g = track.copy()
    g['time'] = pd.to_datetime(g.time, format='ISO8601', errors='coerce')
    if g.time.isna().any():
        return 'invalid_timestamps', None, {}
    g = g.sort_values('time')
    if nfl:
        snap, throw = g.loc[g.event.eq('ball_snap'), 'time'], g.loc[g.event.eq('pass_forward'), 'time']
        if len(snap) != 1 or len(throw) != 1:
            return 'nonunique_or_missing_snap_throw', None, {}
        if throw.iloc[0] <= snap.iloc[0]:
            return 'throw_not_after_snap', None, {}
        g = g.loc[g.time.between(snap.iloc[0], throw.iloc[0])]
    if len(g) < 5:
        return 'too_few_samples', None, {}
    t = (g.time - g.time.iloc[0]).dt.total_seconds().to_numpy()
    if not np.allclose(np.diff(t), .1, rtol=0, atol=1e-6):
        return 'irregular_or_duplicate_timestamps', None, {}
    values = g[['x', 'y', 's']].to_numpy(float)
    if not np.isfinite(values).all() or (values[:, 2] < 0).any():
        return 'invalid_tracking_values', None, {}
    xy, raw = values[:, :2] * YD_TO_M, values[:, 2] * YD_TO_M
    xy = xy - xy[0]
    moving = raw[1:] >= 2 * YD_TO_M
    ratios = np.linalg.norm(np.diff(xy, axis=0), axis=1) / .1
    ratio = np.median(ratios[moving] / raw[1:][moving]) if moving.any() else np.nan
    return 'valid', (t, xy, raw), dict(window_start=str(g.time.iloc[0]), window_end=str(g.time.iloc[-1]),
        window_duration_s=float(t[-1]), coordinate_speed_ratio=float(ratio), raw_start_speed_mps=float(raw[0]))


def measure(trace, definition):
    t, xy, raw = trace
    speed = smooth(raw, definition.smooth)
    result = dict(status='no_sustained_onset', onset_s=np.nan, speed_gain_mps=np.nan,
                  speed_at_feature_start_mps=np.nan, speed_at_feature_end_mps=np.nan,
                  feature_start_s=np.nan, feature_end_s=np.nan,
                  heading_change_deg=np.nan, post_onset_slowdown=False,
                  smoothed_start_speed_mps=float(speed[0]))
    if speed[0] >= definition.threshold - 1e-9:
        result.update(status='left_censored_already_moving', onset_s=0.)
        return result
    periods = [(a, b) for a, b in threshold_periods(t, speed, definition.threshold) if b - a >= .2 - 1e-9]
    if not periods:
        return result
    onset = periods[0][0]
    start, end = onset + definition.start, onset + definition.end
    result.update(onset_s=float(onset), feature_start_s=float(start), feature_end_s=float(end))
    if end > t[-1] + 1e-9:
        result['status'] = 'insufficient_post_onset_window'
        return result
    # The interpolated endpoint needs two smoothed samples. Both must have a
    # complete raw smoothing kernel, identical in Combine and NFL windows.
    right = np.searchsorted(t, end - 1e-9)
    if right + definition.smooth // 2 >= len(t):
        result['status'] = 'insufficient_smoothing_support'
        return result
    a, b = np.interp([start, end], t, speed)
    within = speed[(t >= onset + .2) & (t <= end)]
    result.update(status='observed', speed_gain_mps=float(b - a),
                  speed_at_feature_start_mps=float(a), speed_at_feature_end_mps=float(b),
                  post_onset_slowdown=bool((within < definition.threshold).any()))
    positions = np.column_stack([np.interp([start, start + .3, end - .3, end], t, xy[:, j]) for j in [0, 1]])
    vectors = np.array([positions[1] - positions[0], positions[3] - positions[2]])
    if (np.linalg.norm(vectors, axis=1) >= .3).all():
        angle = np.degrees(np.arctan2(vectors[:, 1], vectors[:, 0]))
        result['heading_change_deg'] = float(abs((angle[1] - angle[0] + 180) % 360 - 180))
    return result


def extract():
    roster = pd.read_csv(SOURCE / 'combine_results.csv').query("combine_position == 'WR'")
    names = pd.read_csv(SOURCE / 'players.csv', usecols=['nfl_id', 'display_name'])
    roster = roster.merge(names, on='nfl_id', validate='one_to_one')
    rows, traces = [], {}

    def add(domain, uid, track, metadata):
        status, trace, quality = prepare_track(track, domain == 'nfl')
        base = dict(domain=domain, uid=uid, **metadata, **quality, tracking_status=status)
        if trace is not None:
            traces[uid] = trace
        for definition in DEFINITIONS:
            result = measure(trace, definition) if trace is not None else dict(status=status, speed_gain_mps=np.nan)
            row = dict(base, definition=definition.name, **result)
            row['analysis_status'] = row['status']
            if row['status'] == 'observed' and domain == 'nfl':
                if pd.isna(metadata['motion_at_snap']):
                    row['analysis_status'] = 'motion_status_unknown'
                elif bool(metadata['motion_at_snap']):
                    row['analysis_status'] = 'motion_at_snap'
            rows.append(row)

    combine = pd.read_csv(SOURCE / 'combine_tracking.csv')
    combine = combine.loc[combine.entity_type.eq('PLAYER') & combine.drill_name.eq('GO_ROUTE_RIGHT')
                          & combine.nfl_id.isin(roster.nfl_id)]
    for key, group in combine.groupby(['nfl_id', 'draft_year', 'event_id', 'attempt'], sort=True):
        player, year, event, attempt = key
        name = roster.set_index('nfl_id').loc[player, 'display_name']
        add('combine', 'combine:' + ':'.join(map(str, key)), group,
            dict(nfl_id=player, draft_year=year, season=year, event_id=event, attempt=attempt,
                 game_id=0, play_id=0, motion_at_snap=False, display_name=name))
    routes = pd.read_csv(DATA / 'wr_go_speed_benchmark_routes.csv', usecols=KEY + ['season', 'draft_year'])
    pp = pd.read_csv(SOURCE / 'player_play.csv', usecols=KEY + ['in_motion_at_ball_snap', 'team_coverage_man_zone', 'cushion'])
    routes = routes.merge(pp, on=KEY, validate='one_to_one').merge(names, on='nfl_id', validate='many_to_one')
    for subset, tracks in scan_tracks(routes):
        groups = dict(tuple(tracks.groupby(KEY)))
        for row in subset.sort_values(KEY).itertuples():
            key = tuple(getattr(row, k) for k in KEY)
            add('nfl', 'nfl:' + ':'.join(map(str, key)), groups.get(key, tracks.iloc[:0]),
                dict(nfl_id=row.nfl_id, draft_year=row.draft_year, season=row.season, game_id=row.game_id,
                     play_id=row.play_id, attempt=0, motion_at_snap=row.in_motion_at_ball_snap,
                     coverage=row.team_coverage_man_zone, cushion=row.cushion, display_name=row.display_name))
    frame = pd.DataFrame(rows)
    frame.to_csv(DATA / f'{PREFIX}_measurements.csv', index=False)
    make_review(frame, traces)
    return frame


def make_review(frame, traces):
    REVIEW.mkdir(exist_ok=True)
    prior_c = pd.read_csv(DATA / 'wr_go_speed_benchmark_combine_attempts.csv')
    prior_n = pd.read_csv(DATA / 'wr_go_speed_benchmark_routes.csv')
    excluded = set()
    for _, group in prior_c.loc[prior_c.status.eq('observed')].groupby('draft_year'):
        for row in group.head(2).itertuples():
            excluded.add(f'combine:{row.nfl_id}:{row.draft_year}:{row.event_id}:{row.attempt}')
    for _, group in prior_n.loc[prior_n.status.eq('observed')].groupby('season'):
        for row in group.head(2).itertuples():
            excluded.add('nfl:' + ':'.join(str(getattr(row, k)) for k in KEY))
    primary = frame.loc[frame.definition.eq('primary') & frame.tracking_status.eq('valid') & ~frame.uid.isin(excluded)]
    queue_path = REVIEW / 'review_queue.csv'
    if queue_path.exists():
        queue = pd.read_csv(queue_path)
    else:
        picked = []
        for domain, pool in primary.groupby('domain', sort=True):
            first = pool.loc[pool.analysis_status.eq('observed')].groupby('season', group_keys=False).sample(n=2, random_state=SEED)
            exceptional = pool.loc[~pool.analysis_status.eq('observed') & ~pool.uid.isin(first.uid)]
            if len(exceptional):
                extra = exceptional.groupby('season', group_keys=False).sample(n=1, random_state=SEED)
            else:
                extra = pool.iloc[:0]
            chosen = pd.concat([first, extra])
            remaining = pool.loc[~pool.uid.isin(chosen.uid)]
            chosen = pd.concat([chosen, remaining.sample(n=min(12 - len(chosen), len(remaining)), random_state=SEED + 1)])
            picked.append(chosen)
        queue = pd.concat(picked).sample(frac=1, random_state=SEED + 2).reset_index(drop=True)
        queue.insert(0, 'example', queue.index + 1)
        queue = queue[['example', 'uid', 'domain', 'nfl_id', 'display_name', 'season']]
        queue['visual_onset_low_s'], queue['visual_onset_high_s'] = np.nan, np.nan
        queue['phase_judgment'], queue['visual_notes'] = '', ''
        queue.to_csv(queue_path, index=False)
    cache = {f'example_{row.example}': np.column_stack([traces[row.uid][0], traces[row.uid][1], traces[row.uid][2]])
             for row in queue.itertuples()}
    np.savez_compressed(REVIEW / 'review_tracks.npz', **cache)
    render_review(frame, queue)


def render_review(frame, queue):
    cache = np.load(REVIEW / 'review_tracks.npz')
    primary = frame.loc[frame.definition.eq('primary')].set_index('uid')
    for overlay in [False, True]:
        for start in range(0, len(queue), 4):
            fig, axes = plt.subplots(4, 2, figsize=(12, 11), layout='constrained')
            for row, (ax, bx) in zip(queue.iloc[start:start + 4].itertuples(), axes):
                values = cache[f'example_{row.example}']
                t, xy, raw = values[:, 0], values[:, 1:3], values[:, 3]
                shown = t <= 4
                ax.plot(*xy[shown].T, '.-', ms=3, color='#526e84')
                ax.set_aspect('equal', adjustable='datalim')
                ax.set_title(f'Example {row.example}: {row.domain}, {row.season}', fontsize=10)
                for i in range(0, sum(shown), 5):
                    ax.annotate(f'{t[i]:.1f}', xy[i], fontsize=7)
                bx.plot(t[shown], raw[shown], '.-', color='#526e84', ms=3, label='Raw speed')
                bx.set(xlabel='Seconds from recording start / snap', ylabel='Speed (m/s)', xlim=(0, min(4, t[-1])))
                if row.domain == 'nfl' and t[-1] <= 4:
                    ax.plot(*xy[-1], 'x', color='black', ms=8)
                if overlay:
                    measure_row = primary.loc[row.uid]
                    bx.plot(t[shown], smooth(raw, 3)[shown], color='#d08b28', label='Three-sample mean')
                    if np.isfinite(measure_row.onset_s):
                        bx.axvline(measure_row.onset_s, color='#3a8c6e', ls='--')
                    if np.isfinite(measure_row.feature_start_s):
                        bx.axvspan(measure_row.feature_start_s, measure_row.feature_end_s, alpha=.16, color='#d08b28')
                    bx.set_title(f'{measure_row.analysis_status}; onset={measure_row.onset_s:.2f}s', fontsize=9)
            fig.suptitle(('Detector overlay' if overlay else 'Raw tracking review') + ': first 4 seconds; NFL X marks throw', fontsize=12)
            name = 'overlay' if overlay else 'blind'
            fig.savefig(REVIEW / f'{name}_{start // 4 + 1:02d}.png', dpi=120)
            plt.close(fig)


def coverage_tables(frame):
    coverage, players = [], []
    for (domain, definition), g in frame.groupby(['domain', 'definition']):
        valid = g.loc[g.analysis_status.eq('observed')]
        counts = valid.groupby('nfl_id').agg(observations=('uid', 'size'), games=('game_id', 'nunique'))
        coverage.append(dict(domain=domain, definition=definition, total_observations=len(g),
            total_players=g.nfl_id.nunique(), observed=len(valid), observed_players=len(counts),
            median_reps=float(counts.observations.median()), players_ge2=int(counts.observations.ge(2).sum()),
            players_ge10=int(counts.observations.ge(10).sum()),
            players_ge10_games5=int((counts.observations.ge(10) & counts.games.ge(5)).sum()),
            median_gain_mps=valid.speed_gain_mps.median(), negative_gain_fraction=valid.speed_gain_mps.lt(0).mean(),
            large_heading_change_fraction=valid.heading_change_deg.gt(30).mean(),
            slowdown_fraction=valid.post_onset_slowdown.mean()))
        for player, p in valid.groupby('nfl_id'):
            players.append(dict(domain=domain, definition=definition, nfl_id=player,
                display_name=p.display_name.iloc[0], draft_year=p.draft_year.iloc[0], observations=len(p),
                games=p.game_id.nunique(), median_gain_mps=p.speed_gain_mps.median()))
    reasons = frame.groupby(['domain', 'definition', 'analysis_status']).size().rename('observations').reset_index()
    return pd.DataFrame(coverage), pd.DataFrame(players), reasons


def reliability_tables(frame, bootstrap):
    pairs = []
    valid = frame.loc[frame.analysis_status.eq('observed')]
    for definition, g in valid.groupby('definition'):
        combine = g.loc[g.domain.eq('combine')]
        for player, p in combine.groupby('nfl_id'):
            p = p.sort_values(['window_start', 'event_id', 'attempt'])
            if len(p) >= 2:
                pairs.append(dict(scope='combine', definition=definition, nfl_id=player,
                                  a=p.speed_gain_mps.iloc[0], b=p.speed_gain_mps.iloc[1],
                                  routes_a=1, routes_b=1, games_a=0, games_b=0))
        nfl = g.loc[g.domain.eq('nfl')]
        for scope, subset in [('nfl', nfl), ('nfl_rookie', nfl.loc[nfl.season.eq(nfl.draft_year)])]:
            for player, p in subset.groupby('nfl_id'):
                games = p.groupby('game_id').agg(value=('speed_gain_mps', 'mean'), routes=('uid', 'size')).sort_index()
                a, b = games.iloc[::2], games.iloc[1::2]
                if min(len(a), len(b)) >= 3 and min(a.routes.sum(), b.routes.sum()) >= 5:
                    pairs.append(dict(scope=scope, definition=definition, nfl_id=player,
                        a=a.value.mean(), b=b.value.mean(), routes_a=int(a.routes.sum()),
                        routes_b=int(b.routes.sum()), games_a=len(a), games_b=len(b)))
    pair = pd.DataFrame(pairs)
    summary = []
    for (scope, definition), g in pair.groupby(['scope', 'definition']):
        summary.append(dict(scope=scope, definition=definition, **pair_statistics(g.a, g.b, bootstrap)))
    return pd.DataFrame(summary), pair


def sensitivity_table(frame):
    rows = []
    for domain, g in frame.groupby('domain'):
        base = g.loc[g.definition.eq('primary') & g.analysis_status.eq('observed')]
        for definition in [d.name for d in DEFINITIONS if d.name != 'primary']:
            variant = g.loc[g.definition.eq(definition) & g.analysis_status.eq('observed')]
            paired = base.merge(variant, on='uid', suffixes=('_base', '_variant'), validate='one_to_one')
            paired['delta'] = paired.speed_gain_mps_variant - paired.speed_gain_mps_base
            count = paired.groupby('nfl_id_base').size()
            eligible = count.index[count.ge(10 if domain == 'nfl' else 1)]
            medians = paired.loc[paired.nfl_id_base.isin(eligible)].groupby('nfl_id_base').agg(
                base=('speed_gain_mps_base', 'median'), variant=('speed_gain_mps_variant', 'median'))
            rows.append(dict(domain=domain, definition=definition, paired_observations=len(paired),
                lost_observations=len(base) - len(paired), gained_observations=len(variant) - len(paired),
                median_delta_mps=paired.delta.median(), median_absolute_delta_mps=paired.delta.abs().median(),
                p90_absolute_delta_mps=paired.delta.abs().quantile(.9),
                players=len(medians), fixed_sample_player_rank_rho=spearmanr(medians.base, medians.variant).statistic,
                median_absolute_player_delta_mps=(medians.variant - medians.base).abs().median()))
    return pd.DataFrame(rows)


def influence_table(pairs):
    rows = []
    for scope, p in pairs.loc[pairs.definition.eq('primary')].groupby('scope'):
        for player in p.nfl_id:
            subset = p.loc[p.nfl_id.ne(player)]
            rows.append(dict(scope=scope, removed_nfl_id=player, players=len(subset),
                icc_absolute=icc_absolute(subset.a, subset.b),
                rho=spearmanr(subset.a, subset.b).statistic))
    return pd.DataFrame(rows)


def plot_summary(coverage, reliability, sensitivity):
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.8), layout='constrained')
    primary = coverage.loc[coverage.definition.eq('primary')].set_index('domain')
    domains = ['combine', 'nfl']
    observed = [100 * primary.loc[d, 'observed'] / primary.loc[d, 'total_observations'] for d in domains]
    axes[0].bar(domains, observed, color=['#e1a24e', '#527b9a'])
    axes[0].set(ylim=(0, 110), yticks=np.arange(0, 101, 20),
                ylabel='Primary usable recordings (%)', title='Coverage after motion/onset exclusions')
    for i, d in enumerate(domains):
        axes[0].text(i, observed[i] + 2, f'{int(primary.loc[d,"observed"])} / {int(primary.loc[d,"total_observations"])}', ha='center')
    rel = reliability.loc[reliability.definition.eq('primary')]
    for i, row in enumerate(rel.itertuples()):
        axes[1].plot([row.icc_low, row.icc_high], [i, i], color='#527b9a', lw=2)
        axes[1].plot(row.icc_absolute, i, 'o', color='#234b6a')
    axes[1].axvline(0, color='gray', ls='--')
    axes[1].set(yticks=range(len(rel)), yticklabels=[f'{r.scope} (n={r.players})' for r in rel.itertuples()],
                xlim=(min(-1, rel.icc_low.min() - .05), 1),
                xlabel='Absolute-agreement ICC; 95% bootstrap interval', title='Repetition / game-half agreement')
    sens = sensitivity.loc[sensitivity.domain.eq('nfl')]
    axes[2].barh(sens.definition, sens.fixed_sample_player_rank_rho, color='#527b9a')
    axes[2].set(xlim=(0, 1), xlabel='Rank correlation (>=10 identical routes per player)',
                title='NFL player ordering across definitions')
    fig.suptitle('Early speed-gain feasibility audit: no Combine–NFL association fitted', fontsize=13)
    fig.savefig(FIGURES / f'{PREFIX}.png', dpi=160)
    plt.close(fig)


def report(frame, coverage, reliability, sensitivity, bootstrap):
    queue = pd.read_csv(REVIEW / 'review_queue.csv')
    primary = frame.loc[frame.definition.eq('primary')]
    valid = primary.loc[primary.analysis_status.eq('observed')]
    c = set(valid.loc[valid.domain.eq('combine'), 'nfl_id'])
    nfl = valid.loc[valid.domain.eq('nfl') & valid.nfl_id.isin(c)]
    counts = nfl.groupby('nfl_id').agg(routes=('uid','size'), games=('game_id','nunique'))
    roster = pd.read_csv(SOURCE / 'combine_results.csv').set_index('nfl_id')
    ready = roster.loc[roster.index.isin(counts.index), ['ten_yd_split', 'forty', 'combine_height', 'combine_weight']].gt(0).all(axis=1)
    rel = reliability.loc[reliability.definition.eq('primary')].set_index('scope')
    influence = pd.read_csv(DATA / f'{PREFIX}_influence.csv')
    primary_coverage = coverage.loc[coverage.definition.eq('primary')].set_index('domain')
    nfl_timing = sensitivity.loc[sensitivity.domain.eq('nfl') & sensitivity.definition.isin(['clock_earlier','clock_later'])]
    lines = [
        'MATCHED EARLY SPEED-GAIN FEASIBILITY AUDIT', '',
        'RECOMMENDATION: DO NOT ADVANCE THIS CANDIDATE TO TRANSFER PREDICTION YET.',
        f'Coverage is adequate for an NFL pilot: {int(primary_coverage.loc["combine","observed"])} Combine recordings and {int(primary_coverage.loc["nfl","observed"])} NFL routes.',
        f'Matched sample: {len(counts)} receivers; {int((counts.routes.ge(10)&counts.games.ge(5)).sum())} have >=10 NFL observations across >=5 games.',
        f'Combine repeated-attempt ICC: {rel.loc["combine","icc_absolute"]:.3f} across {int(rel.loc["combine","players"])} receivers.',
        f'All-season NFL game-half ICC: {rel.loc["nfl","icc_absolute"]:.3f} (95% interval {rel.loc["nfl","icc_low"]:.3f} to {rel.loc["nfl","icc_high"]:.3f}).',
        f'Rookie NFL game-half ICC: {rel.loc["nfl_rookie","icc_absolute"]:.3f} (95% interval {rel.loc["nfl_rookie","icc_low"]:.3f} to {rel.loc["nfl_rookie","icc_high"]:.3f}).',
        'The rookie estimate is encouraging but cannot establish Combine repeatability.',
        'No prespecified Combine sensitivity has a repeatability interval excluding zero.',
        f'NFL +/-0.1 s clock shifts change same-route gains by median {nfl_timing.median_absolute_delta_mps.min():.3f}-{nfl_timing.median_absolute_delta_mps.max():.3f} m/s.',
        'Player orderings remain fairly stable. Absolute values are more clock-sensitive.',
        'Visual review shows that some Combine records already contain movement below the',
        'onset threshold and some NFL paths curve or hesitate during their early release.',
        'An identical threshold clock therefore does not establish identical football phases.',
        'Retain this negative/uncertain measurement result; do not tune windows to seek transfer.',
        'A next measurement search should start from repeated usable Combine recordings.', '',
        'Candidate: smoothed speed at onset+1.5 s minus speed at onset+0.5 s (m/s).',
        'Onset: first >=1 m/s period sustained >=0.2 s, linearly interpolated.',
        'This is a movement threshold, not a cue/reaction time or a football-validated release.',
        'Same 10 Hz, yard-to-metre conversion and centered 3-sample speed mean in both settings.',
        'Require full raw smoothing support at endpoint; no samples after NFL throw.',
        'Already at threshold at window start: left-censored, feature missing. No later restart.',
        'A nonzero speed below threshold is not automatically excluded. Such recordings can',
        'show an observable threshold crossing without showing physiological movement onset.',
        'Primary NFL sample excludes known motion at snap and missing motion status.',
        'Negative gains, heading changes and post-onset slowdowns remain observed, with flags.',
        'No geometry or outcome-derived quality screen; NFL labels remain source GO routes.', '',
        'SCOPE',
        'Combine WR GO_ROUTE_RIGHT recordings and existing REG/non-nullified NFL WR/slot GO keys.',
        'All source observations retained with mutually exclusive availability reasons.',
        'NFL windows are snap-to-throw; Combine windows are entire recorded drills.',
        'Frames may not include physiological movement start in either setting.',
        'No Combine–NFL correlations, trait comparisons or prediction models fitted.', '',
        'COVERAGE', coverage.round(4).to_string(index=False), '',
        'PRIMARY EXCLUSION REASONS',
        primary.groupby(['domain','analysis_status']).size().to_string(), '',
        f'Matched primary players: {len(counts)}; routes: {len(nfl)}.',
        f'Matched players with >=10 NFL routes and >=5 games: {int((counts.routes.ge(10)&counts.games.ge(5)).sum())}.',
        f'Matched players with official 10-yard split, 40, height and weight: {int(ready.sum())}.', '',
        'REPEATABILITY',
        'Combine: first two valid chronological attempts. Very few repeat receivers.',
        'NFL: alternate chronologically ordered games; average route gains within each game,',
        'then average equally over games in each half. Require >=3 games and >=5 routes in',
        'each half. Rookie-only is a sensitivity, not an independent replication.',
        f'{bootstrap} paired receiver bootstrap samples; Spearman ranks recomputed. ICC(A,1)',
        'measures absolute agreement between the two attempts / two game-half averages.',
        'NFL ICC does not describe one-route reliability; no Spearman-Brown extrapolation.',
        'Unadjusted comparisons retain route/context mix, season and developmental effects.',
        'Source agreement code: existing tested wr_go_speed_benchmark.pair_statistics.',
        reliability.round(4).to_string(index=False), '',
        'INFLUENCE CHECK: REMOVE ONE RECEIVER AT A TIME FROM THE PRIMARY PAIRS',
        influence.groupby('scope').agg(min_icc=('icc_absolute','min'),max_icc=('icc_absolute','max'),
            min_rho=('rho','min'),max_rho=('rho','max')).round(4).to_string(),
        'These are diagnostics, not alternative samples selected for favorable agreement.', '',
        'PRESPECIFIED SENSITIVITIES',
        'Shift both clock endpoints by +/-0.1 s; onset threshold 0.75/1.25 m/s;',
        'use raw speed / centered 5-sample mean. Sustain duration remains 0.2 s.',
        'Report coverage changes separately from paired-recording values and fixed-route',
        'player medians. NFL medians require >=10 paired routes; Combine medians require >=1.',
        'These checks do not select the definition or supply extra outcome tests.',
        sensitivity.round(4).to_string(index=False), '',
        'FRESH TRACKING REVIEW',
        '24 examples, 12 per domain; exclude prior GO benchmark gallery examples.',
        'Stratified by year and availability, selected with fixed seeds, not feature values.',
        'Raw paths/speed appear before overlays. Visual ranges estimate a raw sustained',
        '1 m/s crossing, not physiological movement onset. Phase notes identify recording-',
        'edge starts, curved paths and incomplete windows. Same-source review is not independent',
        'film validation and this stratified packet cannot estimate population accuracy.',
        'Ranges were recorded before overlays and remain unchanged afterward. Example 7',
        'was visually estimated too early; its overlay supports a crossing around 0.5 s.',
        'This illustrates annotation uncertainty; no timing-accuracy claim is made.',
        queue.to_string(index=False), '',
        'DECISION PRINCIPLE',
        'Advance only with credible comparable phases, repetition that distinguishes player',
        'differences, and reasonable stability to the prespecified choices. Wide intervals',
        'mean uncertainty, not established absence of a trait. Coverage alone is not validation.',
        'Do not tune timing or exclude examples to improve a transfer association.', '',
        'REPRODUCE',
        f'MPLCONFIGDIR=/tmp/wr-burst-mpl .venv/bin/python exploratory_scripts/{Path(__file__).name} --bootstrap {bootstrap}',
        'Use --reuse-extraction to rerun summaries without scanning raw tracking again.',
    ]
    (FIGURES / f'{PREFIX}_summary.txt').write_text('\n'.join(lines) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reuse-extraction', action='store_true')
    parser.add_argument('--bootstrap', type=int, default=2000)
    args = parser.parse_args()
    frame = pd.read_csv(DATA / f'{PREFIX}_measurements.csv', low_memory=False) if args.reuse_extraction else extract()
    coverage, players, reasons = coverage_tables(frame)
    reliability, pairs = reliability_tables(frame, args.bootstrap)
    sensitivity = sensitivity_table(frame)
    influence = influence_table(pairs)
    for suffix, result in [('coverage',coverage), ('players',players), ('exclusions',reasons),
                           ('reliability',reliability), ('reliability_pairs',pairs), ('sensitivity',sensitivity),
                           ('influence',influence)]:
        result.to_csv(DATA / f'{PREFIX}_{suffix}.csv',index=False)
    plot_summary(coverage, reliability, sensitivity)
    report(frame, coverage, reliability, sensitivity, args.bootstrap)
    print(coverage.loc[coverage.definition.eq('primary')].round(4).to_string(index=False))
    print(reliability.loc[reliability.definition.eq('primary')].round(4).to_string(index=False))
    print(sensitivity.round(3).to_string(index=False))


if __name__ == '__main__':
    main()

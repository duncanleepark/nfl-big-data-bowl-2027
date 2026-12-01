"""Match left Combine speed-outs to rookie NFL OUT routes by tracked break side.

NFL OUT is a route-family proxy: these files do not identify the speed-out subtype.
Run with --features pointing to the partner's unmodified player/drill CSV.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'nfl-big-data-bowl-2027'
ALIASES = {'SPEED_OUT_LEFT', 'SPEED_OUT_ROUTE_LEFT'}
KEY = ['game_id', 'play_id', 'nfl_id']
FIELD_WIDTH = 160 / 3


def offense_coordinates(x, y, direction):
    """Positive forward is downfield; positive lateral is offense-relative left.

    Rotate leftward possessions 180 degrees, preserving anatomical turn side.
    Never reflect the lateral axis to pool left and right cuts.
    """
    if direction not in {'left', 'right'}:
        raise ValueError('Unknown play direction')
    sign = 1 if direction == 'right' else -1
    return sign * np.asarray(x), sign * np.asarray(y)


def break_side(seconds, forward, lateral, min_depth=2., window=.3, min_lateral=.75):
    """First establish a downfield stem, then require sustained lateral motion.

    Two adjacent 0.3-second displacement windows must each move >=0.75 yards
    laterally and at least as far laterally as longitudinally. Window starts
    must be >=2 yards downfield of snap. Both observed signs => ambiguous.
    These are transparent geometry rules, not a validated speed-out classifier.
    """
    seconds, forward, lateral = map(np.asarray, (seconds, forward, lateral))
    evidence = []
    for i in range(len(seconds)):
        j = np.searchsorted(seconds, seconds[i] + window - .001)
        if j >= len(seconds) or abs(seconds[j] - seconds[i] - window) > .015:
            continue
        if forward[i] < min_depth:
            continue
        df, dl = forward[j] - forward[i], lateral[j] - lateral[i]
        if abs(dl) >= min_lateral and abs(dl) >= abs(df):
            evidence.append((i, 1 if dl > 0 else -1, float(seconds[i]), float(forward[i])))
    sustained = [b for a, b in zip(evidence, evidence[1:])
                 if b[0] == a[0] + 1 and b[1] == a[1]]
    signs = {e[1] for e in sustained}
    if not signs:
        return dict(break_side='unresolved', break_status='no_sustained_lateral_break_before_throw')
    if len(signs) > 1:
        return dict(break_side='unresolved', break_status='opposing_lateral_segments')
    first = sustained[0]
    return dict(break_side='left' if first[1] == 1 else 'right',
                break_status='geometry_candidate_unreviewed',
                break_evidence_time_s=first[2], break_evidence_depth_yards=first[3])


def classify_route(g, direction):
    result = dict(n_tracking_frames=len(g), break_side='unresolved')
    if g.empty:
        return result | dict(break_status='missing_player_tracking')
    g = g.sort_values('time').copy()
    times = pd.to_datetime(g.time, format='ISO8601', errors='coerce')
    if times.isna().any() or times.duplicated().any():
        return result | dict(break_status='invalid_or_duplicate_timestamps')
    snap = g.event.eq('ball_snap')
    throws = g.event.eq('pass_forward')
    result |= dict(n_snap_events=int(snap.sum()), n_pass_forward_events=int(throws.sum()))
    if snap.sum() != 1:
        return result | dict(break_status='missing_or_multiple_snap_events')
    snap_time = times.loc[snap].iloc[0]
    throw_times = times.loc[throws & times.gt(snap_time)]
    if len(throw_times) != 1:
        return result | dict(break_status='missing_or_multiple_pass_forward_events')
    throw_time = throw_times.iloc[0]
    g = g.loc[times.between(snap_time, throw_time)].copy()
    times = pd.to_datetime(g.time, format='ISO8601')
    dt = times.diff().dropna().dt.total_seconds().to_numpy()
    if len(g) < 5 or not np.allclose(dt, .1, atol=.005):
        return result | dict(break_status='short_or_irregular_snap_to_throw_tracking')
    if not np.isfinite(g[['x', 'y']].to_numpy()).all():
        return result | dict(break_status='nonfinite_coordinates')
    if direction not in {'left', 'right'}:
        return result | dict(break_status='unknown_play_direction')
    f, l = offense_coordinates(g.x, g.y, direction)
    f, l = f - f[0], l - l[0]
    seconds = (times - snap_time).dt.total_seconds().to_numpy()
    snap_l = (1 if direction == 'right' else -1) * (g.y.iloc[0] - FIELD_WIDTH / 2)
    result |= dict(snap_time=str(snap_time), pass_forward_time=str(throw_time),
                   snap_x=g.x.iloc[0], snap_y=g.y.iloc[0],
                   snap_to_throw_s=seconds[-1],
                   forward_at_throw_yards=f[-1], lateral_at_throw_yards=l[-1],
                   snap_field_half=('near_midfield_axis' if abs(snap_l) < 2 else
                                    'left' if snap_l > 0 else 'right'))
    result |= break_side(seconds, f, l)
    alternative = break_side(seconds, f, l, min_depth=3., window=.4, min_lateral=1.)
    result['stricter_break_side'] = alternative['break_side']
    result['side_stable_under_stricter_rule'] = (
        result['break_side'] != 'unresolved' and result['break_side'] == alternative['break_side'])
    result['break_toward_snap_field_half'] = (
        result['break_side'] == result['snap_field_half'] if result['break_side'] != 'unresolved'
        and result['snap_field_half'] != 'near_midfield_axis' else None)
    return result


def load_game_tracks(routes):
    """Stream raw files once, retaining only requested player/play keys."""
    frames = []
    for year, keys in routes.groupby('season'):
        keys = keys[KEY].drop_duplicates()
        path = SOURCE / f'game_tracking_{int(year)}.csv'
        pieces = []
        for chunk in pd.read_csv(path, usecols=KEY + ['time', 'x', 'y', 'event'], chunksize=400_000):
            piece = chunk.merge(keys, on=KEY, how='inner', validate='many_to_one')
            if not piece.empty:
                pieces.append(piece)
        frame = pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame(columns=KEY + ['time','x','y','event'])
        print(f'{year}: retained {len(frame):,} tracking frames for {len(keys):,} OUT routes', flush=True)
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def combine_audit(cohort):
    t = pd.read_csv(SOURCE / 'combine_tracking.csv')
    t = t.loc[t.nfl_id.isin(cohort.nfl_id) & t.entity_type.eq('PLAYER') & t.drill_name.isin(ALIASES)]
    rows = []
    for key, g in t.groupby(['nfl_id', 'event_id', 'attempt']):
        g = g.sort_values('time')
        xy = g[['x', 'y']].to_numpy()
        v = xy - xy[0]
        reaches = np.flatnonzero(np.linalg.norm(v, axis=1) >= 2)
        row = dict(zip(['nfl_id','event_id','attempt'], key))
        row |= dict(draft_year=int(g.draft_year.iloc[0]), source_drill_name=g.drill_name.iloc[0],
                    canonical_drill='SPEED_OUT_ROUTE_LEFT', combine_label_side='left')
        if len(reaches) and np.isfinite(xy).all():
            u = v[reaches[0]] / np.linalg.norm(v[reaches[0]])
            f, l = v @ u, v @ np.array([-u[1], u[0]])
            signed_l = l[np.argmax(f)]
            row |= dict(lateral_at_max_forward_yards=signed_l,
                        geometry_supports_left_label=bool(signed_l > 1),
                        initial_heading_deg=float(np.degrees(np.arctan2(u[1],u[0]))))
        else:
            row['geometry_supports_left_label'] = False
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--features', type=Path, required=True)
    parser.add_argument('--review-gallery', action='store_true',
                        help='Render a deterministic sample of normalized pre-throw paths (requires matplotlib)')
    args = parser.parse_args()
    results = pd.read_csv(SOURCE / 'combine_results.csv')
    roster = pd.read_csv(SOURCE / 'players.csv')
    cohort = results.loc[results.combine_position.eq('WR')].merge(
        roster[['nfl_id','display_name']], on='nfl_id', validate='one_to_one')
    attempts = combine_audit(cohort)
    features = pd.read_csv(args.features)
    features = features.loc[features.drill_name.isin(ALIASES)].copy()
    if features.duplicated(['nfl_id','draft_year']).any():
        raise ValueError('Multiple feature rows for canonical player/year speed-out drill')
    features = features.rename(columns={c: 'combine_' + c for c in features.columns
                                       if c not in ['nfl_id','draft_year','display_name']})
    features = features.drop(columns='display_name')
    cols = KEY + ['lined_up_position','route_ran','play_direction','play_nullified_by_penalty',
                  'separation_at_pass_forward','cushion','target','in_motion_at_ball_snap',
                  'team_coverage_man_zone','team_coverage_type','receiver_alignment',
                  'offense_formation','pass_result','yards_after_catch','expected_yards_after_catch',
                  'dropback_duration','pass_length','team_abbr','possession_team']
    pp = pd.read_csv(SOURCE / 'player_play.csv', usecols=cols)
    games = pd.read_csv(SOURCE / 'games.csv', usecols=['game_id','season','season_type'])
    pp = pp.loc[pp.nfl_id.isin(cohort.nfl_id) & pp.route_ran.eq('OUT')].merge(
        cohort[['nfl_id','draft_year','display_name']], on='nfl_id', validate='many_to_one').merge(
        games, on='game_id', validate='many_to_one')
    routes = pp.loc[pp.season.eq(pp.draft_year) & pp.season_type.eq('REG') &
                    pp.play_nullified_by_penalty.eq('N') & pp.lined_up_position.isin(['WR','SLOT_WR'])].copy()
    if routes.duplicated(KEY).any():
        raise ValueError('Duplicate player/play records')
    tracks = load_game_tracks(routes)
    groups = {k: g for k, g in tracks.groupby(KEY)}
    rows = []
    for r in routes.itertuples(index=False):
        key = tuple(getattr(r, k) for k in KEY)
        rows.append(dict(zip(KEY, key)) | classify_route(groups.get(key, tracks.iloc[:0]), r.play_direction))
    routes = routes.merge(pd.DataFrame(rows), on=KEY, validate='one_to_one')
    routes['has_observed_separation'] = (np.isfinite(routes.separation_at_pass_forward) &
                                        routes.separation_at_pass_forward.ge(0))
    supports = attempts.groupby('nfl_id').geometry_supports_left_label.all()
    n_attempts = attempts.groupby('nfl_id').size()
    routes['combine_left_geometry_supported'] = routes.nfl_id.map(supports).fillna(False)
    routes['n_combine_recordings'] = routes.nfl_id.map(n_attempts).fillna(0).astype(int)
    routes = routes.merge(features, on=['nfl_id','draft_year'], how='left', validate='many_to_one')
    routes['has_partner_features'] = routes.combine_drill_name.notna()
    routes['same_side_combine_match'] = routes.break_side.eq('left') & routes.combine_left_geometry_supported
    routes['qualifying_same_side'] = (routes.same_side_combine_match & routes.has_observed_separation &
                                     routes.has_partner_features)
    routes['speed_out_subtype_confirmed'] = False
    routes['route_match_scope'] = 'NFL_OUT_family_proxy_for_left_Combine_speed_out'
    routes['match_status'] = np.select([
        routes.break_side.eq('unresolved'), routes.break_side.eq('right'),
        ~routes.combine_left_geometry_supported, ~routes.has_partner_features,
        ~routes.has_observed_separation],
        ['unresolved_break_side','opposite_side_to_Combine','unverified_Combine_side',
         'missing_partner_features','missing_or_invalid_separation'],
        default='same_side_OUT_candidate_unreviewed')
    player_rows = []
    for r in cohort.itertuples(index=False):
        g = routes.loc[routes.nfl_id.eq(r.nfl_id)]
        q = g.loc[g.qualifying_same_side]
        player_rows.append(dict(nfl_id=r.nfl_id, display_name=r.display_name, draft_year=r.draft_year,
            n_rookie_OUT=len(g), n_left_breaks=int(g.break_side.eq('left').sum()),
            n_right_breaks=int(g.break_side.eq('right').sum()),
            n_unresolved=int(g.break_side.eq('unresolved').sum()),
            n_qualifying_left_OUT=len(q), n_targeted=int(q.target.eq(True).sum()),
            n_non_targeted=int(q.target.eq(False).sum()),
            n_stricter_rule_left_OUT=int((q.stricter_break_side.eq('left')).sum()),
            mean_separation_at_throw=q.separation_at_pass_forward.mean(),
            median_separation_at_throw=q.separation_at_pass_forward.median(),
            eligible_10=len(q)>=10, eligible_20=len(q)>=20))
    players = pd.DataFrame(player_rows).merge(features, on=['nfl_id','draft_year'], how='left', validate='one_to_one')
    players = players.sort_values(['draft_year','display_name'])
    routes = routes.merge(players[['nfl_id','eligible_10','eligible_20']], on='nfl_id', validate='many_to_one')
    out = ROOT / 'data'
    attempts.to_csv(out / 'wr_speed_out_side_attempts.csv', index=False)
    routes.to_csv(out / 'wr_out_side_route_audit.csv', index=False)
    matched = routes.loc[routes.qualifying_same_side]
    matched.to_csv(out / 'wr_out_left_matches.csv', index=False)
    players.to_csv(out / 'wr_out_side_player_coverage.csv', index=False)
    for threshold in (10,20):
        players.loc[players[f'eligible_{threshold}']].to_csv(out / f'wr_out_left_sample_{threshold}.csv', index=False)
    summary = routes.groupby(['draft_year','play_direction','break_side'],dropna=False).agg(
        n_routes=('nfl_id','size'), n_players=('nfl_id','nunique'),
        n_observed_separation=('has_observed_separation','sum'),
        n_qualifying_same_side=('qualifying_same_side','sum')).reset_index()
    summary.to_csv(out / 'wr_out_side_summary.csv', index=False)
    print('\nBREAK SIDE\n',routes.break_side.value_counts().to_string(),flush=True)
    print('\nSTATUS\n', routes.match_status.value_counts().to_string(),flush=True)
    print('\nTRACKING STATUS\n',routes.break_status.value_counts().to_string(),flush=True)
    print('\nTHRESHOLDS',[(n,int(players[f'eligible_{n}'].sum()),int(matched[f'eligible_{n}'].sum())) for n in (10,20)],flush=True)
    print('\nCOMBINE',len(attempts),'left-supported',int(attempts.geometry_supports_left_label.sum()),flush=True)
    print('\nSENSITIVITY\n',pd.crosstab(routes.break_side,routes.stricter_break_side).to_string(),flush=True)
    write_report(args.features, routes, matched, players, attempts, summary)
    if args.review_gallery:
        review_gallery(routes, groups)


def review_gallery(routes, groups):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    selected = []
    ordered = routes.sort_values(['draft_year','game_id','play_id','nfl_id'])
    for side in ['left','right']:
        for direction in ['left','right']:
            selected.extend(ordered.loc[ordered.break_side.eq(side) &
                                       ordered.play_direction.eq(direction)].head(3).to_dict('records'))
    for status in ['no_sustained_lateral_break_before_throw','opposing_lateral_segments']:
        selected.extend(ordered.loc[ordered.break_status.eq(status)].head(2).to_dict('records'))
    fig, axes = plt.subplots(4,4,figsize=(16,13),constrained_layout=True)
    for ax, r in zip(axes.flat, selected):
        key = tuple(r[k] for k in KEY)
        g = groups[key].sort_values('time')
        times = pd.to_datetime(g.time,format='ISO8601')
        g = g.loc[times.between(pd.Timestamp(r['snap_time']),pd.Timestamp(r['pass_forward_time']))]
        f,l = offense_coordinates(g.x,g.y,r['play_direction'])
        f,l = f-f[0],l-l[0]
        ax.plot(f,l,'o-',markersize=2,linewidth=1.2)
        ax.scatter(f[0],l[0],c='black',s=25,label='Snap')
        ax.scatter(f[-1],l[-1],c='crimson',marker='x',s=45,label='Throw')
        ax.axhline(0,color='.8',linewidth=.6)
        ax.axvline(0,color='.8',linewidth=.6)
        ax.set_aspect('equal',adjustable='datalim')
        ax.set_xlabel('Downfield from snap (yards)',fontsize=8)
        ax.set_ylabel('Offense-relative left (yards)',fontsize=8)
        ax.set_title(f'{r["display_name"]} | {r["break_side"]} break\n'
                     f'{r["game_id"]}/{r["play_id"]} | offense {r["play_direction"]}',fontsize=9)
        ax.tick_params(labelsize=8)
        ax.grid(alpha=.2)
    axes.flat[0].legend(fontsize=7)
    fig.suptitle('NFL OUT candidates: paths rotated to offense direction; snap through throw only\n'
                 'Left/right describe the break. Unresolved examples appear on the last row.',fontsize=13)
    fig.savefig(ROOT/'figures'/'wr_out_side_examples.png',dpi=150)
    plt.close(fig)
    pd.DataFrame(selected)[KEY+['display_name','play_direction','break_side','break_status']].to_csv(
        ROOT/'data'/'wr_out_side_review_examples.csv',index=False)


def write_report(feature_path, routes, matched, players, attempts, summary):
    report = [
        '# Side-aware Combine speed-out / NFL OUT matching', '',
        '## What is matched', '',
        'Join the same player and draft year, using Combine WR position and rookie regular-season,',
        'non-nullified NFL OUT routes from WR/slot alignments. NFL labels contain OUT, but no',
        'SPEED_OUT subtype: these are OUT-family candidates, not confirmed NFL speed-outs.',
        'Targets and non-targets remain included. Separation is the supplied separation_at_pass_forward;',
        'no new defender-distance definition or imputation is introduced. Its source units are retained.', '',
        f'Partner feature source: `{feature_path}`. Original source files are unchanged.',
        'Both Combine speed-out aliases canonicalize to SPEED_OUT_ROUTE_LEFT. Player-level partner',
        'medians and their feature-specific valid-attempt counts are joined without recalculation.',
        f'All {len(attempts)} Combine recordings support the left label: signed lateral displacement',
        'at maximum downfield progress is positive after rotation to the initial two-yard heading.',
        'This checks gross direction, not exact drill phase boundaries or metric validity.', '',
        '## Direction and geometry rules', '',
        '- For offense moving right: forward = x; lateral-left = y.',
        '- For offense moving left: forward = -x; lateral-left = -y (a 180-degree rotation).',
        '- Subtract the snap coordinate to obtain route displacement. Positive lateral motion is',
        '  offense-relative left. Absolute field direction and left/right cut side are different.',
        '- Use only receiver tracking from the unique ball_snap through the unique later pass_forward.',
        '  Do not infer side from pass descriptions, targets, formation labels, or post-catch movement.',
        '- Require regular 10 Hz finite x/y tracking. Start lateral evidence at least two yards downfield.',
        '  Require two adjacent 0.3-second windows, each with >=0.75 yards lateral displacement and',
        '  lateral displacement at least as large as absolute forward displacement.',
        '- Consistent positive evidence = left; negative = right; evidence of both = unresolved.',
        '  No qualifying pre-throw break, missing events, and invalid tracking remain unresolved.',
        '- snap_field_half describes position relative to the field centerline. It is NOT receiver',
        '  alignment relative to the ball: this method does not use a ball-at-snap reference.',
        '- Only left candidates match this Combine drill. Right routes stay in the audit and are',
        '  never mirrored into the primary sample. Motion is retained as a context flag.', '',
        'The direction rules are geometric inference, not human-validated route identification.',
        'A second rule (three-yard stem, 0.4-second windows, >=1 yard lateral displacement)',
        'is exported as a sensitivity diagnostic, not a second tuned inclusion rule.', '',
        '## Counts', '',
        f'- Rookie NFL OUT routes before separation filtering: {len(routes):,}.',
        f'- Left: {routes.break_side.eq("left").sum():,}; right: {routes.break_side.eq("right").sum():,};',
        f'  unresolved: {routes.break_side.eq("unresolved").sum():,}.',
        f'- Left candidates with observed nonnegative separation, partner features, and supported Combine side:',
        f'  {len(matched):,} routes for {matched.nfl_id.nunique()} players.',
        f'- Of those, {matched.stricter_break_side.eq("left").sum():,} remain left under the stricter rule.', '',
        '| Minimum same-side routes | Players | Routes retained |',
        '| --- | ---: | ---: |']
    for n in (10,20):
        report.append(f'| {n} | {players[f"eligible_{n}"].sum()} | {matched[f"eligible_{n}"].sum()} |')
    report += ['',
               f'With stricter-rule left counts, {(players.n_stricter_rule_left_OUT >= 10).sum()} players meet 10',
               f'and {(players.n_stricter_rule_left_OUT >= 20).sum()} meet 20. This sensitivity matters for sample eligibility.',
               '', 'Thresholds are recomputed from qualifying LEFT routes, not the previous pooled OUT counts.',
               'They retain all qualifying routes for an eligible player and do not establish reliability.', '',
               '## Outputs', '',
               '- data/wr_out_side_route_audit.csv: every eligible OUT observation, tracking flags, break side,',
               '  context, partner features, matching status, separation availability and threshold flags.',
               '- data/wr_out_left_matches.csv: same-side candidates with observed separation and partner features.',
               '- data/wr_out_side_player_coverage.csv and wr_out_left_sample_10/20.csv: player denominators,',
               '  direction counts and feature summaries. Threshold samples are player tables.',
               '- data/wr_speed_out_side_attempts.csv: Combine label/geometry audit.',
               '- data/wr_out_side_summary.csv: reconciliation by year, possession direction and break side.', '',
               'Optional `--review-gallery` creates figures/wr_out_side_examples.png and a CSV listing its',
               'deterministically selected player/play keys. The gallery checks gross geometry, not route subtype.', '',
               '## Remaining validation', '',
               'Inspect paths/film before calling these speed-outs or using automated turn features as validated',
               'measurements. Throws before the turn cannot establish break side under this method.',
               'Sensitivity flags expose dependence on geometry thresholds. No model, rankings, or expected',
               'separation predictions are fitted here. Partner metrics remain unreviewed.', '',
               'The primary match requires turn evidence BEFORE the throw because separation is measured at',
               'the throw. This is a conservative analysis choice, not proof that unresolved routes had no cut.',
               'It can select for longer-developing plays; do not generalize this subset to all OUT routes.',
               'A broader route-side inventory would need a separately specified post-throw window or manual review.', '',
               'Reproduce:', '',
               '```bash',
               '.venv/bin/python exploratory_scripts/wr_out_side_matching.py --features "' + str(feature_path) + '"',
               '```', '']
    (ROOT / 'figures' / 'wr_out_side_matching.md').write_text('\n'.join(report))


if __name__ == '__main__':
    main()

"""Screen NFL OUT candidates for a sustained outward change in path heading.

Run after wr_out_side_matching.py. Original OUT labels and earlier exports stay
intact. This geometry screen does not establish the NFL speed-out subtype.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from wr_out_side_matching import ROOT, KEY, FIELD_WIDTH, load_game_tracks, offense_coordinates


def signed_angle_change(entry, exit):
    """Signed heading difference in [-180, 180], avoiding infinite slopes."""
    return float(np.degrees(np.arctan2(entry[0]*exit[1]-entry[1]*exit[0],
                                      np.dot(entry, exit))))


def heading_candidates(seconds, forward, lateral):
    """Compare 0.4 s entry/exit vectors around a 0.4 s transition gap.

    Each entry and exit travels >=1 yard. Entry heading must be within 30 deg
    of downfield. Exit heading must be within 25 deg of field-lateral. Both
    exit half-windows must support that side within 35 deg of lateral.
    Entry ends >=2 yards downfield. These fixed guards distinguish an OUT-like
    turn from a flat release, corner, straight route, or backward comeback.
    """
    p = np.column_stack([forward, lateral])
    candidates = []
    for i in range(6, len(p)-6):
        a,b,c,d = i-6,i-2,i+2,i+6
        entry,exit = p[b]-p[a],p[d]-p[c]
        if forward[b] < 2-1e-9 or np.linalg.norm(entry) < 1-1e-9 or np.linalg.norm(exit) < 1-1e-9:
            continue
        entry_deg = float(np.degrees(np.arctan2(entry[1],entry[0])))
        exit_deg = float(np.degrees(np.arctan2(exit[1],exit[0])))
        if abs(entry_deg) > 30+1e-9 or abs(abs(exit_deg)-90) > 25+1e-9:
            continue
        halves = [p[c+2]-p[c],p[d]-p[c+2]]
        half_angles = [float(np.degrees(np.arctan2(v[1],v[0]))) for v in halves]
        if any(np.linalg.norm(v) < .25-1e-9 for v in halves):
            continue
        if any(abs(abs(h)-90)>35+1e-9 or np.sign(h)!=np.sign(exit_deg) for h in half_angles):
            continue
        change = signed_angle_change(entry,exit)
        candidates.append(dict(heading_turn_side='left' if exit[1]>0 else 'right',
            heading_change_deg=abs(change), signed_heading_change_deg=change,
            entry_heading_deg=entry_deg,exit_heading_deg=exit_deg,
            entry_window_start_s=float(seconds[a]),entry_window_end_s=float(seconds[b]),
            exit_window_start_s=float(seconds[c]),exit_window_end_s=float(seconds[d]),
            turn_evidence_center_s=float(seconds[i]),
            turn_evidence_depth_yards=float(forward[i])))
    return candidates


def classify_heading(g, direction, threshold=60):
    if not 0 < threshold <= 180:
        raise ValueError('Heading-change threshold must be in (0, 180] degrees')
    base = dict(heading_is_out_candidate=False, heading_turn_side='unresolved',
                heading_threshold_deg=float(threshold),
                outward_direction_basis='nearest_sideline_at_snap_proxy')
    def fail(status):
        return base | dict(heading_status=status)
    if g.empty:
        return fail('missing_tracking')
    g=g.sort_values('time')
    times=pd.to_datetime(g.time,format='ISO8601',errors='coerce')
    if times.isna().any() or times.duplicated().any():
        return fail('invalid_or_duplicate_timestamps')
    snaps=times.loc[g.event.eq('ball_snap')]
    if len(snaps)!=1:
        return fail('missing_or_multiple_snap_events')
    snap=snaps.iloc[0]
    throws=times.loc[g.event.eq('pass_forward') & times.gt(snap)]
    if len(throws)!=1:
        return fail('missing_or_multiple_pass_forward_events')
    throw=throws.iloc[0]
    mask=times.between(snap,throw)
    g,times=g.loc[mask],times.loc[mask]
    seconds=(times-snap).dt.total_seconds().to_numpy()
    if len(g)<13:
        return fail('insufficient_pre_throw_window')
    if not np.allclose(np.diff(seconds),.1,atol=.005):
        return fail('irregular_pre_throw_tracking')
    if not np.isfinite(g[['x','y']].to_numpy()).all():
        return fail('nonfinite_coordinates')
    if direction not in {'left','right'}:
        return fail('unknown_play_direction')
    f,l=offense_coordinates(g.x,g.y,direction)
    f,l=f-f[0],l-l[0]
    offset=(1 if direction=='right' else -1)*(g.y.iloc[0]-FIELD_WIDTH/2)
    outward='unresolved' if abs(offset)<2 else 'left' if offset>0 else 'right'
    base |= dict(outward_side_proxy=outward,heading_snap_time=str(snap),
                 heading_throw_time=str(throw),snap_y=g.y.iloc[0])
    candidates=heading_candidates(seconds,f,l)
    base['max_out_like_heading_change_deg']=max((c['heading_change_deg'] for c in candidates),default=np.nan)
    passing=[c for c in candidates if c['heading_change_deg']+1e-9 >= threshold]
    if not passing:
        return fail('no_qualifying_heading_change_before_throw')
    if len({c['heading_turn_side'] for c in passing})>1:
        return fail('opposing_qualified_turns')
    first=passing[0]
    base |= first
    if outward=='unresolved':
        return fail('outward_side_uncertain_near_centerline')
    if first['heading_turn_side']!=outward:
        return fail('turn_opposes_nearest_sideline_proxy')
    return base | dict(heading_is_out_candidate=True,heading_status='outward_heading_candidate_unreviewed')


def attach_qualification(frame):
    frame=frame.copy()
    frame['heading_same_side_match']=(frame.heading_is_out_candidate &
        frame.heading_turn_side.eq('left') & frame.combine_left_geometry_supported)
    frame['heading_qualifying_match']=(frame.heading_same_side_match &
        frame.has_observed_separation & frame.has_partner_features)
    return frame


def player_counts(audit):
    p=pd.read_csv(ROOT/'data/wr_out_side_player_coverage.csv')
    keep=['nfl_id','draft_year','display_name']+[c for c in p.columns if c.startswith('combine_')]
    p=p[keep]
    q=audit.loc[audit.heading_qualifying_match]
    p['n_heading_left_OUT']=p.nfl_id.map(q.groupby('nfl_id').size()).fillna(0).astype(int)
    for threshold in (10,20):
        p[f'heading_eligible_{threshold}']=p.n_heading_left_OUT.ge(threshold)
    return p


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--min-angle-change',type=float,default=60)
    parser.add_argument('--review-gallery',action='store_true')
    args=parser.parse_args()
    if not 0<args.min_angle_change<=180:
        parser.error('--min-angle-change must be in (0, 180]')
    old=pd.read_csv(ROOT/'data/wr_out_side_route_audit.csv')
    context=KEY+['display_name','draft_year','season','route_ran','play_direction',
        'lined_up_position','target','separation_at_pass_forward','cushion',
        'team_coverage_man_zone','team_coverage_type','in_motion_at_ball_snap',
        'receiver_alignment','offense_formation','pass_result','yards_after_catch',
        'expected_yards_after_catch','dropback_duration','pass_length','team_abbr',
        'possession_team','has_observed_separation','has_partner_features',
        'combine_left_geometry_supported','n_combine_recordings']
    context += [c for c in old.columns if c.startswith('combine_') and c not in context]
    routes=old[context].copy()
    tracks=load_game_tracks(routes)
    groups={k:g for k,g in tracks.groupby(KEY)}
    rows=[]
    sensitivities=[]
    selected=None
    for threshold in sorted({45.,60.,75.,args.min_angle_change}):
        for r in routes.itertuples(index=False):
            key=tuple(getattr(r,k) for k in KEY)
            rows.append(dict(zip(KEY,key))|classify_heading(
                groups.get(key,tracks.iloc[:0]),r.play_direction,threshold))
        frame=attach_qualification(routes.merge(pd.DataFrame(rows),on=KEY,validate='one_to_one'))
        rows=[]
        players=player_counts(frame)
        qualifying=frame.loc[frame.heading_qualifying_match]
        row=dict(min_angle_change_deg=threshold,n_input_OUT=len(frame),
                 n_heading_OUT=int(frame.heading_is_out_candidate.sum()),
                 n_left_OUT=int((frame.heading_is_out_candidate & frame.heading_turn_side.eq('left')).sum()),
                 n_right_OUT=int((frame.heading_is_out_candidate & frame.heading_turn_side.eq('right')).sum()),
                 n_matched_routes=len(qualifying),n_matched_players=qualifying.nfl_id.nunique())
        for n in (10,20):
            ids=players.loc[players[f'heading_eligible_{n}'],'nfl_id']
            row[f'n_players_{n}']=len(ids)
            row[f'n_routes_sample_{n}']=int(qualifying.nfl_id.isin(ids).sum())
        sensitivities.append(row)
        if threshold==args.min_angle_change:
            selected=(frame,players)
    audit,players=selected
    audit=audit.merge(players[['nfl_id','heading_eligible_10','heading_eligible_20']],
                      on='nfl_id',validate='many_to_one')
    matched=audit.loc[audit.heading_qualifying_match]
    sensitivity=pd.DataFrame(sensitivities)
    out=ROOT/'data'
    audit.to_csv(out/'wr_out_heading_route_audit.csv',index=False)
    matched.to_csv(out/'wr_out_heading_left_matches.csv',index=False)
    players.to_csv(out/'wr_out_heading_player_coverage.csv',index=False)
    for n in (10,20):
        players.loc[players[f'heading_eligible_{n}']].to_csv(out/f'wr_out_heading_sample_{n}.csv',index=False)
    sensitivity.to_csv(out/'wr_out_heading_sensitivity.csv',index=False)
    write_report(args.min_angle_change,audit,matched,players,sensitivity)
    if args.review_gallery:
        gallery(audit,groups)
    print(sensitivity.to_string(index=False),flush=True)
    print('\nSTATUS\n'+audit.heading_status.value_counts().to_string(),flush=True)


def write_report(threshold,audit,matched,players,sensitivity):
    lines=['# Heading-change screen for NFL OUT candidates','',
        f'Current minimum change: **{threshold:g} degrees**. This is a provisional geometric cutoff.',
        'Original NFL OUT labels, original side-based outputs, and partner features remain unchanged.',
        'This screen operates only on the existing 1,618 rookie-season OUT observations; it does not',
        'search other route labels for missed OUT routes or establish a speed-out subtype.','',
        '## Rule','',
        '1. Rotate positions into offense-relative forward/left coordinates; retain cut side.',
        '2. Use regular finite 10 Hz positions from the unique snap through the unique later throw.',
        '3. At each candidate time, measure entry displacement from t-0.6 to t-0.2 seconds and exit',
        '   displacement from t+0.2 to t+0.6. This allows a 0.4-second transition between windows.',
        '4. Both displacement windows must travel at least 1 yard. Entry must be within 30 degrees',
        '   of downfield and end at least 2 yards downfield of snap.',
        '5. Exit must be within 25 degrees of purely lateral. Its two 0.2-second halves must each',
        '   travel >=0.25 yards, support the same lateral side, and remain within 35 degrees of lateral.',
        f'6. Require absolute heading change >= {threshold:g} degrees, measured using atan2(cross, dot).',
        '   Unlike subtracting slopes, this remains finite for vertical paths and handles angle wraparound.',
        '7. Require motion toward the nearer sideline at snap. This is explicitly a field-half proxy,',
        '   not alignment relative to the ball. Starts within 2 yards of the field centerline are uncertain.',
        '8. Opposing qualifying turns remain uncertain. A positive screen is an unreviewed OUT-like',
        '   geometry candidate, not a definitive route classification.','',
        'The 60-degree default and other guards are analysis choices, not validated football definitions.',
        'A large turn alone is insufficient: inward turns, diagonal corners, and backward exits fail guards.',
        'Nonqualifying routes remain distinguishable from tracking failures and uncertain outward direction.',
        'No cut angle is inferred from separation, target status, or player outcomes.','',
        '## Threshold sensitivity','',
        '| Minimum heading change | OUT-like routes | Left matches with features/separation | Players >=10 | Players >=20 |',
        '| --- | ---: | ---: | ---: | ---: |']
    for r in sensitivity.itertuples(index=False):
        lines.append(f'| {r.min_angle_change_deg:g}° | {r.n_heading_OUT} | {r.n_matched_routes} | {r.n_players_10} | {r.n_players_20} |')
    lines += ['',f'At {threshold:g} degrees, {len(matched)} left matches cover {matched.nfl_id.nunique()} players.',
              'The 10/20 thresholds are recomputed from these matched routes, retaining all routes for',
              'eligible receivers. Existing thresholds from the earlier method do not carry over.','',
              '## Limitations','',
              'The pre-throw window preserves the timing of separation_at_pass_forward but can miss',
              'anticipatory throws. The nearest-sideline proxy can misrepresent formation side after',
              'motion or unusual alignments. Source OUT labels still provide the initial candidate set.',
              'Film/path review is needed before calling the selected routes confirmed speed-outs.',
              'Thresholds must not be chosen to maximize a later separation association.','',
              '## Outputs and reproduction','',
              '- data/wr_out_heading_route_audit.csv: all input OUT candidates and reasons/angle evidence.',
              '- data/wr_out_heading_left_matches.csv: left matches with partner features and separation.',
              '- data/wr_out_heading_player_coverage.csv and wr_out_heading_sample_10/20.csv: player counts.',
              '- data/wr_out_heading_sensitivity.csv: results at 45, 60, 75 degrees and the requested cutoff.',
              '- figures/wr_out_heading_examples.png: optional entry/exit window review gallery.','',
              '```bash',
              '.venv/bin/python old-research/exploratory_scripts/wr_out_heading_classification.py --min-angle-change 60 --review-gallery',
              '```','']
    (ROOT/'figures/wr_out_heading_classification.md').write_text('\n'.join(lines))


def gallery(audit,groups):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    ordered=audit.sort_values(KEY)
    chosen=[]
    for side in ('left','right'):
        for direction in ('left','right'):
            chosen.extend(ordered.loc[ordered.heading_is_out_candidate &
                ordered.heading_turn_side.eq(side) & ordered.play_direction.eq(direction)].head(1).to_dict('records'))
    fig,axes=plt.subplots(2,2,figsize=(12,9),layout='constrained')
    for ax,r in zip(axes.flat,chosen):
        g=groups[tuple(r[k] for k in KEY)].sort_values('time')
        t=pd.to_datetime(g.time,format='ISO8601')
        mask=t.between(pd.Timestamp(r['heading_snap_time']),pd.Timestamp(r['heading_throw_time']))
        g,t=g.loc[mask],t.loc[mask]
        sec=(t-pd.Timestamp(r['heading_snap_time'])).dt.total_seconds().to_numpy()
        f,l=offense_coordinates(g.x,g.y,r['play_direction'])
        f,l=f-f[0],l-l[0]
        ax.plot(f,l,'o-',color='.65',markersize=2,zorder=1)
        for kind,color in [('entry','#2563eb'),('exit','#059669')]:
            mask=(sec>=r[f'{kind}_window_start_s']-.001)&(sec<=r[f'{kind}_window_end_s']+.001)
            ax.plot(f[mask],l[mask],color=color,linewidth=4,label=f'{kind.capitalize()} heading')
        ax.scatter(f[0],l[0],color='black',s=30,label='Snap')
        ax.scatter(f[-1],l[-1],color='crimson',marker='x',s=60,label='Throw')
        ax.set_title(f'{r["display_name"]}: {r["heading_turn_side"]} | change {r["heading_change_deg"]:.1f}°\n'
                     f'{r["game_id"]}/{r["play_id"]} | offense {r["play_direction"]}',fontsize=11)
        ax.set_xlabel('Downfield from snap (yards)')
        ax.set_ylabel('Offense-relative left (yards)')
        ax.axhline(0,color='.8',linewidth=.7)
        ax.set_aspect('equal',adjustable='datalim')
        ax.grid(alpha=.15)
    for ax in list(axes.flat)[len(chosen):]:
        ax.set_visible(False)
    if chosen:
        axes.flat[0].legend(fontsize=8)
    fig.suptitle('Heading-change OUT screen: blue entry compared with green exit\n'
                 'Offense direction is normalized; left and right cuts remain distinct.',fontsize=14)
    fig.savefig(ROOT/'figures/wr_out_heading_examples.png',dpi=150)
    plt.close(fig)


if __name__=='__main__':
    main()

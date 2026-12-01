"""Extract PDF-defined movement measures on all supplied WR breaking routes.

All seasons, season types, alignments, targets and nullification statuses are
retained for the Combine WR cohort. A row is one player/game/play. Movement
windows stop at the throw; incomplete phases remain missing with reason flags.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'nfl-big-data-bowl-2027'
KEY = ['game_id','play_id','nfl_id']
ROUTES = ['IN','SLANT','ANGLE','POST','OUT','CORNER']
YD_TO_M = .9144
METRICS = [
    'maximum_velocity_mps','time_to_5_mps_s','first_second_acceleration_mps2',
    'high_velocity_effort_count','high_velocity_duration_s',
    'acceleration_effort_count','deceleration_effort_count',
    'acceleration_duration_s','deceleration_duration_s',
    'entry_speed_mps','exit_speed_mps','braking_duration_s',
    'average_braking_intensity_mps2','braking_speed_loss_mps',
    'cut_angle_deg','turn_duration_s','speed_retention_pct']


def angle_delta(a,b):
    """Signed shortest heading change, degrees."""
    return (np.asarray(b)-np.asarray(a)+180)%360-180


def smooth_speed(s):
    """Three-sample centered mean; truncate at measurement-window boundaries."""
    s=np.asarray(s,dtype=float)
    return np.convolve(s,np.ones(3),mode='same') / np.convolve(np.ones(len(s)),np.ones(3),mode='same')


def threshold_periods(t,y,level,above=True):
    """Piecewise-linear threshold crossings; return closed time intervals.

    An interval contributes elapsed time, not a number of frames. No duration
    is added beyond the last sample. Exact thresholds satisfy the condition.
    """
    t,y=np.asarray(t),np.asarray(y)
    z=y-level if above else level-y
    periods=[]
    for i in range(len(t)-1):
        a,b=float(t[i]),float(t[i+1])
        za,zb=z[i],z[i+1]
        if za<0 and zb<0:
            continue
        if za<0 or zb<0:
            cross=a+(b-a)*(-za)/(zb-za)
            if za<0:
                a=cross
            else:
                b=cross
        if b-a<=1e-10:
            continue
        if periods and abs(periods[-1][1]-a)<1e-9:
            periods[-1]=(periods[-1][0],b)
        else:
            periods.append((a,b))
    return periods


def average_window(t,s,start,end):
    """Time-weighted mean of linearly interpolated speed; require full window."""
    if start<t[0]-1e-8 or end>t[-1]+1e-8 or end<=start:
        return np.nan
    knots=np.r_[start,t[(t>start)&(t<end)],end]
    values=np.interp(knots,t,s)
    return float(np.trapezoid(values,knots)/(end-start))


def whole_route_metrics(t,s):
    result={m:np.nan for m in METRICS}
    accel=np.gradient(s,t)
    result['maximum_velocity_mps']=float(np.max(s))
    result['speed_at_snap_mps']=float(s[0])
    for kind,above in [('acceleration',True),('deceleration',False)]:
        periods=threshold_periods(t,accel,3.5 if above else -3.5,above=above)
        result[f'{kind}_effort_count']=sum(b-a>.3+1e-9 for a,b in periods)
        result[f'{kind}_duration_s']=sum(b-a for a,b in periods)
    onset_periods=[(a,b) for a,b in threshold_periods(t,s,1.) if b-a>=.2-1e-9]
    if not onset_periods:
        result['movement_onset_status']='no_sustained_onset'
        result['time_to_5_status']='movement_onset_unavailable'
        result['first_second_acceleration_status']='movement_onset_unavailable'
        return result,accel,None
    onset=onset_periods[0][0]
    result['movement_onset_s']=float(onset)
    result['movement_onset_speed_mps']=float(np.interp(onset,t,s))
    if onset<=1e-9 and s[0]>=1-1e-9:
        result['movement_onset_status']='left_censored_already_moving_at_snap'
        result['time_to_5_status']='onset_left_censored'
        result['first_second_acceleration_status']='onset_left_censored'
        return result,accel,onset
    result['movement_onset_status']='observed_after_snap'
    reaches=[(a,b) for a,b in threshold_periods(t,s,5.) if a>=onset-1e-9 and b-a>=.2-1e-9]
    if reaches:
        result['time_to_5_mps_s']=reaches[0][0]-onset
    result['time_to_5_status']='observed' if reaches else 'no_sustained_5mps_before_throw'
    if onset+1<=t[-1]+1e-9:
        result['first_second_acceleration_mps2']=float(np.interp(onset+1,t,s)-np.interp(onset,t,s))
    result['first_second_acceleration_status']=('observed' if onset+1<=t[-1]+1e-9 else 'insufficient_post_onset_window')
    return result,accel,onset


def sustained_start(t,mask,start=0.,duration=.2):
    """First sample starting a fully observed continuous true run."""
    for i in range(len(t)):
        if t[i]<start-1e-9 or not mask[i]:
            continue
        j=np.searchsorted(t,t[i]+duration-1e-9)
        if j<len(t) and mask[i:j+1].all():
            return i
    return None


def turn_metrics(t,xy,s,accel,onset):
    """Provisional entry/exit phase detection; PDF formulas follow the phases.

    Entry reference = first 0.4 s after observed/left-censored movement onset;
    exit reference = final 0.4 s before throw. Each travels >=0.3 m. Two half-
    vectors in each reference must be within 15 deg of their whole vector.
    Require net direction change >=20 deg. Sustained departure is >=15 deg
    from entry for 0.2 s; sustained exit alignment is within 10 deg for 0.2 s.
    Local headings use centered 0.2-second displacement. No route is excluded
    because the angle is below the earlier OUT-specific 60-degree rule.
    """
    result=dict(cut_measurement_status='no_sustained_movement_onset',cut_side='unresolved',
                cut_quality_flag='cut_unavailable')
    if onset is None:
        return result
    if t[-1]-onset<1.:
        return result|dict(cut_measurement_status='insufficient_entry_exit_windows')
    def vector(a,b):
        return np.array([np.interp(b,t,xy[:,j])-np.interp(a,t,xy[:,j]) for j in range(2)])
    def heading(v):
        return float(np.degrees(np.arctan2(v[1],v[0])))
    entry=vector(onset,onset+.4)
    exit=vector(t[-1]-.4,t[-1])
    if min(np.linalg.norm(entry),np.linalg.norm(exit))<.3:
        return result|dict(cut_measurement_status='insufficient_entry_or_exit_displacement')
    eh,xh=heading(entry),heading(exit)
    entry_halves=[vector(onset,onset+.2),vector(onset+.2,onset+.4)]
    exit_halves=[vector(t[-1]-.4,t[-1]-.2),vector(t[-1]-.2,t[-1])]
    if any(np.linalg.norm(v)<.1 or abs(angle_delta(eh,heading(v)))>15 for v in entry_halves):
        return result|dict(cut_measurement_status='unstable_entry_reference')
    if any(np.linalg.norm(v)<.1 or abs(angle_delta(xh,heading(v)))>15 for v in exit_halves):
        return result|dict(cut_measurement_status='unstable_exit_reference')
    signed=float(angle_delta(eh,xh))
    result |= dict(entry_direction_deg=eh,exit_direction_deg=xh,
                   net_entry_exit_angle_deg=abs(signed))
    if abs(signed)<20-1e-9:
        return result|dict(cut_measurement_status='no_net_turn_at_least_20deg')
    direction=np.full(len(t),np.nan)
    for i in range(1,len(t)-1):
        v=xy[i+1]-xy[i-1]
        if np.linalg.norm(v)>=.08:
            direction[i]=heading(v)
    away=np.abs(angle_delta(eh,direction))>=15-1e-9
    start_i=sustained_start(t,away,start=onset+.4)
    if start_i is None:
        return result|dict(cut_measurement_status='no_sustained_departure')
    aligned=np.abs(angle_delta(xh,direction))<=10+1e-9
    end_i=sustained_start(t,aligned,start=t[start_i]+.2)
    if end_i is None:
        return result|dict(cut_measurement_status='no_sustained_exit_alignment')
    start,end=float(t[start_i]),float(t[end_i])
    if start-.3<t[0]-1e-9 or end+.3>t[-1]+1e-9:
        return result|dict(cut_measurement_status='incomplete_entry_or_exit_speed_window')
    entry_speed=average_window(t,s,start-.3,start)
    exit_speed=average_window(t,s,end,end+.3)
    starts=np.unique(np.r_[start,t[(t>=start)&(t<=end-.2+1e-9)],end-.2])
    means=[average_window(t,s,u,u+.2) for u in starts if u>=start-1e-9 and u+.2<=end+1e-9]
    result |= dict(cut_measurement_status='automated_cut_unreviewed',
        cut_side='left' if signed>0 else 'right',signed_cut_angle_deg=signed,
        cut_angle_deg=abs(signed),cut_meets_60deg=bool(abs(signed)>=60-1e-9),
        turn_start_s=start,turn_end_s=end,turn_duration_s=end-start,
        entry_speed_mps=entry_speed,exit_speed_mps=exit_speed,
        speed_retention_pct=(100*min(means)/entry_speed if means and entry_speed>0 else np.nan))
    observed=direction[(t>=onset+.4)&np.isfinite(direction)]
    unwrapped=np.degrees(np.unwrap(np.radians(observed)))
    steps=np.diff(unwrapped)
    opposing=float(np.maximum(-np.sign(signed)*steps,0).sum())
    variation=float(np.abs(steps).sum())
    complex_path=opposing>20 or variation>abs(signed)+45
    result |= dict(opposing_heading_motion_deg=opposing,total_heading_variation_deg=variation,
        cut_quality_flag=('complex_or_reversing_path' if complex_path else 'single_net_turn_candidate_unreviewed'))
    # A reversal after the selected first exit is a diagnostic, not another cut.
    post=direction[t>end+.2]
    result['post_exit_heading_changes_again']=bool((np.abs(angle_delta(xh,post))>30).any())
    periods=threshold_periods(t,accel,-1.,above=False)
    candidates=[]
    for a,b in periods:
        if b-a>=.2-1e-9 and a>=start-1.-1e-9 and b<=end+.5+1e-9 and b>=start-.5 and a<=end:
            loss=float(np.interp(a,t,s)-np.interp(b,t,s))
            if loss>0:
                candidates.append((loss,a,b))
    if candidates:
        loss,a,b=max(candidates)
        result |= dict(braking_measurement_status='observed_near_selected_turn',
            braking_duration_s=b-a,braking_speed_loss_mps=loss,
            average_braking_intensity_mps2=loss/(b-a),braking_start_s=a,braking_end_s=b)
    else:
        result['braking_measurement_status']='no_qualifying_braking_period_near_turn'
    return result


def extract_route(g,direction):
    result={m:np.nan for m in METRICS}
    result |= dict(measurement_status='missing_player_tracking',
                   cut_measurement_status='tracking_unavailable',
                   braking_measurement_status='cut_unavailable',cut_side='unresolved',
                   cut_quality_flag='cut_unavailable',time_to_5_status='tracking_unavailable',
                   first_second_acceleration_status='tracking_unavailable')
    if g.empty:
        return result,None
    result['n_recorded_frames']=len(g)
    g=g.sort_values('time')
    times=pd.to_datetime(g.time,format='ISO8601',errors='coerce')
    if times.isna().any() or times.duplicated().any():
        return result|dict(measurement_status='invalid_or_duplicate_timestamps'),None
    snaps=times[g.event.eq('ball_snap')]
    if len(snaps)!=1:
        return result|dict(measurement_status='missing_or_multiple_snap_events'),None
    snap=snaps.iloc[0]
    throws=times[g.event.eq('pass_forward') & times.gt(snap)]
    if len(throws)!=1:
        return result|dict(measurement_status='missing_or_multiple_pass_forward_events'),None
    throw=throws.iloc[0]
    mask=times.between(snap,throw)
    g,times=g.loc[mask],times.loc[mask]
    t=(times-snap).dt.total_seconds().to_numpy()
    if len(g)<4 or not np.allclose(np.diff(t),.1,atol=.005):
        return result|dict(measurement_status='short_or_irregular_snap_to_throw_tracking'),None
    if not np.isfinite(g[['x','y','s']].to_numpy()).all() or g.s.lt(0).any():
        return result|dict(measurement_status='nonfinite_or_negative_tracking_values'),None
    if direction not in {'left','right'}:
        return result|dict(measurement_status='unknown_play_direction'),None
    s=smooth_speed(g.s.to_numpy()*YD_TO_M)
    sign=1 if direction=='right' else -1
    xy=g[['x','y']].to_numpy()*sign*YD_TO_M
    xy-=xy[0]
    source_s=g.s.to_numpy()
    positional_speed=np.linalg.norm(np.diff(g[['x','y']].to_numpy(),axis=0),axis=1)/np.diff(t)
    eligible=source_s[1:]>2
    ratio=float(np.median(positional_speed[eligible]/source_s[1:][eligible])) if eligible.any() else np.nan
    features,accel,onset=whole_route_metrics(t,s)
    result |= features
    result |= turn_metrics(t,xy,s,accel,onset)
    offset=sign*(g.y.iloc[0]-80/3)
    side='unresolved' if abs(offset)<2 else 'left' if offset>0 else 'right'
    result |= dict(measurement_status='automated_unreviewed',
        measurement_window='snap_to_pass_forward',window_duration_s=float(t[-1]),
        window_start=str(snap),window_end=str(throw),n_window_frames=len(g),
        snap_field_half_proxy=side,source_speed_unit_assumption='yards_per_second',
        median_coordinate_to_source_speed_ratio=ratio,
        coordinate_speed_ratio_flag=('outside_0_5_to_1_5' if np.isfinite(ratio) and not .5<=ratio<=1.5 else
                                     'within_0_5_to_1_5' if np.isfinite(ratio) else 'insufficient_moving_frames'),
        smoothing_method='centered_three_sample_mean_with_truncated_edges')
    if result['cut_side']!='unresolved' and side!='unresolved':
        result['detected_turn_family_proxy']='outward' if result['cut_side']==side else 'inward'
    else:
        result['detected_turn_family_proxy']='unresolved'
    return result,(t,s,xy)


def load_routes():
    results=pd.read_csv(SOURCE/'combine_results.csv')
    roster=pd.read_csv(SOURCE/'players.csv')
    cohort=results.loc[results.combine_position.eq('WR')].merge(
        roster[['nfl_id','display_name','nfl_position','college_name']],on='nfl_id',validate='one_to_one')
    cohort['height_m']=cohort.combine_height*.0254
    cohort['weight_kg']=cohort.combine_weight*.45359237
    pp=pd.read_csv(SOURCE/'player_play.csv')
    routes=pp.loc[pp.nfl_id.isin(cohort.nfl_id) & pp.route_ran.isin(ROUTES)].copy()
    # Keep source receiving context; unrelated defensive/blocking fields are not features.
    drop=['extended_sack_allowed','pass_rushers_encountered','peak_pressure_probability_allowed',
        'pressure_allowed','sack_allowed','time_to_pressure_allowed','quick_pressure','unblocked_pressure',
        'blitzing','player_get_off','sack','tackle','assist','caused_forced_fumble','recovered_fumble',
        'tackle_for_loss','time_to_pressure','time_to_qb_hurry','coverage_assignment','coverage_assignment_at_snap']
    routes=routes.drop(columns=drop)
    games=pd.read_csv(SOURCE/'games.csv')
    routes=routes.merge(cohort,on='nfl_id',validate='many_to_one').merge(games,on='game_id',validate='many_to_one')
    if routes.duplicated(KEY).any() or routes.season.isna().any():
        raise ValueError('Duplicate route keys or missing season metadata')
    routes['source_route_family']=np.where(routes.route_ran.isin(['IN','SLANT','ANGLE','POST']),'inward','outward')
    routes['years_since_draft']=routes.season-routes.draft_year
    routes['is_rookie_season']=routes.years_since_draft.eq(0)
    routes['is_wr_or_slot_alignment']=routes.lined_up_position.isin(['WR','SLOT_WR'])
    routes['is_regular_nonnullified']=routes.season_type.eq('REG') & routes.play_nullified_by_penalty.eq('N')
    routes['is_regular_nonnullified_wr_alignment']=routes.is_regular_nonnullified & routes.is_wr_or_slot_alignment
    routes['has_observed_separation']=np.isfinite(routes.separation_at_pass_forward)&routes.separation_at_pass_forward.ge(0)
    return routes.sort_values(KEY).reset_index(drop=True)


def scan_tracks(routes):
    """Read the three large files once; hold only requested player-play tracks."""
    for season,subset in routes.groupby('season'):
        keys=subset[KEY]
        pieces=[]
        for chunk in pd.read_csv(SOURCE/f'game_tracking_{int(season)}.csv',
                usecols=KEY+['time','x','y','s','event'],chunksize=400_000):
            piece=chunk.merge(keys,on=KEY,how='inner',validate='many_to_one')
            if not piece.empty:
                pieces.append(piece)
        tracks=pd.concat(pieces,ignore_index=True) if pieces else pd.DataFrame(columns=KEY+['time','x','y','s','event'])
        print(f'{season}: {len(subset):,} routes; {len(tracks):,} retained frames',flush=True)
        yield subset,tracks


def add_high_velocity(routes,traces):
    # Preserve the PDF's equal-player weighting: receiver median of route maxima,
    # then the 75th percentile across receivers. NFL route/year substitutes for drill/year.
    good=routes.loc[routes.maximum_velocity_mps.notna()]
    receiver=good.groupby(['season','route_ran','nfl_id'],as_index=False).maximum_velocity_mps.median()
    references=receiver.groupby(['season','route_ran']).agg(
        high_velocity_reference_mps=('maximum_velocity_mps',lambda s:s.quantile(.75)),
        high_velocity_reference_players=('nfl_id','nunique')).reset_index()
    references['high_velocity_threshold_mps']=references.high_velocity_reference_mps*.85
    references['reference_scope']='NFL_route_type_season_all_season_types'
    routes=routes.merge(references,on=['season','route_ran'],how='left',validate='many_to_one')
    for i,r in routes.iterrows():
        key=tuple(r[k] for k in KEY)
        if key not in traces or not np.isfinite(r.high_velocity_threshold_mps):
            continue
        t,s,_=traces[key]
        periods=threshold_periods(t,s,r.high_velocity_threshold_mps)
        routes.at[i,'high_velocity_effort_count']=sum(b-a>.5+1e-9 for a,b in periods)
        routes.at[i,'high_velocity_duration_s']=sum(b-a for a,b in periods)
    return routes,references


def summaries(routes):
    rows=[]
    for label in ROUTES:
        for season in sorted(routes.season.unique()):
            g=routes.loc[routes.route_ran.eq(label)&routes.season.eq(season)]
            rows.append(dict(route_ran=label,season=season,n_routes=len(g),n_players=g.nfl_id.nunique(),
                n_tracking_metrics=int(g.maximum_velocity_mps.notna().sum()),
                n_cut_metrics=int(g.cut_angle_deg.notna().sum()),
                n_braking_metrics=int(g.braking_duration_s.notna().sum()),
                n_observed_separation=int(g.has_observed_separation.sum()),
                n_regular_nonnullified_wr_alignment=int(g.is_regular_nonnullified_wr_alignment.sum())))
    availability=pd.DataFrame([dict(variable=m,n_available=int(routes[m].notna().sum()),
        n_missing=int(routes[m].isna().sum()),pct_available=100*routes[m].notna().mean()) for m in METRICS])
    player=routes.groupby(['nfl_id','display_name','draft_year'],as_index=False).agg(
        n_routes=('route_ran','size'),n_seasons=('season','nunique'),
        n_routes_with_tracking=('maximum_velocity_mps','count'),n_routes_with_cut=('cut_angle_deg','count'),
        n_routes_with_separation=('has_observed_separation','sum'))
    q=routes.loc[routes.maximum_velocity_mps.notna() & routes.has_observed_separation]
    player['n_metric_and_separation_routes']=player.nfl_id.map(q.groupby('nfl_id').size()).fillna(0).astype(int)
    cut=routes.loc[routes.cut_angle_deg.notna() & routes.has_observed_separation]
    player['n_cut_and_separation_routes']=player.nfl_id.map(cut.groupby('nfl_id').size()).fillna(0).astype(int)
    single=cut.loc[cut.cut_quality_flag.eq('single_net_turn_candidate_unreviewed')]
    player['n_single_turn_and_separation_routes']=player.nfl_id.map(single.groupby('nfl_id').size()).fillna(0).astype(int)
    for n in (10,20):
        player[f'eligible_{n}_pooled_routes']=player.n_metric_and_separation_routes.ge(n)
        player[f'eligible_{n}_single_turn_routes']=player.n_single_turn_and_separation_routes.ge(n)
    pooled=routes.groupby('nfl_id')[METRICS].median().add_suffix('__pooled_median')
    counts_pooled=routes.groupby('nfl_id')[METRICS].count().add_suffix('__valid_routes')
    player=player.merge(pooled,on='nfl_id',validate='one_to_one').merge(counts_pooled,on='nfl_id',validate='one_to_one')
    # Separate direction/family and route-type views accompany pooled medians.
    medians=routes.groupby(['nfl_id','display_name','season','route_ran','cut_side'],dropna=False)[METRICS].median().add_suffix('__median').reset_index()
    counts=routes.groupby(['nfl_id','season','route_ran','cut_side'],dropna=False)[METRICS].count().add_suffix('__valid_routes').reset_index()
    medians=medians.merge(counts,on=['nfl_id','season','route_ran','cut_side'],validate='one_to_one')
    return pd.DataFrame(rows),availability,player,medians


def dictionary():
    units=['m/s','s','m/s^2','count','s','count','count','s','s','m/s','m/s','s','m/s^2','m/s','degrees','s','percent']
    definitions=[
        'Highest three-sample-mean speed in snap-to-throw window.',
        'Time from observed movement onset to first >=5 m/s period sustained >=0.2 s; missing if onset left-censored.',
        'Speed at onset+1 s minus onset speed, divided by 1 s; requires observed onset and full second.',
        'Number of >=85% NFL route/year WR reference speed periods lasting strictly >0.5 s.',
        'All elapsed time at >=85% NFL route/year WR reference speed, including short periods.',
        'Number of signed acceleration >=3.5 m/s^2 periods lasting strictly >0.3 s.',
        'Number of signed acceleration <=-3.5 m/s^2 periods lasting strictly >0.3 s.',
        'All elapsed time with signed acceleration >=3.5 m/s^2.',
        'All elapsed time with signed acceleration <=-3.5 m/s^2.',
        'Time-weighted mean speed in full 0.3 s immediately before automated turn start.',
        'Time-weighted mean speed in full 0.3 s immediately after automated turn end.',
        'Duration of selected <=-1 m/s^2 period lasting >=0.2 s near selected turn.',
        'Positive selected braking speed loss divided by braking duration.',
        'Speed at selected braking-period start minus speed at end.',
        'Smaller angle between stable entry and exit travel directions; automated phases require >=20 degrees.',
        'Sustained exit-alignment time minus sustained entry-departure time.',
        'Lowest full sampled 0.2 s mean speed during turn / entry speed *100; not exit/entry ratio.']
    rows=[]
    for m,u,d in zip(METRICS,units,definitions):
        rows.append(dict(variable=m,unit=u,operational_definition=d,
            relationship_to_pdf=('NFL_analogue_drill_reference_replaced' if m.startswith('high_velocity') else
                                 'PDF_formula_with_documented_smoothing_and_phase_choices'),
            source_definition='wr_route_drills Definitions.pdf',
            missing_value_policy='blank_is_unavailable_not_zero'))
    return pd.DataFrame(rows)


def write_report(routes,coverage,availability,players,references):
    lines=['# Pooled WR inward/outward route movement extraction','',
        'Source definition: /Users/duncanpark/Downloads/wr_route_drills Definitions.pdf (one-page feature table).',
        'Source data: player_play.csv, games.csv, combine_results.csv, players.csv, and game_tracking_2023/2024/2025.csv.',
        'Source files and previous OUT-only outputs are unchanged.','',
        '## Population and pooling','',
        f'{len(routes):,} player/game/play rows for {routes.nfl_id.nunique()} players in the Combine WR cohort.',
        'Requested source labels: IN, SLANT, ANGLE, POST, OUT, CORNER. All supplied seasons (2023-2025),',
        'PRE/REG/POST games, alignments, targeted/non-targeted routes, and nullified statuses are retained.',
        'No minimum route count, observed-separation requirement, or prior 60-degree OUT screen removes a row.',
        'ANGLE includes Combine WRs aligned at RB/FB; alignment remains explicit.',
        'A row is one receiver-route, not a frame. Receiver/season/route/side medians are a separate export.',
        'Season, years_since_draft, source family, actual detected cut side, and alignment are retained.',
        'Pooling preserves these fields; it does not assume that all route types or left/right cuts are equivalent.',
        'Flags identify rookie routes and regular-season non-nullified WR/slot routes for later sensitivity analyses.','',
        '## Source route counts','',
        '| Route | All supplied seasons/types | Tracking speed metrics | Automated cut metrics |',
        '| --- | ---: | ---: | ---: |']
    for label in ROUTES:
        g=routes.loc[routes.route_ran.eq(label)]
        lines.append(f'| {label} | {len(g):,} | {g.maximum_velocity_mps.notna().sum():,} | {g.cut_angle_deg.notna().sum():,} |')
    lines += ['',
        '## Time window, units and numerical choices','',
        'Movement is measured only from ball_snap to pass_forward. Missing/multiple events, missing tracks,',
        'invalid values, or irregular 10 Hz time steps produce missing derived metrics and reason flags.',
        'Early/anticipatory throws can truncate cuts: missing cut measures do not mean the receiver made no turn.',
        'Source x/y and speed are interpreted as yards and yards/s, converted with 0.9144.',
        'A 200,000-frame diagnostic had median coordinate-displacement/source-speed ratio 1.011, supporting',
        'a shared yard-based scale; this is an empirical unit check, not a supplied data-dictionary confirmation.',
        f'Within retained route windows, the median of per-route coordinate/source-speed ratios is',
        f'{routes.median_coordinate_to_source_speed_ratio.median():.3f}. Per-route ratios and diagnostics are exported.',
        'Speed uses a centered three-sample moving mean with truncated edges inside the measurement window.',
        'Signed acceleration is the numerical derivative of smoothed speed. The supplied a field is not used',
        'to identify braking because it is nonnegative in the diagnostic and cannot encode deceleration sign.',
        'Threshold crossings use linear interpolation and elapsed seconds. Counts use the PDF strict >0.5 s',
        'and >0.3 s rules; durations include all qualifying time, including periods too short to count.',
        'Movement onset is >=1 m/s sustained >=0.2 s after snap. If already moving at snap, onset is',
        'left-censored: time-to-5 and first-second acceleration stay unavailable, while other metrics remain.',
        'The PDF does not specify smoothing, onset threshold, or turn-angle tolerances; these are explicit',
        'operational choices and are not claimed to reproduce the partner calculation code.','',
        '## Automated turning and braking','',
        'Entry/exit references use first 0.4 s after movement onset and final 0.4 s before throw.',
        'Each displacement must cover >=0.3 m. Half-window headings must agree within 15 degrees.',
        'Require net heading change >=20 degrees; this noise guard permits shallower slants/posts.',
        'Turn start = first >=15-degree departure from entry sustained 0.2 s; turn end = first alignment',
        'within 10 degrees of exit sustained 0.2 s after departure. Local directions span centered 0.2 s.',
        'Entry/exit speed requires full adjacent 0.3-second windows. Cut side uses signed cross-turn direction;',
        'the offense coordinates rotate 180 degrees on leftward possessions, preserving left/right.',
        'cut_meets_60deg is a diagnostic, not an inclusion filter for these six pooled labels.',
        'The field-half inward/outward proxy is explicitly distinguished from the source route family.',
        'The route can contain a release, rounded break, scramble adjustment or multiple turns; all cut metrics',
        'are automated and unreviewed. post_exit_heading_changes_again identifies a later >30-degree deviation.',
        'cut_quality_flag marks complex/reversing paths when cumulative heading motion opposing the net turn',
        'exceeds 20 degrees or total heading variation exceeds the net angle by >45 degrees. These diagnostic',
        'cut values are retained, not silently accepted as single-cut measurements. Single-turn coverage is',
        'reported separately. This quality flag is also unvalidated.',
        'Braking selects the largest speed loss among <=-1 m/s^2 periods lasting >=0.2 s near the cut:',
        'start within turn_start-1 to turn_end, end within turn_start-0.5 to turn_end+0.5 seconds.',
        'A missing qualifying braking period remains missing rather than a zero-duration brake.',
        'Speed retention uses the minimum complete frame-aligned 0.2-second mean during the turn.',
        'No cap is imposed at 100 percent; a value above 100 can reflect acceleration through the turn.','',
        '## High-velocity reference adaptation','',
        'The PDF specifies drill/year reference speed. NFL observations have route labels rather than drills.',
        'NFL analogue: within route type and NFL season, take each receiver median maximum speed, then the',
        '75th percentile across receivers. The threshold is 85% of that reference. Equal receiver weighting',
        'avoids letting high-volume receivers set the reference through route count alone. All season types',
        'contribute to this descriptive reference. These are NOT original Combine drill-specific thresholds.',
        'References, reference player counts, and thresholds are exported. For future prediction, references',
        'and any preprocessing must be estimated inside training folds to avoid evaluation leakage.','',
        '## Availability','',
        '| Variable | Available routes | Percent |','| --- | ---: | ---: |']
    for r in availability.itertuples(index=False):
        lines.append(f'| {r.variable} | {r.n_available:,} | {r.pct_available:.1f}% |')
    lines += ['', '## Quality and player coverage','',
        f'{routes.cut_quality_flag.eq("single_net_turn_candidate_unreviewed").sum():,} routes have single-net-turn candidate flags;',
        f'{routes.cut_quality_flag.eq("complex_or_reversing_path").sum():,} have complex/reversing-path flags.',
        f'{routes[METRICS].notna().all(axis=1).sum():,} routes have all 17 values; feature availability differs substantially.',
        f'{players.eligible_10_pooled_routes.sum()} players meet 10 and {players.eligible_20_pooled_routes.sum()} meet 20',
        'pooled routes with maximum-speed measures and observed separation.',
        f'{players.eligible_10_single_turn_routes.sum()} players meet 10 and {players.eligible_20_single_turn_routes.sum()} meet 20',
        'single-net-turn candidates with separation. These thresholds describe coverage, not established reliability.',
        'Whole-route speed coverage must not be mistaken for availability of every cut or braking feature.',
        'Player pooled medians include all available values, including flagged complex turns. Per-feature counts',
        'and the separate route/side/season medians allow explicit filtering before modeling.', '',
        '## Files','',
        '- data/wr_breaking_route_metrics.csv: all retained route rows, 17 features, context, flags and metadata.',
        '- data/wr_breaking_route_metric_dictionary.csv: units, formulas, and PDF relationship for each feature.',
        '- data/wr_breaking_route_coverage.csv: route-type/year sample counts and availability.',
        '- data/wr_breaking_route_metric_availability.csv: whole-pool feature completeness.',
        '- data/wr_breaking_route_players.csv: pooled medians, per-feature counts, denominators and 10/20 indicators.',
        '- data/wr_breaking_route_player_season_medians.csv: route/side-specific medians and per-feature counts.',
        '- data/wr_breaking_route_velocity_references.csv: route/year high-speed references.',
        '- figures/wr_breaking_route_examples.png: optional selected path and speed/phase examples.','',
        'Missing values are not imputed. No association model, rankings or expected-separation predictions are fit.',
        'More routes are repeated observations on the same players; they do not increase the independent player count.',
        'Do not compare pooled speed summaries without accounting for route mix, window duration and NFL context.','',
        'Formula, timing, smoothing-boundary, threshold-duration, rotation and complex-path checks:',
        '`python -m unittest discover -s exploratory_scripts -p "test_wr_*.py"`.',
        'The extraction was also checked independently against source player-play keys, per-feature availability,',
        'player denominators, and braking/turn timing identities. These checks do not validate the football phases.','',
        '```bash','.venv/bin/python exploratory_scripts/wr_breaking_route_metrics.py --review-gallery','```','']
    (ROOT/'figures/wr_breaking_route_metrics.md').write_text('\n'.join(lines))


def gallery(routes,traces):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    chosen=[]
    for label in ROUTES:
        subset=routes.loc[routes.route_ran.eq(label)&routes.cut_angle_deg.notna()].sort_values(KEY)
        if subset.empty:
            subset=routes.loc[routes.route_ran.eq(label)&routes.maximum_velocity_mps.notna()].sort_values(KEY)
        if len(subset):
            chosen.append(subset.iloc[len(subset)//2])
    fig,axes=plt.subplots(len(chosen),2,figsize=(12,3*len(chosen)),layout='constrained',squeeze=False)
    for (ax,sp),r in zip(axes,chosen):
        t,s,xy=traces[tuple(r[k] for k in KEY)]
        ax.plot(xy[:,0]/YD_TO_M,xy[:,1]/YD_TO_M,'o-',markersize=2,color='#315f91')
        ax.scatter(0,0,color='black',s=25)
        ax.scatter(xy[-1,0]/YD_TO_M,xy[-1,1]/YD_TO_M,marker='x',color='crimson',s=45)
        ax.set_aspect('equal',adjustable='datalim')
        ax.set_title(f'{r.display_name} | {r.route_ran} | {r.season} {r.season_type}\n{r.game_id}/{r.play_id}',fontsize=10)
        ax.set_xlabel('Downfield from snap (yards)')
        ax.set_ylabel('Offense-relative left (yards)')
        sp.plot(t,s,color='#315f91')
        if np.isfinite(r.get('turn_start_s',np.nan)):
            sp.axvspan(r.turn_start_s,r.turn_end_s,color='#eab308',alpha=.25,label='Automated turn')
        if np.isfinite(r.get('braking_start_s',np.nan)):
            sp.axvspan(r.braking_start_s,r.braking_end_s,color='#dc2626',alpha=.15,label='Selected brake')
        sp.axhline(r.high_velocity_threshold_mps,color='.5',linestyle=':',label='NFL high-speed threshold')
        sp.set_xlabel('Seconds after snap')
        sp.set_ylabel('Smoothed speed (m/s)')
        sp.set_title(f'{r.cut_measurement_status}\n{r.cut_quality_flag}',fontsize=9)
        sp.legend(fontsize=7)
        ax.grid(alpha=.15);sp.grid(alpha=.15)
    fig.suptitle('All-season pooled breaking-route extraction: selected unreviewed examples\n'
                 'Black = snap; red x = throw. Left/right are preserved after offense rotation.',fontsize=13)
    fig.savefig(ROOT/'figures/wr_breaking_route_examples.png',dpi=130)
    plt.close(fig)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-gallery',action='store_true')
    args=parser.parse_args()
    routes=load_routes()
    rows=[];traces={}
    for subset,tracks in scan_tracks(routes):
        groups={k:g for k,g in tracks.groupby(KEY)}
        for r in subset.itertuples(index=False):
            key=tuple(getattr(r,k) for k in KEY)
            values,trace=extract_route(groups.get(key,tracks.iloc[:0]),r.play_direction)
            rows.append(dict(zip(KEY,key))|values)
            if trace is not None:
                traces[key]=trace
    routes=routes.merge(pd.DataFrame(rows),on=KEY,validate='one_to_one')
    routes,references=add_high_velocity(routes,traces)
    routes['source_family_agrees_with_turn_proxy']=np.where(
        routes.detected_turn_family_proxy.isin(['inward','outward']),
        routes.source_route_family.eq(routes.detected_turn_family_proxy),None)
    coverage,availability,players,medians=summaries(routes)
    out=ROOT/'data'
    out.mkdir(exist_ok=True)
    routes.to_csv(out/'wr_breaking_route_metrics.csv',index=False)
    references.to_csv(out/'wr_breaking_route_velocity_references.csv',index=False)
    coverage.to_csv(out/'wr_breaking_route_coverage.csv',index=False)
    availability.to_csv(out/'wr_breaking_route_metric_availability.csv',index=False)
    players.to_csv(out/'wr_breaking_route_players.csv',index=False)
    medians.to_csv(out/'wr_breaking_route_player_season_medians.csv',index=False)
    dictionary().to_csv(out/'wr_breaking_route_metric_dictionary.csv',index=False)
    write_report(routes,coverage,availability,players,references)
    if args.review_gallery:
        gallery(routes,traces)
    print('\nROUTES',len(routes),'PLAYERS',routes.nfl_id.nunique(),flush=True)
    print('\nLABELS\n'+routes.route_ran.value_counts().to_string(),flush=True)
    print('\nMETRIC AVAILABILITY\n'+availability.to_string(index=False),flush=True)
    print('\nTRACKING STATUS\n'+routes.measurement_status.value_counts().to_string(),flush=True)
    print('\nCUT STATUS\n'+routes.cut_measurement_status.value_counts().to_string(),flush=True)


if __name__=='__main__':
    main()

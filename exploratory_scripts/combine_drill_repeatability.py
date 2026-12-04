"""Inventory Combine repeats; screen fixed speed measures within position groups.

Primary generic screen: three-sample-smoothed recording maximum speed.
Prespecified WR course checks: 40 x=20->40 yards, gauntlet y=10<->40 yards.
No NFL outcomes or transfer associations are used.
"""

import argparse
import hashlib
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from wr_breaking_route_metrics import SOURCE, YD_TO_M, smooth_speed
from wr_go_speed_benchmark import icc_absolute

ROOT = Path(__file__).resolve().parents[1]
DATA, FIGURES = ROOT / 'data', ROOT / 'figures'
PREFIX = 'combine_drill_repeatability'
SEED = 20261203
# Known WR speed-out alias was already established in the repository. Other
# superficially similar names remain separate until task compatibility is reviewed.
ALIASES = {'SPEED_OUT_LEFT': 'SPEED_OUT_ROUTE_LEFT'}


def crossing(t, coordinate, gate):
    if coordinate[0] > gate + 1e-9:
        return np.nan
    hits = np.flatnonzero((coordinate[:-1] <= gate) & (coordinate[1:] >= gate)
                           & (coordinate[1:] > coordinate[:-1]))
    if not len(hits):
        return np.nan
    i = hits[0]
    return float(t[i] + (t[i + 1] - t[i]) * (gate - coordinate[i]) / (coordinate[i + 1] - coordinate[i]))


def course_measure(t, xy_yards, drill):
    result = dict(course_status='not_prespecified', central_course_speed_mps=np.nan,
                  course_start_s=np.nan, course_end_s=np.nan, course_direction=np.nan)
    if drill == 'FORTY_YARD_DASH':
        coordinate, start, end = xy_yards[:, 0], 20., 40.
        direction = 1
    elif drill == 'GAUNTLET_DRILL':
        direction = 1 if xy_yards[-1, 1] >= xy_yards[0, 1] else -1
        coordinate = direction * xy_yards[:, 1]
        start, end = (10., 40.) if direction == 1 else (-40., -10.)
    else:
        return result
    a, b = crossing(t, coordinate, start), crossing(t, coordinate, end)
    result.update(course_direction=direction, course_start_s=a, course_end_s=b)
    if not np.isfinite([a, b]).all() or b <= a:
        result['course_status'] = 'missing_or_invalid_gate_bracket'
        return result
    internal = (t >= a - 1e-9) & (t <= b + 1e-9)
    if np.any(np.diff(coordinate[internal]) < -.5):
        result['course_status'] = 'large_reverse_step_in_segment'
        return result
    result.update(course_status='observed', central_course_speed_mps=(end - start) * YD_TO_M / (b - a))
    return result


def extract():
    tracks = pd.read_csv(SOURCE / 'combine_tracking.csv')
    roster = pd.read_csv(SOURCE / 'combine_results.csv', usecols=['nfl_id','draft_year','combine_position'])
    names = pd.read_csv(SOURCE / 'players.csv', usecols=['nfl_id','display_name'])
    tracks = tracks.loc[tracks.entity_type.eq('PLAYER')].merge(
        roster.rename(columns={'draft_year':'roster_year'}), on='nfl_id', validate='many_to_one')
    if not tracks.draft_year.eq(tracks.roster_year).all():
        raise ValueError('Draft-year mismatch')
    rows, review_traces = [], {}
    keys = ['combine_position','drill_name','nfl_id','draft_year','event_id','attempt']
    for key, g in tracks.groupby(keys, sort=True):
        position, raw_drill, player, year, event, attempt = key
        drill = ALIASES.get(raw_drill, raw_drill) if position == 'WR' else raw_drill
        row = dict(combine_position=position, drill_name=drill, raw_drill_name=raw_drill,
                   nfl_id=player, draft_year=year, event_id=event, attempt=attempt)
        g = g.sort_values('time')
        timestamps = pd.to_datetime(g.time, format='ISO8601', errors='coerce')
        values = g[['x','y','s']].to_numpy(float)
        t = (timestamps - timestamps.iloc[0]).dt.total_seconds().to_numpy()
        row.update(recording_start=str(timestamps.iloc[0]), frames=len(g), status='observed',
                   maximum_speed_mps=np.nan, central_course_speed_mps=np.nan,
                   course_status='not_prespecified')
        if len(g) < 5 or not np.isfinite(np.c_[t, values]).all() or (values[:, 2] < 0).any():
            row['status'] = 'invalid_values_or_too_few_frames'
        elif not np.allclose(np.diff(t), .1, rtol=0, atol=1e-6):
            row['status'] = 'irregular_or_duplicate_time'
        else:
            xy, speed = values[:, :2], smooth_speed(values[:, 2] * YD_TO_M)
            row['trajectory_hash'] = hashlib.sha256(np.asarray(np.c_[t,values],dtype='<f8').tobytes()).hexdigest()
            net = xy[-1] - xy[0]
            heading = np.degrees(np.arctan2(net[1], net[0]))
            row.update(maximum_speed_mps=float(speed.max()), peak_at_edge=bool(np.argmax(speed) in [0,len(speed)-1]),
                       duration_s=float(t[-1]), x_start=xy[0,0], y_start=xy[0,1],
                       x_end=xy[-1,0], y_end=xy[-1,1], net_heading_deg=float(heading),
                       net_displacement_m=float(np.linalg.norm(net) * YD_TO_M),
                       start_speed_mps=float(speed[0]))
            if position == 'WR' and drill in ['FORTY_YARD_DASH', 'GAUNTLET_DRILL']:
                row.update(course_measure(t, xy, drill))
                review_traces[(drill, player, str(event), attempt)] = np.column_stack([t, xy * YD_TO_M, speed])
        rows.append(row)
    attempts = pd.DataFrame(rows).merge(names, on='nfl_id', validate='many_to_one')
    attempts.to_csv(DATA / f'{PREFIX}_attempts.csv', index=False)
    make_wr_review(attempts, review_traces)
    return attempts


def inventory(attempts):
    rows = []
    for (position, drill), g in attempts.groupby(['combine_position','drill_name']):
        raw = g.groupby('nfl_id').size()
        valid = g.loc[g.status.eq('observed')].groupby('nfl_id').size()
        rows.append(dict(position=position, drill=drill, recordings=len(g), players=len(raw),
            repeat_players=int(raw.ge(2).sum()), valid_recordings=int(valid.sum()),
            valid_repeat_players=int(valid.ge(2).sum()), years=','.join(map(str,sorted(g.draft_year.unique()))),
            raw_aliases=','.join(sorted(g.raw_drill_name.unique()))))
    return pd.DataFrame(rows)


def icc_batch(a, b):
    """ICC(A,1) across paired rows, including negative finite sample estimates."""
    a, b = np.atleast_2d(a), np.atleast_2d(b)
    n = a.shape[1]
    mean_a, mean_b = a.mean(axis=1), b.mean(axis=1)
    row = (a + b) / 2
    ms_row = 2 * np.var(row, axis=1, ddof=1)
    ms_col = n * (mean_a - mean_b) ** 2 / 2
    ms_error = np.var(a - b, axis=1, ddof=1) / 2
    denominator = ms_row + ms_error + 2 * (ms_col - ms_error) / n
    return np.divide(ms_row - ms_error, denominator, out=np.full(len(denominator),np.nan), where=denominator!=0)


def centered_by_year(a, b, year):
    a, b = a.copy(), b.copy()
    for y in np.unique(year):
        use = year == y
        mean = np.r_[a[use], b[use]].mean()
        a[use] -= mean
        b[use] -= mean
    return a, b


def paired_statistics(pairs, bootstrap):
    a, b, years = pairs.a.to_numpy(), pairs.b.to_numpy(), pairs.draft_year.to_numpy()
    rng = np.random.default_rng(SEED)
    # Sample paired receivers within class; preserve class sample counts.
    sampled = np.column_stack([rng.choice(ix, size=(bootstrap,len(ix)),replace=True)
                               for y in sorted(np.unique(years))
                               for ix in [np.flatnonzero(years==y)]])
    boot = icc_batch(a[sampled], b[sampled])
    ac, bc = centered_by_year(a, b, years)
    centered_boot = []
    for ix in sampled:
        aa, bb = centered_by_year(a[ix],b[ix],years[ix])
        centered_boot.append(icc_absolute(aa,bb))
    loo = [icc_absolute(np.delete(a,i), np.delete(b,i)) for i in range(len(a))]
    return dict(pairs=len(pairs), icc=icc_absolute(a,b),
        low=np.nanquantile(boot,.025),high=np.nanquantile(boot,.975),
        within_year_icc=icc_absolute(ac,bc),
        within_year_low=np.nanquantile(centered_boot,.025),within_year_high=np.nanquantile(centered_boot,.975),
        rho=spearmanr(a,b).statistic, median_absolute_difference=np.median(abs(a-b)),
        mean_second_minus_first=np.mean(b-a), leave_one_out_low=min(loo),leave_one_out_high=max(loo),
        same_direction_pairs=int(pairs.direction_difference_deg.le(30).sum()),
        opposite_direction_pairs=int(pairs.direction_difference_deg.ge(150).sum()),
        other_direction_pairs=int(pairs.direction_difference_deg.between(30,150,inclusive='neither').sum()),
        identical_trace_pairs=int(pairs.identical_trace.sum()),
        classes=','.join(map(str,sorted(np.unique(years)))))


def pair_table(attempts, metric, wr_only=False):
    pairs = []
    valid = attempts.loc[attempts.status.eq('observed')].dropna(subset=[metric])
    if wr_only:
        valid = valid.loc[valid.combine_position.eq('WR') & valid.course_status.eq('observed')]
    for (position, drill, player), p in valid.groupby(['combine_position','drill_name','nfl_id']):
        p = p.sort_values(['recording_start','event_id','attempt'])
        if len(p) < 2:
            continue
        a, b = p.iloc[0],p.iloc[1]
        difference = abs((b.net_heading_deg-a.net_heading_deg+180)%360-180)
        pairs.append(dict(position=position,drill=drill,metric=metric,nfl_id=player,
            draft_year=a.draft_year,display_name=a.display_name,a=a[metric],b=b[metric],
            direction_difference_deg=difference,
            identical_trace=bool(a.trajectory_hash==b.trajectory_hash),
            x_start_a=a.x_start,x_start_b=b.x_start,y_start_a=a.y_start,y_start_b=b.y_start,
            event_a=a.event_id,event_b=b.event_id,attempt_a=a.attempt,attempt_b=b.attempt))
    return pd.DataFrame(pairs)


def run_screen(attempts, bootstrap):
    tables = [pair_table(attempts,'maximum_speed_mps'),pair_table(attempts,'central_course_speed_mps',True)]
    pairs = pd.concat(tables,ignore_index=True)
    rows, classes = [], []
    for (position,drill,metric),g in pairs.groupby(['position','drill','metric']):
        if len(g) < 20:
            continue
        result=dict(position=position,drill=drill,metric=metric,**paired_statistics(g,bootstrap))
        # A declared prioritization heuristic, not a universal reliability standard
        # or certification of a football trait. Phase review remains necessary.
        result['passes_screen'] = (result['pairs']>=30 and result['icc']>=.6 and result['low']>=.3
                                  and result['within_year_icc']>=.5 and result['leave_one_out_low']>=.5)
        class_estimates=[icc_absolute(p.a,p.b) for _,p in g.groupby('draft_year') if len(p)>=10]
        result['minimum_class_icc_n_ge10']=min(class_estimates) if class_estimates else np.nan
        result['class_stability_caution']=bool(any(value<.5 for value in class_estimates))
        rows.append(result)
        for year,p in g.groupby('draft_year'):
            classes.append(dict(position=position,drill=drill,metric=metric,draft_year=year,pairs=len(p),
                                icc=icc_absolute(p.a,p.b) if len(p)>=3 else np.nan))
    return pd.DataFrame(rows),pairs,pd.DataFrame(classes)


def make_wr_review(attempts, traces):
    selected=[]
    for drill in ['GAUNTLET_DRILL','FORTY_YARD_DASH']:
        p=attempts.loc[attempts.combine_position.eq('WR') & attempts.drill_name.eq(drill)
                       & attempts.course_status.eq('observed')]
        p=p.loc[p.groupby('nfl_id').nfl_id.transform('size').ge(2)]
        for year,g in p.groupby('draft_year'):
            player=sorted(g.nfl_id.unique())[len(g.nfl_id.unique())//2]
            selected.extend(g.loc[g.nfl_id.eq(player)].sort_values('recording_start').head(2).to_dict('records'))
    chosen=pd.DataFrame(selected)
    chosen.to_csv(DATA/f'{PREFIX}_review_examples.csv',index=False)
    fig,axes=plt.subplots(6,2,figsize=(12,15),layout='constrained')
    for i in range(0,len(chosen),2):
        ax,bx=axes[i//2]
        for color,(_,row) in zip(['#4c78a8','#e3a34c'],chosen.iloc[i:i+2].iterrows()):
            trace=traces[(row.drill_name,row.nfl_id,str(row.event_id),row.attempt)]
            t,xy,s=trace[:,0],trace[:,1:3],trace[:,3]
            shown = xy[:,[1,0]] if row.drill_name=='GAUNTLET_DRILL' else xy
            ax.plot(*shown.T,color=color,label=f'Rep {int(row.attempt)}')
            ax.plot(*shown[0],'o',color=color,ms=3)
            segment=(t>=row.course_start_s)&(t<=row.course_end_s)
            ax.plot(*shown[segment].T,color=color,lw=4)
            bx.plot(t,s,color=color)
            bx.axvspan(row.course_start_s,row.course_end_s,color=color,alpha=.12)
        ax.set_aspect('equal',adjustable='datalim')
        ax.set_title(f'{row.drill_name}: {row.display_name}, {row.draft_year}',fontsize=9)
        ax.legend(fontsize=7)
        bx.set(xlabel='Seconds from recording start',ylabel='Smoothed speed (m/s)')
    fig.suptitle('Fixed WR examples: bold path / shaded time marks central course segment',fontsize=13)
    fig.savefig(FIGURES/f'{PREFIX}_wr_examples.png',dpi=130)
    plt.close(fig)


def plot_results(summary):
    wr=summary.loc[summary.position.eq('WR')].sort_values(['drill','metric'])
    other=summary.loc[~summary.position.eq('WR') & summary.passes_screen
                      & ~summary.class_stability_caution].sort_values(['position','drill'])
    fig,axes=plt.subplots(1,2,figsize=(14,5.8),layout='constrained')
    for ax,data,title in [(axes[0],wr,'WR measurements with enough repeat pairs to screen'),
                          (axes[1],other,'Other groups: speed screen passes without class cautions')]:
        for i,r in enumerate(data.itertuples()):
            ax.plot([r.low,r.high],[i,i],color='#4c78a8',lw=2)
            ax.plot(r.icc,i,'o',color='#244d70')
        labels=[f'{r.position} {r.drill}\n{"central course" if r.metric=="central_course_speed_mps" else "maximum speed"}, n={r.pairs}'
                for r in data.itertuples()]
        ax.set(yticks=range(len(data)),yticklabels=labels,xlim=(-.1,1),
               xlabel='Absolute-agreement ICC; 95% within-class receiver bootstrap interval')
        ax.set_title(title,fontsize=11)
        ax.tick_params(axis='y',labelsize=8)
        ax.axvline(.6,color='gray',ls='--')
        ax.invert_yaxis()
    fig.suptitle('Combine measurement repeatability screen; phase validity and NFL value remain separate',fontsize=13)
    fig.savefig(FIGURES/f'{PREFIX}.png',dpi=160)
    plt.close(fig)


def report(attempts, inv, summary, classes, bootstrap):
    wr=summary.loc[summary.position.eq('WR')]
    gauntlet=wr.loc[wr.drill.eq('GAUNTLET_DRILL') & wr.metric.eq('central_course_speed_mps')].iloc[0]
    forty=wr.loc[wr.drill.eq('FORTY_YARD_DASH') & wr.metric.eq('central_course_speed_mps')].iloc[0]
    lines=['COMBINE DRILL REPETITION INVENTORY AND MEASUREMENT SCREEN','',
        'A drill is not intrinsically reliable. Agreement belongs to a specified measurement,',
        'population and pair of repetitions. This is a screening audit, not NFL prediction.', '',
        'READOUT',
        'For WRs, GAUNTLET_DRILL and FORTY_YARD_DASH are the two clear priorities.',
        f'Gauntlet central-course speed: {gauntlet.pairs} pairs; ICC {gauntlet.icc:.3f}, 95% interval [{gauntlet.low:.3f}, {gauntlet.high:.3f}].',
        f'Within-class centered ICC {gauntlet.within_year_icc:.3f}; leave-one-out range {gauntlet.leave_one_out_low:.3f}-{gauntlet.leave_one_out_high:.3f}.',
        f'All {gauntlet.pairs} gauntlet pairs are opposite-direction/mirrored recordings.',
        f'40 central-course speed: {forty.pairs} pairs; ICC {forty.icc:.3f}, 95% interval [{forty.low:.3f}, {forty.high:.3f}].',
        'The gauntlet central crossing is the more distinctive next WR measurement candidate;',
        'the 40 provides a repeatable baseline/calibration measurement. Neither establishes',
        'added NFL value beyond conventional testing or a validated catching skill.',
        'Other WR drill labels have at most 17 repeat receivers after the known alias merge.',
        'TE gauntlet maximum speed and tracked-40 maximum speed within the other position',
        'groups also pass this initial screen. Generic DL pass-rush maximum speed passes the',
        'aggregate rule but has a low 2024 class ICC (~0.21); do not promote it as stable.',
        f'Exact duplicate trace pairs across the screened measurements: {int(summary.identical_trace_pairs.sum())}.', '',
        'TRACKING REVIEW OBSERVATIONS',
        'Six fixed WR receiver examples, two repetitions each, were inspected across the',
        'three classes and two drills. Gauntlet central y gates select the approximately',
        'straight crossing between the initial setup turn and terminal slowdown in these',
        'examples. Mirrored paths are evident. The measurement does not identify catches.',
        '40 paths cover the common x gates; Jacob Cowing has visibly different early speed',
        'profiles across reps, illustrating why recording-start clocks are not interchangeable',
        'with fixed course positions. No recording is excluded based on that discrepancy.',
        'These 12 paths are illustrative tracking review, not independent film validation.', '',
        'WR RESULTS',wr.round(4).to_string(index=False),'',
        'WR RECORDING INVENTORY',inv.loc[inv.position.eq('WR')].sort_values('valid_repeat_players',ascending=False).to_string(index=False),'',
        'ALL POSITION GROUPS: DECLARED SCREEN PASSES',
        summary.loc[summary.passes_screen].round(4).to_string(index=False),'',
        'ALL SCREENED MEASUREMENTS',summary.round(4).to_string(index=False),'',
        'WITHIN-CLASS POINT ESTIMATES',classes.round(4).to_string(index=False),'',
        'ALL RAW RECORDING COUNTS',inv.sort_values(['position','valid_repeat_players'],ascending=[True,False]).to_string(index=False),'',
        'METHODS AND LIMITS',
        'Player entities from supplied Combine tracking, joined to Combine-position roster.',
        'Within each position/drill, a recording is nfl_id/draft_year/event_id/attempt.',
        'Only known WR SPEED_OUT_LEFT alias is merged into SPEED_OUT_ROUTE_LEFT. Other',
        'similar labels, notably DB LINE/LINE_DRILL, remain distinct pending phase review.',
        'Finite x/y/nonnegative speed and regular 0.1 s timestamps; at least five samples.',
        'Generic prespecified metric: maximum centered three-sample mean speed, m/s.',
        'It describes a whole recording and is not an isolated football phase or capacity.',
        'Additional WR phase candidates fixed from coordinate inventory before reliability:',
        '40: progress speed over x=20->40 source yards; gauntlet: y=10->40 or 40->10 yards.',
        'Both use linearly interpolated gate times, full brackets, and no reverse step >0.5',
        'source yards inside the scored segment. Speed is course distance / segment time.',
        'These fixed course positions are not official timing gates; tag offsets and course',
        'geometry remain possible influences. Central gauntlet speed does not measure hands.',
        'First two valid chronological recordings per receiver; no best-attempt selection.',
        'Metrics are screened only at >=20 independent receiver pairs. Inventory includes all.',
        f'{bootstrap} paired receiver bootstraps within draft class; absolute-agreement ICC(A,1).',
        'Year-centered sensitivity subtracts each class paired grand mean from both attempts.',
        'Year-wise point estimates, leave-one-receiver-out range, paired differences and',
        'direction differences are exported. Same-direction <=30 degrees, opposite >=150.',
        'Exact trace fingerprints compare elapsed times, x/y and raw speed across recordings.',
        'Mirrored reps are cross-direction agreement, not same-side test-retest reliability.',
        'Working prioritization rule: >=30 pairs, ICC>=0.6, lower interval>=0.3, centered',
        'ICC>=0.5, leave-one-out minimum>=0.5. This is a declared triage rule, not a universal',
        'psychometric standard or independent confirmation of selected metrics. Screen passes',
        'are additionally flagged when a class with >=10 pairs has ICC<0.5; this is a',
        'heterogeneity warning, reported separately from the declared aggregate rule.',
        'across many drills require fresh measurement validation before a claim or ranking.',
        'No positions are pooled for ICC; between-position differences must not inflate it.',
        'Pairs are taken from the same Combine session; day-to-day stability is unmeasured.',
        'No NFL outcomes, cross-domain association or incremental predictive benefit tested.',
        'Twelve fixed WR tracking paths/speed curves (two reps in each class/drill) support',
        'course review, not independent film/ball-event validation. Generic metrics for other',
        'positions remain unreviewed and must not be promoted as position-specific skills.', '',
        'REPRODUCE',
        f'MPLCONFIGDIR=/tmp/wr-drill-mpl .venv/bin/python exploratory_scripts/{Path(__file__).name} --bootstrap {bootstrap}',
        'Use --reuse-extraction to avoid rereading tracks.']
    (FIGURES/f'{PREFIX}_summary.txt').write_text('\n'.join(lines)+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bootstrap',type=int,default=2000)
    parser.add_argument('--reuse-extraction',action='store_true')
    args=parser.parse_args()
    attempts=pd.read_csv(DATA/f'{PREFIX}_attempts.csv') if args.reuse_extraction else extract()
    inv=inventory(attempts)
    summary,pairs,classes=run_screen(attempts,args.bootstrap)
    for suffix,frame in [('inventory',inv),('summary',summary),('pairs',pairs),('classes',classes)]:
        frame.to_csv(DATA/f'{PREFIX}_{suffix}.csv',index=False)
    plot_results(summary)
    report(attempts,inv,summary,classes,args.bootstrap)
    print(summary.loc[summary.position.eq('WR')].round(4).to_string(index=False))
    print('\nOTHER SCREEN PASSES')
    print(summary.loc[summary.passes_screen & ~summary.position.eq('WR')].round(4).to_string(index=False))


if __name__=='__main__':
    main()

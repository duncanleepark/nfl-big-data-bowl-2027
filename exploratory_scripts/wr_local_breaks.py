"""Run local heading-change detection and create a stratified fresh review packet."""
from pathlib import Path

import numpy as np
import pandas as pd

from wr_breaking_route_metrics import (ROOT, KEY, scan_tracks, smooth_speed, YD_TO_M,
                                      average_window, threshold_periods, angle_delta)

OUT = ROOT / 'figures/wr_local_break_review'


def movements(t, xy, speed):
    # Compare consecutive centered directions. Invalid low-displacement headings
    # interrupt the run so stationary jitter cannot accumulate angle.
    displacement = xy[2:] - xy[:-2]
    heading = np.degrees(np.arctan2(displacement[:, 1], displacement[:, 0]))
    heading[np.linalg.norm(displacement, axis=1) < .08] = np.nan
    change = angle_delta(heading[:-1], heading[1:])
    sign = np.where(change >= 1.5, 1, np.where(change <= -1.5, -1, 0))
    breaks = []
    previous_end = 0.
    acceleration = np.gradient(speed, t)
    slowing = threshold_periods(t, acceleration, -1e-9, above=False)
    for indices in np.split(np.arange(len(sign)), np.flatnonzero(np.diff(sign)) + 1):
        if len(indices) < 2 or not sign[indices[0]]:
            continue
        angle = change[indices].sum()
        if abs(angle) < 20:
            continue
        first, last = indices[0], indices[-1]
        start, last_seen = t[first+1], t[last+2]
        # Two subsequent valid headings with little further turn in the same
        # direction support completion. A reversal also terminates a movement.
        following = change[last+1:last+3]
        complete = (len(following) == 2 and np.isfinite(following).all()
                    and np.all(following * sign[first] < 1.5))
        end = last_seen if complete else np.nan
        candidates = [(a,b) for a,b in slowing if a > t[0]+1e-8
                      and a >= max(previous_end, start-.8)-1e-8 and a <= start+1e-8
                      and b >= start-.2-1e-8 and b-a >= .2-1e-8
                      and np.interp(a,t,speed)-np.interp(min(b,last_seen),t,speed) >= .2]
        a,b = max(candidates, default=(np.nan,np.nan))
        entry = average_window(t,speed,a-.3,a) if np.isfinite(a) else np.nan
        exit_speed = average_window(t,speed,end,end+.3) if complete else np.nan
        duration = end-a
        retention = np.nan
        if entry > 0 and duration >= .2-1e-8:
            starts = np.r_[a,t[(t>a)&(t<end-.2)],end-.2]
            retention = 100 * min(average_window(t,speed,u,u+.2) for u in starts)/entry
        breaks.append(dict(movement=len(breaks)+1, heading_start_s=start,
            last_heading_change_s=last_seen, heading_end_s=end, signed_angle_deg=angle,
            exit_confirmed=complete, braking_start_s=a,
            slowing_end_s=b if b<t[-1]-1e-8 else np.nan, turn_duration_s=duration,
            entry_speed_mps=entry, exit_speed_mps=exit_speed, speed_retention_pct=retention))
        previous_end = last_seen
    return breaks


def main():
    routes = pd.read_csv(ROOT/'data/wr_breaking_route_metrics.csv',low_memory=False)
    rows, traces = [], {}
    for subset, tracks in scan_tracks(routes):
        for key,g in tracks.groupby(KEY):
            # Use the established validated snap/throw window and orientation.
            traces[key] = g.sort_values('time')[['time','x','y','s']]
        for r in subset.itertuples():
            key = tuple(getattr(r,k) for k in KEY)
            g = traces.pop(key,None)
            if pd.isna(r.maximum_velocity_mps):
                continue
            times = pd.to_datetime(g.time,format='ISO8601')
            start = pd.Timestamp(r.window_start)
            mask = times.between(start,pd.Timestamp(r.window_end))
            t = (times[mask]-start).dt.total_seconds().to_numpy()
            xy = g.loc[mask,['x','y']].to_numpy()*YD_TO_M
            xy = (xy-xy[0])*(1 if r.play_direction=='right' else -1)
            s = smooth_speed(g.loc[mask,'s'].to_numpy()*YD_TO_M)
            found = movements(t,xy,s)
            rows.extend(dict(zip(KEY,key))|event for event in found)
            traces[('plot',*key)] = (t,xy,s)
    events = pd.DataFrame(rows)
    events.to_csv(ROOT/'data/wr_local_break_events.csv', index=False)
    inventory = routes[KEY+['season','route_ran','display_name','home_team_abbr','visitor_team_abbr','quarter','game_clock','measurement_status','is_regular_nonnullified_wr_alignment']].copy()
    stats = events.groupby(KEY).agg(n_breaks=('movement','size'),n_brakes=('braking_start_s','count'),max_angle=('signed_angle_deg',lambda a:a.abs().max()))
    inventory = inventory.join(stats,on=KEY)
    valid = inventory.measurement_status.eq('automated_unreviewed')
    inventory.loc[valid,['n_breaks','n_brakes']] = inventory.loc[valid,['n_breaks','n_brakes']].fillna(0)
    inventory.to_csv(ROOT/'data/wr_local_break_routes.csv', index=False)
    review(inventory,events,traces)
    print(valid.sum(),inventory.n_breaks.gt(0).sum(),len(events),events.exit_confirmed.sum(),events.braking_start_s.count(),flush=True)


def review(inventory,events,traces):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    OUT.mkdir(exist_ok=True)
    prior = pd.read_csv(ROOT/'figures/wr_route_review/review_queue.csv')
    # Use 2023 only: all prior review packet plays and documented galleries
    # are from 2024/2025. Exclude previously reviewed receivers as well.
    pool = inventory.loc[inventory.season.eq(2023) & inventory.is_regular_nonnullified_wr_alignment
        & inventory.n_breaks.notna() & ~inventory.display_name.isin(prior.display_name)].copy()
    pool['stratum'] = np.select([pool.n_breaks.eq(0),pool.n_breaks.gt(1),pool.n_brakes.eq(0),
        pool.max_angle.lt(60)],['no candidate','multiple','no matched brake','shallow braked'],default='sharp braked')
    picked = pool.groupby('stratum').sample(n=4,random_state=4301).sample(frac=1,random_state=4302).reset_index(drop=True)
    picked['example'] = picked.index+1
    picked.to_csv(OUT/'key.csv',index=False)
    for page in range(4):
        for overlay in [False,True]:
            fig,axes=plt.subplots(5,2,figsize=(11,14),layout='constrained')
            for (_,r),(path,curve) in zip(picked.iloc[5*page:5*page+5].iterrows(),axes):
                key=tuple(r[k] for k in KEY)
                t,xy,s=traces[('plot',*key)]
                path.plot(*xy.T,'.-',ms=3);path.set_aspect('equal',adjustable='datalim')
                path.plot(*xy[-1],'kx');curve.plot(t,s);curve.set(xlabel='Seconds since snap',ylabel='Speed (m/s)')
                path.set_title(f'{r.example}. {r.display_name} | {r.route_ran} | {r.visitor_team_abbr} at {r.home_team_abbr} Q{r.quarter} {r.game_clock}')
                for j in range(0,len(t),5):
                    path.annotate(f'{t[j]:.1f}',xy[j],fontsize=7)
                if overlay:
                    for e in events.set_index(KEY).loc[[key]].itertuples() if r.n_breaks else []:
                        curve.axvspan(e.heading_start_s,e.last_heading_change_s,color='orange',alpha=.3)
                        if np.isfinite(e.braking_start_s):curve.axvline(e.braking_start_s,color='green',ls='--')
                        if e.exit_confirmed:curve.plot(e.heading_end_s,np.interp(e.heading_end_s,t,s),'ko',ms=4)
            fig.suptitle('Orange: direction change    Green: lead-in braking    Dot: confirmed exit' if overlay else 'Independent review | Path labels are seconds since snap')
            fig.savefig(OUT/f'{"scored" if overlay else "blind"}_{page+1}.png',dpi=85)
            plt.close(fig)


if __name__ == '__main__':
    main()

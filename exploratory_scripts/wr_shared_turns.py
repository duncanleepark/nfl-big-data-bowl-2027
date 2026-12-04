"""Shared local heading-phase pilot. No braking requirement; no outcome tuning.
Run from root. Review annotations are preserved; unreviewed rows cannot certify validity.
"""
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from wr_breaking_route_metrics import ROOT,SOURCE,KEY,YD_TO_M,smooth_speed,average_window,scan_tracks
from wr_local_breaks import movements
from wr_pivot_review import pivot_candidates

OUT=ROOT/'figures/wr_shared_turn_review'
DATA=ROOT/'data'

def measure(t,xy,s):
    """One row per local movement; identical rules in both environments."""
    rows=[]
    for e in movements(t,xy,s):
        a,b=e['heading_start_s'],e['heading_end_s']
        entry=average_window(t,s,a-.3,a)
        exit_speed=average_window(t,s,b,b+.3) if np.isfinite(b) else np.nan
        minimum=np.nan
        if np.isfinite(b) and b-a>=.2:
            starts=np.unique(np.r_[a,t[(t>a)&(t<b-.2)],b-.2])
            minimum=min(average_window(t,s,u,u+.2) for u in starts)
        rows.append(e|dict(entry_speed_mps=entry,exit_speed_mps=exit_speed,
            turn_duration_s=b-a,minimum_speed_mps=minimum,
            speed_retention_pct=100*minimum/entry if entry>0 else np.nan,
            complete=bool(np.isfinite([entry,exit_speed,minimum,b]).all()),
            definition='local_heading_v1_no_brake_required'))
    return rows

def main():
    OUT.mkdir(exist_ok=True)
    allrows=[];traces={};inventory=[]
    def add(domain,key,g,start=None,end=None,rotation=1,**meta):
        g=g.sort_values('time');times=pd.to_datetime(g.time,format='ISO8601')
        if start is not None:
            mask=times.between(pd.Timestamp(start),pd.Timestamp(end));g=g.loc[mask];times=times.loc[mask]
        if len(g)<5:return
        t=(times-times.iloc[0]).dt.total_seconds().to_numpy()
        xy=g[['x','y']].to_numpy()*YD_TO_M*rotation;xy-=xy[0]
        s=g.s.to_numpy()*YD_TO_M
        if not np.isfinite(np.c_[t,xy,s]).all() or not np.allclose(np.diff(t),.1,atol=1e-6):return
        s=smooth_speed(s);events=measure(t,xy,s)
        uid=domain+':'+':'.join(map(str,key))
        base=dict(uid=uid,domain=domain,
                  has_near_stop_redirection=any(pivot_candidates(t,xy,s)),**meta)
        inventory.append(base|dict(n_movements=len(events)))
        allrows.extend(base|e for e in events)
        traces[uid]=(t,xy,s,events)
    roster=pd.read_csv(SOURCE/'combine_results.csv');ids=set(roster.loc[roster.combine_position.eq('WR'),'nfl_id'])
    c=pd.read_csv(SOURCE/'combine_tracking.csv');c=c[c.nfl_id.isin(ids)&c.entity_type.eq('PLAYER')&c.drill_name.isin(['SPEED_OUT_LEFT','SPEED_OUT_ROUTE_LEFT'])]
    for key,g in c.groupby(['nfl_id','draft_year','event_id','attempt']):
        add('combine',key,g,nfl_id=key[0],draft_year=key[1],season=key[1],game_id=0,attempt=key[3])
    r=pd.read_csv(DATA/'wr_breaking_route_metrics.csv',low_memory=False)
    r=r[r.route_ran.eq('OUT')&r.is_regular_nonnullified_wr_alignment&r.maximum_velocity_mps.notna()]
    for subset,tracks in scan_tracks(r):
        groups=dict(tuple(tracks.groupby(KEY)))
        for row in subset.itertuples():
            key=tuple(getattr(row,k) for k in KEY)
            add('nfl',key,groups[key],row.window_start,row.window_end,1 if row.play_direction=='right' else -1,
                nfl_id=row.nfl_id,draft_year=row.draft_year,season=row.season,game_id=row.game_id,attempt=0)
    events=pd.DataFrame(allrows);inv=pd.DataFrame(inventory)
    events.to_csv(DATA/'wr_shared_turn_events.csv',index=False);inv.to_csv(DATA/'wr_shared_turn_inventory.csv',index=False)
    # Review sample fixed across reruns, includes missing/incomplete and multiple turns.
    queue=OUT/'review_queue.csv'
    if queue.exists(): picked=pd.read_csv(queue)
    else:
        inv['stratum']=np.where(inv.n_movements.eq(0),'none',np.where(inv.n_movements.gt(1),'multiple','single'))
        samples=[]
        for domain,n in [('combine',24),('nfl',40)]:
            pool=inv[inv.domain.eq(domain)].copy()
            # Balance year/stratum first, then fill from remaining routes.
            first=pool.groupby(['season','stratum'],group_keys=False).sample(n=1,random_state=20271201)
            rest=pool[~pool.uid.isin(first.uid)].sample(n=min(n-len(first),len(pool)-len(first)),random_state=20271202)
            samples.append(pd.concat([first,rest]))
        picked=pd.concat(samples).reset_index(drop=True)
        for field in ['review_status','manual_start_s','manual_end_s','manual_side','notes']:picked[field]=''
        picked.to_csv(queue,index=False)
    for page in range((len(picked)+3)//4):
        fig,axes=plt.subplots(4,2,figsize=(11,12),layout='constrained')
        for (idx,row),(ax,bx) in zip(picked.iloc[page*4:page*4+4].iterrows(),axes):
            t,xy,s,es=traces[row.uid];ax.plot(*xy.T,'.-',ms=2);ax.set_aspect('equal',adjustable='datalim')
            ax.set_title(f'{idx+1}: {row.domain}, player {row.nfl_id}, {row.season}',fontsize=10)
            for j in range(0,len(t),5):ax.annotate(f'{t[j]:.1f}',xy[j],fontsize=7)
            bx.plot(t,s);bx.set(xlabel='Seconds from window start',ylabel='Speed m/s')
            for e in es:
                bx.axvspan(e['heading_start_s'],e['last_heading_change_s'],alpha=.2,color='orange')
                if np.isfinite(e['heading_end_s']):bx.axvline(e['heading_end_s'],color='black',ls=':')
                if np.isfinite(e['braking_start_s']):bx.axvline(e['braking_start_s'],color='green',ls='--')
        fig.suptitle('Provisional detector: orange heading change; dotted exit; green braking')
        fig.savefig(OUT/f'page_{page+1:02d}.png',dpi=100);plt.close(fig)
    # Conservative single candidate: exactly one complete positive turn, 30–100 degrees.
    # A near-stop redirection indicates another phase or a different movement.
    # Exclude visually confirmed arcs where review labels are available.
    arcs = picked.loc[picked['arc_review'].eq('continuous_arc'), 'uid'] if 'arc_review' in picked else []
    corrections = picked.loc[picked['review_status'].eq('needs_correction'), 'uid']
    candidates=events[events.complete & events.signed_angle_deg.between(30,100)].copy()
    candidates=candidates[candidates.groupby('uid').uid.transform('size').eq(1)]
    excluded = candidates.has_near_stop_redirection | candidates.uid.isin(arcs) | candidates.uid.isin(corrections)
    print('Removed from completed-cut sample:', candidates.loc[excluded].groupby('domain').size().to_dict())
    candidates = candidates.loc[~excluded]
    candidates.to_csv(DATA/'wr_shared_turn_candidates.csv',index=False)
    summary=candidates.groupby('domain').agg(events=('uid','size'),players=('nfl_id','nunique'))
    print(summary.to_string())
    (OUT/'status.json').write_text(json.dumps(dict(definition='local_heading_v1_no_brake_required',
        review_rows=len(picked),review_complete=int(picked.review_status.eq('accepted').sum()),
        modeling_status='blocked_pending_phase_review_and_reliability',
        selection='one complete positive 30–100 degree candidate per recording; excludes near-stop redirections, reviewed arcs and corrections; provisional'),indent=2))
    print('Review packet saved:',OUT,flush=True)

if __name__=='__main__':main()

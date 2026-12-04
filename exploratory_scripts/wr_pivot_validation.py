"""Apply the unchanged pivot screen to OUT routes from previously unreviewed receivers."""

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from wr_pivot_review import DATA, KEY, REVIEW, ROOT, YD_TO_M, pivot_candidates, scan_tracks, smooth_speed

OUTPUT = ROOT / 'figures' / 'wr_pivot_validation'


def main():
    reviewed = pd.read_csv(REVIEW)
    routes = pd.read_csv(DATA / 'wr_breaking_route_metrics.csv', low_memory=False)
    selected = routes.loc[
        routes.route_ran.eq('OUT') & routes.is_regular_nonnullified_wr_alignment
        & routes.maximum_velocity_mps.notna() & ~routes.nfl_id.isin(reviewed.nfl_id)
    ].sort_values(KEY)
    records, traces = [], {}
    for subset, tracks in scan_tracks(selected):
        groups = dict(tuple(tracks.groupby(KEY)))
        for row in subset.itertuples():
            key = tuple(getattr(row, name) for name in KEY)
            track = groups[key].sort_values('time')
            times = pd.to_datetime(track.time, format='ISO8601')
            window = times.between(pd.Timestamp(row.window_start), pd.Timestamp(row.window_end))
            t = (times[window] - times[window].iloc[0]).dt.total_seconds().to_numpy()
            xy = track.loc[window, ['x', 'y']].to_numpy() * YD_TO_M
            xy = (xy - xy[0]) * (1 if row.play_direction == 'right' else -1)
            speed = smooth_speed(track.loc[window, 's'].to_numpy() * YD_TO_M)
            peaks = list(pivot_candidates(t, xy, speed))
            # Rank unflagged routes with an observable slowdown and recovery.
            troughs = [
                speed[i] for i in range(1, len(t) - 1)
                if speed[i-1] >= speed[i] < speed[i+1]
                and speed[:i].max() >= 1.5 and speed[i+1:].max() >= 1.5
            ]
            records.append(dict(zip(KEY, key)) | dict(
                season=row.season, pivot_count=len(peaks),
                trough_mps=min(troughs, default=np.nan),
                **(peaks[0] if peaks else {})))
            traces[key] = (t, xy, speed)
    result = pd.DataFrame(records)
    result.to_csv(DATA / 'wr_pivot_validation_routes.csv', index=False)
    flagged = result[result.pivot_count.gt(0)]
    unflagged = result[result.pivot_count.eq(0)]
    near = unflagged.dropna(subset=['trough_mps']).nsmallest(8, 'trough_mps')
    others = unflagged.drop(index=near.index)
    random = others.sample(n=min(8, len(others)), random_state=2712)
    sample = pd.concat([flagged, near, random]).sample(frac=1, random_state=512).reset_index(drop=True)
    sample.insert(0, 'example', sample.index + 1)
    OUTPUT.mkdir(exist_ok=True)
    sample.to_csv(DATA / 'wr_pivot_validation_sample.csv', index=False)
    for start in range(0, len(sample), 4):
        fig, axes = plt.subplots(4, 2, figsize=(10, 10), layout='constrained')
        for row, (path, curve) in zip(sample.iloc[start:start+4].itertuples(), axes):
            key = tuple(getattr(row, name) for name in KEY)
            t, xy, speed = traces[key]
            path.plot(*xy.T, '.-', ms=2)
            path.set_aspect('equal', adjustable='datalim')
            path.set_title(f'Example {row.example}')
            for i in range(0, len(t), 5):
                path.annotate(f'{t[i]:.1f}', xy[i], fontsize=8)
            curve.plot(t, speed)
            curve.set(xlabel='Seconds from snap', ylabel='Speed (m/s)')
        for ax in axes[len(sample.iloc[start:start+4]):].flat:
            ax.axis('off')
        fig.savefig(OUTPUT / f'page_{start//4+1:02d}.png', dpi=100)
        plt.close(fig)
    print(f'{len(result)} routes, {result.nfl_id.nunique()} receivers, '
          f'{len(flagged)} flagged routes, {flagged.nfl_id.nunique()} flagged receivers')
    print(f'Plot sample: {len(flagged)} flags, {len(near)} low troughs, {len(random)} random unflagged')


if __name__ == '__main__':
    main()

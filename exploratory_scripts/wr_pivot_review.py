"""Screen the fixed NFL review routes for large redirections around a speed trough."""

import numpy as np
import pandas as pd

from wr_breaking_route_metrics import KEY, ROOT, YD_TO_M, angle_delta, scan_tracks, smooth_speed

REVIEW = ROOT / 'figures' / 'wr_shared_turn_review' / 'review_queue.csv'
DATA = ROOT / 'data'


def pivot_candidates(t, xy, speed):
    """Compare travel directions on either side of a near-stop.

    Times identify the speed minimum and the direction sampling windows.
    They do not estimate the start or exit of the football movement.
    """
    for center in np.flatnonzero(
        (speed[1:-1] <= 0.75) & (speed[1:-1] <= speed[:-2]) &
        (speed[1:-1] < speed[2:])
    ) + 1:
        offset = t - t[center]
        before = np.flatnonzero((offset >= -0.6 - 1e-8) & (offset < 0) & (speed >= 1.5))
        after = np.flatnonzero((offset <= 0.6 + 1e-8) & (offset > 0) & (speed >= 1.5))
        if not len(before) or not len(after):
            continue
        left, right = before[-1], after[0]
        if left < 2 or right + 2 >= len(t):
            continue
        vectors = np.array([xy[left] - xy[left-2], xy[right+2] - xy[right]])
        if np.any(np.linalg.norm(vectors, axis=1) < 0.25):
            continue
        heading = np.degrees(np.arctan2(vectors[:, 1], vectors[:, 0]))
        angle = float(angle_delta(*heading))
        if abs(angle) >= 90:
            yield dict(pivot_s=t[center], min_speed_mps=speed[center],
                       signed_angle_deg=angle, side='left' if angle > 0 else 'right',
                       incoming_window_end_s=t[left], outgoing_window_start_s=t[right])


def main():
    queue = pd.read_csv(REVIEW)
    queue['example'] = queue.index + 1
    queue = queue.loc[queue.domain.eq('nfl')].copy()
    queue[KEY] = queue.uid.str.split(':', expand=True).iloc[:, 1:].astype(int).to_numpy()
    routes = pd.read_csv(DATA / 'wr_breaking_route_metrics.csv', low_memory=False)
    selected = routes.merge(queue[KEY + ['example']], on=KEY, validate='one_to_one')
    assert len(selected) == len(queue)
    rows = []
    for subset, tracks in scan_tracks(selected):
        groups = dict(tuple(tracks.groupby(KEY)))
        for row in subset.itertuples():
            key = tuple(getattr(row, name) for name in KEY)
            track = groups[key].sort_values('time')
            times = pd.to_datetime(track.time, format='ISO8601')
            window = times.between(pd.Timestamp(row.window_start), pd.Timestamp(row.window_end))
            t = (times[window] - times[window].iloc[0]).dt.total_seconds().to_numpy()
            xy = track.loc[window, ['x', 'y']].to_numpy() * YD_TO_M
            speed = smooth_speed(track.loc[window, 's'].to_numpy() * YD_TO_M)
            peaks = list(pivot_candidates(t, xy, speed))
            base = dict(example=row.example, **dict(zip(KEY, key)), pivot_count=len(peaks))
            rows.extend([base | peak for peak in peaks] or [base])
    result = pd.DataFrame(rows).sort_values('example')
    result.to_csv(DATA / 'wr_pivot_review.csv', index=False)
    print(result.loc[result.pivot_count.gt(0)].round(2).to_string(index=False))


if __name__ == '__main__':
    main()

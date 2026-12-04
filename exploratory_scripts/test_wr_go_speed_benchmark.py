"""Check event censoring, fixed windows, and benchmark measurement agreement."""

import unittest

import numpy as np
import pandas as pd

from wr_go_speed_benchmark import icc_absolute, predict, speed_features


class GoSpeedBenchmarkTests(unittest.TestCase):
    def track(self):
        t = np.arange(41) * .1
        return pd.DataFrame(dict(
            time=pd.Timestamp('2025-01-01') + pd.to_timedelta(t, unit='s'),
            x=t * 4, y=np.zeros(len(t)), s=np.full(len(t), 4.),
            event=['ball_snap'] + [''] * 29 + ['pass_forward'] + [''] * 10))

    def test_post_throw_speed_cannot_change_outcome(self):
        track = self.track()
        before, _ = speed_features(track, nfl=True)
        track.loc[31:, 's'] = 100
        after, _ = speed_features(track, nfl=True)
        self.assertEqual(before['maximum_velocity_mps'], after['maximum_velocity_mps'])
        self.assertEqual(after['duration_s'], 3.)

    def test_fixed_window_does_not_borrow_future_speed(self):
        track = self.track()
        before, _ = speed_features(track, nfl=True)
        track.loc[26:, 's'] = 20
        after, _ = speed_features(track, nfl=True)
        self.assertEqual(before['fixed_2_5s_maximum_velocity_mps'],
                         after['fixed_2_5s_maximum_velocity_mps'])
        self.assertGreater(after['maximum_velocity_mps'], before['maximum_velocity_mps'])

    def test_early_throw_leaves_fixed_outcome_missing(self):
        track = self.track()
        track.loc[30, 'event'] = ''
        track.loc[20, 'event'] = 'pass_forward'
        result, _ = speed_features(track, nfl=True)
        self.assertTrue(np.isnan(result['fixed_2_5s_maximum_velocity_mps']))
        self.assertTrue(np.isfinite(result['maximum_velocity_mps']))

    def test_missing_or_duplicate_events_are_excluded(self):
        track = self.track()
        track.loc[5, 'event'] = 'ball_snap'
        self.assertEqual(speed_features(track, nfl=True)[0]['status'],
                         'nonunique_or_missing_snap_throw')
        track.loc[track.event.eq('ball_snap'), 'event'] = ''
        self.assertEqual(speed_features(track, nfl=True)[0]['status'],
                         'nonunique_or_missing_snap_throw')

    def test_irregular_samples_are_excluded(self):
        result, _ = speed_features(self.track().drop(index=10), nfl=True)
        self.assertEqual(result['status'], 'irregular_or_duplicate_timestamps')

    def test_invalid_timestamp_is_excluded(self):
        track = self.track()
        track.loc[10, 'time'] = pd.NaT
        self.assertEqual(speed_features(track, nfl=True)[0]['status'], 'invalid_timestamps')

    def test_agreement_penalizes_a_systematic_offset(self):
        a = np.arange(10, dtype=float)
        self.assertAlmostEqual(icc_absolute(a, a), 1.)
        self.assertLess(icc_absolute(a, a + 10), .2)

    def test_predictions_do_not_depend_on_other_test_players(self):
        train = pd.DataFrame({'forty': [4.3, 4.4, 4.5, 4.6], 'speed': [8., 7., 6., 5.]})
        test = pd.DataFrame({'forty': [4.35, 4.55]})
        before = predict(train, test, ['forty'], 'speed')[0]
        test.loc[1, 'forty'] = 100
        after = predict(train, test, ['forty'], 'speed')[0]
        self.assertEqual(before, after)


if __name__ == '__main__':
    unittest.main()

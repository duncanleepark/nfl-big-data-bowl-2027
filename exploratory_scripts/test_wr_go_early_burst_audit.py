"""Check common clocks, censoring, smoothing support and signed speed gains."""

import unittest

import numpy as np
import pandas as pd

from wr_go_early_burst_audit import Definition, measure, prepare_track, YD_TO_M


class EarlyBurstTests(unittest.TestCase):
    def trace(self, last=3.):
        t = np.arange(round(last * 10) + 1) * .1
        speed = 2 * t
        return t, np.column_stack([t ** 2, np.zeros(len(t))]), speed

    def track(self):
        t, xy, speed = self.trace(4.)
        return pd.DataFrame(dict(time=pd.Timestamp('2025-01-01') + pd.to_timedelta(t, unit='s'),
            x=xy[:, 0] / YD_TO_M, y=xy[:, 1] / YD_TO_M, s=speed / YD_TO_M,
            event=['ball_snap'] + [''] * 24 + ['pass_forward'] + [''] * 15))

    def test_linear_acceleration_has_expected_movement_clock_and_gain(self):
        result = measure(self.trace(), Definition('primary'))
        self.assertEqual(result['status'], 'observed')
        self.assertAlmostEqual(result['onset_s'], .5)
        self.assertAlmostEqual(result['feature_start_s'], 1.)
        self.assertAlmostEqual(result['feature_end_s'], 2.)
        self.assertAlmostEqual(result['speed_gain_mps'], 2.)

    def test_early_throw_is_missing_not_low_performance(self):
        result = measure(self.trace(1.8), Definition('primary'))
        self.assertEqual(result['status'], 'insufficient_post_onset_window')
        self.assertTrue(np.isnan(result['speed_gain_mps']))

    def test_full_endpoint_smoothing_support_is_required(self):
        result = measure(self.trace(2.), Definition('primary'))
        self.assertEqual(result['status'], 'insufficient_smoothing_support')
        raw = measure(self.trace(2.), Definition('raw', smooth=1))
        self.assertEqual(raw['status'], 'observed')

    def test_already_moving_cannot_be_replaced_by_later_restart(self):
        t, xy, speed = self.trace()
        speed[:4] = 2.
        speed[4:7] = 0.
        result = measure((t, xy, speed), Definition('primary'))
        self.assertEqual(result['status'], 'left_censored_already_moving')
        self.assertTrue(np.isnan(result['speed_gain_mps']))

    def test_negative_gain_remains_observed(self):
        t, xy, _ = self.trace()
        speed = np.interp(t, [0, 1, 2, 3], [0, 3, 1, 1])
        result = measure((t, xy, speed), Definition('primary'))
        self.assertEqual(result['status'], 'observed')
        self.assertLess(result['speed_gain_mps'], 0)

    def test_post_throw_values_cannot_change_measurement(self):
        track = self.track()
        _, trace, _ = prepare_track(track, True)
        before = measure(trace, Definition('primary'))
        track.loc[26:, ['s', 'x', 'y']] = 10000
        _, trace, _ = prepare_track(track, True)
        after = measure(trace, Definition('primary'))
        self.assertEqual(before, after)

    def test_units_and_recording_clock_match_between_domains(self):
        track = self.track().iloc[:26]
        status_c, trace_c, _ = prepare_track(track, False)
        status_n, trace_n, _ = prepare_track(track, True)
        self.assertEqual(status_c, 'valid')
        self.assertEqual(status_n, 'valid')
        c, n = measure(trace_c, Definition('primary')), measure(trace_n, Definition('primary'))
        self.assertEqual(c, n)
        self.assertAlmostEqual(c['speed_gain_mps'], 2.)

    def test_irregular_tracking_is_rejected(self):
        status, trace, _ = prepare_track(self.track().drop(index=10), True)
        self.assertEqual(status, 'irregular_or_duplicate_timestamps')
        self.assertIsNone(trace)


if __name__ == '__main__':
    unittest.main()

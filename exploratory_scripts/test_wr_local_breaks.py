import unittest

import numpy as np

from wr_local_breaks import movements


def route(headings, speeds):
    t = np.arange(len(speeds)) / 10
    theta = np.radians(headings)
    xy = np.cumsum(.1 * speeds[:, None] * np.column_stack((np.cos(theta), np.sin(theta))), axis=0)
    return movements(t, xy, speeds)


class LocalBreakTests(unittest.TestCase):
    def test_opposing_movements_and_missing_brake(self):
        headings = np.r_[np.zeros(12), np.linspace(0,70,7), np.full(8,70), np.linspace(70,0,7),np.zeros(10)]
        result = route(headings,np.full(len(headings),5.))
        self.assertEqual(len(result),2)
        self.assertGreater(result[0]['signed_angle_deg'],0)
        self.assertLess(result[1]['signed_angle_deg'],0)
        self.assertTrue(all(e['exit_confirmed'] and np.isnan(e['braking_start_s']) for e in result))

    def test_larger_late_brake_cannot_replace_lead_in(self):
        headings=np.r_[np.zeros(15),np.linspace(0,90,8),np.full(20,90)]
        t=np.arange(len(headings))/10
        speeds=6-np.clip((t-1.1)*2,0,1)+np.clip((t-1.7)*2,0,1)-np.clip((t-2.4)*5,0,4)
        result=route(headings,speeds)
        self.assertEqual(len(result),1)
        self.assertLess(result[0]['braking_start_s'],1.5)
        self.assertTrue(np.isfinite(result[0]['turn_duration_s']))

    def test_throw_during_turn_preserves_partial_detection(self):
        headings=np.r_[np.zeros(12),np.linspace(0,65,8)]
        event=route(headings,np.full(len(headings),5.))[0]
        self.assertFalse(event['exit_confirmed'])
        self.assertTrue(np.isnan(event['exit_speed_mps']))

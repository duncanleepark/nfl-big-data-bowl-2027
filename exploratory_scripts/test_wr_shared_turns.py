import unittest
import numpy as np
from wr_shared_turns import measure

class SharedTurnsTests(unittest.TestCase):
    def track(self,accelerating=False,truncated=False):
        h=np.r_[np.zeros(15),np.linspace(0,70,8),np.full(15,70)]
        if truncated:h=h[:21]
        t=np.arange(len(h))*.1;s=4+.4*t if accelerating else np.full(len(t),5.)
        xy=np.cumsum(.1*s[:,None]*np.c_[np.cos(np.radians(h)),np.sin(np.radians(h))],axis=0)
        return t,xy,s
    def test_constant_speed_turn_needs_no_brake(self):
        e=measure(*self.track())[0]
        self.assertTrue(e['complete']);self.assertAlmostEqual(e['speed_retention_pct'],100)
        self.assertTrue(np.isnan(e['braking_start_s']))
    def test_accelerating_turn_is_retained(self):
        e=measure(*self.track(True))[0]
        self.assertTrue(e['complete']);self.assertGreater(e['speed_retention_pct'],100)
    def test_truncation_is_not_completed(self):
        e=measure(*self.track(truncated=True))[0]
        self.assertFalse(e['complete']);self.assertTrue(np.isnan(e['turn_duration_s']))
    def test_rotation_preserves_measurement(self):
        t,xy,s=self.track();a=measure(t,xy,s)[0];b=measure(t,-xy,s)[0]
        self.assertAlmostEqual(a['signed_angle_deg'],b['signed_angle_deg'])
        self.assertAlmostEqual(a['turn_duration_s'],b['turn_duration_s'])

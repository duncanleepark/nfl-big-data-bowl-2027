"""Heading-change, outward-direction, and timing checks on known geometry."""
import unittest
import numpy as np
import pandas as pd

from wr_out_heading_classification import classify_heading, signed_angle_change
from wr_out_side_matching import FIELD_WIDTH


def route(entry_deg=0,exit_deg=90,direction='right',snap_y=38,throw_at=35):
    t=np.arange(46)/10
    entry=np.array([np.cos(np.radians(entry_deg)),np.sin(np.radians(entry_deg))])
    exit=np.array([np.cos(np.radians(exit_deg)),np.sin(np.radians(exit_deg))])
    p=5*np.minimum(t,1.2)[:,None]*entry+5*np.maximum(t-1.2,0)[:,None]*exit
    x,y=30+p[:,0],snap_y+p[:,1]
    if direction=='left':
        x,y=120-x,FIELD_WIDTH-y
    g=pd.DataFrame(dict(time=pd.date_range('2023-10-01',periods=len(t),freq='100ms').astype(str),
                        x=x,y=y,event=''))
    g.loc[0,'event']='ball_snap'
    g.loc[throw_at,'event']='pass_forward'
    return g


class HeadingTests(unittest.TestCase):
    def test_vertical_exit_and_rotation_preserve_left_side(self):
        for direction in ['left','right']:
            r=classify_heading(route(direction=direction),direction)
            self.assertTrue(r['heading_is_out_candidate'])
            self.assertEqual(r['heading_turn_side'],'left')
            self.assertAlmostEqual(r['heading_change_deg'],90)

    def test_right_out_on_right_half(self):
        for direction in ['left','right']:
            r=classify_heading(route(exit_deg=-90,snap_y=15,direction=direction),direction)
            self.assertTrue(r['heading_is_out_candidate'])
            self.assertEqual(r['heading_turn_side'],'right')

    def test_same_angle_inward_turn_is_not_out(self):
        r=classify_heading(route(exit_deg=-90,snap_y=38),'right')
        self.assertFalse(r['heading_is_out_candidate'])
        self.assertEqual(r['heading_status'],'turn_opposes_nearest_sideline_proxy')

    def test_threshold_changes_acceptance(self):
        g=route(exit_deg=70)
        self.assertTrue(classify_heading(g,'right',60)['heading_is_out_candidate'])
        self.assertFalse(classify_heading(g,'right',75)['heading_is_out_candidate'])

    def test_exact_angle_and_entry_boundaries_are_inclusive(self):
        r=classify_heading(route(entry_deg=30,exit_deg=90),'right',60)
        self.assertTrue(r['heading_is_out_candidate'])
        self.assertAlmostEqual(r['heading_change_deg'],60)

    def test_measures_change_from_entry_not_absolute_exit(self):
        g=route(entry_deg=25,exit_deg=75)
        self.assertTrue(classify_heading(g,'right',45)['heading_is_out_candidate'])
        self.assertFalse(classify_heading(g,'right',60)['heading_is_out_candidate'])

    def test_corner_and_comeback_fail_exit_geometry(self):
        for angle in [45,135]:
            self.assertFalse(classify_heading(route(exit_deg=angle),'right',30)['heading_is_out_candidate'])

    def test_straight_and_flat_routes_fail(self):
        for entry,exit in [(0,0),(90,90)]:
            self.assertFalse(classify_heading(route(entry,exit),'right',45)['heading_is_out_candidate'])

    def test_early_throw_does_not_use_later_turn(self):
        r=classify_heading(route(throw_at=10),'right')
        self.assertFalse(r['heading_is_out_candidate'])

    def test_near_centerline_outward_direction_is_uncertain(self):
        r=classify_heading(route(snap_y=FIELD_WIDTH/2),'right')
        self.assertEqual(r['heading_status'],'outward_side_uncertain_near_centerline')

    def test_missing_and_irregular_tracking_fail(self):
        g=route()
        g.loc[g.event.eq('ball_snap'),'event']=''
        self.assertFalse(classify_heading(g,'right')['heading_is_out_candidate'])
        self.assertEqual(classify_heading(route().drop(index=10),'right')['heading_status'],
                         'irregular_pre_throw_tracking')

    def test_angle_wraparound_uses_shortest_angle(self):
        def vec(deg):
            return np.array([np.cos(np.radians(deg)),np.sin(np.radians(deg))])
        self.assertAlmostEqual(signed_angle_change(vec(179),vec(-179)),2)

    def test_invalid_threshold_rejected(self):
        for threshold in [0,181,float('nan')]:
            with self.assertRaises(ValueError):
                classify_heading(route(),'right',threshold)


if __name__=='__main__':
    unittest.main()

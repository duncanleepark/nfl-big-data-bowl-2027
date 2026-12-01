"""Scientific direction and event-window regression checks; no source data needed."""
import unittest

import numpy as np
import pandas as pd

from wr_out_side_matching import FIELD_WIDTH, break_side, classify_route


def path(direction='right', cut='left', throw_index=30):
    t = np.arange(41)/10
    x = 30 + np.minimum(t*5,5)
    y = 35 + np.maximum(t-1,0)*5*(1 if cut=='left' else -1)
    if direction == 'left':
        x,y = 120-x,FIELD_WIDTH-y
    g = pd.DataFrame(dict(time=pd.date_range('2023-10-01',periods=len(t),freq='100ms').astype(str),
                          x=x,y=y,event=''))
    g.loc[0,'event']='ball_snap'
    g.loc[throw_index,'event']='pass_forward'
    return g


class DirectionTests(unittest.TestCase):
    def test_possession_rotation_preserves_anatomical_side(self):
        for cut in ['left','right']:
            for direction in ['left','right']:
                self.assertEqual(classify_route(path(direction,cut),direction)['break_side'],cut)

    def test_post_throw_movement_cannot_determine_side(self):
        r = classify_route(path(throw_index=8),'right')
        self.assertEqual(r['break_side'],'unresolved')
        self.assertEqual(r['break_status'],'no_sustained_lateral_break_before_throw')

    def test_missing_snap_and_throw_are_not_inferred(self):
        for event in ['ball_snap','pass_forward']:
            g=path()
            g.loc[g.event.eq(event),'event']=''
            self.assertEqual(classify_route(g,'right')['break_side'],'unresolved')

    def test_irregular_tracking_rejected(self):
        self.assertEqual(classify_route(path().drop(index=12),'right')['break_status'],
                         'short_or_irregular_snap_to_throw_tracking')

    def test_duplicate_timestamps_rejected(self):
        g=path()
        g.loc[12,'time']=g.loc[11,'time']
        self.assertEqual(classify_route(g,'right')['break_status'],'invalid_or_duplicate_timestamps')

    def test_pre_snap_motion_cannot_determine_side(self):
        g=path()
        g.loc[:0,'y']=1000
        g.loc[0,'event']=''
        g.loc[6,'event']='ball_snap'
        self.assertEqual(classify_route(g,'right')['break_side'],'left')

    def test_opposite_lateral_segments_are_ambiguous(self):
        t=np.arange(61)/10
        f=np.minimum(t*5,5)
        l=np.where(t<3,np.maximum(t-1,0)*5,10-(t-3)*5)
        self.assertEqual(break_side(t,f,l)['break_status'],'opposing_lateral_segments')

    def test_unknown_direction_rejected(self):
        self.assertEqual(classify_route(path(),'unknown')['break_status'],'unknown_play_direction')


if __name__=='__main__':
    unittest.main()

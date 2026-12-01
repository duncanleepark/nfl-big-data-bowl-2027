"""Checks of PDF formulas, timing boundaries, units, and mirrored paths."""
import unittest
import numpy as np
import pandas as pd

from wr_breaking_route_metrics import (YD_TO_M,threshold_periods,average_window,
    whole_route_metrics,turn_metrics,extract_route,add_high_velocity,angle_delta,
    braking_led_cut_onset,heading_turn_metrics,TURN_DEFINITION)


def track(direction='right',throw_at=45,already_moving=False):
    t=np.arange(51)/10
    f=np.minimum(t*5,10)
    l=np.maximum(t-2,0)*5
    x,y=30+f,38+l
    if direction=='left':
        x,y=120-x,160/3-y
    speed=np.full(len(t),5.)
    if not already_moving:
        speed[:8]=np.linspace(0,5,8)
    g=pd.DataFrame(dict(time=pd.date_range('2023-10-01',periods=len(t),freq='100ms').astype(str),
                        x=x,y=y,s=speed,event=''))
    g.loc[0,'event']='ball_snap'
    g.loc[throw_at,'event']='pass_forward'
    return g


class FormulaTests(unittest.TestCase):
    def test_elapsed_threshold_time_has_no_extra_frame(self):
        t=np.arange(4)/10
        p=threshold_periods(t,np.ones(4),.5)
        self.assertAlmostEqual(sum(b-a for a,b in p),.3)

    def test_interpolates_threshold_crossings(self):
        self.assertEqual(threshold_periods(np.array([0.,1.,2.]),np.array([0.,2.,0.]),1.),[(.5,1.5)])

    def test_short_period_duration_is_retained_even_if_not_an_effort(self):
        t=np.arange(5)/10
        s=4*t
        r,_,_=whole_route_metrics(t,s)
        self.assertAlmostEqual(r['acceleration_duration_s'],.4)
        self.assertEqual(r['acceleration_effort_count'],1)
        t=t[:4];r,_,_=whole_route_metrics(t,4*t)
        self.assertAlmostEqual(r['acceleration_duration_s'],.3)
        self.assertEqual(r['acceleration_effort_count'],0)

    def test_time_weighted_average_and_full_window_requirement(self):
        t=np.array([0.,.1,.2,.3,.4]);s=10*t
        self.assertAlmostEqual(average_window(t,s,.05,.35),2.)
        self.assertTrue(np.isnan(average_window(t,s,-.1,.2)))

    def test_first_second_formula_and_sustained_five(self):
        t=np.arange(41)/10;s=3*t
        r,_,onset=whole_route_metrics(t,s)
        self.assertAlmostEqual(onset,1/3)
        self.assertAlmostEqual(r['first_second_acceleration_mps2'],3.)
        self.assertAlmostEqual(r['time_to_5_mps_s'],4/3)

    def test_left_censored_onset_does_not_invent_start(self):
        t=np.arange(31)/10
        r,_,_=whole_route_metrics(t,np.full(len(t),6.))
        self.assertTrue(np.isnan(r['time_to_5_mps_s']))
        self.assertTrue(np.isnan(r['first_second_acceleration_mps2']))
        self.assertEqual(r['movement_onset_status'],'left_censored_already_moving_at_snap')

    def test_signed_deceleration_derived_from_speed(self):
        t=np.arange(21)/10;r,_,_=whole_route_metrics(t,10-4*t)
        self.assertAlmostEqual(r['deceleration_duration_s'],2)
        self.assertEqual(r['deceleration_effort_count'],1)

    def test_speed_units_and_offense_rotation(self):
        a,_=extract_route(track('right',already_moving=True),'right')
        b,_=extract_route(track('left',already_moving=True),'left')
        self.assertAlmostEqual(a['maximum_velocity_mps'],5*YD_TO_M)
        self.assertEqual(a['cut_side'],'left')
        self.assertEqual(b['cut_side'],'left')
        self.assertAlmostEqual(a['cut_angle_deg'],b['cut_angle_deg'])

    def test_missing_throw_and_irregular_times_are_flagged(self):
        g=track();g.loc[g.event.eq('pass_forward'),'event']=''
        r,_=extract_route(g,'right')
        self.assertEqual(r['measurement_status'],'missing_or_multiple_pass_forward_events')
        r,_=extract_route(track().drop(index=15),'right')
        self.assertEqual(r['measurement_status'],'short_or_irregular_snap_to_throw_tracking')

    def test_post_throw_values_cannot_change_metrics(self):
        g=track(throw_at=35);a,_=extract_route(g,'right')
        g.loc[36:,'s']=1000;g.loc[36:,'x']=1000
        b,_=extract_route(g,'right')
        self.assertEqual(a['maximum_velocity_mps'],b['maximum_velocity_mps'])
        self.assertEqual(a['cut_angle_deg'],b['cut_angle_deg'])

    def test_retention_uses_minimum_turn_speed_not_exit_speed(self):
        t=np.arange(61)/10
        xy=np.column_stack([np.minimum(t*3,6),np.maximum(t-2,0)*3])
        s=np.full(len(t),6.);s[(t>=1.9)&(t<=2.2)]=3.
        r=turn_metrics(t,xy,s,np.gradient(s,t),0.)
        self.assertEqual(r['cut_measurement_status'],'automated_cut_unreviewed')
        self.assertLess(r['speed_retention_pct'],100*r['exit_speed_mps']/r['entry_speed_mps'])
        if 'braking_speed_loss_mps' in r:
            self.assertAlmostEqual(r['average_braking_intensity_mps2']*r['braking_duration_s'],r['braking_speed_loss_mps'])

    def test_reference_gives_each_receiver_equal_weight(self):
        rows=[];traces={}
        for play,nfl,speed in [(1,1,4.),(2,1,4.),(3,1,4.),(4,2,8.)]:
            rows.append(dict(game_id=1,play_id=play,nfl_id=nfl,season=2023,route_ran='OUT',maximum_velocity_mps=speed))
            traces[(1,play,nfl)]=(np.array([0.,1.]),np.array([speed,speed]),None)
        frame,refs=add_high_velocity(pd.DataFrame(rows),traces)
        self.assertAlmostEqual(refs.high_velocity_reference_mps.iloc[0],7.)
        self.assertEqual(frame.high_velocity_effort_count.tolist(),[0.,0.,0.,1.])

    def test_angle_wraparound(self):
        self.assertAlmostEqual(float(angle_delta(179,-179)),2.)

    def test_braking_led_onset_includes_mild_slowing_before_braking_core(self):
        t=np.arange(6,dtype=float)
        s=np.array([1.,3.,2.,1.,2.,4.])
        r=braking_led_cut_onset(t,s,np.gradient(s,t),1.9,2.5)
        self.assertAlmostEqual(r['braking_led_turn_start_s'],4/3)
        self.assertAlmostEqual(r['slowing_end_s'],3.)
        self.assertLess(r['braking_led_turn_start_s'],1.9)

    def test_braking_led_onset_does_not_invent_slowing_for_accelerating_cut(self):
        t=np.arange(6,dtype=float);s=1.+t
        r=braking_led_cut_onset(t,s,np.gradient(s,t))
        self.assertTrue(np.isnan(r['braking_led_turn_start_s']))
        self.assertEqual(r['braking_onset_status'],'no_associated_braking_measurement')

    def test_braking_led_onset_excludes_preceding_constant_speed_plateau(self):
        t=np.arange(7,dtype=float);s=np.array([3.,3.,3.,2.,1.,2.,3.])
        r=braking_led_cut_onset(t,s,np.gradient(s,t),2.5,3.5)
        self.assertAlmostEqual(r['braking_led_turn_start_s'],1.)
        self.assertEqual(r['braking_onset_status'],'observed_braking_led_onset')

    def test_braking_led_onset_flags_left_and_right_censoring(self):
        t=np.arange(5,dtype=float)
        s=np.array([5.,4.,3.,4.,5.])
        r=braking_led_cut_onset(t,s,np.gradient(s,t),.5,1.5)
        self.assertTrue(np.isnan(r['braking_led_turn_start_s']))
        self.assertEqual(r['braking_onset_status'],'slowing_already_underway_at_window_start')
        s=np.array([1.,3.,2.,1.,0.])
        r=braking_led_cut_onset(t,s,np.gradient(s,t),2.,3.)
        self.assertTrue(np.isfinite(r['braking_led_turn_start_s']))
        self.assertTrue(np.isnan(r['slowing_end_s']))
        self.assertEqual(r['braking_onset_status'],'observed_onset_slowing_continues_at_throw')

    def test_primary_features_begin_at_braking_and_preserve_directional_exit(self):
        t=np.arange(61)/10
        xy=np.column_stack([np.minimum(t*3,6),np.maximum(t-2,0)*3])
        s=np.where(t<1,2+4*t,np.where(t<2.3,6-2*(t-1),3.4+3*(t-2.3)))
        accel=np.gradient(s,t)
        old=heading_turn_metrics(t,xy,s,accel,0.)
        r=turn_metrics(t,xy,s,accel,0.)
        self.assertEqual(r['turn_definition'],TURN_DEFINITION)
        self.assertLess(r['turn_start_s'],r['heading_turn_start_s'])
        self.assertEqual(r['heading_turn_start_s'],old['turn_start_s'])
        self.assertEqual(r['turn_end_s'],old['turn_end_s'])
        self.assertAlmostEqual(r['turn_duration_s'],r['turn_end_s']-r['turn_start_s'])
        self.assertAlmostEqual(r['entry_speed_mps'],average_window(t,s,r['turn_start_s']-.3,r['turn_start_s']))
        self.assertEqual(r['heading_entry_speed_mps'],old['entry_speed_mps'])
        self.assertNotAlmostEqual(r['entry_speed_mps'],old['entry_speed_mps'])
        self.assertEqual(r['heading_speed_retention_pct'],old['speed_retention_pct'])
        self.assertNotAlmostEqual(r['speed_retention_pct'],old['speed_retention_pct'])
        for field in ['exit_speed_mps','cut_angle_deg','braking_duration_s',
                      'braking_speed_loss_mps','average_braking_intensity_mps2']:
            self.assertEqual(r[field],old[field])

    def test_no_braking_onset_does_not_fall_back_to_heading_start(self):
        t=np.arange(61)/10
        xy=np.column_stack([np.minimum(t*3,6),np.maximum(t-2,0)*3])
        r=turn_metrics(t,xy,np.full(len(t),6.),np.zeros(len(t)),0.)
        self.assertTrue(np.isfinite(r['heading_turn_start_s']))
        self.assertTrue(np.isfinite(r['turn_end_s']))
        self.assertTrue(np.isfinite(r['exit_speed_mps']))
        for field in ['turn_start_s','turn_duration_s','entry_speed_mps','speed_retention_pct']:
            self.assertTrue(np.isnan(r[field]))
        self.assertEqual(r['turn_phase_status'],'braking_onset_unavailable')

    def test_missing_pre_braking_speed_window_does_not_erase_turn_duration(self):
        t=np.arange(41)/10
        xy=np.column_stack([np.minimum(t*3,2.4),np.maximum(t-.8,0)*3])
        s=5-2*np.clip(t-.2,0,.8)+np.maximum(t-1,0)
        r=turn_metrics(t,xy,s,np.gradient(s,t),0.)
        self.assertTrue(np.isfinite(r['turn_duration_s']))
        self.assertTrue(np.isfinite(r['exit_speed_mps']))
        self.assertTrue(np.isnan(r['entry_speed_mps']))
        self.assertTrue(np.isnan(r['speed_retention_pct']))
        self.assertEqual(r['entry_speed_status'],'incomplete_pre_braking_speed_window')

    def test_invalid_track_still_exports_definition_and_availability_fields(self):
        r,_=extract_route(track().iloc[:0],'right')
        self.assertEqual(r['turn_definition'],TURN_DEFINITION)
        self.assertEqual(r['turn_phase_status'],'heading_phase_unavailable')
        self.assertTrue(np.isnan(r['heading_entry_speed_mps']))

    def test_clean_turn_has_single_turn_quality_flag(self):
        r,_=extract_route(track(already_moving=True),'right')
        self.assertEqual(r['cut_quality_flag'],'single_net_turn_candidate_unreviewed')

    def test_complex_return_path_is_not_called_a_single_turn(self):
        t=np.arange(81)/10
        # Three distinct legs: forward, left, forward, then right.
        x=np.minimum(t,2)*3+np.maximum(np.minimum(t-4,2),0)*3
        y=np.maximum(np.minimum(t-2,2),0)*3-np.maximum(t-6,0)*3
        r=turn_metrics(t,np.column_stack([x,y]),np.full(len(t),3.),np.zeros(len(t)),0.)
        self.assertEqual(r['cut_measurement_status'],'automated_cut_unreviewed')
        self.assertEqual(r['cut_quality_flag'],'complex_or_reversing_path')


if __name__=='__main__':
    unittest.main()

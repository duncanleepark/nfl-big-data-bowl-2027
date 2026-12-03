"""Independent ICC checks and fixed, mirrored course-gate behavior."""

import unittest

import numpy as np

from combine_drill_repeatability import course_measure, crossing, icc_batch, centered_by_year, YD_TO_M
from wr_go_speed_benchmark import icc_absolute


class CombineRepeatabilityTests(unittest.TestCase):
    def test_vectorized_icc_matches_scalar_reference(self):
        rng=np.random.default_rng(7)
        a=rng.normal(size=(50,40))
        b=.7*a+rng.normal(size=(50,40))*.5
        expected=[icc_absolute(x,y) for x,y in zip(a,b)]
        np.testing.assert_allclose(icc_batch(a,b),expected,atol=1e-12)

    def test_forty_uses_fixed_course_gates_and_converts_units(self):
        t=np.arange(51)*.1
        xy=np.column_stack([10+10*t,np.zeros(len(t))])
        result=course_measure(t,xy,'FORTY_YARD_DASH')
        self.assertEqual(result['course_status'],'observed')
        self.assertAlmostEqual(result['course_start_s'],1.)
        self.assertAlmostEqual(result['course_end_s'],3.)
        self.assertAlmostEqual(result['central_course_speed_mps'],10*YD_TO_M)

    def test_gauntlet_mirror_preserves_course_speed(self):
        t=np.arange(56)*.1
        forward=np.column_stack([np.zeros(len(t)),10*t])
        reverse=np.column_stack([np.zeros(len(t)),55-10*t])
        a=course_measure(t,forward,'GAUNTLET_DRILL')
        b=course_measure(t,reverse,'GAUNTLET_DRILL')
        self.assertEqual(a['course_direction'],1)
        self.assertEqual(b['course_direction'],-1)
        self.assertEqual(a['course_status'],'observed')
        self.assertEqual(b['course_status'],'observed')
        self.assertAlmostEqual(a['central_course_speed_mps'],b['central_course_speed_mps'])

    def test_missing_start_gate_is_not_reconstructed(self):
        t=np.arange(31)*.1
        xy=np.column_stack([25+10*t,np.zeros(len(t))])
        result=course_measure(t,xy,'FORTY_YARD_DASH')
        self.assertEqual(result['course_status'],'missing_or_invalid_gate_bracket')
        self.assertTrue(np.isnan(result['central_course_speed_mps']))

    def test_large_reverse_step_inside_segment_is_flagged(self):
        t=np.arange(51)*.1
        xy=np.column_stack([10+10*t,np.zeros(len(t))])
        xy[20,0]=27
        result=course_measure(t,xy,'FORTY_YARD_DASH')
        self.assertEqual(result['course_status'],'large_reverse_step_in_segment')

    def test_year_centering_removes_cohort_offsets_not_pair_bias(self):
        rng=np.random.default_rng(47)
        years=np.repeat([2023,2024],20)
        shift=np.repeat([-5.,5.],20)
        a=shift+rng.normal(0,.2,40)
        b=shift+rng.normal(0,.2,40)+.1
        ac,bc=centered_by_year(a,b,years)
        for year in np.unique(years):
            use=years==year
            self.assertAlmostEqual(np.r_[ac[use],bc[use]].mean(),0.)
        self.assertAlmostEqual((b-a).mean(),(bc-ac).mean())
        self.assertGreater(icc_absolute(a,b),icc_absolute(ac,bc)+.5)


if __name__=='__main__':
    unittest.main()

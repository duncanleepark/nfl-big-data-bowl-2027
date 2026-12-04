"""Held-out residual expectations and conditional repeatability checks."""

import unittest

import numpy as np
import pandas as pd

from wr_gauntlet_distinctive_signal import BASE, residualize, conditional_variance, predict_baseline
from wr_go_speed_benchmark import icc_absolute


def sample(extra_sd=.3,rep_sd=.1,n=90):
    rng=np.random.default_rng(953)
    forty=4.5+rng.normal(0,.15,n)
    height=72+rng.normal(0,2,n)
    weight=195+rng.normal(0,15,n)
    expected=7.5-3*(forty-4.5)+.01*(weight-195)-.02*(height-72)
    effect=rng.normal(0,extra_sd,n)
    a=expected+effect+rng.normal(0,rep_sd,n)
    b=expected+effect+rng.normal(0,rep_sd,n)
    return pd.DataFrame(dict(nfl_id=np.arange(n),draft_year=2023+np.arange(n)%3,
        forty=forty,combine_height=height,combine_weight=weight,a=a,b=b,gauntlet_mean_mps=(a+b)/2))


class GauntletDistinctiveTests(unittest.TestCase):
    def test_held_out_runs_cannot_change_their_expected_speed(self):
        frame=sample()
        before,_,_=residualize(frame,BASE)
        changed=frame.copy()
        use=changed.draft_year.eq(2024)
        changed.loc[use,['a','b','gauntlet_mean_mps']]+=2
        after,_,_=residualize(changed,BASE)
        np.testing.assert_allclose(before.loc[use,'expected_gauntlet_mps'],after.loc[use,'expected_gauntlet_mps'],atol=1e-12)
        np.testing.assert_allclose(after.loc[use,'residual_a_mps']-before.loc[use,'residual_a_mps'],2.)

    def test_residualization_preserves_each_rep_difference(self):
        frame=sample()
        result,_,_=residualize(frame,BASE)
        np.testing.assert_allclose(result.residual_b_mps-result.residual_a_mps,frame.b-frame.a,atol=1e-12)

    def test_test_distribution_does_not_affect_preprocessing(self):
        frame=sample()
        train=frame[frame.draft_year.ne(2025)]
        test=frame[frame.draft_year.eq(2025)].copy()
        a,_,_,_=predict_baseline(train,test,BASE,1.)
        test.loc[test.index[-1],'forty']=100
        b,_,_,_=predict_baseline(train,test,BASE,1.)
        self.assertAlmostEqual(a[0],b[0])

    def test_conditional_model_can_remove_a_pure_sprint_signal(self):
        frame=sample(extra_sd=0.,rep_sd=.05,n=120)
        fit=conditional_variance(frame,BASE)
        self.assertGreater(icc_absolute(frame.a,frame.b),.95)
        self.assertLess(fit['conditional_icc'],.15)

    def test_conditional_model_retains_independent_repeated_variation(self):
        frame=sample(extra_sd=.3,rep_sd=.1,n=120)
        fit=conditional_variance(frame,BASE)
        self.assertGreater(fit['conditional_icc'],.75)
        self.assertAlmostEqual(fit['conditional_player_sd_mps'],.3,delta=.08)

    def test_bootstrap_copies_are_distinct_reml_clusters(self):
        frame=sample()
        before=conditional_variance(frame,BASE)
        copied=frame.assign(nfl_id=1)
        after=conditional_variance(copied,BASE)
        self.assertEqual(before,after)


if __name__=='__main__':
    unittest.main()

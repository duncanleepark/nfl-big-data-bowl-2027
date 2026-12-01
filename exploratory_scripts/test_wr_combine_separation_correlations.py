"""Check receiver aggregation and inference against known statistical cases."""
import unittest
import numpy as np
import pandas as pd

from wr_combine_separation_correlations import (SCORES,rank_corr,paired_bootstrap,
    permutation_p,fdr_adjust,aggregate_players)


class CorrelationTests(unittest.TestCase):
    def test_tied_monotonic_ranks(self):
        self.assertAlmostEqual(rank_corr([1,1,2,3],[4,4,3,1]),-1)
        self.assertAlmostEqual(rank_corr([1,2,4,8],[1,4,16,64]),1)

    def test_constant_input_is_undefined(self):
        self.assertTrue(np.isnan(rank_corr([1,1,1],[1,2,3])))

    def test_bootstrap_resamples_pairs(self):
        x=np.arange(10.);y=2*x+5
        low,high,n=paired_bootstrap(x,y,np.random.default_rng(1),1000)
        self.assertAlmostEqual(low,1);self.assertAlmostEqual(high,1)
        self.assertEqual(n,1000)

    def test_permutation_matches_known_small_exact_probability(self):
        # A perfect ordering or its reversal are 2 out of 5! equally likely permutations.
        p=permutation_p(np.arange(5),np.arange(5),np.random.default_rng(7),19999)
        self.assertAlmostEqual(p,2/120,delta=.005)
        self.assertGreater(p,0)

    def test_fixed_family_bh(self):
        p=[.01,.04,.03]
        np.testing.assert_allclose(fdr_adjust(p),[.03,.04,.04])
        np.testing.assert_allclose(fdr_adjust(p,reserved=3),[.06,.08,.08])

    def test_player_median_uses_routes_not_independent_observations(self):
        combine=pd.DataFrame([dict(nfl_id=1,draft_year=2023,display_name='A',
                                   **{s:50. for s in SCORES})])
        rows=[]
        for i,(sep,kind,alignment) in enumerate([(1.,'REG','WR'),(2.,'REG','WR'),
                                                (100.,'PRE','WR'),(np.nan,'REG','WR'),(8.,'REG','RB')]):
            rows.append(dict(game_id=20230000+i,play_id=i,nfl_id=1,draft_year=2023,
                display_name='A',route_ran='IN',separation_at_pass_forward=sep,
                season_type=kind,play_nullified_by_penalty='N',lined_up_position=alignment,
                season=2023,target=False,cushion=3.))
        routes=pd.DataFrame(rows)
        all_players,_=aggregate_players(combine,routes,'all_available')
        self.assertEqual(len(all_players),1)
        self.assertEqual(all_players.n_selected_routes.iloc[0],5)
        self.assertEqual(all_players.n_separation_routes.iloc[0],4)
        self.assertEqual(all_players.median_nfl_separation.iloc[0],5.)
        regular,_=aggregate_players(combine,routes,'regular_nonnullified_wr_slot')
        self.assertEqual(regular.n_separation_routes.iloc[0],2)
        self.assertEqual(regular.median_nfl_separation.iloc[0],1.5)

    def test_duplicate_receiver_route_is_rejected(self):
        combine=pd.DataFrame([dict(nfl_id=1,draft_year=2023)])
        rows=pd.DataFrame([dict(game_id=1,play_id=1,nfl_id=1),dict(game_id=1,play_id=1,nfl_id=1)])
        with self.assertRaisesRegex(ValueError,'Duplicate NFL'):
            aggregate_players(combine,rows,'all_available')


if __name__=='__main__':
    unittest.main()

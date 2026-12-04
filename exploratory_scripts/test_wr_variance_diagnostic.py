"""Independent checks of the likelihood, nested covariance and bootstrap clusters."""

import unittest

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.linalg import cho_factor, cho_solve

from wr_variance_diagnostic import VarianceModel, resample_players


class VarianceDiagnosticTests(unittest.TestCase):
    def sample(self, seed=1234):
        rng = np.random.default_rng(seed)
        player = np.repeat(np.arange(45), 12)
        game = np.tile(np.repeat(np.arange(4), 3), 45)
        x = np.column_stack([np.ones(len(player)), rng.normal(size=len(player))])
        effect = rng.normal(0, .8, 45)
        game_effect = rng.normal(0, .5, (45, 4))
        y = 4 + 1.2 * x[:, 1] + effect[player] + game_effect[player, game]
        y += rng.normal(0, 1, len(player))
        return y, x, player, game

    def test_woodbury_likelihood_matches_dense_covariance(self):
        y, x, player, game = self.sample()
        y, x, player, game = [v[:60] for v in [y, x, player, game]]
        model = VarianceModel(y, x, player, game, nested_game=True)
        a, b = .4, .7
        same_player = player[:, None] == player[None, :]
        same_game = same_player & (game[:, None] == game[None, :])
        covariance = np.eye(len(y)) + a * same_game + b * same_player
        factor = cho_factor(covariance, lower=True)
        inverse = cho_solve(factor, np.eye(len(y)))
        z = (y - y.mean()) / y.std()
        xx = x.T @ inverse @ x
        beta = np.linalg.solve(xx, x.T @ inverse @ z)
        residual = z - x @ beta
        scale = residual @ inverse @ residual / (len(y) - x.shape[1])
        objective = (2 * np.log(np.diag(factor[0])).sum() + np.linalg.slogdet(xx)[1]
                     + (len(y) - x.shape[1]) * np.log(scale))
        self.assertAlmostEqual(model.evaluate(a, b), objective, places=9)

    def test_player_only_fit_matches_independent_statsmodels(self):
        y, x, player, game = self.sample()
        ours = VarianceModel(y, x, player, game).fit()
        oracle = sm.MixedLM(y, x, groups=player).fit(
            reml=True, method='bfgs', disp=False, gtol=1e-10, maxiter=1000)
        self.assertTrue(oracle.converged)
        self.assertAlmostEqual(ours['player_variance'], oracle.cov_re[0, 0], places=4)
        self.assertAlmostEqual(ours['residual_variance'], oracle.scale, places=4)
        np.testing.assert_allclose(ours['beta'], oracle.fe_params, atol=1e-5)

    def test_nested_fit_matches_independent_statsmodels(self):
        y, x, player, game = self.sample()
        ours = VarianceModel(y, x, player, game, nested_game=True).fit()
        frame = pd.DataFrame(dict(y=y, x=x[:, 1], player=player, game=game))
        oracle = sm.MixedLM.from_formula('y ~ x', groups='player', re_formula='1',
                    vc_formula={'game': '0 + C(game)'}, data=frame).fit(
                        reml=True, method='bfgs', disp=False)
        self.assertTrue(oracle.converged)
        self.assertAlmostEqual(ours['player_variance'], oracle.cov_re.iloc[0, 0], places=3)
        self.assertAlmostEqual(ours['game_variance'], oracle.vcomp[0], places=3)
        self.assertAlmostEqual(ours['residual_variance'], oracle.scale, places=3)

    def test_permuting_rows_preserves_variance_components(self):
        y, x, player, game = self.sample()
        order = np.random.default_rng(9).permutation(len(y))
        before = VarianceModel(y, x, player, game, True).fit()
        after = VarianceModel(y[order], x[order], player[order], game[order], True).fit()
        for component in ['player_variance', 'game_variance', 'residual_variance']:
            self.assertAlmostEqual(before[component], after[component], places=5)

    def test_zero_player_variance_is_an_allowed_boundary(self):
        player = np.repeat(np.arange(20), 4)
        y = np.tile([-1., 1., -1., 1.], 20)
        x = np.ones((len(y), 1))
        result = VarianceModel(y, x, player, np.arange(len(y))).fit()
        self.assertEqual(result['player_variance'], 0)
        self.assertEqual(result['conditional_player_icc'], 0)
        self.assertTrue(result['player_boundary'])

    def test_partition_sums_to_one(self):
        result = VarianceModel(*self.sample(), nested_game=True).fit()
        self.assertAlmostEqual(sum(result[f'{s}_share'] for s in
                                   ['context', 'player', 'game', 'residual']), 1.)

    def test_resampling_preserves_histories_and_separates_duplicate_draws(self):
        frame = pd.DataFrame(dict(nfl_id=np.repeat([10, 20, 30], [2, 3, 4]),
                                  draft_year=2023))
        for seed in range(20):
            ix, groups = resample_players(frame, np.random.default_rng(seed))
            self.assertEqual(len(np.unique(groups)), 3)
            for group in np.unique(groups):
                selected = frame.iloc[ix[groups == group]]
                self.assertEqual(selected.nfl_id.nunique(), 1)
                original = frame[frame.nfl_id.eq(selected.nfl_id.iloc[0])]
                self.assertEqual(selected.index.tolist(), original.index.tolist())


if __name__ == '__main__':
    unittest.main()

"""Leakage, covariance weighting and hierarchical-regression checks."""

import unittest

import numpy as np
import pandas as pd
from scipy.linalg import cho_factor, cho_solve
from scipy.optimize import minimize_scalar

from wr_go_pooled_analysis import (
    Scenario, Design, evaluate_scenario, fit_measurement_regression,
    player_measurements, receiver_summaries, fit_context,
)


def synthetic_frame():
    rng = np.random.default_rng(741)
    rows = []
    for player in range(30):
        year = 2023 + player // 10
        forty, height, weight, go = 4.5 + rng.normal(0, .1), 72 + rng.normal(), 195 + rng.normal(0, 12), 9.4 + rng.normal(0, .4)
        effect = rng.normal(0, .2)
        for game in range(3):
            game_effect = rng.normal(0, .15)
            for route in range(3):
                duration = rng.uniform(1.8, 4.5)
                start, cushion = rng.uniform(0, .7), rng.uniform(2, 9)
                man, slot, motion = rng.integers(0, 2, 3)
                speed = (7.4 - 1.2 * (forty - 4.5) + .25 * (go - 9.4)
                         + .35 * (duration - 3) + effect + game_effect + rng.normal(0, .35))
                rows.append(dict(nfl_id=player, cluster=player, draft_year=year, season=year,
                    game_id=year * 100 + game, play_id=player * 10 + route,
                    display_name=f'Player {player}', combine_reps=1, forty=forty,
                    combine_height=height, combine_weight=weight, combine_go_speed_mps=go,
                    duration_s=duration, duration_squared=duration ** 2, speed_at_start_mps=start,
                    cushion=cushion, is_man=float(man), is_slot=float(slot), motion=float(motion),
                    maximum_velocity_mps=speed))
    return pd.DataFrame(rows)


class PooledGoTests(unittest.TestCase):
    def test_held_out_nfl_outcomes_cannot_change_their_predictions(self):
        frame = synthetic_frame()
        scenario = Scenario('test', 'Test', 'maximum_velocity_mps', frame)
        _, before, _, _, _ = evaluate_scenario(scenario)
        changed = frame.copy()
        changed.loc[changed.draft_year.eq(2024), 'maximum_velocity_mps'] += 3
        _, after, _, _, _ = evaluate_scenario(scenario, changed)
        columns = ['mean_prediction', 'baseline_prediction', 'augmented_prediction']
        np.testing.assert_allclose(before.loc[before.draft_year.eq(2024), columns],
                                   after.loc[after.draft_year.eq(2024), columns], atol=1e-12)
        self.assertGreater((after.evaluation_target - before.evaluation_target).abs().max(), 1)

    def test_held_out_context_cannot_change_their_combine_predictions(self):
        frame = synthetic_frame()
        scenario = Scenario('test', 'Test', 'maximum_velocity_mps', frame)
        _, before, _, _, _ = evaluate_scenario(scenario)
        changed = frame.copy()
        changed.loc[changed.draft_year.eq(2025), 'duration_s'] += .5
        changed['duration_squared'] = changed.duration_s ** 2
        _, after, _, _, _ = evaluate_scenario(scenario, changed)
        for column in ['baseline_prediction', 'augmented_prediction']:
            np.testing.assert_allclose(before.loc[before.draft_year.eq(2025), column],
                                       after.loc[after.draft_year.eq(2025), column], atol=1e-12)

    def test_training_standardization_is_independent_of_test_distribution(self):
        train = pd.DataFrame({'x': [1., 2., 3.]})
        design = Design(train, ['x'])
        test = pd.DataFrame({'x': [1., 100.]})
        first = design.transform(test)[0].copy()
        test.loc[1, 'x'] = 1e6
        np.testing.assert_array_equal(first, design.transform(test)[0])

    def test_meta_regression_matches_independent_dense_reml(self):
        rng = np.random.default_rng(14)
        x = np.column_stack([np.ones(30), rng.normal(size=30)])
        variance = rng.uniform(.02, .2, 30)
        y = x @ [7., .2] + rng.normal(size=30) * np.sqrt(variance + .08)
        beta, tau = fit_measurement_regression(y, variance, x)

        def oracle(v):
            inverse = np.diag(1 / (variance + v))
            xx = x.T @ inverse @ x
            b = np.linalg.solve(xx, x.T @ inverse @ y)
            residual = y - x @ b
            return np.log(variance + v).sum() + np.linalg.slogdet(xx)[1] + residual @ inverse @ residual

        optimum = minimize_scalar(oracle, bounds=(0, 10), method='bounded', options={'xatol':1e-10})
        self.assertAlmostEqual(tau, optimum.x, places=6)
        inverse = np.diag(1 / (variance + optimum.x))
        expected = np.linalg.solve(x.T @ inverse @ x, x.T @ inverse @ y)
        np.testing.assert_allclose(beta, expected, atol=1e-7)

    def test_game_correlation_reduces_precision_of_same_game_repetitions(self):
        frame = synthetic_frame().query('nfl_id == 0').copy()
        values = np.full(len(frame), 7.)
        separate, _ = player_measurements(frame, values, .2, .8)
        together = frame.assign(game_id=1)
        same, _ = player_measurements(together, values, .2, .8)
        self.assertGreater(same.sampling_variance.iloc[0], separate.sampling_variance.iloc[0])
        self.assertAlmostEqual(separate.measurement.iloc[0], 7.)
        self.assertAlmostEqual(same.sampling_variance.iloc[0], .2 + .8 / len(frame))

    def test_receiver_summaries_are_invariant_to_row_order(self):
        frame = synthetic_frame()
        scenario = Scenario('test', 'Test', 'maximum_velocity_mps', frame)
        before, _, _ = receiver_summaries(scenario)
        permuted = Scenario('test', 'Test', scenario.target,
                            frame.sample(frac=1, random_state=42).reset_index(drop=True))
        after, _, _ = receiver_summaries(permuted)
        columns = ['pooled_speed_mps', 'pooled_se_mps', 'shrinkage_reliability']
        np.testing.assert_allclose(before.sort_values('nfl_id')[columns],
                                   after.sort_values('nfl_id')[columns], atol=1e-5)

    def test_receiver_estimates_and_uncertainty_match_dense_henderson_system(self):
        frame = synthetic_frame()
        scenario = Scenario('test', 'Test', 'maximum_velocity_mps', frame)
        players, _, variance = receiver_summaries(scenario)
        design, _, _, model = fit_context(frame, scenario.target, False)
        x = design.transform(frame)[:, model.columns]
        zp = np.eye(model.n_players)[model.player]
        zg = np.eye(len(model.count))[model.game]
        joint = np.column_stack([x, zp, zg])
        penalty = np.r_[np.zeros(x.shape[1]),
                        np.full(zp.shape[1], 1 / variance['player_variance']),
                        np.full(zg.shape[1], 1 / variance['game_variance'])]
        information = joint.T @ joint / variance['residual_variance'] + np.diag(penalty)
        factor = cho_factor(information, lower=True)
        covariance = cho_solve(factor, np.eye(len(penalty)))
        coefficients = cho_solve(factor, joint.T @ frame[scenario.target] / variance['residual_variance'])
        target = np.zeros((model.n_players, len(penalty)))
        target[:, np.flatnonzero(model.columns == 0)[0]] = 1
        target[:, x.shape[1]:x.shape[1] + model.n_players] = np.eye(model.n_players)
        expected = target @ coefficients
        expected_variance = np.einsum('ij,jk,ik->i', target, covariance, target)
        np.testing.assert_allclose(players.pooled_speed_mps, expected, atol=1e-7)
        np.testing.assert_allclose(players.pooled_se_mps ** 2, expected_variance, atol=1e-7)


if __name__ == '__main__':
    unittest.main()

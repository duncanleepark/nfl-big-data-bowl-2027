# Initial Combine score / NFL separation correlations

Combine input: `/Users/duncanpark/Downloads/wr_combined_route_metrics.csv`.
NFL input: `/Users/duncanpark/nfl-big-data-bowl-2027/data/wr_breaking_route_metrics.csv`. Source files and prior exports are unchanged.

## Design

Six score/separation tests only: burst, route speed, sustained speed, braking intensity, turning
quickness and speed through cut. The user confirmed higher scores are better and each score is
an average of route-drill percentiles. Scores are used as supplied, not reweighted or recomputed.
No NFL movement-transfer correlations or context-adjusted models are run in this stage.
Outcome: receiver median of all finite nonnegative separation_at_pass_forward values on the six
source labels IN, SLANT, ANGLE, POST, OUT, CORNER. Separation is retained in supplied units.
All available seasons, PRE/REG/POST, alignments, targets/non-targets are primary. No requirement
for derived NFL speed/cut availability is imposed. The 60-degree OUT rule is not an inclusion filter.
Join on nfl_id and draft_year; one observation per receiver, with equal receiver weight.
Route count is the count with observed separation, not all participation records.
Primary minimum = 10 observed-separation routes; sensitivity minimum = 20.
A further prespecified sensitivity keeps only REG, non-nullified, WR/SLOT_WR alignments.
Each scope/threshold reaggregates separation and recomputes coverage.
All six scores are observed for the actual eligible samples; the exported cohort policy requires
all six scores to preserve a common primary comparison set.

## Statistical methods

Two-sided Spearman rank correlations. Ties use average ranks.
5,000 paired receiver bootstrap samples, percentile 95% confidence intervals;
ranks are recomputed inside each bootstrap sample. NFL routes are not resampled as independent players.
99,999 independent random permutations of receiver outcomes, with the +1 Monte Carlo
correction for p-values. Root random seed = 20271120; each analysis has separate reproducible streams.
Benjamini-Hochberg corrections are exported across the six separation tests and across the originally
planned 12-test family. Because the six mechanical tests have not been run, the latter conservatively
assigns them p=1. It preserves the planned family size without inventing their results.
Sensitivities are descriptive robustness checks, not extra chances to select a significant result.
Leave-one-player-out correlation ranges diagnose influential receivers. Intervals are pointwise,
not simultaneous 95% bands. Permutations and bootstraps are across receivers without covariate adjustment.

## Coverage

104 matched players; 96 meet the primary threshold.
Primary routes contributing to receiver medians: 16,972.
Draft-year counts: {2023: 38, 2024: 30, 2025: 28}.
Unmatched Combine-only players: ['Lideatrick Griffin', 'Kaden Prather'].
Unmatched NFL-only players: ['Elijah Higgins'].

## Primary results

| Combine score | Receivers | Spearman rho | 95% CI | Permutation p | Adjusted p, six | Adjusted p, planned 12 |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Burst | 96 | +0.004 | [-0.187, +0.198] | 0.9716 | 0.9716 | 1.0000 |
| Route speed | 96 | -0.072 | [-0.270, +0.133] | 0.4868 | 0.5842 | 1.0000 |
| Sustained speed | 96 | -0.079 | [-0.272, +0.109] | 0.4440 | 0.5842 | 1.0000 |
| Braking intensity | 96 | +0.195 | [-0.015, +0.382] | 0.0558 | 0.1291 | 0.2583 |
| Turning quickness | 96 | +0.261 | [+0.069, +0.438] | 0.0104 | 0.0627 | 0.1254 |
| Speed through cut | 96 | -0.189 | [-0.375, +0.012] | 0.0646 | 0.1291 | 0.2583 |

0 of six primary tests have adjusted p<0.05 across the six separation tests;
0 pass the conservative originally planned 12-test correction.
The largest positive association is turning_quickness_score: rho=+0.261,
pointwise 95% CI [+0.069, +0.438], unadjusted p=0.01045,
six-test adjusted p=0.06270.
Statistical significance after correction and a pointwise interval excluding zero are different criteria.

## Sensitivity results

| Scope | Minimum routes | Score | Receivers | rho | 95% CI |
| --- | ---: | --- | ---: | ---: | --- |
| all_available | 20 | burst_score | 82 | +0.087 | [-0.130, +0.300] |
| all_available | 20 | route_speed_score | 82 | -0.012 | [-0.236, +0.217] |
| all_available | 20 | sustained_speed_score | 82 | -0.044 | [-0.248, +0.164] |
| all_available | 20 | braking_intensity_score | 82 | +0.163 | [-0.058, +0.375] |
| all_available | 20 | turning_quickness_score | 82 | +0.253 | [+0.049, +0.439] |
| all_available | 20 | speed_through_cut_score | 82 | -0.103 | [-0.309, +0.115] |
| regular_nonnullified_wr_slot | 10 | burst_score | 75 | +0.234 | [-0.002, +0.439] |
| regular_nonnullified_wr_slot | 10 | route_speed_score | 75 | -0.010 | [-0.250, +0.240] |
| regular_nonnullified_wr_slot | 10 | sustained_speed_score | 75 | -0.108 | [-0.329, +0.119] |
| regular_nonnullified_wr_slot | 10 | braking_intensity_score | 75 | +0.205 | [-0.041, +0.424] |
| regular_nonnullified_wr_slot | 10 | turning_quickness_score | 75 | +0.196 | [-0.024, +0.399] |
| regular_nonnullified_wr_slot | 10 | speed_through_cut_score | 75 | -0.102 | [-0.315, +0.122] |
| regular_nonnullified_wr_slot | 20 | burst_score | 68 | +0.259 | [+0.015, +0.477] |
| regular_nonnullified_wr_slot | 20 | route_speed_score | 68 | +0.077 | [-0.177, +0.321] |
| regular_nonnullified_wr_slot | 20 | sustained_speed_score | 68 | -0.090 | [-0.324, +0.152] |
| regular_nonnullified_wr_slot | 20 | braking_intensity_score | 68 | +0.166 | [-0.075, +0.400] |
| regular_nonnullified_wr_slot | 20 | turning_quickness_score | 68 | +0.191 | [-0.040, +0.401] |
| regular_nonnullified_wr_slot | 20 | speed_through_cut_score | 68 | -0.095 | [-0.323, +0.157] |

## Interpretation and limits

These are raw between-receiver associations, not causal effects or held-out prediction accuracy.
Route mix, cushion, coverage, alignment, team/QB, time to throw, draft class and unequal NFL exposure
can influence separation. Pooling several seasons gives earlier classes longer exposure.
Preseason and unusual alignments are included in the requested primary pool; compare the REG WR/slot sensitivity.
The supplied Combine scores are automated/unreviewed, and some cut scores rely on one drill/attempt;
their per-score counts and spread fields remain in the player export. Spreads are not treated as standard errors.
The prior hitch-route correlation reported in the screenshot is not tested here: HITCH is outside this pool.
NFL smoothing differences do not enter this stage because only the supplied separation outcome is used.
A confidence interval crossing zero does not establish absence of a relationship.
Any later adjustment/prediction stage must be reported separately rather than reinterpreting these raw tests.

## Outputs

- data/wr_combine_separation_results.csv: all 24 score/scope/threshold results, uncertainty, p-values and corrections.
- data/wr_combine_separation_players.csv: complete outer-join coverage audit, aggregated outcomes and score inputs.
- data/wr_combine_separation_primary_players.csv: one row for each primary included receiver.
- figures/wr_combine_separation_scatterplots.png: all six primary scatterplots, colored by draft year.
- figures/wr_combine_separation_correlations.png: 10-route versus 20-route interval comparison.

Methods references: [SciPy Spearman documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.spearmanr.html)
and [statsmodels multiple testing documentation](https://www.statsmodels.org/stable/generated/statsmodels.stats.multitest.multipletests.html).

```bash
.venv/bin/python old-research/exploratory_scripts/wr_combine_separation_correlations.py --combine-scores "/Users/duncanpark/Downloads/wr_combined_route_metrics.csv"
```

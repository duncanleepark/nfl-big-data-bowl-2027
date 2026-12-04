# Original versus revised WR movement measurements

Original: `data/wr_breaking_route_metrics_heading_v1.csv`.
Revised: `data/wr_breaking_route_metrics.csv`.

## Design

All 19,782 receiver-route keys are identical. Revised definition: `braking_led_onset_heading_exit_v2`.
Only turn start, entry speed, turn duration and speed retention change. All other original
values, including directional exit, cut angle, braking-core metrics, separation and context,
were checked against the archived export. Original heading_* audit fields match the archive.
Same-route changes use only routes measured by both definitions, separately for each feature.
A median paired change is the median of route-level differences, not the difference of medians.
Primary scope includes all supplied seasons, game types and alignments. A REG, non-nullified,
WR/slot sensitivity is exported separately. Missing values are never replaced by zero.

## Measurement changes on the same routes

| Feature | Paired routes | Original median | Revised median | Median paired change | Middle 50% of paired changes |
| --- | ---: | ---: | ---: | ---: | --- |
| Entry speed | 2,840 | 5.337 | 5.936 | +0.236 | [+0.002, +0.764] |
| Turn duration | 2,845 | 0.900 | 1.084 | +0.185 | [-0.454, +0.447] |
| Speed retention | 2,819 | 86.801 | 81.149 | -2.798 | [-9.474, -0.000] |

Entry speed is in m/s, duration in seconds, and retention in percent.
Retention changes are percentage points. Higher speed/longer time/lower retention follow
from changed phase boundaries and denominators; these shifts do not establish better measurement.

## Coverage and selection

| Feature | Original routes | Revised routes | Lost routes | Original retained | Original players >=10 | Revised players >=10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Entry speed | 9,253 | 2,840 | 6,413 | 30.7% | 84 | 63 |
| Turn duration | 9,253 | 2,845 | 6,408 | 30.7% | 84 | 63 |
| Speed retention | 9,253 | 2,819 | 6,434 | 30.5% | 84 | 62 |

Player thresholds here count observed feature values, with no separation requirement.
No revised-only measurements are gained. The retained sample is selected for an associated
braking core and observed slowing onset; the existing heading detector is still required.
These are coverage thresholds, not reliability guarantees.

| Feature | Original median, all original routes | Original median, retained routes only | Revised median, same retained routes |
| --- | ---: | ---: | ---: |
| Entry speed | 4.839 | 5.337 | 5.936 |
| Turn duration | 0.600 | 0.900 | 1.084 |
| Speed retention | 102.337 | 86.801 | 81.149 |

The first-to-second-column difference reflects route selection; the second-to-third
reflects changed measurement on a fixed sample. These are descriptive median comparisons,
not an additive causal decomposition.

Loss reasons among previously measured routes:

| Feature | Reason | Routes |
| --- | --- | ---: |
| Entry speed | incomplete_pre_braking_speed_window | 5 |
| Entry speed | no_associated_braking_measurement | 6,262 |
| Entry speed | slowing_already_underway_at_window_start | 146 |
| Turn duration | no_associated_braking_measurement | 6,262 |
| Turn duration | slowing_already_underway_at_window_start | 146 |
| Speed retention | entry_speed_unavailable_or_nonpositive | 5 |
| Speed retention | no_associated_braking_measurement | 6,262 |
| Speed retention | slowing_already_underway_at_window_start | 146 |
| Speed retention | turn_shorter_than_retention_window | 21 |

## Start-time shifts

On 2,845 paired routes, the revised start is earlier on 1,741 (61.2%), later on 1,099 (38.6%), and unchanged on 5.
Median revised-minus-original start = -0.185 s; middle 50% [-0.447, +0.454] s.
Braking-led does not guarantee an earlier start: the unchanged association rule selects the
largest eligible speed loss near the entire heading-based phase. On rounded or complex paths
that slowing episode may start after heading departure. See the route/quality strata and
individual route export before treating this as a uniform timing correction.

## Player summaries on identical routes

Each receiver median uses the same routes under both definitions; eligibility is recomputed
for each feature. Each receiver contributes once. These are numerical measurement orderings,
not talent rankings. Correlations are descriptive; there are no independence-based p-values.

| Feature | Minimum paired routes | Players | Rank correlation of player medians | Median absolute rank movement |
| --- | ---: | ---: | ---: | ---: |
| Entry speed | 10 | 63 | 0.832 | 6.0 |
| Entry speed | 20 | 48 | 0.803 | 4.0 |
| Turn duration | 10 | 63 | 0.561 | 12.5 |
| Turn duration | 20 | 48 | 0.482 | 10.0 |
| Speed retention | 10 | 62 | 0.833 | 6.0 |
| Speed retention | 20 | 48 | 0.816 | 5.0 |

Actual pooled old/new player medians are also exported; unlike the fixed-route
comparison, those medians combine changes in the definition and available route mix.

## Route-family coverage

| Route | Original turn durations | Revised turn durations | Retained | Median paired duration change (s) |
| --- | ---: | ---: | ---: | ---: |
| ANGLE | 16 | 5 | 31.2% | -0.546 |
| CORNER | 1522 | 195 | 12.8% | -0.112 |
| IN | 2401 | 1407 | 58.6% | +0.286 |
| OUT | 2187 | 751 | 34.3% | +0.070 |
| POST | 1448 | 280 | 19.3% | +0.035 |
| SLANT | 1679 | 207 | 12.3% | +0.136 |

## Reviewed examples

| Receiver | Original start | Revised start | Exit (same) | Original duration | Revised duration | Original retention | Revised retention |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Jaxon Smith-Njigba | 2.100 | 1.483 | 2.600 | 0.500 | 1.117 | 86.988 | 72.579 |
| Johnny Wilson | 1.900 | 1.377 | 2.400 | 0.500 | 1.023 | 81.104 | 72.445 |
| Adonai Mitchell | 2.600 | 2.563 | 3.300 | 0.700 | 0.737 | 91.547 | 91.901 |
| Xavier Hutchinson | 2.200 | 2.807 | 5.600 | 3.400 | 2.793 | 42.058 | 38.920 |
| Demario Douglas | 2.800 | 1.749 | 3.600 | 0.800 | 1.851 | 183.730 | 15.708 |
| Puka Nacua | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable |

Puka remains unavailable under both definitions: this revision changes the start of
an already measured directional phase and does not repair missing directional exits.

## Outputs and interpretation

- `data/wr_turn_definition_comparison_routes.csv`: all route keys, paired values/deltas, flags and film identifiers.
- `data/wr_turn_definition_comparison_summary.csv`: coverage and same-route changes by scope, route, quality, season, class and side.
- `data/wr_turn_definition_comparison_players.csv`: full-sample and fixed-route player medians, counts and measurement ranks.
- `data/wr_turn_definition_comparison_player_summary.csv`: fixed-route player comparisons at 10/20 routes.
- `data/wr_turn_definition_comparison_onsets.csv`: timing shifts overall and by route/quality/season.
- `data/wr_turn_definition_comparison_loss_reasons.csv`: mutually exclusive missingness reasons for each affected feature.
- `figures/wr_turn_definition_comparison.png`: paired values and full-range change distributions.

The revision changes both the measurement and the population on which it is available.
It is not yet a validated improvement and is not necessarily a drop-in replacement for
Combine score comparisons. No Combine scores, separation tests or predictive models are rerun.
Further validation should use fresh routes, including later-shifted and no-braking cases,
rather than choosing definitions to improve an outcome association.

Reproduce: `.venv/bin/python exploratory_scripts/compare_wr_turn_definitions.py`.

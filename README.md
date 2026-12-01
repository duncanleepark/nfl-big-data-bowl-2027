# nfl-big-data-bowl-2027
2027 NFL Big Data Bowl Repository

## EDGE/DT draft models

Build the joined combine and draft table, then fit Model A:

```bash
pip install -r requirements.txt
python build_edge_dt_table.py
python model_a.py
python model_b.py
```

Model A estimates `log(draft pick)` separately for EDGE and DT using
position-normalized combine traits. Missing measurements are retained with
explicit missingness indicators. It writes coefficient and prediction tables
under `data/` and the coefficient plot to `figures/model_a_coefficients.png`.

Model B estimates log-transformed career AV, games, and seasons started from
the same traits while controlling for log draft pick. It uses only rows marked
`outcome_ready` and writes its results to `data/model_b_coefficients.csv`,
`data/model_b_predictions.csv`, and `figures/model_b_coefficients.png`.

## EDGE Combine pass-rush movement audit

Run `python exploratory_scripts/edge_pass_rush_audit.py` to reproduce the
movement audit. It starts with roster DE/OLB and the exact `PASS_RUSH_DRILL`
label, then excludes players with `INTERIOR_LINE` on more than 50% of their
known defensive alignments in supplied 2023–2025 regular-season, non-nullified
plays. Players without qualifying alignment observations remain provisional.
The shared rule and exclusions are documented in the
[cohort review](figures/edge_pass_rush_cohort.md). Each
player/event/attempt is sorted by timestamp. Movement onset is the first of
three consecutive frames at speed >= 1.0 in the source's native units. The
exploratory feature is speed at onset + 0.5 seconds minus speed at onset. The
threshold detects movement rather than the drill cue, and units need to be
confirmed against the data dictionary. Attempts starting at or above the
threshold, with invalid values, missing onset/window, or irregular timestamps
through the window are flagged and excluded. No smoothing is applied.

The script writes attempt-level quality flags and metrics, player-level median
metrics, paired attempts, and a summary under `data/`. It creates a 15-player
example gallery (`figures/edge_pass_rush_examples.png`), selected across draft
years independently of speed gain, and a repeatability plot
(`figures/edge_pass_rush_repeatability.png`). Repeatability compares each
player's first two usable attempts chronologically using absolute-agreement
ICC(A,1), with a player bootstrap interval. The player-level median uses all
usable attempts; it is a provisional aggregation, not a validated measure.

In the filtered cohort, 112 of 116 attempts are usable (59 players); 52 players
have a pair. ICC is 0.058 (player-bootstrap 95% interval -0.205 to 0.409),
and median absolute paired difference is 0.276 source speed units. Some
windows include changes or pauses in motion, and the broad interval reflects
limited precision. This does not establish reliable player-level measurement;
review unusual attempts and alternative onset/phase definitions before using
the metric in an NFL-outcome model. NFL alignment data define the cohort;
no NFL performance outcomes are used to select players or evaluate this metric.

### Drill setup and direction

Run `python exploratory_scripts/edge_pass_rush_setup.py` after the movement
audit to inspect the recorded setup. All 55 retained players with multiple
recordings cover both mirrored path directions. Attempt numbers are not stable
side labels across years, and the 52 usable pairs contain 51
opposite-direction pairs. The ICC above primarily measures agreement across
mirrored reps with uncertain phase alignment, rather than same-side
test-retest reliability. See [the setup audit](figures/edge_pass_rush_setup.md)
and [all recorded paths](figures/edge_pass_rush_setup.png) for counts, geometry,
footage limitations, and the next steps for defining EDGE get-off.

### Combine burst versus rookie NFL get-off

Run `.venv/bin/python exploratory_scripts/edge_get_off.py` to compare
movement-aligned Combine features with supplied rookie-season NFL
`player_get_off` on regular-season EDGE passing plays. It exports attempt flags,
player coverage, direction-specific features, player-bootstrap associations and
a scatterplot. The default requires 20 observed NFL values per player; 36
players qualify. Primary rank correlation is -0.048 (95% interval -0.330 to
0.256), which does not establish a relationship. See [methods and limitations](figures/edge_get_off.md).
The Combine cue, contact phase and exact NFL field definition still need
validation; these are exploratory movement measures, not validated reaction times.

### Official 10-yard baseline and tracked 40s

Run `.venv/bin/python exploratory_scripts/edge_forty_audit.py` for the official
split baseline and a separate tracking quality/repeatability audit. The baseline
includes 27 players: rank correlation 0.440 (95% interval 0.057–0.762) between
official 10-yard split and median rookie NFL get-off. Tracking contains 86 reps
for 46 players; fixed early course-segment times have ICC 0.736 across 40 pairs,
with substantial uncertainty and player sensitivity. These moving-segment times
are not official splits or reaction times. See [the audit](figures/edge_forty_audit.md)
for geometry, quality flags, coverage, uncertainty and remaining validation work.

## WR speed-out and NFL OUT-route coverage

Run `.venv/bin/python exploratory_scripts/wr_out_coverage.py` to build the sample
and coverage tables. `SPEED_OUT_LEFT` and `SPEED_OUT_ROUTE_LEFT` are treated as
the same drill. All 107 Combine WRs have recordings. With observed separation
on rookie regular-season, non-nullified NFL OUT routes aligned at WR or slot,
46 players meet the primary 10-route threshold (1,310 routes), and 24 meet the
20-route sensitivity threshold (991 routes). Targets and non-targets are included.
See [full player coverage and sample funnel](figures/wr_out_coverage.md).
Player, qualifying-route, threshold-sample, and year-summary CSVs are exported
under `data/wr_out_*`; raw Combine recording metadata is in
`data/wr_speed_out_attempts.csv`. These are coverage-qualified samples pending
movement-quality review, not fitted separation models.

### Match OUT routes by break side

Run `.venv/bin/python exploratory_scripts/wr_out_side_matching.py --features
"/path/to/wr_route_drills.csv"` to join partner speed-out metrics to rookie NFL
OUT routes with a tracked left break before the throw. Both Combine aliases
describe left cuts; all 124 recordings support that direction geometrically.
NFL tracking is rotated into the offense's direction, preserving left/right
turn side. Right breaks and unresolved paths remain in the route audit.

The NFL source has `OUT`, with no separate speed-out subtype. These remain
unreviewed OUT-family candidates. The conservative pre-throw geometry rule
produces 354 same-side observations for 61 players; 11 players meet 10 routes
(158 observations) and 2 meet 20 (42 observations). Thresholds are recomputed
after side matching, and sensitivity to the geometry rule is material.
See [methods, exclusions and outputs](figures/wr_out_side_matching.md).
Add `--review-gallery` to render selected paths with matplotlib.

Direction/event-window checks:
`python -m unittest discover -s exploratory_scripts -p test_wr_out_side_matching.py`.

### Screen OUT candidates by change in heading

Run `.venv/bin/python exploratory_scripts/wr_out_heading_classification.py
--min-angle-change 60 --review-gallery` after the side-matching pipeline to
apply an adjustable minimum change in path heading. Angles handle vertical
segments without undefined slopes. The screen requires a downfield entry,
a sustained approximately lateral exit, and an outward turn using the nearer
sideline at snap as an explicit proxy. Left/right cuts remain distinct.

This operates on existing NFL `OUT` labels and the snap-to-throw window.
It does not establish a speed-out subtype. At the provisional 60-degree
cutoff, 72 routes pass the geometry screen; 30 left matches have partner
metrics and separation across 19 players. No player meets 10 matched routes.
The script also exports sensitivity at 45 and 75 degrees. See
[the rule and threshold results](figures/wr_out_heading_classification.md).
Earlier side-based exports remain available for comparison.

### Pool all available inward/outward WR routes and extract movement measures

Run `.venv/bin/python exploratory_scripts/wr_breaking_route_metrics.py
--review-gallery` to extract the 17 measures in the partner's route-drill
definitions from NFL tracking. The pool retains every supplied `IN`, `SLANT`,
`ANGLE`, `POST`, `OUT`, and `CORNER` observation for the Combine WR cohort:
19,782 receiver-routes for 105 players across 2023–2025, including PRE/REG/POST
and every alignment. `ANGLE` occurs for WRs aligned at RB/FB. Season, route,
alignment, rookie status, target, coverage, cushion and separation remain
explicit. The earlier OUT-specific 60-degree screen is not a pooling filter.

Speed and acceleration measures are available for 17,203 routes, automated
turn measures for 9,253, and braking measures for 2,991. Metrics stop at the
throw; missing events and incomplete phases remain missing with reason flags.
Of the automated turns, 1,023 have complex/reversing-path diagnostics. Movement
onsets already underway at snap are flagged rather than assigned false start
times. The high-speed reference uses an explicit NFL route/year analogue of
the Combine drill/year definition.

The main export is `data/wr_breaking_route_metrics.csv`, with dictionaries,
coverage, high-speed references, pooled player medians, and route/side/season
medians alongside it. See [definitions, choices and limitations](figures/wr_breaking_route_metrics.md)
and [selected paths and phase windows](figures/wr_breaking_route_examples.png).
These are provisional movement features, not fitted separation models.

### Initial Combine score / NFL separation correlations

Run `.venv/bin/python exploratory_scripts/wr_combine_separation_correlations.py
--combine-scores "/path/to/wr_combined_route_metrics.csv"` to test the six
supplied average-percentile scores against each receiver's median NFL
separation at the throw. All available seasons, game types and alignments
are primary. Each receiver contributes one observation; route counts qualify
the sample and do not weight the correlation.

The primary 10-route sample contains 96 receivers and 16,972 observed-separation
routes. Turning quickness has the largest positive rank correlation (0.261;
pointwise 95% player-bootstrap interval 0.069–0.438). Its permutation p-value
is 0.01045, rising to 0.06270 after correcting across the six separation tests.
None of the primary tests passes that correction. The export also preserves
the planned 12-test family conservatively while the movement-transfer tests
remain unrun. These are unadjusted associations, not prediction results.

The script uses 5,000 paired player bootstraps and 99,999 random permutations,
and repeats the tests at 20 routes and on regular-season, non-nullified WR/slot
plays. See [results, methods and caveats](figures/wr_combine_separation_correlations.md),
[scatterplots](figures/wr_combine_separation_scatterplots.png), and
[route-count comparison](figures/wr_combine_separation_correlations.png).
Results and joined-player audits are exported under `data/wr_combine_separation_*`.

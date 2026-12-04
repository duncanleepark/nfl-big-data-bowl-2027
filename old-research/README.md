# Old research

Historical experiments moved out of the current WR turning-transfer workspace.
Scripts, derived data, figures, and annotations retain their relative layout here.
The detailed project documentation from before the reorganization is preserved below.

## Contents

- Root Python scripts: historical EDGE/DT draft and career-outcome models and arm-length analysis.
- `exploratory_scripts/edge_*`, `review_edge_attempts.py`, and `edge_video_annotations.csv`: EDGE research and video observations.
- `exploratory_scripts/defense_position_analysis.py`: exploratory defensive scoring.
- Other WR scripts: earlier OUT screening, separation correlations, GO-route speed transfer, and production prediction.
- `data/` and `figures/`: corresponding historical exports and reports.

The [current project README](../README.md) describes the active WR turning work.
Raw competition data remain in `../nfl-big-data-bowl-2027/`. Archived studies that
need the current NFL movement table read it from `../data/`; they do not duplicate it.

## Running archived work

Run commands from the repository root, using the existing environment. For example:

```bash
.venv/bin/python old-research/model_a.py
.venv/bin/python old-research/model_b.py
.venv/bin/python old-research/exploratory_scripts/edge_forty_audit.py --help
.venv/bin/python old-research/exploratory_scripts/wr_combine_separation_correlations.py --help
.venv/bin/python -m unittest discover -s old-research/exploratory_scripts -p 'test_*.py'
```

Archived outputs are written to `old-research/data/` and `old-research/figures/`.
Within the historical documentation below, unprefixed `data/` and `figures/`
output paths refer to those archive directories. Active WR extraction and review
commands still use `exploratory_scripts/` at the repository root.
Partner inputs in `~/Downloads` and live nflverse downloads retain their previous requirements.

## Previous project documentation

# nfl-big-data-bowl-2027
2027 NFL Big Data Bowl Repository

## EDGE/DT draft models

Build the joined combine and draft table, then fit Model A:

```bash
pip install -r requirements.txt
python old-research/build_edge_dt_table.py
python old-research/model_a.py
python old-research/model_b.py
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

Run `python old-research/exploratory_scripts/edge_pass_rush_audit.py` to reproduce the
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

Run `python old-research/exploratory_scripts/edge_pass_rush_setup.py` after the movement
audit to inspect the recorded setup. All 55 retained players with multiple
recordings cover both mirrored path directions. Attempt numbers are not stable
side labels across years, and the 52 usable pairs contain 51
opposite-direction pairs. The ICC above primarily measures agreement across
mirrored reps with uncertain phase alignment, rather than same-side
test-retest reliability. See [the setup audit](figures/edge_pass_rush_setup.md)
and [all recorded paths](figures/edge_pass_rush_setup.png) for counts, geometry,
footage limitations, and the next steps for defining EDGE get-off.

### Combine burst versus rookie NFL get-off

Run `.venv/bin/python old-research/exploratory_scripts/edge_get_off.py` to compare
movement-aligned Combine features with supplied rookie-season NFL
`player_get_off` on regular-season EDGE passing plays. It exports attempt flags,
player coverage, direction-specific features, player-bootstrap associations and
a scatterplot. The default requires 20 observed NFL values per player; 36
players qualify. Primary rank correlation is -0.048 (95% interval -0.330 to
0.256), which does not establish a relationship. See [methods and limitations](figures/edge_get_off.md).
The Combine cue, contact phase and exact NFL field definition still need
validation; these are exploratory movement measures, not validated reaction times.

### Official 10-yard baseline and tracked 40s

Run `.venv/bin/python old-research/exploratory_scripts/edge_forty_audit.py` for the official
split baseline and a separate tracking quality/repeatability audit. The baseline
includes 27 players: rank correlation 0.440 (95% interval 0.057–0.762) between
official 10-yard split and median rookie NFL get-off. Tracking contains 86 reps
for 46 players; fixed early course-segment times have ICC 0.736 across 40 pairs,
with substantial uncertainty and player sensitivity. These moving-segment times
are not official splits or reaction times. See [the audit](figures/edge_forty_audit.md)
for geometry, quality flags, coverage, uncertainty and remaining validation work.

## WR speed-out and NFL OUT-route coverage

Run `.venv/bin/python old-research/exploratory_scripts/wr_out_coverage.py` to build the sample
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

Run `.venv/bin/python old-research/exploratory_scripts/wr_out_side_matching.py --features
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
`python -m unittest discover -s old-research/exploratory_scripts -p test_wr_out_side_matching.py`.

### Screen OUT candidates by change in heading

Run `.venv/bin/python old-research/exploratory_scripts/wr_out_heading_classification.py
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

Speed and acceleration measures are available for 17,203 routes, heading
geometry and exit speed for 9,253, and braking-core measures for 2,991.
The revised braking-led definition supplies 2,845 turn durations, 2,840 entry
speeds and 2,819 speed-retention values. Metrics stop at the
throw; missing events and incomplete phases remain missing with reason flags.
Of the automated turns, 1,023 have complex/reversing-path diagnostics. Movement
onsets already underway at snap are flagged rather than assigned false start
times. The high-speed reference uses an explicit NFL route/year analogue of
the Combine drill/year definition.

The main export is `data/wr_breaking_route_metrics.csv`, with dictionaries,
coverage, high-speed references, pooled player medians, and route/side/season
medians alongside it. See [definitions, choices and limitations](../figures/wr_breaking_route_metrics.md)
and [selected paths and phase windows](../figures/wr_breaking_route_examples.png).
These are provisional movement features, not fitted separation models.

For manual review, run `.venv/bin/python exploratory_scripts/review_wr_routes.py`.
It writes six half-speed tracking replays, two galleries and a review queue to
`figures/wr_route_review/`, preserving annotations and the selected examples on
later runs. A green star marks the primary braking-led turn start: the beginning
of the sustained speed decrease containing the selected braking period. Red
shows that slowing episode; yellow retains the original heading-based phase.
The extraction now uses that onset for entry speed, turn duration and speed
retention, keeping the original directional endpoint. Without an observed
braking onset these three features remain missing; independent cut angle,
exit speed and braking-core values retain their definitions. Original phase
boundaries and affected values remain in `heading_*` fields, and the original
exports are preserved as `data/wr_breaking_route*_heading_v1.csv`.
Combine partner scores retain their supplied definitions: their generating
extraction and percentile-scoring code is not present in this checkout.
Use `--only 3` to rerender one animation, or `--skip-animations` to refresh
the galleries and queue while retaining existing animations.

Run `.venv/bin/python exploratory_scripts/compare_wr_turn_definitions.py` to
compare the archived heading-based measurements with the revised features.
The [comparison report](../figures/wr_turn_definition_comparison.md) and
[plots](../figures/wr_turn_definition_comparison.png) separate same-route value
changes from coverage loss, include player medians on identical routes, and
export route, quality and season breakdowns under `data/wr_turn_definition_comparison_*`.

### Initial Combine score / NFL separation correlations

Run `.venv/bin/python old-research/exploratory_scripts/wr_combine_separation_correlations.py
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

### Review individual changes of direction

Run `.venv/bin/python exploratory_scripts/wr_local_breaks.py` to produce
`data/wr_local_break_routes.csv` (all receiver-routes) and
`data/wr_local_break_events.csv` (one row per candidate movement).
Routes with unusable tracking have an unknown count. Valid tracks without
a qualifying turn have count zero. The two previous analysis tables serve
as baselines.

At 10 Hz, the pilot groups consecutive heading changes of at least 1.5
degrees per frame in the same direction, requiring at least two increments
and 20 degrees total. Two subsequent heading increments below the same-direction
threshold confirm an exit. Otherwise the last observed change remains available.
For each movement the detector selects the latest slowing episode beginning
within 0.8 seconds before departure, after the preceding movement, and still
active within 0.2 seconds of departure. It must last at least 0.2 seconds and
lose at least 0.2 m/s by the last observed change. These are provisional
thresholds. Speed and directional measurements use snap-to-throw samples.
A blank feature means its inputs could not be measured.

The [review packet](../figures/wr_local_break_review/) contains four pages of
five paths each, with raw path and speed views and corresponding detector
overlays. Four examples were sampled from each of five detector-defined
strata. Use these examples for diagnosis; their mix differs from the full
population.

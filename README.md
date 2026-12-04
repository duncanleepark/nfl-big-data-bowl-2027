# NFL Big Data Bowl 2027: WR gauntlet transfer

**Research question: Does gauntlet crossing speed help predict how receivers carry speed through NFL catches, beyond their 40 and body size?**

Current focus: establish whether the gauntlet contains a repeatable movement
component beyond conventional testing, then validate an NFL catch-speed
counterpart before evaluating predictive transfer. Gauntlet crossing speed is
a movement measurement; it does not establish catching ability by itself.

The candidate is speed over the fixed central gauntlet course, y=10–40 source
yards in either direction. All 93 repeated WR pairs are mirrored repetitions
from the same Combine session. Raw agreement is ICC 0.725 (95% interval
0.607–0.811). The tracked 40 provides a reliable comparator; conventional 40,
height and weight form the primary baseline.

## Current research status

| Stage | Status | Evidence / next decision |
| --- | --- | --- |
| Raw gauntlet repeatability | Complete; promising | 93 paired receivers, ICC 0.725; class-centered ICC 0.692. [Inventory and methods](figures/combine_drill_repeatability_summary.txt). |
| Distinctive component beyond 40 and size | Complete; repeatable under the specified controls | 86 paired receivers: conditional ICC 0.714, 95% interval 0.561–0.794. Held-out class-centered residual ICC 0.713. Adding tracked-40 speed on 84 receivers leaves conditional ICC 0.715. [Report](figures/wr_gauntlet_distinctive_summary.txt). |
| NFL catch-window measurement | Pending | Audit targeted completed catches, approach/post-catch speed, immediate contact, observation windows and repeatability across games. |
| Incremental NFL prediction | Not run | Compare 40 + size against the same baseline plus gauntlet speed on identical receivers, with class holdouts and full-refit uncertainty. |

No NFL catch result should be inferred from the Combine repeatability checks.
All three draft classes have already been inspected; later class holdouts remain
exploratory, not a fresh prospective validation. YAC above the supplied expectation
is a possible secondary outcome after its definition is checked.

## Distinctive gauntlet signal beyond the baseline

```bash
MPLCONFIGDIR=/tmp/wr-gauntlet-mpl .venv/bin/python exploratory_scripts/wr_gauntlet_distinctive_signal.py --bootstrap 2000
```

The primary sample has 86 receivers with two valid mirrored gauntlet runs and
positive official 40, height and weight; seven of the original 93 repeat
receivers lack a 40 and are not imputed. Unadjusted and adjusted agreement use
identical receiver pairs. Each held-out draft class receives an expected
two-run mean gauntlet speed fitted on other classes only, with equal receiver
weight, training-only standardization and a fixed ridge penalty of 1. Both
held-out runs subtract the same expected value.

| Same-sample measurement check | Estimate | 95% full-refit receiver-bootstrap interval |
| --- | ---: | --- |
| Raw gauntlet agreement, 86 receivers | ICC 0.727 | 0.607–0.812 |
| Held-out residual agreement | ICC 0.768 | 0.664–0.857 |
| Held-out residual agreement after class centering | ICC 0.713 | 0.585–0.813 |
| Conditional mixed-model receiver ICC, adjusting for 40 + size + class | 0.714 | 0.561–0.794 |
| Stronger controls including tracked-40 central speed, 84 receivers | Conditional ICC 0.715 | 0.560–0.792 |

The mixed model estimates a recurring receiver SD of 0.287 m/s and a
rep-residual SD of 0.182 m/s. Leaving one receiver out and refitting produces
conditional ICCs of 0.699–0.745. Unpenalized expectation fitting gives similar
residual agreement. Each of the four specifications uses 2,000 paired-receiver
bootstraps that refit the entire analysis; there were no failed replicates.

**Calibration warning:** the 40 + size model predicts held-out gauntlet means
poorly: R² −0.206, RMSE 0.353 m/s versus 0.343 for the fold-training mean.
An imperfect expectation adds shared prediction error to both run residuals,
so the higher raw residual ICC is not evidence of improved measurement.
Class-centering and the separate conditional variance model support the
remaining repeatable variation, but the residual score is not a calibrated
scouting ranking. Linear controls and measured sprint tests do not perfectly
remove every aspect of athletic ability.

**Decision:** advance to NFL catch-window feasibility. This is Combine-only
measurement evidence, not an answer to the research question. Pacing, coaching,
protocol, tag/course geometry and same-session conditions can also create
repeatable differences; catching skill and NFL added value remain untested.

Outputs: `data/wr_gauntlet_distinctive_*.csv`,
[full methods and results](figures/wr_gauntlet_distinctive_summary.txt), and the
[agreement and calibration figure](figures/wr_gauntlet_distinctive.png).

## Dead ends and blocked approaches

This is a record of what not to repeat unchanged. A negative or imprecise result
does not prove that an entire drill or physical trait is useless. Reopen an
approach only with new data, a corrected/independently validated measurement,
or a materially different prespecified question. Do not choose windows, route
thresholds or exclusions because they improve an NFL association.

| Status | Approach | Finding | What to avoid / condition for reopening |
| --- | --- | --- | --- |
| Closed for the current feature | Full-recording Combine GO maximum speed predicting NFL GO speed | Original 57-player benchmark: held-out MAE 0.2739 → 0.2831 m/s when adding GO speed to the 40. [Report](figures/wr_go_speed_benchmark_summary.txt). | Do not rerun the same peak feature with different exposure cutoffs hoping for a gain. Combine and NFL peak opportunities differ substantially. |
| Closed for the current feature | Rescue GO maximum speed by pooling NFL routes across games | 65 receivers, 4,411 routes: 40 + size MAE 0.2312 → 0.2362 m/s with GO speed; improvement −0.0050, 95% interval −0.0386 to +0.0139. Rookie, fixed-window and original-cohort checks also fail to improve. [Report](figures/wr_go_pooled_summary.txt). | Pooling yields useful NFL precision estimates but did not establish incremental value for this Combine predictor. Keep those estimates as a benchmark. |
| Measurement gate not met | GO speed gained 0.5–1.5 s after sustained movement threshold | 102 Combine recordings / 4,710 NFL routes. Combine repeated-attempt ICC −0.017 across seven receivers; all-season NFL game-half ICC 0.160, interval −0.089 to 0.635. [Audit](figures/wr_go_early_burst_summary.txt). | Do not fit a transfer model or sweep timing definitions. More repeat evidence and comparable phase validation are needed; a later restart must not replace a missing initial start. |
| Parked: sparse and provisional | Shared local-turn OUT pilot | 48 matched players / 163 routes, median two routes each; only four players have ≥10. Adding Combine retention or exit speed worsens every exported class-fold MAE in these exploratory pilots. [Retention](data/wr_shared_turn_transfer_pilot.csv), [exit speed](data/wr_shared_turn_exit_speed_transfer.csv). | Do not interpret player ranks or tiny prediction differences as talent evidence. Reopen after fresh phase/exit validation and adequate repeated observations. |
| Parked: coverage collapses | Strict same-side, ≥60-degree NFL OUT screen as a speed-out counterpart | Only 30 matched observations across 19 receivers have partner metrics and separation; no receiver reaches ten routes. [Archive](old-research/README.md). | Do not fit receiver-level transfer on this screened sample or relax geometry to obtain a favorable association. More validated comparable observations are needed. |
| Not an established association | Supplied Combine percentile scores versus pooled NFL separation | 96 receivers; strongest positive raw association was turning quickness, rho 0.261, but adjusted p=0.0627 across six tests; none passes that correction. [Report](old-research/figures/wr_combine_separation_correlations.md). | Do not promote the best unadjusted correlation, select a favorable sensitivity, or treat it as held-out prediction. Context and measurement validity remain unresolved. |
| Archived: no gain for the specified model | All six supplied Combine scores added to draft-pick-based rookie production prediction | In the 76-player primary analysis, leave-one-out log RMSE is 1.925 for all six scores versus 1.818 for draft only. [Validation export](old-research/data/wr_rookie_draft_value_validation.csv). | Do not reuse this six-score bundle as a demonstrated improvement. A new reliable measurement and a prespecified outcome/evaluation are a different question; individual-score results are not all equivalent. |
| Archived measurement gate not met | EDGE pass-rush early burst / NFL get-off | The archived early-burst measure had ICC 0.058 across 52 pairs, mainly opposite-direction; rookie get-off association rho −0.048 across 36 players. [Archive](old-research/README.md). | Do not call a recording-start or movement-threshold clock reaction time. Cue, contact and mirrored-phase alignment need validation before reuse. |
| Calibration blocked | Archived EDGE early fixed gates in tracked 40s | Positive repeatability did not resolve start-location confounding: rank correlation 0.637 between x12→22 time and recording-start x; x12→17 speed gain correlation 0.943. [Audit](old-research/figures/edge_forty_audit.md). | Do not present those early gates as official splits or calibrated acceleration traits. These findings do not invalidate the separately defined central WR 40 comparator. |

Other measurement constraints remain active: the braking-led turn revision retains
only about 31% of previously available turn durations and changes the selected
route population. It is not a validated drop-in replacement for heading-based
or partner Combine definitions. Preserve `*_heading_v1` references, fixed review
queues and manual notes. See the [definition comparison](figures/wr_turn_definition_comparison.md).

Historical EDGE/DT draft/career, WR production and earlier separation experiments
remain in [old-research](old-research/README.md). Their code, results and limitations
are retained; they are not evidence that the current gauntlet question has been answered.

## Preserved turning research

The earlier focus was to determine whether a receiver's turning behavior at the
Combine predicts comparable movement in NFL routes. Establish compatible phase
definitions and repeatable measurements before evaluating transfer. The methods,
reports and reproduction commands below remain available.

## Project layout

- `exploratory_scripts/`: active WR movement extraction, review, comparison, and tests.
- `data/`: current WR movement exports, heading-definition reference snapshots,
  local-break events, and transfer-audit tables. Generated CSVs are ignored by Git.
- `figures/`: current WR reports, path galleries, tracking replays, and review annotations.
- `nfl-big-data-bowl-2027/`: shared original competition CSVs; these remain in place.
- [old-research/](old-research/README.md): historical EDGE/DT, defensive scoring,
  draft/production prediction, WR separation, and earlier OUT-screening experiments.

## Reproduce the earlier turning work

Use the repository root as the working directory and install `requirements.txt`
in a Python environment. The supplied Combine drill summaries and their definition
PDF are separate partner inputs; their generating code is not in this repository.

1. Extract NFL movement features and an optional path gallery:

   ```bash
   .venv/bin/python exploratory_scripts/wr_breaking_route_metrics.py --review-gallery
   ```

2. Create or refresh the fixed review examples and tracking replays:

   ```bash
   .venv/bin/python exploratory_scripts/review_wr_routes.py
   ```

3. Detect individual changes of direction and build the local-break review packet:

   ```bash
   .venv/bin/python exploratory_scripts/wr_local_breaks.py
   ```

   This uses the review queue created in step 2 to exclude previously reviewed examples.

4. Compare the preserved heading-based features with the revised braking-led features:

   ```bash
   .venv/bin/python exploratory_scripts/compare_wr_turn_definitions.py
   ```

5. Audit Combine/NFL measurement compatibility and coverage:

   ```bash
   .venv/bin/python exploratory_scripts/wr_turning_transfer_audit.py --combine-drills "/path/to/wr_route_drills.csv"
   ```

   The default partner-input location is `~/Downloads/wr_route_drills.csv`.

## Methods and review material

- [NFL movement definitions and limitations](figures/wr_breaking_route_metrics.md).
- [Heading-based versus braking-led comparison](figures/wr_turn_definition_comparison.md).
- [Local-break review observations](figures/wr_local_break_review/README.md).
- [Combine direction and phase audit gallery](figures/wr_turning_transfer_audit.png).
- [Fixed NFL tracking review examples](figures/wr_route_review/).

Heading-based turning and braking-led preparation are distinct measurements.
The `*_heading_v1` exports remain active reference inputs, not disposable duplicates.
Keep review selections and manual annotations with the corresponding galleries.

## Checks

```bash
.venv/bin/python -m unittest discover -s exploratory_scripts -p 'test_*.py'
```

Archived workflows and their tests are documented in [old-research/README.md](old-research/README.md).

## Shared local-turn pilot

Run `exploratory_scripts/wr_shared_turns.py` to apply identical local heading
measurements to Combine speed-outs and regular-season NFL OUT routes. This writes
`data/wr_shared_turn_*.csv` and a fixed 64-route packet under
`figures/wr_shared_turn_review/`. Existing annotations in `review_queue.csv` are
preserved. The measurements are provisional; no reviewed validity is implied.

Run `exploratory_scripts/wr_shared_turn_reliability.py` for paired Combine attempts
and alternating-game NFL split summaries. NFL halves require three candidate
movements each. Correlations and player bootstrap intervals are descriptive,
not absolute-agreement reliability estimates or transfer prediction results.
The pilot retains exactly one complete positive 30–100-degree candidate per
recording; other movements may occur in the same recording. These geometry
choices require review and must not be selected by outcome correlations.

Review heading departure, exit, and intended football break before fitting
transfer models. Braking onset is a separate diagnostic. The existing local
exit rule allows reversals to terminate a movement; this needs particular review
before calling an endpoint an established exit direction. NFL windows end at the
throw, so incomplete turns are unobserved rather than poor performances.

## GO-speed benchmark

Run the official-40 versus raw Combine GO-speed comparison:

```bash
MPLCONFIGDIR=/tmp/wr-go-mpl .venv/bin/python exploratory_scripts/wr_go_speed_benchmark.py
```

This extracts all Combine WR `GO_ROUTE_RIGHT` recordings and regular-season,
non-nullified NFL GO routes at WR/slot. It evaluates receiver median route
maximum speed with draft classes held out, training-only standardization and
identical player samples for every model. The primary threshold is ten routes;
sensitivities use twenty routes, rookie seasons, a fixed 2.5-second NFL window,
body size and observed throw time. The throw-time model is diagnostic rather
than a Combine-only scouting model. Use `--reuse-extraction` to reuse the raw
extraction exports after an analysis-only change.

Outputs: `data/wr_go_speed_benchmark_*.csv`, the
[summary and methods](figures/wr_go_speed_benchmark_summary.txt),
[benchmark figure](figures/wr_go_speed_benchmark.png), and
[fixed tracking examples](figures/wr_go_speed_benchmark_examples.png).
The primary 57-player comparison does not improve over the 40 alone; rookie-only
gains remain uncertain and shrink with size/time controls. Full Combine peaks
occur later than typical NFL throws, so these realized-speed measures must not
be interpreted as identical maximum-speed opportunities. No separation or
production models are fitted by this benchmark.

## NFL movement variance diagnostic

Run a descriptive receiver/context/repetition variance decomposition using the
existing GO-speed and shared local-turn exports:

```bash
MPLCONFIGDIR=/tmp/wr-variance-mpl .venv/bin/python exploratory_scripts/wr_variance_diagnostic.py --bootstrap 1000
```

Outputs are `data/wr_variance_diagnostic_*.csv`, the
[methods and results](figures/wr_variance_diagnostic_summary.txt), and a
[variance-component figure](figures/wr_variance_diagnostic.png). Restricted
maximum likelihood separates receiver differences from residual variation;
GO models also separate nested receiver-game differences. Fixed context
includes observed timing, coverage, alignment and movement geometry as
appropriate. Unadjusted/adjusted fits use identical complete-case samples;
receiver-cluster bootstraps refit every model. The turning pilot is sparse and
selected. These are descriptive model-based components, not causal shares,
sensor-error estimates, Combine transfer tests, or scouting predictions.

## Pooled GO-speed prediction

Run the analysis that pools NFL routes across games and carries their unequal
measurement precision into a Combine-trait comparison:

```bash
MPLCONFIGDIR=/tmp/wr-go-pooled-mpl .venv/bin/python exploratory_scripts/wr_go_pooled_analysis.py --bootstrap 1000
```

The baseline uses official 40, height and weight; the augmented model adds raw
Combine GO speed. Each class holdout refits the shared NFL context adjustment,
receiver/game variance components, trait standardization and hierarchical
measurement-error regression using training receivers only. Held-out NFL game
means supply common evaluation targets; predictions use Combine traits alone.
Receiver-cluster bootstraps refit the whole pipeline. Rookie-only, fixed-window
and original-57-player analyses are sensitivities. Full-sample pooled NFL
receiver estimates and approximate uncertainty intervals are descriptive.

Outputs: `data/wr_go_pooled_*.csv`, the
[methods and results](figures/wr_go_pooled_summary.txt),
[comparison figure](figures/wr_go_pooled.png), and
[receiver uncertainty figure](figures/wr_go_pooled_receivers.png). The NFL
target is a context-adjusted movement level, not future separation or production.
All three classes were already inspected, so this remains exploratory.

The current primary analysis has 65 receivers and 4,411 routes. Adding Combine
GO maximum speed changes held-out MAE from 0.2312 to 0.2362 m/s, an improvement
of -0.0050 m/s (95% full-pipeline bootstrap interval -0.0386 to +0.0139).
Rookie-only, fixed-window and original-cohort point estimates also fail to
improve; all comparison intervals include zero. Median conditional NFL
shrinkage reliability is 0.714, but no incremental Combine predictive benefit
is established.

## Matched early speed-gain audit

```bash
MPLCONFIGDIR=/tmp/wr-burst-mpl .venv/bin/python exploratory_scripts/wr_go_early_burst_audit.py --bootstrap 2000
```

This measures speed gained from 0.5 to 1.5 seconds after a sustained 1 m/s
crossing, with identical smoothing and endpoint support in Combine and NFL
tracking. Already-moving starts, early throws and motion are flagged. Six
prespecified timing/onset/smoothing sensitivities retain their own availability.
Use `--reuse-extraction` to refresh summaries without rescanning tracking.

Outputs: `data/wr_go_early_burst_*.csv`, the
[audit report](figures/wr_go_early_burst_summary.txt),
[coverage and agreement figure](figures/wr_go_early_burst.png), and a
[fresh raw/overlay tracking review packet](figures/wr_go_early_burst_review/).
The packet preserves raw-first visual notes and is not independent film validation.

The candidate has 102 usable Combine recordings and 4,710 NFL routes, with
69 matched receivers. Repeated-attempt agreement is unestablished across seven
Combine receivers; all-season NFL game-half ICC is 0.160 (95% interval -0.089
to 0.635). Rookie-only agreement is better but uncertain. Do not advance this
candidate to transfer prediction yet. No Combine-NFL association or prediction
model is fitted by this audit.

## Combine drill repeatability inventory

```bash
MPLCONFIGDIR=/tmp/wr-drill-mpl .venv/bin/python exploratory_scripts/combine_drill_repeatability.py --bootstrap 2000
```

This inventories every supplied position/drill, then screens recording maximum
speed within position groups with at least 20 paired receivers. Two WR course
measurements are fixed from geometry: x=20–40 yards in the 40, and y=10–40 yards
in either direction in the gauntlet. It reports class-centered agreement,
class-specific estimates, individual influence, direction and duplicate traces.

WR gauntlet central-course speed has ICC 0.725 across 93 mirrored pairs (95%
interval 0.607–0.811); WR 40 central-course speed has ICC 0.889 across 82 pairs
(0.831–0.936). Both warrant further phase validation. These are movement
measurements, not established catching skills or demonstrated NFL added value.

Outputs: `data/combine_drill_repeatability_*.csv`, the
[full inventory and methods](figures/combine_drill_repeatability_summary.txt),
[agreement figure](figures/combine_drill_repeatability.png), and
[fixed WR tracking examples](figures/combine_drill_repeatability_wr_examples.png).
Other positions are screened separately; a failed maximum-speed screen does
not establish that every possible measurement from that drill is unreliable.

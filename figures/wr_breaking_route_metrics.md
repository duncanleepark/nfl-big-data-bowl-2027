# Pooled WR inward/outward route movement extraction

Source definition: /Users/duncanpark/Downloads/wr_route_drills Definitions.pdf (one-page feature table).
Source data: player_play.csv, games.csv, combine_results.csv, players.csv, and game_tracking_2023/2024/2025.csv.
Source files and previous OUT-only outputs are unchanged.

## Turn-phase revision

Current definition: braking_led_onset_heading_exit_v2.
Turn preparation begins at the sustained speed decrease containing the selected braking core.
The directional exit remains independently measured by the original heading rule.
Entry speed, turn duration and speed retention use the revised start; original affected values
and directional boundaries remain in heading_* fields. Braking-core values, exit speed and
cut angle retain their prior definitions. No manual timings are hard-coded into extraction.
Missing braking onset does not fall back to a heading-based start. Feature-specific flags
distinguish unavailable onset, insufficient pre-braking data and short retention windows.
The supplied Combine drill summaries and percentile scores have not been recalculated:
their generating phase-extraction and percentile-aggregation code is absent from this checkout.
The revised NFL features must not be assumed to share identical phase definitions with those scores.

## Population and pooling

19,782 player/game/play rows for 105 players in the Combine WR cohort.
Requested source labels: IN, SLANT, ANGLE, POST, OUT, CORNER. All supplied seasons (2023-2025),
PRE/REG/POST games, alignments, targeted/non-targeted routes, and nullified statuses are retained.
No minimum route count, observed-separation requirement, or prior 60-degree OUT screen removes a row.
ANGLE includes Combine WRs aligned at RB/FB; alignment remains explicit.
A row is one receiver-route, not a frame. Receiver/season/route/side medians are a separate export.
Season, years_since_draft, source family, actual detected cut side, and alignment are retained.
Pooling preserves these fields; it does not assume that all route types or left/right cuts are equivalent.
Flags identify rookie routes and regular-season non-nullified WR/slot routes for later sensitivity analyses.

## Source route counts

| Route | All supplied seasons/types | Tracking speed metrics | Heading geometry | Braking-led duration |
| --- | ---: | ---: | ---: | ---: |
| IN | 4,874 | 4,152 | 2,401 | 1,407 |
| SLANT | 2,883 | 2,662 | 1,679 | 207 |
| ANGLE | 24 | 23 | 16 | 5 |
| POST | 4,340 | 3,724 | 1,448 | 280 |
| OUT | 4,188 | 3,661 | 2,187 | 751 |
| CORNER | 3,473 | 2,981 | 1,522 | 195 |

## Time window, units and numerical choices

Movement is measured only from ball_snap to pass_forward. Missing/multiple events, missing tracks,
invalid values, or irregular 10 Hz time steps produce missing derived metrics and reason flags.
Early/anticipatory throws can truncate cuts: missing cut measures do not mean the receiver made no turn.
Source x/y and speed are interpreted as yards and yards/s, converted with 0.9144.
A 200,000-frame diagnostic had median coordinate-displacement/source-speed ratio 1.011, supporting
a shared yard-based scale; this is an empirical unit check, not a supplied data-dictionary confirmation.
Within retained route windows, the median of per-route coordinate/source-speed ratios is
0.990. Per-route ratios and diagnostics are exported.
Speed uses a centered three-sample moving mean with truncated edges inside the measurement window.
Signed acceleration is the numerical derivative of smoothed speed. The supplied a field is not used
to identify braking because it is nonnegative in the diagnostic and cannot encode deceleration sign.
Threshold crossings use linear interpolation and elapsed seconds. Counts use the PDF strict >0.5 s
and >0.3 s rules; durations include all qualifying time, including periods too short to count.
Movement onset is >=1 m/s sustained >=0.2 s after snap. If already moving at snap, onset is
left-censored: time-to-5 and first-second acceleration stay unavailable, while other metrics remain.
The PDF does not specify smoothing, onset threshold, or turn-angle tolerances; these are explicit
operational choices and are not claimed to reproduce the partner calculation code.

## Automated turning and braking

Entry/exit references use first 0.4 s after movement onset and final 0.4 s before throw.
Each displacement must cover >=0.3 m. Half-window headings must agree within 15 degrees.
Require net heading change >=20 degrees; this noise guard permits shallower slants/posts.
Heading-phase departure = first >=15-degree departure from entry sustained 0.2 s;
heading exit = first alignment within 10 degrees of exit sustained 0.2 s after departure.
Local directions span centered 0.2 s. These original boundaries remain in heading_turn_start_s/end_s.
Primary turn start is the braking-led onset described below; turn end remains the heading exit.
Entry speed uses the full 0.3 s before braking-led onset; exit speed uses 0.3 s after heading exit.
Each feature has its own availability flag. Cut side uses signed cross-turn direction;
the offense coordinates rotate 180 degrees on leftward possessions, preserving left/right.
cut_meets_60deg is a diagnostic, not an inclusion filter for these six pooled labels.
The field-half inward/outward proxy is explicitly distinguished from the source route family.
The route can contain a release, rounded break, scramble adjustment or multiple turns; all cut metrics
are automated and unreviewed. post_exit_heading_changes_again identifies a later >30-degree deviation.
cut_quality_flag marks complex/reversing paths when cumulative heading motion opposing the net turn
exceeds 20 degrees or total heading variation exceeds the net angle by >45 degrees. These diagnostic
cut values are retained, not silently accepted as single-cut measurements. Single-turn coverage is
reported separately. This quality flag is also unvalidated.
Braking selects the largest speed loss among <=-1 m/s^2 periods lasting >=0.2 s near the cut:
start within heading_turn_start-1 to heading_turn_end, end within
heading_turn_start-0.5 to heading_turn_end+0.5 seconds. The association rule is unchanged.
A missing qualifying braking period remains missing rather than a zero-duration brake.
Expand the selected braking core to its containing >=0.2 s negative-acceleration episode.
The zero crossing into slowing (numerical threshold -1e-9 m/s^2) defines braking-led turn onset.
A preceding constant-speed plateau is excluded. Onset already underway at snap remains missing.
slowing_end_s is separate from turn_end_s and remains missing if slowing continues at the throw.
No associated braking core means no braking-led start, duration, entry speed or retention.
Heading geometry and independent exit-speed/braking values remain available on those routes.
Turn duration = heading exit minus braking-led onset; no positive interval remains unavailable.
Speed retention uses the minimum complete sampled 0.2-second mean over this revised interval,
divided by revised entry speed. Intervals shorter than 0.2 s retain duration but not retention.
No cap is imposed at 100 percent; a value above 100 can reflect acceleration through the turn.

## High-velocity reference adaptation

The PDF specifies drill/year reference speed. NFL observations have route labels rather than drills.
NFL analogue: within route type and NFL season, take each receiver median maximum speed, then the
75th percentile across receivers. The threshold is 85% of that reference. Equal receiver weighting
avoids letting high-volume receivers set the reference through route count alone. All season types
contribute to this descriptive reference. These are NOT original Combine drill-specific thresholds.
References, reference player counts, and thresholds are exported. For future prediction, references
and any preprocessing must be estimated inside training folds to avoid evaluation leakage.

## Availability

| Variable | Available routes | Percent |
| --- | ---: | ---: |
| maximum_velocity_mps | 17,203 | 87.0% |
| time_to_5_mps_s | 12,737 | 64.4% |
| first_second_acceleration_mps2 | 16,132 | 81.5% |
| high_velocity_effort_count | 17,203 | 87.0% |
| high_velocity_duration_s | 17,203 | 87.0% |
| acceleration_effort_count | 17,203 | 87.0% |
| deceleration_effort_count | 17,203 | 87.0% |
| acceleration_duration_s | 17,203 | 87.0% |
| deceleration_duration_s | 17,203 | 87.0% |
| entry_speed_mps | 2,840 | 14.4% |
| exit_speed_mps | 9,253 | 46.8% |
| braking_duration_s | 2,991 | 15.1% |
| average_braking_intensity_mps2 | 2,991 | 15.1% |
| braking_speed_loss_mps | 2,991 | 15.1% |
| cut_angle_deg | 9,253 | 46.8% |
| turn_duration_s | 2,845 | 14.4% |
| speed_retention_pct | 2,819 | 14.3% |

## Quality and player coverage

8,230 routes have single-net-turn candidate flags;
1,023 have complex/reversing-path flags.
2,041 routes have all 17 values; feature availability differs substantially.
97 players meet 10 and 83 meet 20
pooled routes with maximum-speed measures and observed separation.
82 players meet 10 and 73 meet 20
single-net-turn candidates with separation. These thresholds describe coverage, not established reliability.
The preceding single-turn counts describe heading geometry, not revised-feature completeness.
63 players meet 10 and 47 meet 20
routes with braking-led duration and observed separation; per-feature counts remain separate.
Whole-route speed coverage must not be mistaken for availability of every cut or braking feature.
Player pooled medians include all available values, including flagged complex turns. Per-feature counts
and the separate route/side/season medians allow explicit filtering before modeling.

## Files

- data/wr_breaking_route_metrics.csv: all retained route rows, 17 features, context, flags and metadata.
- data/wr_breaking_route_metric_dictionary.csv: units, formulas, and PDF relationship for each feature.
- data/wr_breaking_route_coverage.csv: route-type/year sample counts and availability.
- data/wr_breaking_route_metric_availability.csv: whole-pool feature completeness.
- data/wr_breaking_route_players.csv: pooled medians, per-feature counts, denominators and 10/20 indicators.
- data/wr_breaking_route_player_season_medians.csv: route/side-specific medians and per-feature counts.
- data/wr_breaking_route_velocity_references.csv: route/year high-speed references.
- data/wr_breaking_route*_heading_v1.csv: preserved original exports before this revision.
- figures/wr_breaking_route_examples.png: optional selected path and speed/phase examples.

Missing values are not imputed. No association model, rankings or expected-separation predictions are fit.
More routes are repeated observations on the same players; they do not increase the independent player count.
Do not compare pooled speed summaries without accounting for route mix, window duration and NFL context.

Formula, timing, smoothing-boundary, threshold-duration, rotation and complex-path checks:
`python -m unittest discover -s exploratory_scripts -p "test_wr_*.py"`.
The extraction was also checked independently against source player-play keys, per-feature availability,
player denominators, and braking/turn timing identities. These checks do not validate the football phases.

```bash
.venv/bin/python exploratory_scripts/wr_breaking_route_metrics.py --review-gallery
```

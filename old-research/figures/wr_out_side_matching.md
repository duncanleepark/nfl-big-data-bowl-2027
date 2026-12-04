# Side-aware Combine speed-out / NFL OUT matching

## What is matched

Join the same player and draft year, using Combine WR position and rookie regular-season,
non-nullified NFL OUT routes from WR/slot alignments. NFL labels contain OUT, but no
SPEED_OUT subtype: these are OUT-family candidates, not confirmed NFL speed-outs.
Targets and non-targets remain included. Separation is the supplied separation_at_pass_forward;
no new defender-distance definition or imputation is introduced. Its source units are retained.

Partner feature source: `/Users/duncanpark/Downloads/wr_route_drills.csv`. Original source files are unchanged.
Both Combine speed-out aliases canonicalize to SPEED_OUT_ROUTE_LEFT. Player-level partner
medians and their feature-specific valid-attempt counts are joined without recalculation.
All 124 Combine recordings support the left label: signed lateral displacement
at maximum downfield progress is positive after rotation to the initial two-yard heading.
This checks gross direction, not exact drill phase boundaries or metric validity.

## Direction and geometry rules

- For offense moving right: forward = x; lateral-left = y.
- For offense moving left: forward = -x; lateral-left = -y (a 180-degree rotation).
- Subtract the snap coordinate to obtain route displacement. Positive lateral motion is
  offense-relative left. Absolute field direction and left/right cut side are different.
- Use only receiver tracking from the unique ball_snap through the unique later pass_forward.
  Do not infer side from pass descriptions, targets, formation labels, or post-catch movement.
- Require regular 10 Hz finite x/y tracking. Start lateral evidence at least two yards downfield.
  Require two adjacent 0.3-second windows, each with >=0.75 yards lateral displacement and
  lateral displacement at least as large as absolute forward displacement.
- Consistent positive evidence = left; negative = right; evidence of both = unresolved.
  No qualifying pre-throw break, missing events, and invalid tracking remain unresolved.
- snap_field_half describes position relative to the field centerline. It is NOT receiver
  alignment relative to the ball: this method does not use a ball-at-snap reference.
- Only left candidates match this Combine drill. Right routes stay in the audit and are
  never mirrored into the primary sample. Motion is retained as a context flag.

The direction rules are geometric inference, not human-validated route identification.
A second rule (three-yard stem, 0.4-second windows, >=1 yard lateral displacement)
is exported as a sensitivity diagnostic, not a second tuned inclusion rule.

## Counts

- Rookie NFL OUT routes before separation filtering: 1,618.
- Left: 361; right: 403;
  unresolved: 854.
- Left candidates with observed nonnegative separation, partner features, and supported Combine side:
  354 routes for 61 players.
- Of those, 300 remain left under the stricter rule.

| Minimum same-side routes | Players | Routes retained |
| --- | ---: | ---: |
| 10 | 11 | 158 |
| 20 | 2 | 42 |

With stricter-rule left counts, 8 players meet 10
and 1 meet 20. This sensitivity matters for sample eligibility.

Thresholds are recomputed from qualifying LEFT routes, not the previous pooled OUT counts.
They retain all qualifying routes for an eligible player and do not establish reliability.

## Outputs

- data/wr_out_side_route_audit.csv: every eligible OUT observation, tracking flags, break side,
  context, partner features, matching status, separation availability and threshold flags.
- data/wr_out_left_matches.csv: same-side candidates with observed separation and partner features.
- data/wr_out_side_player_coverage.csv and wr_out_left_sample_10/20.csv: player denominators,
  direction counts and feature summaries. Threshold samples are player tables.
- data/wr_speed_out_side_attempts.csv: Combine label/geometry audit.
- data/wr_out_side_summary.csv: reconciliation by year, possession direction and break side.

Optional `--review-gallery` creates figures/wr_out_side_examples.png and a CSV listing its
deterministically selected player/play keys. The gallery checks gross geometry, not route subtype.

## Remaining validation

Inspect paths/film before calling these speed-outs or using automated turn features as validated
measurements. Throws before the turn cannot establish break side under this method.
Sensitivity flags expose dependence on geometry thresholds. No model, rankings, or expected
separation predictions are fitted here. Partner metrics remain unreviewed.

The primary match requires turn evidence BEFORE the throw because separation is measured at
the throw. This is a conservative analysis choice, not proof that unresolved routes had no cut.
It can select for longer-developing plays; do not generalize this subset to all OUT routes.
A broader route-side inventory would need a separately specified post-throw window or manual review.

Reproduce:

```bash
.venv/bin/python old-research/exploratory_scripts/wr_out_side_matching.py --features "/Users/duncanpark/Downloads/wr_route_drills.csv"
```

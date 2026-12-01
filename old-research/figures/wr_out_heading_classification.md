# Heading-change screen for NFL OUT candidates

Current minimum change: **60 degrees**. This is a provisional geometric cutoff.
Original NFL OUT labels, original side-based outputs, and partner features remain unchanged.
This screen operates only on the existing 1,618 rookie-season OUT observations; it does not
search other route labels for missed OUT routes or establish a speed-out subtype.

## Rule

1. Rotate positions into offense-relative forward/left coordinates; retain cut side.
2. Use regular finite 10 Hz positions from the unique snap through the unique later throw.
3. At each candidate time, measure entry displacement from t-0.6 to t-0.2 seconds and exit
   displacement from t+0.2 to t+0.6. This allows a 0.4-second transition between windows.
4. Both displacement windows must travel at least 1 yard. Entry must be within 30 degrees
   of downfield and end at least 2 yards downfield of snap.
5. Exit must be within 25 degrees of purely lateral. Its two 0.2-second halves must each
   travel >=0.25 yards, support the same lateral side, and remain within 35 degrees of lateral.
6. Require absolute heading change >= 60 degrees, measured using atan2(cross, dot).
   Unlike subtracting slopes, this remains finite for vertical paths and handles angle wraparound.
7. Require motion toward the nearer sideline at snap. This is explicitly a field-half proxy,
   not alignment relative to the ball. Starts within 2 yards of the field centerline are uncertain.
8. Opposing qualifying turns remain uncertain. A positive screen is an unreviewed OUT-like
   geometry candidate, not a definitive route classification.

The 60-degree default and other guards are analysis choices, not validated football definitions.
A large turn alone is insufficient: inward turns, diagonal corners, and backward exits fail guards.
Nonqualifying routes remain distinguishable from tracking failures and uncertain outward direction.
No cut angle is inferred from separation, target status, or player outcomes.

## Threshold sensitivity

| Minimum heading change | OUT-like routes | Left matches with features/separation | Players >=10 | Players >=20 |
| --- | ---: | ---: | ---: | ---: |
| 45° | 203 | 88 | 0 | 0 |
| 60° | 72 | 30 | 0 | 0 |
| 75° | 34 | 14 | 0 | 0 |

At 60 degrees, 30 left matches cover 19 players.
The 10/20 thresholds are recomputed from these matched routes, retaining all routes for
eligible receivers. Existing thresholds from the earlier method do not carry over.

## Limitations

The pre-throw window preserves the timing of separation_at_pass_forward but can miss
anticipatory throws. The nearest-sideline proxy can misrepresent formation side after
motion or unusual alignments. Source OUT labels still provide the initial candidate set.
Film/path review is needed before calling the selected routes confirmed speed-outs.
Thresholds must not be chosen to maximize a later separation association.

## Outputs and reproduction

- data/wr_out_heading_route_audit.csv: all input OUT candidates and reasons/angle evidence.
- data/wr_out_heading_left_matches.csv: left matches with partner features and separation.
- data/wr_out_heading_player_coverage.csv and wr_out_heading_sample_10/20.csv: player counts.
- data/wr_out_heading_sensitivity.csv: results at 45, 60, 75 degrees and the requested cutoff.
- figures/wr_out_heading_examples.png: optional entry/exit window review gallery.

```bash
.venv/bin/python old-research/exploratory_scripts/wr_out_heading_classification.py --min-angle-change 60 --review-gallery
```

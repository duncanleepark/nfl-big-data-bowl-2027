# NFL Big Data Bowl 2027: WR turning transfer

Current focus: determine whether a receiver's turning behavior at the Combine
predicts comparable movement in NFL routes. Establish compatible phase
definitions and repeatable measurements before evaluating transfer.

## Project layout

- `exploratory_scripts/`: active WR movement extraction, review, comparison, and tests.
- `data/`: current WR movement exports, heading-definition reference snapshots,
  local-break events, and transfer-audit tables. Generated CSVs are ignored by Git.
- `figures/`: current WR reports, path galleries, tracking replays, and review annotations.
- `nfl-big-data-bowl-2027/`: shared original competition CSVs; these remain in place.
- [old-research/](old-research/README.md): historical EDGE/DT, defensive scoring,
  draft/production prediction, WR separation, and earlier OUT-screening experiments.

## Run the current work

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

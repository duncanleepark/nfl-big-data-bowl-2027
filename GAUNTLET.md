# WR gauntlet speed and yards after the catch

**Research question:** Does Combine gauntlet crossing speed tell us which wide
receivers carry speed through an NFL catch and gain more yards after it, beyond
what we can predict from their official 40, height, and weight?

The first half-second after the catch is the starting point. A receiver can
keep running, slow to secure the ball, or redirect upfield even while moving at
roughly the same speed. An immediate tackle or the sideline can end the play
before those differences are observable. We will measure the transition around
the catch first, then test whether the Combine drill predicts it, and finally
check whether the signal adds value for yards after the catch (YAC).

Use the mean speed over the fixed central gauntlet course (y = 10–40 source
yards in either direction) across the first two valid mirrored runs. Raw
agreement was ICC 0.725 across 93 receivers. In the 86 receivers with an
official 40, height, and weight, conditional ICC was 0.714 (95% interval
0.561–0.794), and adding tracked 40 speed barely changed the estimate. These
are same-session results for a course-speed measurement. The residual score
from the 40 and size model is poorly calibrated out of sample, so the transfer
comparison will use measured crossing speed. NFL repeatability, transfer, and
YAC prediction are still open. [Combine measurement report](figures/wr_gauntlet_distinctive_summary.txt)

## Decision 1. Can we measure a repeatable NFL catch transition?

Start with targeted, completed passes on non-nullified regular-season plays
with the receiver lined up at WR or slot. A preliminary count found 3,868
catches across 79 receivers. Of those, 3,847 had one completion marker and
tracking timestamps extending at least 0.5 seconds on either side. The overlap
with paired gauntlet runs and complete 40 and size data was 64 receivers and
2,789 catches before event, contact, and tracking checks.

1. **Verify the catch and live-play window.** Review a fixed sample across
   seasons, route types, and contact situations before looking at any gauntlet
   associations. Check whether the recorded completion frame marks possession,
   including on touchdown catches. Use film where available. Flag ambiguous
   events, gaps in tracking, early defender contact, and plays ending at the
   sideline, on a tackle, or at the goal line. Tracking can extend beyond the
   end of live play. Keep those catches in the coverage audit and count why
   each lacks a usable window.
2. **Measure movement on both sides of the catch.** Start the audit with mean
   approach speed from −0.5 to −0.1 seconds and mean post-catch speed from
   +0.1 to +0.5 seconds, relative to the catch frame. Compare post-catch speed
   in m/s at a common approach speed to avoid an unstable ratio on slow
   arrivals. Use change of direction and upfield displacement to interpret
   examples where similar speeds lead to different paths. Keep them as
   diagnostics in this first test. For the primary estimate, require a full
   live post-catch window before first observed contact. Report how that rule
   changes the sample and show immediate-contact catches separately.
3. **Check agreement across games.** Adjust for approach speed and measured
   catch context, such as route family, alignment, pass depth, and room to run
   at the catch where observable. Split each receiver's games into alternating
   halves and report absolute agreement, its uncertainty, and catch and game
   counts. Report whether the observed catches support a stable receiver-level
   estimate, including by draft class and in a rookie-only check. Advance to
   prediction when the review supports the measurement and repeated games can
   distinguish receivers with useful precision. This population describes
   movement on completed catches with room to continue the play.

## Decision 2. Does gauntlet speed improve prediction?

Freeze the window, eligibility rules, context variables, and minimum useful
error reduction before examining the association with gauntlet speed. Compare
**official 40 + height + weight** with **official 40 + height + weight +
gauntlet crossing speed** on the same receivers and NFL catches. Report the
change in receiver-level mean absolute error in m/s, overall and by held-out
draft class, with a paired 95% interval.

Fit context adjustment, precision estimates, and predictor scaling on the
training receivers in each fold. Account for unequal catch counts and repeated
catches within games when estimating NFL receiver movement. Weight receivers
equally in the final accuracy comparison. Held-out NFL plays provide evaluation
targets, while the predictions use Combine data only. Bootstrap whole receiver
histories within draft class and refit the pipeline. The 2023–2025 class holdouts
remain exploratory because all three classes have already informed the research.
[Evaluation precedent](figures/wr_go_pooled_summary.txt)

## Decision 3. Does the signal add value for YAC?

If the catch measurement is repeatable and gauntlet speed improves its
prediction, evaluate **actual YAC minus supplied expected YAC**, in yards per
completed catch, as the secondary outcome. Verify how expected YAC is defined,
when its inputs are measured, and which catches have both values. If the
expectation already accounts for receiver speed or defender position at the
catch, the residual measures value beyond the context included in that model.

Test the link between the measured catch transition and YAC above expectation,
then compare the same two Combine models for predicting receiver-level YAC above
expectation on identical samples. Start with the defined catch-window cohort
and report how results change across a broader set of completed catches with
observed YAC and expected YAC. Use the same class holdouts and report error in
yards per catch. A separate comparison that adds draft pick to both baselines
can ask whether gauntlet speed adds information beyond draft capital. Study
total receiving yards later using a consistent exposure horizon, such as each
receiver's rookie regular season.

The submission should show what happens on representative catches, where the
sample narrows, and how much prediction improves with gauntlet speed, with
uncertainty. A repeatable transition establishes an NFL movement measure. A
held-out improvement for YAC is the result needed to claim added YAC value.

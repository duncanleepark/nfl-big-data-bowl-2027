# Review of 20 fresh NFL routes

Each page has five receiver paths with half-second labels and synchronized speed curves. Read the raw page before opening the overlay. The X marks the throw. On the overlay, orange spans the detected heading change, green marks the start of associated braking, and a black dot marks a confirmed directional exit.

| Examples | Raw tracking | Detector overlay |
| --- | --- | --- |
| 1–5 | [Raw paths](blind_1.png) | [Scored paths](scored_1.png) |
| 6–10 | [Raw paths](blind_2.png) | [Scored paths](scored_2.png) |
| 11–15 | [Raw paths](blind_3.png) | [Scored paths](scored_3.png) |
| 16–20 | [Raw paths](blind_4.png) | [Scored paths](scored_4.png) |

I visually estimated the movement counts and approximate heading boundaries from the raw tracking pages before reading the detector times for these plays. These observations are judgments from the same tracking source. Independent film annotations are still needed. [Visual observations](visual_review.csv) · [Play identifiers and film locations](key.csv)

The detector agreed on movement count for 14 of the 17 paths with a clear visual count. Three gentle curves were ambiguous. On the 13 nonzero, count-matched paths, the median absolute difference between the first detected heading departure and the approximate visual estimate was 0.10 seconds. The plots label time every 0.5 seconds, so those manual estimates are approximate. This comparison assesses heading departure. Braking onset and turn completion are different landmarks.

Examples 8 and 17 contained an additional detected movement. Example 19 showed a shallow sweep that the detector missed. In example 13, the receiver appears to establish his new direction near 2.2 seconds, but the detector withholds an exit. Ten movements in this packet received a brake match. Nine were on paths where the visual movement count agreed, and each selected slowing episode appeared plausible against the speed curve. Example 8 has an extra detected movement, making attribution uncertain. This deliberately stratified sample does not estimate league-wide accuracy.

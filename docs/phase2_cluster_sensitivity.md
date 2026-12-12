# Phase 2 cluster sensitivity: 7 day chaining gap (reported only)

Generated 2026-12-12 (UTC) by `python -m tacgate.phase2.cluster_sensitivity`. Development period only; the holdout was not read or evaluated. The seven logged trials (T0001 to T0007) are re-reported; **no new trial was logged and no rule, threshold or window changed.** This is a sensitivity view: it never selects or ranks anything, the table order is the trial order, and no rule is picked.

## 1. The fixed definition

Fixed in advance by the user on 2026-12-12 (proposed by Claude, approved by the user); one named constant, `CLUSTER_GAP_7D_MS`, next to the 24 hour one in `src/tacgate/phase2/cluster_metrics.py`. It is the second setting of the same `cluster_groups` function, not a copy.

- **Chaining gap 7 days:** sort the episodes of one side and one view by start time. An episode joins the current cluster if its start is within 7 days of the previous episode's start in that cluster (chained; "within" includes exactly 7 days). Otherwise it starts a new cluster.
- Everything else is exactly as in the existing cluster metrics: the first episode of each cluster is the tested one, primary lead window 1 hour, two-sided 95 percent exact Clopper-Pearson interval, TOO FEW under 4 clusters, long and short never mixed.
- The 24 hour gap stays the main view (`docs/phase2_cluster_metrics.md`, unchanged). The 7 day view is a sensitivity view only.

## 2. The re-run is the same run

The saved results do not contain the per-decision gate series, so the same rules and the same seeded anchors were re-run on the development period without writing any trial row. First, every existing metric of T0001 to T0007 was recomputed and compared with the saved number: **13,894 values compared, 0 differences.** (Had one differed, the run would have stopped.)

## 3. Episodes and clusters, per side and view

| View | Side | Episodes | 24 hour clusters | 7 day clusters |
|---|---|---|---|---|
| 24h / 30 percent (primary) | long | 5 | 5 | 3 |
| 24h / 30 percent (primary) | short | 20 | 20 | 13 |
| 4h / 20 percent (reported only) | long | 15 | 11 | 8 |
| 4h / 20 percent (reported only) | short | 22 | 20 | 11 |
| 1h / 20 percent (reported only) | long | 12 | 10 | 7 |
| 1h / 20 percent (reported only) | short | 19 | 13 | 8 |

- 24h / 30 percent, long: 3 independent clusters under 7 days (TOO FEW).
- 24h / 30 percent, short: 13 independent clusters under 7 days.
- 4h / 20 percent, long: 8 independent clusters under 7 days.
- 4h / 20 percent, short: 11 independent clusters under 7 days.
- 1h / 20 percent, long: 7 independent clusters under 7 days.
- 1h / 20 percent, short: 8 independent clusters under 7 days.

## 4. Per trial: all-episode, 24 hour cluster and 7 day cluster capture

Lead window 1 hour, alarm = stay out, whole development test period. Each rate is captured/total with the two-sided 95 percent exact interval. Trials in trial order, nothing ranked.

### 24h / 30 percent (primary), long side

| Trial | All-episode capture | 24 hour cluster capture | 7 day cluster capture | 7 day verdict |
|---|---|---|---|---|
| T0001 always stay out | 5/5 = 100% [48%, 100%] | 5/5 = 100% [48%, 100%] | 3/3 = 100% [29%, 100%] | TOO FEW |
| T0002 never | 0/5 = 0% [0%, 52%] | 0/5 = 0% [0%, 52%] | 0/3 = 0% [0%, 71%] | TOO FEW |
| T0003 random | 4/5 = 80% [28%, 99%] | 4/5 = 80% [28%, 99%] | 3/3 = 100% [29%, 100%] | TOO FEW |
| T0004 R1 realized_volatility | 5/5 = 100% [48%, 100%] | 5/5 = 100% [48%, 100%] | 3/3 = 100% [29%, 100%] | TOO FEW |
| T0005 R2 funding_extreme | 0/5 = 0% [0%, 52%] | 0/5 = 0% [0%, 52%] | 0/3 = 0% [0%, 71%] | TOO FEW |
| T0006 R3 exchange_gap | 3/5 = 60% [15%, 95%] | 3/5 = 60% [15%, 95%] | 2/3 = 67% [9%, 99%] | TOO FEW |
| T0007 R4 price_cascade | 5/5 = 100% [48%, 100%] | 5/5 = 100% [48%, 100%] | 3/3 = 100% [29%, 100%] | TOO FEW |

### 24h / 30 percent (primary), short side

| Trial | All-episode capture | 24 hour cluster capture | 7 day cluster capture | 7 day verdict |
|---|---|---|---|---|
| T0001 always stay out | 20/20 = 100% [83%, 100%] | 20/20 = 100% [83%, 100%] | 13/13 = 100% [75%, 100%] | descriptive only |
| T0002 never | 0/20 = 0% [0%, 17%] | 0/20 = 0% [0%, 17%] | 0/13 = 0% [0%, 25%] | descriptive only |
| T0003 random | 16/20 = 80% [56%, 94%] | 16/20 = 80% [56%, 94%] | 11/13 = 85% [55%, 98%] | descriptive only |
| T0004 R1 realized_volatility | 17/20 = 85% [62%, 97%] | 17/20 = 85% [62%, 97%] | 11/13 = 85% [55%, 98%] | descriptive only |
| T0005 R2 funding_extreme | 7/20 = 35% [15%, 59%] | 7/20 = 35% [15%, 59%] | 4/13 = 31% [9%, 61%] | descriptive only |
| T0006 R3 exchange_gap | 7/20 = 35% [15%, 59%] | 7/20 = 35% [15%, 59%] | 5/13 = 38% [14%, 68%] | descriptive only |
| T0007 R4 price_cascade | 19/20 = 95% [75%, 100%] | 19/20 = 95% [75%, 100%] | 12/13 = 92% [64%, 100%] | descriptive only |

### 4h / 20 percent (reported only), long side

| Trial | All-episode capture | 24 hour cluster capture | 7 day cluster capture | 7 day verdict |
|---|---|---|---|---|
| T0001 always stay out | 15/15 = 100% [78%, 100%] | 11/11 = 100% [72%, 100%] | 8/8 = 100% [63%, 100%] | descriptive only |
| T0002 never | 0/15 = 0% [0%, 22%] | 0/11 = 0% [0%, 28%] | 0/8 = 0% [0%, 37%] | descriptive only |
| T0003 random | 11/15 = 73% [45%, 92%] | 8/11 = 73% [39%, 94%] | 7/8 = 88% [47%, 100%] | descriptive only |
| T0004 R1 realized_volatility | 14/15 = 93% [68%, 100%] | 10/11 = 91% [59%, 100%] | 7/8 = 88% [47%, 100%] | descriptive only |
| T0005 R2 funding_extreme | 2/15 = 13% [2%, 40%] | 2/11 = 18% [2%, 52%] | 2/8 = 25% [3%, 65%] | descriptive only |
| T0006 R3 exchange_gap | 7/15 = 47% [21%, 73%] | 7/11 = 64% [31%, 89%] | 6/8 = 75% [35%, 97%] | descriptive only |
| T0007 R4 price_cascade | 14/15 = 93% [68%, 100%] | 10/11 = 91% [59%, 100%] | 7/8 = 88% [47%, 100%] | descriptive only |

### 4h / 20 percent (reported only), short side

| Trial | All-episode capture | 24 hour cluster capture | 7 day cluster capture | 7 day verdict |
|---|---|---|---|---|
| T0001 always stay out | 22/22 = 100% [85%, 100%] | 20/20 = 100% [83%, 100%] | 11/11 = 100% [72%, 100%] | descriptive only |
| T0002 never | 0/22 = 0% [0%, 15%] | 0/20 = 0% [0%, 17%] | 0/11 = 0% [0%, 28%] | descriptive only |
| T0003 random | 12/22 = 55% [32%, 76%] | 12/20 = 60% [36%, 81%] | 7/11 = 64% [31%, 89%] | descriptive only |
| T0004 R1 realized_volatility | 17/22 = 77% [55%, 92%] | 15/20 = 75% [51%, 91%] | 6/11 = 55% [23%, 83%] | descriptive only |
| T0005 R2 funding_extreme | 8/22 = 36% [17%, 59%] | 7/20 = 35% [15%, 59%] | 3/11 = 27% [6%, 61%] | descriptive only |
| T0006 R3 exchange_gap | 8/22 = 36% [17%, 59%] | 7/20 = 35% [15%, 59%] | 6/11 = 55% [23%, 83%] | descriptive only |
| T0007 R4 price_cascade | 20/22 = 91% [71%, 99%] | 18/20 = 90% [68%, 99%] | 9/11 = 82% [48%, 98%] | descriptive only |

### 1h / 20 percent (reported only), long side

| Trial | All-episode capture | 24 hour cluster capture | 7 day cluster capture | 7 day verdict |
|---|---|---|---|---|
| T0001 always stay out | 12/12 = 100% [74%, 100%] | 10/10 = 100% [69%, 100%] | 7/7 = 100% [59%, 100%] | descriptive only |
| T0002 never | 0/12 = 0% [0%, 26%] | 0/10 = 0% [0%, 31%] | 0/7 = 0% [0%, 41%] | descriptive only |
| T0003 random | 7/12 = 58% [28%, 85%] | 7/10 = 70% [35%, 93%] | 6/7 = 86% [42%, 100%] | descriptive only |
| T0004 R1 realized_volatility | 11/12 = 92% [62%, 100%] | 9/10 = 90% [55%, 100%] | 6/7 = 86% [42%, 100%] | descriptive only |
| T0005 R2 funding_extreme | 1/12 = 8% [0%, 38%] | 1/10 = 10% [0%, 45%] | 1/7 = 14% [0%, 58%] | descriptive only |
| T0006 R3 exchange_gap | 6/12 = 50% [21%, 79%] | 6/10 = 60% [26%, 88%] | 5/7 = 71% [29%, 96%] | descriptive only |
| T0007 R4 price_cascade | 11/12 = 92% [62%, 100%] | 9/10 = 90% [55%, 100%] | 6/7 = 86% [42%, 100%] | descriptive only |

### 1h / 20 percent (reported only), short side

| Trial | All-episode capture | 24 hour cluster capture | 7 day cluster capture | 7 day verdict |
|---|---|---|---|---|
| T0001 always stay out | 19/19 = 100% [82%, 100%] | 13/13 = 100% [75%, 100%] | 8/8 = 100% [63%, 100%] | descriptive only |
| T0002 never | 0/19 = 0% [0%, 18%] | 0/13 = 0% [0%, 25%] | 0/8 = 0% [0%, 37%] | descriptive only |
| T0003 random | 13/19 = 68% [43%, 87%] | 9/13 = 69% [39%, 91%] | 7/8 = 88% [47%, 100%] | descriptive only |
| T0004 R1 realized_volatility | 17/19 = 89% [67%, 99%] | 11/13 = 85% [55%, 98%] | 6/8 = 75% [35%, 97%] | descriptive only |
| T0005 R2 funding_extreme | 10/19 = 53% [29%, 76%] | 6/13 = 46% [19%, 75%] | 2/8 = 25% [3%, 65%] | descriptive only |
| T0006 R3 exchange_gap | 5/19 = 26% [9%, 51%] | 4/13 = 31% [9%, 61%] | 4/8 = 50% [16%, 84%] | descriptive only |
| T0007 R4 price_cascade | 18/19 = 95% [74%, 100%] | 12/13 = 92% [64%, 100%] | 7/8 = 88% [47%, 100%] | descriptive only |

## 5. In plain words

**How many independent clusters under 7 days.** 24h / 30 percent long: 3 (from 5 episodes); 24h / 30 percent short: 13 (from 20 episodes); 4h / 20 percent long: 8 (from 15 episodes); 4h / 20 percent short: 11 (from 22 episodes); 1h / 20 percent long: 7 (from 12 episodes); 1h / 20 percent short: 8 (from 19 episodes). The 7 day count is never above the 24 hour count in any view or side, as it must be. In the primary view the long side has too few clusters to say anything (TOO FEW) and the short side has 13.

**Can any baseline's capture rate be supported by an interval of that width?** The test used here is only descriptive: does the 7 day interval of a rule stay clear of the random anchor's (T0003) interval and clear of the always-on gate's (T0001)? An interval that overlaps the random anchor cannot be told apart from random states at that width.

- 24h / 30 percent, long: no baseline assessed (TOO FEW clusters).
- 24h / 30 percent, short: 4 of 4 baselines overlap the random anchor.
- 4h / 20 percent, long: 4 of 4 baselines overlap the random anchor.
- 4h / 20 percent, short: 4 of 4 baselines overlap the random anchor.
- 1h / 20 percent, long: 4 of 4 baselines overlap the random anchor.
- 1h / 20 percent, short: 4 of 4 baselines overlap the random anchor.

Intervals that do not overlap the random anchor: none. The always-on gate (T0001) captures every cluster by construction, so a high capture alone is not skill; the stay-out share (not shown here) is what pays for it. With 7 to 13 clusters the 7 day intervals of the four baselines are 36 to 69 points wide, so **no baseline shows a capture rate that an interval of that width can support**, and no claim is made.

**What the 7 day view does to the baselines compared with the episode view** (all-episode rate against 7 day cluster rate, in percentage points; trial order, not ranked):

- 24h / 30 percent, long: random 80% to 100% (+20); R1 100% to 100% (+0); R2 0% to 0% (+0); R3 60% to 67% (+7); R4 100% to 100% (+0) (TOO FEW clusters).
- 24h / 30 percent, short: random 80% to 85% (+5); R1 85% to 85% (-0); R2 35% to 31% (-4); R3 35% to 38% (+3); R4 95% to 92% (-3).
- 4h / 20 percent, long: random 73% to 88% (+14); R1 93% to 88% (-6); R2 13% to 25% (+12); R3 47% to 75% (+28); R4 93% to 88% (-6).
- 4h / 20 percent, short: random 55% to 64% (+9); R1 77% to 55% (-23); R2 36% to 27% (-9); R3 36% to 55% (+18); R4 91% to 82% (-9).
- 1h / 20 percent, long: random 58% to 86% (+27); R1 92% to 86% (-6); R2 8% to 14% (+6); R3 50% to 71% (+21); R4 92% to 86% (-6).
- 1h / 20 percent, short: random 68% to 88% (+19); R1 89% to 75% (-14); R2 53% to 25% (-28); R3 26% to 50% (+24); R4 95% to 88% (-7).

Reading: the 7 day view merges episodes that recur within a week, so each rate rests on fewer events and moves by several points, and the intervals widen. In this data the R3 rate rises in every view that has enough clusters, and the R1 and R4 rates fall or stay; that is a description of these numbers, not a finding, and the random anchor moves too. No rate here supports a claim that a gate works.

## Decisions

**Decided by the user (2026-12-12, proposed by Claude, approved by the user):** the chaining gap of 7 days (one named constant, `CLUSTER_GAP_7D_MS`); that it is a sensitivity view only and never selects or ranks anything; that everything else is as in the existing cluster metrics; that no trial is logged and no rule, threshold or window changes; that the holdout is not read.

**OPEN (not decided):**

- Whether 7 days is the right scale. It was fixed in advance and not tuned; no other value was tried and none is added here.
- What the cluster count means for the Gate 2 verdict: with 3 long and 13 short 7 day clusters in the primary view, whether Gate 2 can reach a verdict at all, or only a descriptive report.

- Consequence to settle before any new rule is built: under the 7 day chaining gap the primary 24 h / 30 percent view has 3 long and 13 short independent clusters on the development data, and no baseline separates from the random anchor. The holdout has only 4 long and 5 short episodes (counts given by the user, not read here), so it cannot add a verdict either. Decide (1) whether a Gate 2 pass is achievable at all on this data, (2) whether more Stage A rules should be built or the project should move to paper trading as the only informative out-of-sample test with a simple pre-declared gate, and (3) how the kill criteria are applied when the cluster count is this small.


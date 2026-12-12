# Gate 2 verdict

**Verdict: Gate 2 is NOT PASSED and NOT FAILED.** The development data cannot show skill. This is not evidence that a gate works, and it is not evidence that a gate does not work. The project is a **prototype with validation in progress.**

No new analysis was done for this document and no evaluation was re-run. Every number below is copied from the file named next to it.

## 1. What Gate 2 required

From `docs/phase2_plan.md`, section 11 (Kill criteria, Development), approved on 2026-11-21: the best Stage A rule on the development walk-forward must capture at least 50 percent of the 30 percent / 24 h episodes while spending at most 25 percent of the time in caution or stay out (stated for this task as a stay-out share of 25 percent or less), **and** beat the random gate's capture by at least 20 percentage points. Otherwise we stop and do not build Stage B. The primary view is 24 h / 30 percent, lead window 1 hour, alarm = stay out, long and short never pooled (`docs/phase2_plan.md`, Decisions).

## 2. What the development data shows: the episode view

Source: `docs/phase2_gate2_baselines.md`, section 3 (primary view 24h_30pct, lead 60 min, stay out, whole test period 2025-09 to 2026-07, 95,905 decision times). Nominally, R1 and R4 meet the criterion; this is the episode view, in which later episodes of one burst count as separate episodes.

| Gate | Side | Episodes | Capture rate (95% interval) | Random gate: median [2.5%, 97.5%] | Stay-out share | Caution share |
|---|---|---|---|---|---|---|
| R1 realized_volatility | long | 5 | 5/5 = 100% [48%, 100%] | 0% [0%, 40%] | 6.2% | 4.3% |
| R1 realized_volatility | short | 20 | 17/20 = 85% [62%, 97%] | 5% [0%, 25%] | 6.2% | 4.3% |
| R4 price_cascade | long | 5 | 5/5 = 100% [48%, 100%] | 0% [0%, 60%] | 5.5% | 4.3% |
| R4 price_cascade | short | 20 | 19/20 = 95% [75%, 100%] | 10% [0%, 30%] | 5.2% | 4.2% |

The always-stay-out anchor in the same table captures 5/5 = 100% [48%, 100%] (long) and 20/20 = 100% [83%, 100%] (short) at a stay-out share of 100.0%, so a high capture alone is not skill. The same report says plainly: "No rule is chosen. No result is a claim that a gate works." and that with 5 long episodes even a capture of 5 of 5 has a lower limit of about 48 percent.

## 3. What the development data shows: the 7 day cluster view

Source: `docs/phase2_cluster_sensitivity.md`, sections 3 and 4 (primary view 24h / 30 percent). Episodes recur within days, so the independent events are clusters. Under the 7 day chaining gap there are **3 long and 13 short independent clusters** (5 and 20 episodes; 5 and 20 clusters under the 24 hour gap). The long side is TOO FEW (under 4 clusters).

| Gate | Side | 7 day cluster capture (95% interval) |
|---|---|---|
| T0003 random (anchor) | long | 3/3 = 100% [29%, 100%] |
| T0004 R1 realized_volatility | long | 3/3 = 100% [29%, 100%] |
| T0007 R4 price_cascade | long | 3/3 = 100% [29%, 100%] |
| T0003 random (anchor) | short | 11/13 = 85% [55%, 98%] |
| T0004 R1 realized_volatility | short | 11/13 = 85% [55%, 98%] |
| T0007 R4 price_cascade | short | 12/13 = 92% [64%, 100%] |

The always-stay-out anchor (T0001) is 3/3 = 100% [29%, 100%] (long) and 13/13 = 100% [75%, 100%] (short). The report's own statement (section 5): no baseline's 7 day interval stays clear of the random anchor's, so **no baseline shows a capture rate that an interval of that width can support**, and no claim is made. The random anchor itself captures 11/13 on the short side.

## 4. The verdict

- **Gate 2 is NOT PASSED:** the criterion can only be met nominally, in the episode view, where the independent events are far fewer than the episodes; in the 7 day cluster view the long side has too few clusters for any verdict and, on the short side, every baseline interval overlaps the random anchor's.
- **Gate 2 is NOT FAILED:** nothing in the data shows that R1 or R4 do worse than the criterion, and the criterion's own requirement (a capture rate an interval can support) cannot be tested with this many independent events.
- **The development data cannot show skill.** It is neither evidence that a gate works nor evidence that it does not.
- **The holdout is left unspent.** It has only 4 long and 5 short episodes (`docs/phase2_plan.md`, Open questions), and the plan's own rule says fewer than 4 episodes for the label used means no go; 4 and 5 cannot give a verdict either way. Evaluating it once would use up the only frozen sample for no answer. The holdout caveat also stands: it is frozen against fitting, but the price history including the 2026-08-22 event was already studied (`docs/phase2_plan.md`, Decisions, item 1).
- **The only informative out-of-sample test is paper trading** with the two frozen gates (`docs/frozen_gate_v0.md`, `config/frozen_gate_v0.json`): R1 and R4, side by side, evaluated separately, no combined gate, for at least 8 weeks, with a period without a risk episode extended.
- **The project is a prototype with validation in progress.** No real money, and no claim that the gate protects anyone.

## 5. Sources of the numbers

| Number | Source file |
|---|---|
| Gate 2 criterion (50 percent, 25 percent, 20 points) | `docs/phase2_plan.md`, section 11 |
| Episode-view captures, random gate, stay-out and caution shares, anchors | `docs/phase2_gate2_baselines.md`, section 3 |
| 5 long and 20 short episodes; 95,905 decision times | `docs/phase2_gate2_baselines.md`, sections 2 and 3 |
| 3 long and 13 short 7 day clusters; 5 and 20 under the 24 hour gap | `docs/phase2_cluster_sensitivity.md`, section 3 |
| 7 day cluster captures and intervals | `docs/phase2_cluster_sensitivity.md`, section 4 |
| No baseline separates from the random anchor | `docs/phase2_cluster_sensitivity.md`, section 5 |
| Holdout 4 long and 5 short episodes | `docs/phase2_plan.md`, Open questions |
| Frozen gate definitions, cut-offs, kill criteria | `docs/frozen_gate_v0.md`, `config/frozen_gate_v0.json` |

## Decisions

**Decided by the user (2026-12-12, proposed by Claude, approved by the user):** the two frozen gates R1 and R4 for paper trading, evaluated separately and never combined; R2 and R3 not used; the cut-offs computed once from the development data and then stored.

**This document records, it does not decide:** that Gate 2 is neither passed nor failed, that the holdout stays unspent and that paper trading is the only informative test. These follow from the numbers above; the user confirms them by approving this document.

**OPEN (not decided):**

- How the plan's kill criteria are applied when the independent cluster count is this small (they were written for episode counts).
- Whether a later, larger dataset (more months of the recorder's data) should be used for a new Gate 2 attempt with a new frozen rule, and under which new trial rows.

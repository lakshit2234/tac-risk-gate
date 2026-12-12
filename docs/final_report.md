# Final report: tac-risk-gate (status at 2026-12-12)

**Written for the project owner's records and for showing the project to others.** It is a prototype under paper validation. **It is not a validated gate.** Nothing here claims skill, edge, profit or accuracy, and nothing here is investment advice. Every number below is copied from the file named in brackets after it; a number with no source was left out.

## 1. Question and scope

- **Question:** can a simple rule tell, at a given 5-minute moment, that holding leveraged exposure in TACUSDT perpetual futures is too risky? The output is one of clear, caution or stay out, long and short separate [CLAUDE.md, docs/phase2_plan.md].
- **It is not a price predictor.** It never places orders; market data is read-only and public [CLAUDE.md].
- **Risk defaults of the project:** spot first, leverage cap 3x, isolated margin only, 1% risk per trade, stop-loss set at entry [CLAUDE.md].
- **Primary label:** a 24-hour horizon with a 30 percent adverse move. The 4-hour / 20 percent and 1-hour / 20 percent views are reported only and never used to select anything [docs/phase2_plan.md, Decisions].
- **Out of scope:** forecasting direction, order code, any real-money trading.

## 2. Data and its known problems

- **Binance TACUSDT perpetual 1m klines:** 707,389 rows, 2025-07-15 10:30 to 2026-11-18 16:18 UTC, 5,814 zero-volume candles, quality check PASS [docs/gate1_summary.md, docs/quality_klines_report.md].
- **Bybit 1m klines:** used as a cross-check only. 123,561 of 707,404 candles have zero volume, so a Bybit close may be stale [docs/phase2_plan.md, Open questions]. Closes differ by more than 1% in 328 minutes [docs/gate1_summary.md].
- **Binance funding:** 2,947 rows with one 8 h gap, 2026-06-24 00:00 to 08:00 UTC [docs/gate1_summary.md].
- **Forward recorder:** Binance keeps only the latest 30 days of open interest, long/short ratio and taker data, so a recorder collects them from 2026-10-19. Gaps in it are permanent once the history window has passed [docs/gate1_summary.md, src/tacgate/data/recorder.py]. On 2026-12-12 the recorder backfill failed with HTTP 400 because its start sat at the 30-day edge. It was fixed with a safety margin, and the last row before the recorder stopped was 2026-11-21 19:50 UTC [docs/experiment_log.md].
- **Bulk archive metrics:** open interest and ratios from the Binance bulk archive are only candidates. Values before 2026-07-12 are an unverified era (73.4% of the file) and the series has regime shifts around 2026-07-12 and 2026-11-16 [docs/gate1_summary.md]. None of it is used by the frozen gates.
- **Not used:** the bulk taker ratio (taker flow would come from our own klines) [docs/gate1_summary.md].
- **No spot market was found:** the Binance spot request for TACUSDT returned HTTP 400, so a spot-versus-perp test could not be run [docs/gate1_summary.md].
- **DeFiLlama price refresh failed on 2026-12-12 with HTTP 400** (response body not shown, not diagnosed). DeFiLlama price is a cross-check only and feeds no rule [docs/experiment_log.md].
- **Few independent events:** the curated big events group into 7 episodes (2025-10-10, 2025-11-26, 2026-05-11, 2026-06-29, 2026-07-07, 2026-08-22, 2026-08-26). More days of history do not add independent episodes [docs/gate1_summary.md].
- **Not verified by the owner:** every web-sourced fact in `data/static/` and every source in `literature_scan.md` was read by Claude Code and not independently checked [docs/gate1_summary.md].

## 3. Look-ahead discipline

- **Known-time rules:** a 1m kline is known at its open + 60 seconds; funding at its fundingTime; daily external rows (CoinGecko, DeFiLlama) at timestamp + 24 h; backfilled recorder rows at timestamp + 10 minutes [docs/gate1_summary.md, docs/phase2_features_check.md].
- **Decision times** are every 5 minutes. At decision time t the candle that closed at t is the newest one used. The candle that opens at t is never used [docs/phase2_features_check.md].
- **A missing minute makes a feature NaN.** Nothing is filled, imputed or interpolated [docs/phase2_features_check.md].
- **Mandatory look-ahead test:** every feature builder needs an automated test that a feature value at t does not change if the data after t are cut or replaced [docs/phase2_plan.md, section 7].
- **Training rows** for a test month must have their label known at or before the start of that month (an embargo error is raised otherwise) [docs/phase2_walkforward_check.md].
- **The live runner uses the same feature code** and refuses to use a still-forming candle [docs/live_runner.md].

## 4. Labels and periods

- **Label:** over the next H hours, a long risk event is a fall of at least x from the close at t, a short risk event is a rise of at least x. It is measured on Binance last-price klines, which is a proxy: mark-price klines are not downloaded [docs/phase2_plan.md, section 2].
- **Counts:** 141,189 valid decision times for the 24 h label. At 24 h / 30 percent there are 11 long and 28 short episodes in total [docs/phase2_plan.md, section 2]. One fall makes many consecutive decision times positive, so the episode count is the honest sample size [docs/phase2_plan.md].
- **Development period:** decision times up to 2026-07-31 00:00 UTC. **Embargo:** 24 hours. **Holdout:** from 2026-08-01 00:00 UTC, end open [docs/phase2_plan.md, Decisions]. Development holds 7 long and 23 short episodes at 24 h / 30 percent; the holdout holds 4 long and 5 short [docs/phase2_plan.md, Open questions].
- **The holdout is frozen against fitting but not unseen:** the price history including the 2026-08-22 event was already studied. Paper trading is the only truly out-of-sample test [docs/phase2_plan.md, Decisions, item 1].
- **The token cliff is 2026-07-15** (TGE + 12 months). About 42 percent of supply starts vesting then. Development data is mostly before it and the holdout entirely after it, so results are also reported split at that date [docs/phase2_plan.md, Open questions]. After the cliff the short side has 1 episode in the development test months [docs/phase2_plan.md, Open questions].

## 5. Evaluation design

- **Walk-forward** by calendar month. The first test month is 2025-09 and the test months stop at the development end [docs/phase2_walkforward_check.md].
- **Primary alarm:** state 2 (stay out). Primary lead window 1 hour; 15 minutes and 4 hours are reported only [docs/phase2_walkforward_check.md].
- **Random anchor:** a gate's own alarm series shifted circularly, 1000 shifts, seed 20261121, reported as its median and 2.5 / 97.5 percent values [docs/phase2_walkforward_check.md].
- **Intervals:** two-sided 95 percent exact Clopper-Pearson. A part with fewer than 4 episodes prints TOO FEW instead of a verdict [docs/phase2_walkforward_check.md].
- **Trial log:** every variant is written to `docs/trial_log.csv` before it is evaluated. More than 50 trials before the holdout is evaluated would make every result exploratory only [docs/phase2_plan.md, sections 5 and 11]. The trial count is now 9 [docs/frozen_gate_v0.md].
- **Cluster view:** later episodes of one burst are not independent events. Under a 24 hour chaining gap there are 5 long and 20 short clusters in the primary view. Under the 7 day gap, fixed on 2026-12-12 as a sensitivity view only, there are 3 long and 13 short [docs/phase2_cluster_sensitivity.md].
- **Remaining move** after the first alarm is a reported-only metric [docs/phase2_cluster_metrics.md].

## 6. Baseline results (descriptive facts, no claim)

Four plain percentile rules were run on the development test months 2025-09 to 2026-07 (95,905 decision times). Primary view 24 h / 30 percent, lead 60 minutes, alarm = stay out, whole test period [docs/phase2_gate2_baselines.md, sections 2 and 3]. **No rule was chosen.**

| Gate | Side | Episodes | Capture rate (95% interval) | Random gate: median [2.5%, 97.5%] | Stay-out share | Caution share |
|---|---|---|---|---|---|---|
| R1 realized_volatility | long | 5 | 5/5 = 100% [48%, 100%] | 0% [0%, 40%] | 6.2% | 4.3% |
| R1 realized_volatility | short | 20 | 17/20 = 85% [62%, 97%] | 5% [0%, 25%] | 6.2% | 4.3% |
| R2 funding_extreme | long | 5 | 0/5 = 0% [0%, 52%] | 0% [0%, 40%] | 8.8% | 22.5% |
| R2 funding_extreme | short | 20 | 7/20 = 35% [15%, 59%] | 45% [25%, 70%] | 44.9% | 10.6% |
| R3 exchange_gap | long | 5 | 3/5 = 60% [15%, 95%] | 0% [0%, 60%] | 9.3% | 7.0% |
| R3 exchange_gap | short | 20 | 7/20 = 35% [15%, 59%] | 10% [0%, 30%] | 9.3% | 7.0% |
| R4 price_cascade | long | 5 | 5/5 = 100% [48%, 100%] | 0% [0%, 60%] | 5.5% | 4.3% |
| R4 price_cascade | short | 20 | 19/20 = 95% [75%, 100%] | 10% [0%, 30%] | 5.2% | 4.2% |
| always stay out (anchor) | long | 5 | 5/5 = 100% [48%, 100%] | 100% [100%, 100%] | 100.0% | 0.0% |
| always stay out (anchor) | short | 20 | 20/20 = 100% [83%, 100%] | 100% [100%, 100%] | 100.0% | 0.0% |
| random (anchor) | long | 5 | 4/5 = 80% [28%, 99%] | 80% [20%, 100%] | 10.0% | 10.0% |
| random (anchor) | short | 20 | 16/20 = 80% [56%, 94%] | 70% [45%, 90%] | 9.8% | 10.0% |

- **R2's stay-out share is high because of ties,** not a bug: funding sits at one floor value, 0.00005, in about 58 percent of the funding rows [docs/phase2_gate2_baselines.md, section 9].
- **R3 depends on the open zero-volume Bybit issue** [docs/phase2_plan.md, Open questions].
- **A high capture alone is not skill:** the always-stay-out anchor captures everything at a stay-out share of 100.0% [docs/phase2_gate2_baselines.md].
- **7-day cluster view, primary 24 h / 30 percent** [docs/phase2_cluster_sensitivity.md, section 4]:

| Gate | Side | 7-day cluster capture (95% interval) |
|---|---|---|
| T0003 random | long | 3/3 = 100% [29%, 100%] |
| T0004 R1 realized_volatility | long | 3/3 = 100% [29%, 100%] |
| T0007 R4 price_cascade | long | 3/3 = 100% [29%, 100%] |
| T0003 random | short | 11/13 = 85% [55%, 98%] |
| T0004 R1 realized_volatility | short | 11/13 = 85% [55%, 98%] |
| T0007 R4 price_cascade | short | 12/13 = 92% [64%, 100%] |

The report's own statement: no baseline's 7-day interval stays clear of the random anchor's [docs/phase2_cluster_sensitivity.md, section 5].

## 7. Why Gate 2 is neither passed nor failed

- **What Gate 2 required:** the best rule captures at least 50 percent of the 30 percent / 24 h episodes while spending at most 25 percent of the time in caution or stay out, and beats the random gate's capture by at least 20 percentage points [docs/phase2_plan.md, section 11].
- **Not passed:** the criterion is met only nominally, in the episode view, where the independent events are far fewer than the episodes. In the 7-day cluster view the long side has too few clusters (3, TOO FEW) and on the short side every baseline interval overlaps the random anchor's [docs/gate2_verdict.md].
- **Not failed:** nothing shows that R1 or R4 do worse than the criterion, and the data cannot test a capture rate to that precision [docs/gate2_verdict.md].
- **The development data cannot show skill.** The holdout (4 long, 5 short episodes) cannot give a verdict either, so it is left unspent [docs/gate2_verdict.md].
- **The only informative out-of-sample test left is paper trading** with the two frozen gates [docs/gate2_verdict.md].

## 8. Frozen specification and pre-registration

- **Two separate gates, no combined gate** [docs/frozen_gate_v0.md]:
  - R1 realized_volatility: `rv_1h`, high tail, the same state for long and short.
  - R4 price_cascade: long `drawdown_1h`, low tail; short `runup_1h`, high tail.
  - R2 and R3 are not used (R2: ties at the funding floor; R3: the open zero-volume Bybit issue).
- **Cut-offs** were computed once from development data only (decision times 2025-07-15 11:30 to 2026-07-31 00:00 UTC, NaN rows dropped), with the percentile definitions of `rules_baseline.py`, and stored as plain numbers [config/frozen_gate_v0.json, docs/frozen_gate_v0.md]:

| Gate | Side | Feature, tail | Caution cut-off | Stay-out cut-off | Rows |
|---|---|---|---|---|---|
| R1 | long and short | `rv_1h`, high | 0.003817624588755898 | 0.005183718765719159 | 109,590 |
| R4 | long | `drawdown_1h`, low | -0.026760563380281654 | -0.03792275000560674 | 109,591 |
| R4 | short | `runup_1h`, high | 0.02766476810414975 | 0.0402945908326755 | 109,591 |

- **Integrity:** SHA-256 `d29d3337d6406541052de1604e586c3707d3043c2a3354199706938389b17e35`. A test fails if the file changes. Any change needs a new spec version and a new trial row [docs/frozen_gate_v0.md].
- **Pre-registration:** the git commit time of the commit that added the spec is the pre-registration time. Trials `T0008` and `T0009` (family `frozen_gate_v0`) were logged and not evaluated [docs/frozen_gate_v0.md, docs/trial_log.csv].
- **Caveat:** the cut-offs come from mostly pre-cliff data, so the paper stay-out share may differ from development [docs/frozen_gate_v0.md].

## 9. The live runner

- `python -m tacgate.gate.live init / run-once / run / status` computes the R1 and R4 states every 5 minutes from Binance 1m klines only, and appends them to `data/paper/gate_states.csv` (append-only, no duplicates, not committed) [docs/live_runner.md].
- **After offline time it catches up** from public klines and logs every missed decision time; rows computed late show `late_seconds` [docs/live_runner.md].
- **It refuses to run** if the spec hash differs from the one in `paper_start.json`, in `docs/frozen_gate_v0.md` or in the last log row [docs/live_runner.md].
- **Paper start:** 2026-12-12 09:30:00 UTC, with the spec hash above [data/paper/paper_start.json].
- **Known limitation:** `status` computes shares over all logged rows, including rows with `data_complete=false`, which can bias the kill-rule check slightly low. A split by `data_complete` is a known follow-up [docs/live_runner.md].
- **What the log claims:** nothing about skill. It does not match episodes or measure capture [docs/live_runner.md].

## 10. Paper-trading plan and kill rules

- **Minimum 8 weeks.** Stop if the time in stay out is above 50 percent. A period with no risk episode shows false alarms only and must be extended [docs/frozen_gate_v0.md, config/frozen_gate_v0.json].
- **No paper drawdown stop:** the plan's drawdown stop is not used because the gates carry no capital [docs/frozen_gate_v0.md, Decisions].
- **A risk episode in paper trading** is the same 24 h / 30 percent definition, long and short separate [docs/frozen_gate_v0.md].
- **A false alarm:** a stay-out spell is a false alarm if no episode of the same side begins within 24 hours after the spell's first decision time [docs/frozen_gate_v0.md, Decisions].
- **Metrics reported at the end:** episodes; clusters with the 7-day gap; capture with two-sided Clopper-Pearson intervals; stay-out share; false alarms; remaining move; always per gate and per side [docs/frozen_gate_v0.md].
- **No real money** before the paper period ends and the owner has resolved the legality and tax of crypto futures in India and has read the Binance TACUSDT contract specification [docs/frozen_gate_v0.md].

## 11. Open and unverified items

Copied from the documents; none is resolved here.

- **The kill criteria with so few clusters:** how they apply when the independent cluster count is this small [docs/gate2_verdict.md, docs/phase2_plan.md].
- **Whether 7 days is the right chaining scale** (fixed in advance, not tuned) [docs/phase2_cluster_sensitivity.md].
- **Whether a later, larger dataset should be used** for a new Gate 2 attempt with a new frozen rule and new trial rows [docs/gate2_verdict.md].
- **Whether the holdout is ever evaluated.** It is left unspent for now [docs/frozen_gate_v0.md].
- **Mark price vs last price:** the label should be re-checked once mark-price klines are downloaded. Whether liquidation uses mark or last price for TACUSDT is not verified [docs/phase2_plan.md, section 2; docs/gate1_summary.md].
- **The Binance TACUSDT contract specification** (maintenance margin, liquidation price) is an open item for the owner [docs/phase2_plan.md, Decisions, item 5].
- **India:** legality and tax treatment of crypto futures, not researched [docs/gate1_summary.md].
- **Zero-volume Bybit candles** may make `bybit_gap` show a gap that is not a real price difference [docs/phase2_plan.md].
- **Listing-week behaviour:** development data includes the listing week, so any rule using volume or range features must also be reported without the first 7 days after listing [docs/phase2_plan.md].
- **Capture does not measure how much of the move was still ahead** when the alarm came; for R4 the alarm is triggered by the start of the same move [docs/phase2_plan.md, docs/phase2_cluster_metrics.md].
- **Funding staleness:** the latest funding rate is held until the next funding time, with no age limit [docs/phase2_gate2_baselines.md].
- **Cause of the 2026-07-12 and 2026-11-16 shifts** in the bulk metrics is unknown [docs/gate1_summary.md].
- **Unlock calendar** is unknown; third-party trackers disagree [docs/gate1_summary.md].
- **Everything web-sourced** in `data/static/` and `literature_scan.md` is unchecked by the owner [docs/gate1_summary.md].
- **The recorder quality report** should be regenerated before it is cited as current [docs/gate1_summary.md].
- **The DeFiLlama price refresh failure** is not diagnosed [docs/experiment_log.md].

## 12. What would count as success and failure at the end of paper trading

- **Failure is pre-registered.** The paper period fails if the stay-out share goes above 50 percent, or if the project is stopped under the kill rules of section 10 [docs/frozen_gate_v0.md]. A period with no risk episode is neither success nor failure: it must be extended [docs/frozen_gate_v0.md].
- **No numeric success threshold has been pre-registered.** The documents list the metrics to report (section 10) but no capture or false-alarm level that would count as a pass. **OPEN (proposal, not decided):** the owner declares such a threshold in writing before looking at paper results, and states in advance how it applies when the number of independent clusters is small.
- **Honest limit:** with so few independent episodes, even the paper result may be unable to show that a gate works [docs/gate2_verdict.md, docs/phase2_plan.md]. The most the end of paper trading can say is what the two frozen gates did, with their intervals.

## 13. Next steps

- Keep the live runner and the forward recorder running; check the stay-out share after the first week [docs/frozen_gate_v0.md, docs/live_runner.md].
- Split the `status` shares by `data_complete` [docs/live_runner.md].
- Declare a success threshold in writing before the paper results are read (section 12).
- Resolve the owner's non-code items (India legality and tax, the contract specification) before any real money [docs/frozen_gate_v0.md].
- Diagnose the DeFiLlama price refresh failure and regenerate the recorder quality report [docs/experiment_log.md, docs/gate1_summary.md].
- Gate 4 is not started.

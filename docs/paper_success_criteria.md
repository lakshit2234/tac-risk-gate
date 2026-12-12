# Paper-trading success criteria (pre-registered)

**Decided by the user on 2026-12-12, before any paper-trading result was read. Commit time is the pre-registration time.**

These criteria judge the two frozen gates of `docs/frozen_gate_v0.md` (R1 realized_volatility and R4 price_cascade) at the end of paper trading. The numbers 50, 95, 15, 4 and 75 percent below were **fixed in advance and may not be changed after any result is read.** A change after that point would be a new logged version of the criteria, not an edit of this file.

## 1. Scope

- **Per gate and per side, separately:** R1 long, R1 short, R4 long, R4 short. R1 uses the same state for long and short, but its two sides are still judged separately. **No pooling and no combined gate.**
- **Evaluated once, at the end of the paper period** (minimum 8 weeks, `config/frozen_gate_v0.json`, `docs/frozen_gate_v0.md`). The log `data/paper/gate_states.csv` is not read before then for any success claim. `status` may be used to watch the kill rule only (`docs/live_runner.md`).
- **Descriptive only.** No significance claim is made anywhere.
- **Definitions are not repeated here.** They are in: the risk episode (24 h horizon, 30 percent adverse move, long and short separate, episode and event time as in the harness) in `docs/frozen_gate_v0.md` section 6 and `docs/phase2_plan.md` section 2; the lead window and the capture rate in `docs/phase2_plan.md` section 4 (primary lead window 1 hour, decision times in [event time - 1 h, event time - 5 min]); the false alarm in `docs/frozen_gate_v0.md` (Decisions, item 1); expected rows, `data_complete` and stay-out share in `docs/live_runner.md`.

## 2. The outcomes

### (1) FAIL, if any of these holds

- The **stay-out time share is above 50 percent** (the kill rule already in `config/frozen_gate_v0.json`).
- The **logged rows are below 95 percent of the expected rows** (`docs/live_runner.md`, status: rows expected).
- **`data_complete` is below 95 percent** of the logged rows.

The two data conditions are about the runner's log, which is shared by all four sides. If one fails, all four sides fail on data.

### (2) INCONCLUSIVE, for a side with fewer than 4 same-side episodes

Extend the paper period. **Make no claim** for that side. Episodes are counted per side (a long side is judged on long episodes only).

### (3) TOO RESTRICTIVE, if the stay-out share is above 15 percent of the time

The gate is not useful as a gate. Any change is a **new logged version** (new spec version, new hash, new trial row), **never an edit of v0** (`docs/frozen_gate_v0.md`, section 3).

### (4) CONSISTENT WITH USEFULNESS, NOT PROVEN

For a side with **4 or more episodes**, when **both** hold:

- **at least 75 percent of the episodes** had stay out at or before the event time within the 1 hour lead window; and
- **the stay-out share is at most 15 percent.**

**Always also report, for every side, whatever the outcome:**

- the random-shift comparison, the same method as `docs/phase2_walkforward_check.md` (the gate's own series shifted circularly inside the period, 1000 shifts, seed 20261121);
- false-alarm spells per week (false alarm as in `docs/frozen_gate_v0.md`);
- lead times (`docs/phase2_plan.md`, section 4);
- the episodes, the clusters with the 7 day gap and the capture with two-sided Clopper-Pearson intervals, as listed in `docs/frozen_gate_v0.md`, section 7.

**No significance claim** is made from any of them.

### How the outcomes combine

- **The share and data conditions need no episodes.** FAIL (1) and TOO RESTRICTIVE (3) are decided from the stay-out share and the data completeness alone, for every side, even when the side has fewer than 4 episodes.
- **FAIL comes first.** A side that fails (1) is reported as FAIL, whatever else holds.
- **Otherwise, a side above 15 percent is TOO RESTRICTIVE,** a side with fewer than 4 episodes is INCONCLUSIVE, and a side that passes neither of those and meets (4) is CONSISTENT WITH USEFULNESS, NOT PROVEN.
- A side with 4 or more episodes that meets the share limit but not the 75 percent capture level gets no label of usefulness: it is reported as NOT CONSISTENT WITH USEFULNESS at this level, with the numbers.

## 3. What a good outcome does and does not mean

**(5) Even if (4) is met, the gate is NOT validated.** It only allows **considering Gate 4** (tiny size, no leverage), and only after **both** of these have happened:

- the owner has read the Binance TACUSDT contract specification (maintenance margin; whether liquidation uses the mark or the last price); and
- the owner has resolved the legality and the tax treatment of crypto futures in India.

## 4. Plain limits

- **8 weeks give few episodes.** At least 4 episodes per side are needed for any label other than INCONCLUSIVE, and even 4 or 5 episodes give wide intervals (`docs/gate2_verdict.md`, `docs/phase2_plan.md`, section 4).
- **This test is descriptive.** It describes what two frozen rules did in one short period. It does not prove that a gate works.
- **A period without a risk episode** shows false alarms only and must be extended (`docs/frozen_gate_v0.md`).
- **The cut-offs come mostly from before the 2026-07-15 cliff,** so the stay-out share in paper trading may differ from the development one (`docs/frozen_gate_v0.md`).
- **The 75 and 15 percent numbers** were fixed in advance and **may not be changed after results are read.**

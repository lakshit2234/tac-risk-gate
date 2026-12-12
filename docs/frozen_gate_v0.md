# Frozen gate specification v0 (pre-registered for paper trading)

This is a **prototype with validation in progress.** The two gates below are frozen so that paper trading, the only informative out-of-sample test left (`docs/gate2_verdict.md`), judges exactly what was written down before it started. Nothing here says the gates work.

## 1. The two gates

Fixed by the user on 2026-12-12 (proposed by Claude, approved by the user). State: 0 = clear, 1 = caution, 2 = stay out. A NaN feature gives state 0. The two gates run side by side and are **evaluated separately. There is no combined gate.**

- **R1 realized_volatility:** feature `rv_1h`, high tail; the same state for long and short.
- **R4 price_cascade:** long side: `drawdown_1h`, low tail (a big fall); short side: `runup_1h`, high tail (a big rise).
- **Not used:** R2 funding_extreme (ties at the funding floor value make its stay-out share depend on the tie, not on the percentile) and R3 exchange_gap (it depends on the open zero-volume Bybit issue).

Feature definitions are those of `src/tacgate/phase2/features_klines.py` (the code in `src/tacgate/gate/spec.py` imports that module and does not copy them). Long and short are never pooled.

## 2. The cut-offs (plain numbers, never recomputed)

Computed **once**, by `python -m tacgate.gate.build_spec compute`, from the development data only: decision times from 2025-07-15 11:30:00 UTC to 2026-07-31 00:00:00 UTC (the development end, 2026-07-31 00:00 UTC), rows with a NaN feature dropped, the Binance last-price 1m klines cut before 2026-08-01 00:00 UTC. The percentile definitions are those of `rules_baseline.py` (`numpy.percentile`, linear interpolation): stay out at or beyond the 95th percentile (high tail) or the 5th (low tail), caution at or beyond the 90th or the 10th.

| Gate | Side | Feature, tail | Caution cut-off | Stay-out cut-off | Development rows used |
|---|---|---|---|---|---|
| R1 realized_volatility | long | `rv_1h`, high tail | 0.003817624588755898 | 0.005183718765719159 | 109,590 |
| R1 realized_volatility | short | `rv_1h`, high tail | 0.003817624588755898 | 0.005183718765719159 | 109,590 |
| R4 price_cascade | long | `drawdown_1h`, low tail | -0.026760563380281654 | -0.03792275000560674 | 109,591 |
| R4 price_cascade | short | `runup_1h`, high tail | 0.02766476810414975 | 0.0402945908326755 | 109,591 |

High tail: state 2 if x is at or above the stay-out cut-off, else 1 if at or above the caution cut-off, else 0. Low tail: state 2 if x is at or below the stay-out cut-off, else 1 if at or below the caution cut-off, else 0.

These cut-offs differ from the month-by-month cut-offs in `docs/phase2_gate2_baselines.md` (section 7), which were fitted on each test month's training rows; the frozen ones use all development rows once.

## 3. Integrity

The specification is `config/frozen_gate_v0.json`. Its SHA-256 (with line endings normalised to LF, so a Windows checkout gives the same value):

```
sha256: d29d3337d6406541052de1604e586c3707d3043c2a3354199706938389b17e35
```

`tests/test_frozen_gate.py` fails if the file changes (the hash is also written in that test). **Any change needs a new spec version (a new file, never an edit of this one), a new hash, and a new trial row in `docs/trial_log.csv`.** `build_spec` refuses to overwrite an existing file.

## 4. Pre-registration

The **git commit time of the commit that adds this file and the JSON is the pre-registration time.** Before that commit the gates are not frozen. The trial log rows `T0008` and `T0009` (family `frozen_gate_v0`, horizon 24, threshold 0.3) were appended and **not evaluated**: their development result reference is "none, not evaluated; paper trading is the evaluation". The trial count is now 9.

## 5. Kill criteria for paper trading (also plain fields in the JSON)

- Minimum 8 weeks of paper trading.
- Stop if the time in stay out is above 50 percent.
- A period with no risk episode shows false alarms only; it proves nothing about capture and must be extended.
- No real money before the paper period ends **and** the user has resolved the legality and tax treatment of crypto futures in India **and** has read the Binance TACUSDT contract specification (maintenance margin; whether liquidation uses mark or last price).

## 6. What counts as a risk episode in paper trading

The same definition as the development labels: a 24-hour horizon with a 30 percent adverse move on the Binance last-price klines (`docs/phase2_plan.md`, section 2), **long and short separate**, events counted as in the harness. The primary lead window is 1 hour (capture = stay out at some decision time, every 5 minutes, in the hour before the event time).

## 7. Metrics to report at the end

Per gate (R1 and R4 separately) and per side (long and short separately), never pooled:

1. **Episodes** (risk episodes in the paper period).
2. **Clusters with the 7 day chaining gap** (the definition of `docs/phase2_cluster_sensitivity.md`); the 24 hour gap is shown next to it.
3. **Capture** of the first episode of each cluster and of all episodes, with two-sided 95 percent exact Clopper-Pearson intervals and TOO FEW under 4 clusters.
4. **Stay-out share** (share of decision times in state 2); caution share next to it.
5. **False alarms:** continuous stay-out spells that no episode of the same side followed, as decided in the Decisions section below.
6. **Remaining move** after the first alarm, as defined in `docs/phase2_cluster_metrics.md` (reported only).

## Decisions

**Decided by the user on 2026-12-12** (proposed by Claude, approved by the user):

1. **False alarm:** a stay-out spell is a false alarm if no episode of the same side (24 h horizon, 30 percent adverse move) begins within 24 hours after the first decision time of that spell.
2. **No paper drawdown stop.** The paper drawdown stop from the plan is not used, because the gates carry no capital. The kill rules are the ones in the JSON: time in stay out above 50 percent; minimum 8 weeks; a period with no risk episode must be extended.
3. **Gate 2 wording:** the wording that quotes both the stay-out and the caution shares (`docs/gate2_verdict.md`) is accepted.
4. Two separate gates R1 and R4, no combined gate; R2 and R3 not used; cut-offs computed once from the development data with the `rules_baseline.py` percentile definitions, then stored as plain numbers and never recomputed; the kill criteria in section 5.

**OPEN (not decided):**

- The cut-offs come from the 2025-07 to 2026-07 development data, mostly before the 2026-07-15 cliff, so the stay-out share in paper trading may differ from the 6 percent seen in development. Check it after the first week. The 50 percent kill rule applies.
- Whether the holdout is ever evaluated. It is left unspent for now (`docs/gate2_verdict.md`); nothing here decides to evaluate it.

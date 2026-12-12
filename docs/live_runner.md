# Live paper-trading gate runner

**A prototype under paper validation. The log is not evidence that a gate works.** It records what the two frozen gates (`config/frozen_gate_v0.json`, `docs/frozen_gate_v0.md`) say at every 5-minute decision time, so paper trading judges exactly what was pre-registered. It places no orders, uses no API key and reads only public Binance klines.

## Commands (Windows, from `D:\TAC GATE\tac-risk-gate`)

```
python -m tacgate.gate.live init        # once: writes data/paper/paper_start.json
python -m tacgate.gate.live run-once    # catch up, log up to the latest completed decision time, exit
python -m tacgate.gate.live run         # loop: run-once every 5 minutes (10 s after each boundary); Ctrl+C stops it
python -m tacgate.gate.live status      # read-only summary
```

- **init** writes `paper_start_utc` (the next 5-minute boundary after now), the SHA-256 of the spec and the git commit. It never overwrites an existing file and refuses any start before 2026-12-12 00:00 UTC. The runner computes decision times only at or after `paper_start_utc`.
- **Every start** recomputes the SHA-256 of `config/frozen_gate_v0.json` (line endings ignored) and compares it with `paper_start.json`, the hash written in `docs/frozen_gate_v0.md` and the last logged row; the loader must also validate the file. Any mismatch: it refuses to run and says why.
- **Catch-up:** after the laptop was off, `run-once` and `run` fetch the public 1m klines from the first missing decision time (minus the 61-candle window and a margin) and log every missed decision time in order, paging at the API limit of 1500 candles. A 418 (IP ban) stops everything without retrying; 429 and network errors are retried with back-off and then logged to `data/paper/live_errors.log` (ten failed cycles in a row stop the loop).

## What the runner computes

At each 5-minute boundary t it uses only 1m candles with open time + 60 s at or before t (the candle that closes at t is the newest; the still-forming candle is never used, and a decision time is logged only when the candle closing at t has been fetched). The features come from `tacgate.phase2.features_klines.build_features` (`rv_1h`, `drawdown_1h`, `runup_1h`, Binance klines only) and the states from `tacgate.gate.spec.gate_states`, the same code the batch tests use. R1 and R4 are separate gates; long and short are separate; there is no combined state.

## The log: `data/paper/gate_states.csv`

Append-only, one row per decision time, never rewritten, no duplicates (a second run adds nothing). `data/paper/` is git-ignored.

| Column | Meaning |
|---|---|
| `decision_time_utc` | the 5-minute decision time |
| `r1_rv_1h`, `r1_state` | R1 feature and state (the same for long and short) |
| `r4_long_drawdown_1h`, `r4_long_state` | R4 long side (low tail) |
| `r4_short_runup_1h`, `r4_short_state` | R4 short side (high tail) |
| `data_complete` | `true` if all 61 one-minute candles of the window exist |
| `computed_at_utc` | when the row was computed |
| `late_seconds` | computed_at minus decision time (catch-up rows are visibly late) |
| `spec_sha256` | hash of the frozen spec used |

States: 0 clear, 1 caution, 2 stay out. A window with a missing candle gives an empty feature (NaN), the state the frozen function returns for NaN (0) and `data_complete=false`; a missing candle is never filled.

## What the log does and does not claim

It is a record of gate states. It does **not** match episodes, measure capture or claim any skill: that is the paper-trading evaluation at the end (`docs/frozen_gate_v0.md`, section 7). `status` prints the kill-rule check on the stay-out share (above 50 percent) and nothing about performance. The cut-offs come from mostly pre-2026-07-15 data, so check the stay-out share after the first week.

## Safe operation

Run only one runner at a time. The runner does not touch the recorder or `data/raw`.

## Limitations

- `status` computes the stay-out and caution shares over all logged rows, including rows with `data_complete=false` (state 0 as returned by the spec function). This can bias the kill-rule check slightly low. A split by `data_complete` is a known follow-up.

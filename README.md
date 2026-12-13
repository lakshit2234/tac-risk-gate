# tac-risk-gate

A risk gate for **TACUSDT perpetual futures** (TAC Protocol). At each 5-minute decision time it says one of **clear / caution / stay out**, for the long side and the short side separately.

**It is not a price predictor.** It does not say where the price will go. It flags when conditions look too risky to hold leveraged exposure.

**It is a prototype under paper validation. It is not a validated gate.** Nobody should trade on it.

## Risks first

- **The gate is not shown to beat random.** On the development data the primary view has 3 long and 13 short independent clusters (7-day chaining), and no baseline separates from the random anchor (`docs/phase2_cluster_sensitivity.md`).
- **The holdout is unspent, and the price history was studied.** It holds only 4 long and 5 short episodes, so it cannot give a verdict. It is frozen against fitting but not unseen (`docs/gate2_verdict.md`, `docs/phase2_plan.md`).
- **Paper trading is the only out-of-sample test.** It needs at least 8 weeks, and a period with no risk episode shows false alarms only and must be extended (`docs/frozen_gate_v0.md`).
- **The cut-offs come mostly from before the 2026-07-15 token cliff.** The share of time in stay out may differ in paper trading from what development showed (`docs/frozen_gate_v0.md`).
- **Leverage can liquidate a position.** The label uses last-price klines as a proxy; whether the exchange liquidates on mark or last price for TACUSDT is not verified (`docs/phase2_plan.md`).
- **No real money before paper trading ends.** The owner must also read the Binance TACUSDT contract specification first (`docs/frozen_gate_v0.md`).
- **Legality and tax of crypto futures in India are the owner's open item.** They are not researched here (`docs/gate1_summary.md`).
- **Not financial advice.** Nothing in this repo is a recommendation to buy, sell or hold anything.

## Status

| Gate | State |
|---|---|
| Gate 1: data quality | **Passed.** The data is clean enough to start Phase 2, under fixed rules. It does not mean any edge exists (`docs/gate1_summary.md`). |
| Gate 2: development evidence | **Not passed and not failed.** The development data cannot show skill. It is not evidence that a gate works or does not work (`docs/gate2_verdict.md`). |
| Gate 3: paper trading | **Running since 2026-12-12 09:30 UTC** (`docs/frozen_gate_v0.md`, `docs/live_runner.md`). Two frozen gates, R1 and R4, evaluated separately. |
| Gate 4 | **Not started.** |

The criteria that will judge paper trading were fixed before any result was read: `docs/paper_success_criteria.md`.

## How it works, in five lines

1. **Data:** public Binance (and Bybit) TACUSDT klines and funding, plus a forward recorder for data Binance keeps for only about 30 days. Read-only, no API key.
2. **Labels:** a risk episode is a 30 percent adverse move within 24 hours, long and short separate (`docs/phase2_plan.md`).
3. **Rules:** R1 realized volatility (`rv_1h`) and R4 price cascade (long: a big 1-hour fall, short: a big 1-hour rise). Frozen cut-offs in `config/frozen_gate_v0.json`. No combined gate.
4. **Evaluation:** walk-forward on the development period, a trial log, a random anchor, exact intervals, a cluster view (`docs/phase2_gate2_baselines.md`).
5. **Live:** a runner appends the R1 and R4 states every 5 minutes to an append-only log (`data/paper/gate_states.csv`, not committed).

## How to run (Windows)

**What the repo defines for setup, and what it does not:**

- `requirements.txt` lists the packages used: pandas, requests, pytest, python-dotenv.
- `pyproject.toml` defines the package `tacgate` (src layout, Python 3.10 or newer). It lists no dependencies.
- It sets `pythonpath = ["src"]` for pytest, so `python -m pytest` finds `tacgate` **without any install**.
- `python -m tacgate...` outside pytest needs `tacgate` to be importable. The repo does **not** document an install step for that. The project's own `.venv` (git-ignored) has `tacgate` installed in editable mode, so the commands below work there. In a fresh environment, `python -m pip install -e .` is the standard way to install a package defined by this `pyproject.toml`; nothing else in the repo tells you to run it.
- A virtual environment is a suggestion, not a requirement of the repo.

From PowerShell, at the repo root. The path has a space, so keep the quotes:

```powershell
cd "D:\TAC GATE\tac-risk-gate"
python -m pip install -r requirements.txt    # only if the packages are missing
python -m pytest                             # offline tests

python -m tacgate.gate.live init       # once: writes data/paper/paper_start.json
python -m tacgate.gate.live run-once   # catch up and log, then exit
python -m tacgate.gate.live run        # loop every 5 minutes; Ctrl+C stops it
python -m tacgate.gate.live status     # read-only summary

python -m tacgate.data.recorder backfill   # history Binance still holds (about 30 days)
python -m tacgate.data.recorder run        # forward recorder, every 5 minutes
```

A static status page and how to preview and deploy it: `docs/web_dashboard.md`. How the page updates itself (publisher to a small public data repo): `docs/live_publishing.md`.

Details, log columns and limits: `docs/live_runner.md`. Run one runner and one recorder at a time. Do not change `config/frozen_gate_v0.json`: the runner refuses to start if its hash changes.

## Repo map

- `src/tacgate/data/`: fetchers, the forward recorder, data-quality checks.
- `src/tacgate/phase2/`: loaders, features, labels, walk-forward harness, baseline rules, cluster metrics.
- `src/tacgate/gate/`: the frozen spec loader (`spec.py`), the one-time cut-off builder (`build_spec.py`), the live runner (`live.py`).
- `config/frozen_gate_v0.json`: the frozen gate specification.
- `tests/`: pytest suite, offline.
- `data/`: raw and processed data and the paper log. Contents are not committed.
- `docs/gate1_summary.md`: data quality and known gaps.
- `docs/phase2_plan.md`: decisions, open questions, kill criteria.
- `docs/gate2_verdict.md`: why Gate 2 is neither passed nor failed.
- `docs/frozen_gate_v0.md`: the two frozen gates, hash, pre-registration.
- `docs/live_runner.md`: the live runner.
- `docs/final_report.md`: the full write-up.
- `docs/experiment_log.md` and `docs/trial_log.csv`: every experiment and every trial.
- `CLAUDE.md`: project rules and phases.

## What the log does and does not claim

The state log is a record of what two frozen rules said at each 5-minute time. It does **not** claim skill, edge, profit or accuracy. It does not match episodes or measure capture; that is done once, at the end of paper trading, with the metrics listed in `docs/frozen_gate_v0.md`. With so few independent episodes, even that end result may be unable to show that the gate works.

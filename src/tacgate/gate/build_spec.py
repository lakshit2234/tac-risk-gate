"""ONE-TIME computation of the frozen gate cut-offs (config/frozen_gate_v0.json). Not part of any live path; it refuses to overwrite an existing file.

Cut-offs come from the development klines only (decision times up to 2026-07-31 00:00 UTC; the klines are cut before the holdout first), rows with a NaN
feature dropped, with the exact percentile definitions of tacgate.phase2.rules_baseline (np.percentile, linear): stay out at or beyond the 95th (high tail) or
5th (low tail), caution at or beyond the 90th or 10th. The feature builder is tacgate.phase2.features_klines.build_features (not copied).

  python -m tacgate.gate.build_spec compute [--data-dir data/raw] [--out config/frozen_gate_v0.json]
  python -m tacgate.gate.build_spec log-trials      # appends the two frozen_gate_v0 rows to docs/trial_log.csv, once
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from tacgate.gate import spec as sp
from tacgate.phase2 import features_klines as fk
from tacgate.phase2 import labels as lb
from tacgate.phase2 import loaders as ld
from tacgate.phase2 import rules_baseline as rb
from tacgate.phase2 import walkforward as wf

FIXED_ON = "2026-12-12"
FAMILY = "frozen_gate_v0"
REPO = Path(__file__).resolve().parents[3]


def development_features(data_dir: Path):
    """Feature rows at decision times up to 2026-07-31 00:00 UTC, from the Binance klines cut BEFORE the holdout start (no later candle is used)."""
    b = ld.load_klines(Path(data_dir) / "binance_TACUSDT_1m.csv", "binance")
    b = b[b["ts_ms"] < lb.HOLDOUT_START_MS]
    return fk.development_rows(fk.build_features(b, None))


def cutoffs(x: np.ndarray, tail: str) -> tuple[float, float, int]:
    """(stay-out cut-off, caution cut-off, rows used): the percentile definitions of rules_baseline, NaN rows dropped."""
    x = np.asarray(x, dtype="float64")
    x = x[np.isfinite(x)]
    hi, lo = (rb.PCT_STAY_OUT_HIGH, rb.PCT_CAUTION_HIGH) if tail == sp.HIGH else (rb.PCT_STAY_OUT_LOW, rb.PCT_CAUTION_LOW)
    return float(np.percentile(x, hi)), float(np.percentile(x, lo)), int(len(x))


def _utc(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def build_spec(data_dir: Path) -> dict:
    dev = development_features(data_dir)
    rules = {}
    used_ms = []
    for rule, sides in sp.EXPECTED_FEATURES.items():
        rules[rule] = {"sides": {}}
        for side, (feat, tail) in sides.items():
            so, ca, n = cutoffs(dev[feat].to_numpy(), tail)
            rules[rule]["sides"][side] = {"feature": feat, "tail": tail, "caution_cutoff": ca, "stay_out_cutoff": so, "n_rows": n}
            used_ms += [int(dev.loc[np.isfinite(dev[feat]), "decision_ms"].min()), int(dev.loc[np.isfinite(dev[feat]), "decision_ms"].max())]
    return {
        "spec_version": sp.SPEC_VERSION,
        "created_utc": FIXED_ON,
        "fixed_by_user_on": FIXED_ON + " (proposed by Claude, approved by the user)",
        "description": "Two separate gates for paper trading, evaluated separately, never combined. State 0 = clear, 1 = caution, 2 = stay out; a NaN feature gives 0.",
        "state_rule": {"high_tail": "2 if x >= stay_out_cutoff, else 1 if x >= caution_cutoff, else 0",
                       "low_tail": "2 if x <= stay_out_cutoff, else 1 if x <= caution_cutoff, else 0",
                       "percentiles": {"high_tail": {"stay_out": rb.PCT_STAY_OUT_HIGH, "caution": rb.PCT_CAUTION_HIGH},
                                       "low_tail": {"stay_out": rb.PCT_STAY_OUT_LOW, "caution": rb.PCT_CAUTION_LOW},
                                       "method": "numpy.percentile (linear interpolation) over the development rows with a finite feature"}},
        "combined_gate": False,
        "rules": rules,
        "not_used": {"R2_funding_extreme": "ties at the funding floor value make its stay-out share depend on the tie, not on the percentile",
                     "R3_exchange_gap": "depends on the open zero-volume Bybit issue (17.5 percent of Bybit 1m candles have zero volume)"},
        "development_data": {
            "source": "data/raw/binance_TACUSDT_1m.csv (Binance last-price 1m klines), cut before 2026-08-01 00:00 UTC; features from tacgate.phase2.features_klines.build_features",
            "decision_time_first_utc": _utc(min(used_ms)), "decision_time_last_utc": _utc(max(used_ms)), "decision_time_last_ms": int(max(used_ms)),
            "decision_times_up_to_utc": "2026-07-31 00:00:00", "nan_rows_dropped": True},
        "described_for": {"horizon_h": 24, "threshold": 0.3, "lead_window_min": 60, "decision_grid_min": 5},
        "paper_trading_kill_criteria": {
            "min_weeks": 8,
            "stop_if_stay_out_share_above": 0.5,
            "no_risk_episode_period_must_be_extended": True,
            "no_real_money_before": ["the paper trading period has ended",
                                     "the user has resolved the legality and tax treatment of crypto futures in India",
                                     "the user has read the Binance TACUSDT contract specification"]},
    }


def write_spec(spec: dict, out: Path) -> None:
    out = Path(out)
    if out.exists():
        raise FileExistsError(f"{out} exists: the frozen spec is never overwritten; a change needs a new spec version and a new trial row")
    sp.validate(spec)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(spec, f, indent=2, ensure_ascii=False)
        f.write("\n")


def log_trials(trial_log: Path = wf.TRIAL_LOG, spec_file: str = "config/frozen_gate_v0.json") -> list[str]:
    """Append the two frozen_gate_v0 rows, once. They are not evaluated: paper trading is the evaluation."""
    import csv
    p = Path(trial_log)
    if p.exists() and any(r["family"] == FAMILY for r in csv.DictReader(open(p, encoding="utf-8", newline=""))):
        raise wf.HarnessError(f"the {FAMILY} trials are already in the trial log; they are logged once")
    ref = "none, not evaluated; paper trading is the evaluation"
    notes = f"frozen for paper trading, spec {spec_file} (version {sp.SPEC_VERSION}, {FIXED_ON}); not evaluated"
    return [
        wf.append_trial(FAMILY, "R1 realized_volatility, frozen cut-offs: rv_1h, stay out at or above its development 95th percentile, caution at or above the 90th; same state for long and short",
                        24, 0.3, "rv_1h", ref, notes, p),
        wf.append_trial(FAMILY, "R4 price_cascade, frozen cut-offs: long drawdown_1h low tail (5th/10th), short runup_1h high tail (95th/90th)",
                        24, 0.3, "drawdown_1h+runup_1h", ref, notes, p),
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="One-time frozen gate spec builder.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compute")
    c.add_argument("--data-dir", default=str(REPO / "data" / "raw"))
    c.add_argument("--out", default=str(sp.SPEC_PATH))
    sub.add_parser("log-trials")
    args = ap.parse_args(argv)
    if args.cmd == "compute":
        spec = build_spec(Path(args.data_dir))
        write_spec(spec, Path(args.out))
        print(json.dumps(spec["rules"], indent=2))
        print(json.dumps(spec["development_data"], indent=2))
        print("sha256", sp.sha256_of(Path(args.out)))
        return 0
    print("trial ids:", log_trials(REPO / wf.TRIAL_LOG))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

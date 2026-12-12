"""Exports a small, whitelisted status file for the static dashboard (site/, docs/web_dashboard.md). Read-only on the paper log.

Reads data/paper/paper_start.json, data/paper/gate_states.csv and config/frozen_gate_v0.json and writes ONE json file (default site/data/status.json) with an
explicit whitelist of fields. Nothing from data/raw, data/processed, the recorder or any kline is read; the lower bound of every date is paper_start_utc.
It refuses to export if the spec hash differs from paper_start.json, the pre-registered document or any logged row. PROTOTYPE under paper validation: it
reports states and shares only, no performance claim.

  python -m tacgate.gate.export_site [--out site/data/status.json]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

from tacgate.data import binance_klines as bk
from tacgate.gate import live
from tacgate.gate import spec as sp

REPO = live.REPO
DEFAULT_OUT = REPO / "site" / "data" / "status.json"
TARGET_WEEKS = 8
HOUR_MS = 3_600_000
DAY_MS = 86_400_000
WINDOWS = {"last_24h": DAY_MS, "last_7d": 7 * DAY_MS}
MIN_WINDOW_COVERAGE = 0.95  # a window share is null unless the paper period spans the window and at least this share of its decision times is logged
KILL_THRESHOLD = 0.5  # config/frozen_gate_v0.json: stop if the time in stay out is above 50 percent
SERIES = {  # key -> (spec rule, side, log state column, log value column, label)
    "R1": ("R1_realized_volatility", "long", "r1_state", "r1_rv_1h", "R1 realized volatility (long and short, same state)"),
    "R4_long": ("R4_price_cascade", "long", "r4_long_state", "r4_long_drawdown_1h", "R4 price cascade, long"),
    "R4_short": ("R4_price_cascade", "short", "r4_short_state", "r4_short_runup_1h", "R4 price cascade, short"),
}
FEATURE_WORDS = {"rv_1h": "1-hour volatility", "drawdown_1h": "1-hour drawdown", "runup_1h": "1-hour run-up"}
# the whitelist (the tests compare against these exactly)
TOP_KEYS = ("generated_utc", "paper_start_utc", "target_weeks", "earliest_end_utc", "days_elapsed", "rows_logged", "rows_expected", "rows_missing",
            "data_complete_share", "last_decision_time_utc", "gates", "kill_rule", "timeline", "spec_sha256")
GATE_KEYS = ("label", "feature", "tail", "state", "value", "caution_cutoff", "stay_out_cutoff", "reason", "shares")
SHARE_KEYS = ("all", "last_24h", "last_7d")
SHARE_VALUE_KEYS = ("caution", "stay_out")
KILL_KEYS = ("stay_out_share_threshold", "triggered")
POINT_KEYS = ("hour_utc", "worst_state", "last_value")


class ExportError(RuntimeError):
    """The export is refused (the message says why)."""


def _num(x, digits: int = 8):
    """Fixed float formatting: 8 significant digits, None for NaN or missing."""
    if x is None:
        return None
    x = float(x)
    return float(f"{x:.{digits}g}") if math.isfinite(x) else None


def _share(x) -> float | None:
    return None if x is None else round(float(x), 6)


def _reason(state, value, feature, tail, caution, stay_out) -> str:
    word = FEATURE_WORDS[feature]
    if state is None:
        return "No rows logged yet."
    if value is None:
        return "No value at the last decision time (missing candles); the rule returns clear for a missing value."
    side = "at or above" if tail == sp.HIGH else "at or below"
    below = "below" if tail == sp.HIGH else "above"
    if state == 2:
        return f"{word.capitalize()} {value:.5g} is {side} the stay-out cut-off {stay_out:.5g}."
    if state == 1:
        return f"{word.capitalize()} {value:.5g} is {side} the caution cut-off {caution:.5g} but {below} the stay-out cut-off {stay_out:.5g}."
    return f"{word.capitalize()} {value:.5g} is {below} the caution cut-off {caution:.5g}; no rule fired."


def _window_share(times: np.ndarray, states: np.ndarray, last_ms: int, start_ms: int, window_ms: int):
    """(caution, stay_out) over the decision times in (last - window, last], or None if the period is shorter than the window or too few rows are logged."""
    if last_ms - start_ms < window_ms:
        return None
    m = times > last_ms - window_ms
    expected = window_ms // live.GRID_MS
    if m.sum() < MIN_WINDOW_COVERAGE * expected:
        return None
    s = states[m]
    return {"caution": _share((s == 1).mean()), "stay_out": _share((s == 2).mean())}


def build_status(paper_dir: Path = live.PAPER_DIR, spec_path: Path = sp.SPEC_PATH, clock=bk.now_ms) -> dict:
    paper_dir = Path(paper_dir)
    for p in (paper_dir / live.START_FILE, Path(spec_path)):
        if not p.exists():
            raise ExportError(f"missing file: {p}")
    try:
        spec = live.check_spec(paper_dir, spec_path)  # spec validates; hash equals paper_start.json, the pre-registered doc and the last logged row
        start = live.read_start(paper_dir)
    except (live.RunnerError, sp.SpecError) as exc:
        raise ExportError(str(exc)) from exc
    sha = sp.sha256_of(spec_path)
    log = live.read_log(paper_dir)
    if len(log) and (log["spec_sha256"] != sha).any():
        raise ExportError("a logged row carries a different spec hash than the spec file. Not exporting.")
    s0, now = start["paper_start_ms"], clock()
    if len(log):
        log = log.assign(_t=[live.parse_utc(t) for t in log["decision_time_utc"]])
        log = log[log["_t"] >= s0].sort_values("_t").drop_duplicates("_t")  # paper rows only, never earlier than the paper start
    n = len(log)
    times = log["_t"].to_numpy(dtype="int64") if n else np.array([], dtype="int64")
    expected = max(0, (now - s0) // live.GRID_MS + 1) if now >= s0 else 0
    in_range = int(((times >= s0) & (times <= now)).sum()) if n else 0
    last_ms = int(times[-1]) if n else None
    out = {
        "generated_utc": live.utc_str(now), "paper_start_utc": live.utc_str(s0), "target_weeks": TARGET_WEEKS,
        "earliest_end_utc": live.utc_str(s0 + TARGET_WEEKS * 7 * DAY_MS), "days_elapsed": round(max(0.0, (now - s0) / DAY_MS), 4),
        "rows_logged": n, "rows_expected": int(expected), "rows_missing": int(max(0, expected - in_range)),
        "data_complete_share": _share((log["data_complete"] == "true").mean()) if n else None,
        "last_decision_time_utc": live.utc_str(last_ms) if n else None,
        "gates": {}, "timeline": {}, "spec_sha256": sha,
        "kill_rule": {"stay_out_share_threshold": KILL_THRESHOLD, "triggered": {}},
    }
    for key, (rule, side, state_col, value_col, label) in SERIES.items():
        c = spec["rules"][rule]["sides"][side]
        feature, tail, ca, so = c["feature"], c["tail"], c["caution_cutoff"], c["stay_out_cutoff"]
        gate = {"label": label, "feature": feature, "tail": tail, "caution_cutoff": _num(ca), "stay_out_cutoff": _num(so)}
        if n:
            states = log[state_col].astype(int).to_numpy()
            vals = np.array([float(v) if v != "" else np.nan for v in log[value_col]])
            state, value = int(states[-1]), _num(vals[-1])
            shares = {"all": {"caution": _share((states == 1).mean()), "stay_out": _share((states == 2).mean())}}
            for name, w in WINDOWS.items():
                shares[name] = _window_share(times, states, last_ms, s0, w)
            hours = {}
            for t, st, v in zip(times, states, vals):
                h = int(t - t % HOUR_MS)
                prev = hours.get(h)
                hours[h] = (max(int(st), prev[0]) if prev else int(st), _num(v) if np.isfinite(v) else None)
            h0, h1 = int(s0 - s0 % HOUR_MS), int(last_ms - last_ms % HOUR_MS)
            pts = []
            for h in range(h0, h1 + 1, HOUR_MS):
                w = hours.get(h)
                pts.append({"hour_utc": live.utc_str(h), "worst_state": None if w is None else int(w[0]), "last_value": None if w is None else w[1]})
            out["timeline"][key] = pts
            triggered = bool(shares["all"]["stay_out"] is not None and shares["all"]["stay_out"] > KILL_THRESHOLD)
        else:
            state, value = None, None
            shares = {k: None for k in SHARE_KEYS}
            out["timeline"][key] = []
            triggered = False
        gate.update({"state": state, "value": value, "reason": _reason(state, value, feature, tail, ca, so), "shares": shares})
        out["gates"][key] = gate
        out["kill_rule"]["triggered"][key] = triggered
    return out


def write_atomic(data: dict, out: Path) -> None:
    """Deterministic JSON (sorted keys, compact), written to a temp file in the same folder and then renamed."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=out.name + ".", suffix=".tmp", dir=out.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, out)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Export the whitelisted dashboard status file from the paper log (read-only).")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--dir", default=str(live.PAPER_DIR), help="paper folder (default %(default)s)")
    args = ap.parse_args(argv)
    try:
        data = build_status(Path(args.dir))
        write_atomic(data, Path(args.out))
    except ExportError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {args.out}: {data['rows_logged']} rows logged, {data['rows_expected']} expected, last decision time {data['last_decision_time_utc']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

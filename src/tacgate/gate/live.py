"""Live paper-trading gate runner (docs/live_runner.md). PROTOTYPE under paper validation: it logs states, it claims nothing.

Every 5 minutes it computes the R1 and R4 states of the FROZEN spec (config/frozen_gate_v0.json) from Binance TACUSDT perpetual 1m klines only and appends one
row per decision time to data/paper/gate_states.csv (append-only, idempotent). After offline time it catches up from the public klines and logs every missed
decision time. The features come from tacgate.phase2.features_klines.build_features and the states from tacgate.gate.spec.gate_states, so live and batch share
one code path. Read-only public data, no API key, no order code.

  python -m tacgate.gate.live init | run-once | run | status [--dir DIR]
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
import requests

from tacgate.data import binance_klines as bk
from tacgate.data.recorder import append_rows, next_target_ms
from tacgate.gate import spec as sp
from tacgate.phase2 import features_klines as fk

REPO = Path(__file__).resolve().parents[3]
PAPER_DIR = REPO / "data" / "paper"  # git-ignored: no state log is ever committed
START_FILE, LOG_FILE, ERROR_FILE = "paper_start.json", "gate_states.csv", "live_errors.log"
EARLIEST_START_MS = int(datetime(2026, 12, 12, tzinfo=timezone.utc).timestamp() * 1000)  # nothing before this day is ever computed
GRID_MS = fk.GRID_MS  # 5-minute decision times, the same grid as the development rows
MIN_MS = fk.MIN_MS
WINDOW_CANDLES = 61  # rv_1h uses 61 closes (60 returns); drawdown_1h and runup_1h use the last 60 of them
FETCH_MARGIN_MS = 5 * MIN_MS  # fetched on top of the window, before the first decision time to compute
LIVE_OFFSET_MS = 10_000  # run this long after each 5-minute boundary so the closing candle is published
MAX_CONSECUTIVE_FAILURES = 10
COLUMNS = ["decision_time_utc", "r1_rv_1h", "r1_state", "r4_long_drawdown_1h", "r4_long_state", "r4_short_runup_1h", "r4_short_state",
           "data_complete", "computed_at_utc", "late_seconds", "spec_sha256"]
log = logging.getLogger(__name__)


class RunnerError(RuntimeError):
    """The runner refuses to go on (the message says why)."""


def utc_str(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def parse_utc(text: str) -> int:
    return int(datetime.strptime(text.strip().replace("T", " ").rstrip("Z"), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp() * 1000)


def next_boundary_after(now_ms: int) -> int:
    return now_ms - now_ms % GRID_MS + GRID_MS


def git_commit(repo: Path = REPO) -> str:
    try:
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20, check=True).stdout.strip() or "unknown"
    except Exception:  # not a git checkout, git missing: record that, do not fail
        return "unknown"


def log_error(paper_dir: Path, kind: str, message: str, clock: Callable[[], int] = bk.now_ms) -> None:
    p = Path(paper_dir) / ERROR_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(f"{utc_str(clock())} | {kind} | {message}\n")


# --------------------------------------------------------------------- init ---

def init(paper_dir: Path = PAPER_DIR, spec_path: Path = sp.SPEC_PATH, clock=bk.now_ms, repo: Path = REPO, start_ms: int | None = None) -> dict:
    """Write paper_start.json once. The start is the next 5-minute boundary after now; never before 2026-12-12 00:00 UTC; never overwrites."""
    paper_dir = Path(paper_dir)
    path = paper_dir / START_FILE
    if path.exists():
        raise RunnerError(f"{path} already exists: the paper start is written once and never overwritten")
    sp.load_spec(spec_path)  # the spec must validate before a start is written
    start = next_boundary_after(clock()) if start_ms is None else int(start_ms)
    if start % GRID_MS:
        raise RunnerError("the paper start must be on a 5-minute boundary")
    if start < EARLIEST_START_MS:
        raise RunnerError(f"refusing a paper start before 2026-12-12 00:00 UTC (got {utc_str(start)}): the holdout period is never touched")
    info = {"paper_start_utc": utc_str(start), "paper_start_ms": start, "spec_file": "config/frozen_gate_v0.json",
            "spec_sha256": sp.sha256_of(spec_path), "git_commit": git_commit(repo), "created_utc": utc_str(clock())}
    paper_dir.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8", newline="\n") as f:  # "x": fails if the file appeared meanwhile
        json.dump(info, f, indent=2)
        f.write("\n")
    return info


def read_start(paper_dir: Path = PAPER_DIR) -> dict:
    path = Path(paper_dir) / START_FILE
    if not path.exists():
        raise RunnerError(f"{path} not found: run `python -m tacgate.gate.live init` first")
    info = json.loads(path.read_text(encoding="utf-8"))
    if any(k not in info for k in ("paper_start_ms", "spec_sha256")) or info["paper_start_ms"] % GRID_MS or info["paper_start_ms"] < EARLIEST_START_MS:
        raise RunnerError(f"{path} is not a valid paper start file")
    return info


# ------------------------------------------------------------ the log file ---

def log_path(paper_dir: Path) -> Path:
    return Path(paper_dir) / LOG_FILE


def read_log(paper_dir: Path) -> pd.DataFrame:
    """The complete rows of the log (a partial last line, e.g. after a crash, is ignored)."""
    p = log_path(paper_dir)
    if not p.exists() or p.stat().st_size == 0:
        return pd.DataFrame(columns=COLUMNS)
    data = p.read_bytes()
    rows = [bk._row(data, span) for i, span in enumerate(bk._complete_lines(data)) if i > 0]
    rows = [r for r in rows if len(r) == len(COLUMNS)]
    return pd.DataFrame(rows, columns=COLUMNS, dtype=str)


def last_logged_ms(paper_dir: Path) -> int | None:
    """Decision time of the last COMPLETE row (never a partial line), or None."""
    p = log_path(paper_dir)
    if not p.exists() or p.stat().st_size == 0:
        return None
    data = p.read_bytes()
    last = None
    for i, span in enumerate(bk._complete_lines(data)):
        if i == 0:
            continue
        row = bk._row(data, span)
        if len(row) != len(COLUMNS):
            break
        last = row
    return parse_utc(last[0]) if last else None


def check_spec(paper_dir: Path = PAPER_DIR, spec_path: Path = sp.SPEC_PATH) -> dict:
    """Refuse (RunnerError) unless the spec file validates and its SHA-256 equals the paper start file's, the pre-registered document's and the last logged row's."""
    start = read_start(paper_dir)
    try:
        spec = sp.load_spec(spec_path)
    except sp.SpecError as exc:
        raise RunnerError(f"the frozen spec does not validate: {exc}") from exc
    now_hash = sp.sha256_of(spec_path)
    if now_hash != start["spec_sha256"]:
        raise RunnerError(f"spec hash mismatch: {spec_path} has {now_hash} but paper_start.json froze {start['spec_sha256']}. The frozen spec changed; a change needs a new spec version and a new trial row. Not running.")
    doc = REPO / "docs" / "frozen_gate_v0.md"
    if Path(spec_path) == sp.SPEC_PATH and doc.exists() and now_hash not in doc.read_text(encoding="utf-8"):
        raise RunnerError(f"spec hash {now_hash} is not the hash written in {doc}. Not running.")
    log_df = read_log(paper_dir)
    if len(log_df) and log_df["spec_sha256"].iloc[-1] != now_hash:
        raise RunnerError("the last logged row carries a different spec hash than the spec file. Not running.")
    return spec


# ------------------------------------------------------------------ klines ---

def fetch_closed_klines(session, start_ms: int, now: int, sleep=time.sleep) -> pd.DataFrame:
    """Closed 1m candles with open time from start_ms (paged at the API limit). A candle whose close time is not before `now` (the forming one) is dropped."""
    rows: dict[int, list] = {}
    cursor = start_ms
    limit = bk.MAX_LIMIT
    while cursor <= now:
        page = bk.get_with_retry(session, {"symbol": bk.SYMBOL, "interval": bk.INTERVAL, "startTime": cursor, "endTime": now, "limit": limit}, sleep=sleep)
        if not page:
            break
        for r in page:
            if int(r[6]) < now:
                rows[int(r[0])] = r
        last_open = int(page[-1][0])
        if last_open < cursor or len(page) < limit:
            break
        cursor = last_open + bk.INTERVAL_MS
        sleep(bk.REQUEST_SLEEP)
    ix = {c: i for i, c in enumerate(bk.COLUMNS)}
    out = pd.DataFrame({"ts_ms": np.array(sorted(rows), dtype="int64")})
    for c in ("high", "low", "close", "volume", "taker_buy_base_volume"):
        out[c] = [float(rows[t][ix[c]]) for t in out["ts_ms"]]
    return out


# ------------------------------------------------------------------ compute ---

def compute_rows(klines: pd.DataFrame, first_t: int, last_t: int, spec: dict, sha: str, computed_at_ms: int) -> list[list]:
    """One log row per 5-minute decision time in [first_t, last_t]. Features from features_klines.build_features (only candles that opened at least 60 s before t),
    states from spec.gate_states. A window with a missing candle gives NaN features, state 0 (the frozen function's answer) and data_complete=false."""
    feats = fk.build_features(klines, None).set_index("decision_ms")
    have = set(int(t) for t in klines["ts_ms"])
    out = []
    for t in range(first_t, last_t + 1, GRID_MS):
        f = feats.loc[t]
        rv, dd, ru = float(f["rv_1h"]), float(f["drawdown_1h"]), float(f["runup_1h"])
        s = sp.gate_states(rv, dd, ru, spec)
        assert s["R1_realized_volatility"]["long"] == s["R1_realized_volatility"]["short"]
        complete = all(o in have for o in range(t - WINDOW_CANDLES * MIN_MS, t, MIN_MS))
        fmt = lambda x: "" if not np.isfinite(x) else repr(x)
        out.append([utc_str(t), fmt(rv), s["R1_realized_volatility"]["long"], fmt(dd), s["R4_price_cascade"]["long"], fmt(ru), s["R4_price_cascade"]["short"],
                    "true" if complete else "false", utc_str(computed_at_ms), f"{(computed_at_ms - t) / 1000:.3f}", sha])
    return out


def run_once(paper_dir: Path = PAPER_DIR, session=None, sleep=time.sleep, clock=bk.now_ms, spec_path: Path = sp.SPEC_PATH, say=print) -> int:
    """Catch up and log every decision time up to the latest completed one; return the number of rows added. Idempotent."""
    paper_dir = Path(paper_dir)
    spec = check_spec(paper_dir, spec_path)
    start = read_start(paper_dir)["paper_start_ms"]
    sha = sp.sha256_of(spec_path)
    path = log_path(paper_dir)
    bk.repair_csv(path, COLUMNS)  # drop a partial last line left by a crash (a spec mismatch has already refused above: nothing is touched then)
    last = last_logged_ms(paper_dir)
    first_t = start if last is None else last + GRID_MS
    now = clock()
    if first_t > now:
        say(f"nothing to do: the next decision time {utc_str(first_t)} UTC has not closed yet")
        return 0
    session = session or requests.Session()
    df = fetch_closed_klines(session, first_t - (WINDOW_CANDLES * MIN_MS + FETCH_MARGIN_MS), now, sleep)
    if df.empty:
        say("no closed candles returned: nothing logged")
        return 0
    # a decision time is complete only when the candle closing at t (open t - 60 s) has been fetched, or a later one has (then it is a real hole)
    newest = int(df["ts_ms"].max()) + MIN_MS
    last_t = newest - newest % GRID_MS
    if last_t < first_t:
        say(f"nothing to do: the candle closing at {utc_str(first_t)} UTC is not published yet")
        return 0
    rows = compute_rows(df, first_t, last_t, spec, sha, clock())
    append_rows(path, COLUMNS, rows)
    say(f"logged {len(rows)} decision time(s), {rows[0][0]} to {rows[-1][0]} UTC" + (f" ({sum(r[7] == 'false' for r in rows)} with missing candles)" if any(r[7] == "false" for r in rows) else ""))
    return len(rows)


def run_loop(paper_dir: Path = PAPER_DIR, session=None, sleep=time.sleep, clock=bk.now_ms, wait: Callable[[float], bool] | None = None,
             max_cycles: int | None = None, spec_path: Path = sp.SPEC_PATH, say=print) -> int:
    """run-once every 5 minutes, LIVE_OFFSET_MS after the boundary. 0 = stopped by the user, 1 = refused, banned (418) or too many failures."""
    session = session or requests.Session()
    wait = wait or (lambda s: (time.sleep(s), False)[1])
    cycles = failures = 0
    while True:
        try:
            run_once(paper_dir, session, sleep, clock, spec_path, say)
            failures = 0
        except RunnerError as exc:
            say(f"REFUSED: {exc}")
            log_error(paper_dir, "REFUSED", str(exc), clock)
            return 1
        except bk.IPBannedError as exc:
            say(f"STOPPED: {exc}")
            log_error(paper_dir, "FATAL", str(exc), clock)
            return 1
        except Exception as exc:  # 429 after its retries, network errors: log, try again next cycle
            failures += 1
            msg = f"{type(exc).__name__}: {exc}"
            say(f"cycle failed ({failures} in a row): {msg}")
            log_error(paper_dir, "ERROR", msg, clock)
            if failures >= MAX_CONSECUTIVE_FAILURES:
                log_error(paper_dir, "FATAL", f"{failures} consecutive failures", clock)
                return 1
        cycles += 1
        if max_cycles is not None and cycles >= max_cycles:
            return 0
        now = clock()
        if wait(max(0.0, (next_target_ms(now, GRID_MS // 1000, LIVE_OFFSET_MS) - now) / 1000)):
            say("Stopped cleanly.")
            return 0


# ------------------------------------------------------------------- status ---

def status(paper_dir: Path = PAPER_DIR, clock=bk.now_ms, spec_path: Path = sp.SPEC_PATH) -> str:
    """Read-only summary. No performance claims and no episode matching."""
    start = read_start(paper_dir)
    now = clock()
    s0 = start["paper_start_ms"]
    df = read_log(paper_dir)
    expected = max(0, (now - s0) // GRID_MS + 1) if now >= s0 else 0
    logged = {parse_utc(t) for t in df["decision_time_utc"]}
    missing = max(0, expected - len(logged & set(range(s0, now + 1, GRID_MS))))
    try:
        sp.load_spec(spec_path)
        spec_line = "matches paper_start.json" if sp.sha256_of(spec_path) == start["spec_sha256"] else "MISMATCH with paper_start.json (the runner will refuse to run)"
    except sp.SpecError as exc:
        spec_line = f"INVALID ({exc})"
    L = ["Paper-trading gate runner status (prototype under paper validation; the log claims nothing about skill)", "",
         f"paper start:        {start['paper_start_utc']} UTC",
         f"days elapsed:       {max(0.0, (now - s0) / 86_400_000):.2f}",
         f"spec sha256:        {start['spec_sha256']} ({spec_line})",
         f"rows logged:        {len(df)}", f"rows expected:      {expected} (5-minute decision times from the start up to now)",
         f"missing rows:       {missing} (includes decision times not computed yet)"]
    if not len(df):
        return "\n".join(L + ["", "no rows logged yet"]) + "\n"
    complete = (df["data_complete"] == "true").mean()
    L += [f"data_complete:      {100 * complete:.1f}% of rows", f"last decision time: {df['decision_time_utc'].iloc[-1]} UTC", "",
          "Share of logged rows by state (caution = 1, stay out = 2); current state of the last row:"]
    cols = [("R1 realized_volatility (long and short, same state)", "r1_state"), ("R4 price_cascade long", "r4_long_state"), ("R4 price_cascade short", "r4_short_state")]
    kill = []
    for name, c in cols:
        st = df[c].astype(int)
        so, ca = (st == 2).mean(), (st == 1).mean()
        L.append(f"  {name}: caution {100 * ca:.1f}%, stay out {100 * so:.1f}%, now {int(st.iloc[-1])}")
        if so > 0.5:
            kill.append(name)
    L += ["", "Kill rule (stay-out share above 50 percent): " + ("TRIGGERED for " + "; ".join(kill) + ". The pre-registered rule says stop and review." if kill else "not triggered."),
          "Cut-offs come from mostly pre-2026-07-15 development data: check the stay-out share after the first week."]
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------- main ---

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Live paper-trading gate runner (R1 and R4 of the frozen spec).")
    ap.add_argument("command", choices=["init", "run-once", "run", "status"])
    ap.add_argument("--dir", default=str(PAPER_DIR), help="paper folder (default %(default)s)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    d = Path(args.dir)
    try:
        if args.command == "init":
            info = init(d)
            print(f"paper start written: {info['paper_start_utc']} UTC (spec sha256 {info['spec_sha256']}, commit {info['git_commit']})")
            return 0
        if args.command == "status":
            print(status(d), end="")
            return 0
        if args.command == "run-once":
            run_once(d)
            return 0
        import threading
        stop = threading.Event()
        return run_loop(d, wait=stop.wait)
    except RunnerError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    except bk.IPBannedError as exc:
        print(f"STOPPED: {exc}", file=sys.stderr)
        log_error(d, "FATAL", str(exc))
        return 1
    except KeyboardInterrupt:
        print("Stopped.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

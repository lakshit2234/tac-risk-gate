"""Tests for the live paper-trading gate runner. Offline: synthetic klines, a fake session and a fake clock. No network, no data/raw."""
import json
import shutil
import subprocess
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from tacgate.data import binance_klines as bk
from tacgate.data.recorder import append_rows
from tacgate.gate import live
from tacgate.gate import spec as sp
from tacgate.phase2 import features_klines as fk
from tacgate.phase2 import labels as lb

MIN = 60_000
GRID = 300_000


def ms(text):
    return int(datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp() * 1000)


SERIES_FIRST = ms("2026-12-11 20:00:00")
SERIES_LAST = ms("2026-12-13 14:00:00")


def make_series(seed=7):
    """Minute open -> (open, high, low, close). Calm drift with volatile bursts so that both gates leave state 0 sometimes."""
    rng = np.random.default_rng(seed)
    n = (SERIES_LAST - SERIES_FIRST) // MIN + 1
    sd = np.full(n, 0.0006)
    for b in rng.choice(n - 200, 12, replace=False):
        sd[b:b + 90] = 0.0045
    close = 1.0 * np.exp(np.cumsum(rng.normal(0, 1, n) * sd))
    openp = np.r_[1.0, close[:-1]]
    hi = np.maximum(openp, close) * (1 + np.abs(rng.normal(0, 0.0003, n)))
    lo = np.minimum(openp, close) * (1 - np.abs(rng.normal(0, 0.0003, n)))
    return {SERIES_FIRST + i * MIN: (openp[i], hi[i], lo[i], close[i]) for i in range(n)}


SERIES = make_series()


class Clock:
    def __init__(self, text):
        self.t = ms(text)

    def __call__(self):
        return self.t


class FakeSession:
    """Serves /fapi/v1/klines like Binance: candles with open in [startTime, endTime] (the FORMING candle included), at most `limit`."""

    def __init__(self, clock, missing=(), series=None, status=200, patch=None):
        self.clock, self.missing, self.series, self.status, self.patch = clock, set(missing), series or SERIES, status, patch or {}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(dict(params))
        if self.status != 200:
            return Resp(self.status, None, {"Retry-After": "60"})
        now = self.clock()
        opens = [o for o in sorted(self.series) if params["startTime"] <= o <= min(params["endTime"], now) and o not in self.missing]
        rows = []
        for o in opens[: params["limit"]]:
            op, hi, lo, cl = self.patch.get(o, self.series[o])
            rows.append([o, str(op), str(hi), str(lo), str(cl), "100.0", o + 59_999, "100.0", 10, "50.0", "50.0", "0"])
        return Resp(200, rows)


class Resp:
    def __init__(self, status, payload, headers=None):
        self.status_code, self._p, self.headers, self.text = status, payload, headers or {}, ""

    def json(self):
        return self._p

    def raise_for_status(self):
        pass


def paper(tmp_path, now="2026-12-12 10:02:30"):
    d = tmp_path / "paper"
    info = live.init(d, clock=Clock(now), repo=tmp_path)
    return d, info


def rows(d):
    return live.read_log(d)


def run(d, now, **kw):
    clock = Clock(now)
    sess = kw.pop("session", None) or FakeSession(clock, **kw)
    n = live.run_once(d, sess, sleep=lambda s: None, clock=clock, say=lambda m: None)
    return n, sess


# ----------------------------------------------------------------- init ---

def test_init_writes_next_boundary_hash_and_commit(tmp_path):
    d, info = paper(tmp_path)
    assert info["paper_start_utc"] == "2026-12-12 10:05:00" and info["paper_start_ms"] % GRID == 0
    assert info["spec_sha256"] == sp.sha256_of() and "git_commit" in info
    assert json.loads((d / "paper_start.json").read_text())["paper_start_utc"] == "2026-12-12 10:05:00"


def test_init_on_a_boundary_starts_at_the_next_one(tmp_path):
    info = live.init(tmp_path / "p", clock=Clock("2026-12-12 10:05:00"), repo=tmp_path)
    assert info["paper_start_utc"] == "2026-12-12 10:10:00"


def test_init_refuses_to_overwrite(tmp_path):
    d, info = paper(tmp_path)
    before = (d / "paper_start.json").read_bytes()
    with pytest.raises(live.RunnerError, match="already exists"):
        live.init(d, clock=Clock("2026-12-12 12:00:00"), repo=tmp_path)
    assert (d / "paper_start.json").read_bytes() == before


def test_init_refuses_a_start_before_2026_12_12(tmp_path):
    with pytest.raises(live.RunnerError, match="before 2026-12-12"):
        live.init(tmp_path / "p", clock=Clock("2026-12-11 23:00:00"), repo=tmp_path)
    with pytest.raises(live.RunnerError, match="before 2026-12-12"):
        live.init(tmp_path / "q", clock=Clock("2026-12-13 00:00:00"), repo=tmp_path, start_ms=ms("2026-12-11 23:55:00"))
    assert not (tmp_path / "p" / "paper_start.json").exists()


def test_default_folder_is_git_ignored_and_in_the_repo():
    assert live.PAPER_DIR == live.REPO / "data" / "paper"
    r = subprocess.run(["git", "-C", str(live.REPO), "check-ignore", "-q", "data/paper/gate_states.csv"])
    assert r.returncode == 0


# ----------------------------------------------------------------- grid ---

def test_grid_is_the_development_grid(tmp_path):
    assert live.GRID_MS == fk.GRID_MS == lb.GRID_MS == 300_000
    kl = pd.DataFrame({"ts_ms": list(SERIES), "high": [v[1] for v in SERIES.values()], "low": [v[2] for v in SERIES.values()],
                       "close": [v[3] for v in SERIES.values()], "volume": 1.0, "taker_buy_base_volume": 0.5})
    dev = set(int(t) for t in fk.build_features(kl, None)["decision_ms"])
    d, _ = paper(tmp_path)
    run(d, "2026-12-12 18:00:20")
    got = [live.parse_utc(t) for t in rows(d)["decision_time_utc"]]
    assert got and all(t % GRID == 0 and t in dev for t in got)
    assert got == list(range(ms("2026-12-12 10:05:00"), ms("2026-12-12 18:00:00") + 1, GRID))


# --------------------------------------------------------------- parity ---

def test_live_equals_batch_features_and_states(tmp_path):
    d, _ = paper(tmp_path)
    run(d, "2026-12-12 20:00:20")
    log = rows(d)
    closed = {o: v for o, v in SERIES.items() if o + 59_999 < ms("2026-12-12 20:00:20")}
    kl = pd.DataFrame({"ts_ms": list(closed), "high": [v[1] for v in closed.values()], "low": [v[2] for v in closed.values()],
                       "close": [v[3] for v in closed.values()], "volume": 100.0, "taker_buy_base_volume": 50.0})
    batch = fk.build_features(kl, None).set_index("decision_ms")
    spec = sp.load_spec()
    seen = set()
    for _, r in log.iterrows():
        t = live.parse_utc(r["decision_time_utc"])
        f = batch.loc[t]
        assert float(r["r1_rv_1h"]) == f["rv_1h"] and float(r["r4_long_drawdown_1h"]) == f["drawdown_1h"] and float(r["r4_short_runup_1h"]) == f["runup_1h"]
        s = sp.gate_states(f["rv_1h"], f["drawdown_1h"], f["runup_1h"], spec)
        assert (int(r["r1_state"]), int(r["r4_long_state"]), int(r["r4_short_state"])) == (s["R1_realized_volatility"]["long"], s["R4_price_cascade"]["long"], s["R4_price_cascade"]["short"])
        seen |= {int(r["r1_state"]), int(r["r4_long_state"]), int(r["r4_short_state"])}
        assert r["spec_sha256"] == sp.sha256_of() and r["data_complete"] == "true"
    assert len(log) > 100 and 2 in seen  # the series really exercises the cut-offs


# ----------------------------------------------------------- idempotence ---

def test_second_run_adds_nothing(tmp_path):
    d, _ = paper(tmp_path)
    n1, _ = run(d, "2026-12-12 12:00:20")
    before = (d / "gate_states.csv").read_bytes()
    n2, sess = run(d, "2026-12-12 12:00:40")
    assert n1 > 0 and n2 == 0 and (d / "gate_states.csv").read_bytes() == before
    t = rows(d)["decision_time_utc"]
    assert t.is_unique and list(t) == sorted(t)


# --------------------------------------------------------------- catch-up ---

def test_catch_up_after_a_gap_logs_every_missed_time_in_order(tmp_path):
    d, _ = paper(tmp_path)
    run(d, "2026-12-12 11:00:20")
    last = live.last_logged_ms(d)
    assert last == ms("2026-12-12 11:00:00")
    n, _ = run(d, "2026-12-12 15:30:20")  # laptop was off for 4.5 hours
    t = [live.parse_utc(x) for x in rows(d)["decision_time_utc"]]
    assert t == list(range(ms("2026-12-12 10:05:00"), ms("2026-12-12 15:30:00") + 1, GRID))
    late = rows(d)["late_seconds"].astype(float)
    assert late.iloc[-1] == pytest.approx(20.0) and late.iloc[-n] > 4 * 3600 - 600  # catch-up rows show how late they were computed


def test_gap_longer_than_the_api_limit_is_paged(tmp_path):
    d, _ = paper(tmp_path, "2026-12-12 00:02:30")
    n, sess = run(d, "2026-12-13 12:00:20")  # 36 hours = 2160 candles > 1500
    assert len(sess.calls) >= 2 and all(c["limit"] == 1500 for c in sess.calls)
    t = [live.parse_utc(x) for x in rows(d)["decision_time_utc"]]
    assert t == list(range(ms("2026-12-12 00:05:00"), ms("2026-12-13 12:00:00") + 1, GRID)) and n == len(t)
    assert (rows(d)["data_complete"] == "true").all()


def test_nothing_before_the_paper_start_is_logged(tmp_path):
    d, info = paper(tmp_path)
    run(d, "2026-12-12 12:00:20")
    assert live.parse_utc(rows(d)["decision_time_utc"].iloc[0]) == info["paper_start_ms"]


def test_run_before_the_first_decision_time_does_nothing(tmp_path):
    d, _ = paper(tmp_path)
    n, sess = run(d, "2026-12-12 10:03:00")
    assert n == 0 and not sess.calls and not (d / "gate_states.csv").exists()


# ------------------------------------------------------------ no look-ahead ---

def test_the_forming_candle_is_never_used(tmp_path):
    now = "2026-12-12 12:00:30"  # the 12:00 candle is forming
    clock = Clock(now)
    df = live.fetch_closed_klines(FakeSession(clock), ms("2026-12-12 11:00:00"), clock(), sleep=lambda s: None)
    assert int(df["ts_ms"].max()) == ms("2026-12-12 11:59:00")
    # wildly different forming candle: the logged values must not change
    d1, _ = paper(tmp_path / "a")
    d2, _ = paper(tmp_path / "b")
    run(d1, now)
    run(d2, now, patch={ms("2026-12-12 12:00:00"): (9.0, 99.0, 0.1, 50.0)})
    assert (d1 / "gate_states.csv").read_bytes() == (d2 / "gate_states.csv").read_bytes()
    assert rows(d1)["decision_time_utc"].iloc[-1] == "2026-12-12 12:00:00"  # the candle closing at 12:00 (opened 11:59) is complete


def test_an_unpublished_closing_candle_is_not_logged_yet(tmp_path):
    d, _ = paper(tmp_path)
    run(d, "2026-12-12 12:00:05", missing={ms("2026-12-12 11:59:00")})  # the candle closing at 12:00 is not published yet
    assert rows(d)["decision_time_utc"].iloc[-1] == "2026-12-12 11:55:00"
    run(d, "2026-12-12 12:00:30")  # published now: the next run adds 12:00
    assert rows(d)["decision_time_utc"].iloc[-1] == "2026-12-12 12:00:00"
    assert rows(d)["decision_time_utc"].is_unique


def test_a_candle_is_known_only_after_it_closes():
    # the decision time t may use a candle only if open + 60 s <= t: candle 11:59 for t = 12:00, never candle 12:00
    kl = pd.DataFrame({"ts_ms": [SERIES_FIRST + i * MIN for i in range(200)], "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0, "taker_buy_base_volume": 1.0})
    f = fk.build_features(kl, None)
    assert (f["decision_ms"] - kl["ts_ms"].max() <= MIN).all()


# ---------------------------------------------------------- missing candles ---

def test_missing_candle_gives_data_complete_false_and_state_zero_never_filled(tmp_path):
    d, _ = paper(tmp_path)
    hole = ms("2026-12-12 10:30:00")
    run(d, "2026-12-12 13:00:20", missing={hole})
    log = rows(d).set_index("decision_time_utc")
    bad = log[log["data_complete"] == "false"]
    assert list(bad.index) == [live.utc_str(t) for t in range(ms("2026-12-12 10:35:00"), ms("2026-12-12 11:30:00") + 1, GRID)]
    assert (bad["r1_rv_1h"] == "").all() and (bad["r4_long_drawdown_1h"] == "").all() and (bad["r4_short_runup_1h"] == "").all()  # NaN, not 0
    assert (bad[["r1_state", "r4_long_state", "r4_short_state"]].astype(int) == 0).all().all()  # exactly the frozen function's answer for NaN
    assert log.loc["2026-12-12 10:30:00", "data_complete"] == "true" and log.loc["2026-12-12 11:35:00", "data_complete"] == "true"


# ---------------------------------------------------------------- hash ---

def test_hash_mismatch_refuses_to_run(tmp_path):
    spec_copy = tmp_path / "spec.json"
    shutil.copy(sp.SPEC_PATH, spec_copy)
    d = tmp_path / "paper"
    live.init(d, spec_path=spec_copy, clock=Clock("2026-12-12 10:02:30"), repo=tmp_path)
    clock = Clock("2026-12-12 12:00:20")
    assert live.run_once(d, FakeSession(clock), lambda s: None, clock, spec_copy, say=lambda m: None) > 0  # fine while unchanged
    spec_copy.write_text(spec_copy.read_text(encoding="utf-8").replace('"stay_out_cutoff": 0.005183718765719159', '"stay_out_cutoff": 0.005'), encoding="utf-8")
    sess = FakeSession(clock)
    with pytest.raises(live.RunnerError, match="hash mismatch"):
        live.run_once(d, sess, lambda s: None, clock, spec_copy, say=lambda m: None)
    assert not sess.calls  # refused before any request
    out = []
    code = live.run_loop(d, sess, lambda s: None, clock, wait=lambda s: True, spec_path=spec_copy, say=out.append)
    assert code == 1 and any("REFUSED" in m and "hash mismatch" in m for m in out)
    assert "MISMATCH" in live.status(d, clock, spec_copy)


def test_a_different_hash_in_the_log_refuses(tmp_path):
    d, _ = paper(tmp_path)
    run(d, "2026-12-12 11:00:20")
    text = (d / "gate_states.csv").read_text().replace(sp.sha256_of(), "0" * 64)
    (d / "gate_states.csv").write_text(text)
    with pytest.raises(live.RunnerError, match="different spec hash"):
        live.check_spec(d)


def test_the_real_spec_hash_is_the_pre_registered_one(tmp_path):
    d, _ = paper(tmp_path)
    assert live.check_spec(d)["spec_version"] == "v0"


# ------------------------------------------------------------ errors / 418 ---

def test_418_stops_without_a_retry_loop(tmp_path):
    d, _ = paper(tmp_path)
    clock = Clock("2026-12-12 12:00:20")
    sess = FakeSession(clock, status=418)
    out = []
    code = live.run_loop(d, sess, lambda s: None, clock, wait=lambda s: False, max_cycles=5, say=out.append)
    assert code == 1 and len(sess.calls) == 1 and any("STOPPED" in m for m in out)
    assert "FATAL" in (d / "live_errors.log").read_text()


def test_partial_last_line_is_repaired_then_no_loss_or_duplicates(tmp_path):
    d, _ = paper(tmp_path)
    run(d, "2026-12-12 11:00:20")
    with open(d / "gate_states.csv", "ab") as f:
        f.write(b"2026-12-12 11:05:00,0.00")  # crash mid-write
    run(d, "2026-12-12 11:30:20")
    t = [live.parse_utc(x) for x in rows(d)["decision_time_utc"]]
    assert t == list(range(ms("2026-12-12 10:05:00"), ms("2026-12-12 11:30:00") + 1, GRID))


# --------------------------------------------------------------- status ---

def test_status_on_a_small_synthetic_log(tmp_path):
    d, info = paper(tmp_path)
    s0 = info["paper_start_ms"]
    sha = sp.sha256_of()
    rws = []
    for i in range(10):
        t = s0 + i * GRID
        rws.append([live.utc_str(t), "0.004", 2 if i < 3 else 1 if i < 5 else 0, "-0.01", 0, "0.01", 0, "true" if i != 4 else "false", live.utc_str(t + 20_000), "20.000", sha])
    append_rows(d / "gate_states.csv", live.COLUMNS, rws)
    clock = Clock("2026-12-12 11:00:00")
    before = (d / "gate_states.csv").read_bytes()
    out = live.status(d, clock)
    assert (d / "gate_states.csv").read_bytes() == before  # read-only
    for want in ["paper start:        2026-12-12 10:05:00 UTC", "rows logged:        10", "rows expected:      12", "missing rows:       2",
                 "data_complete:      90.0%", "last decision time: 2026-12-12 10:50:00 UTC", "caution 20.0%, stay out 30.0%, now 0",
                 "R4 price_cascade long: caution 0.0%, stay out 0.0%", "not triggered"]:
        assert want in out, want
    assert "episode" not in out.lower() and "capture" not in out.lower()  # no performance claims, no matching


def test_status_flags_the_kill_rule_above_50_percent(tmp_path):
    d, info = paper(tmp_path)
    s0, sha = info["paper_start_ms"], sp.sha256_of()
    append_rows(d / "gate_states.csv", live.COLUMNS,
                [[live.utc_str(s0 + i * GRID), "0.01", 2, "0", 0, "0", 0, "true", live.utc_str(s0 + i * GRID), "0.000", sha] for i in range(4)])
    out = live.status(d, Clock("2026-12-12 10:20:00"))
    assert "TRIGGERED for R1 realized_volatility" in out


def test_status_with_an_empty_log(tmp_path):
    d, _ = paper(tmp_path)
    assert "no rows logged yet" in live.status(d, Clock("2026-12-12 10:00:00"))

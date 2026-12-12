"""Tests for the frozen gate specification (config/frozen_gate_v0.json, docs/frozen_gate_v0.md)."""
import copy
import json
import math
import re
from pathlib import Path

import numpy as np
import pytest

from tacgate.gate import build_spec as bs
from tacgate.gate import spec as sp

REPO = Path(__file__).resolve().parents[1]
EXPECTED_SHA256 = "d29d3337d6406541052de1604e586c3707d3043c2a3354199706938389b17e35"  # changing the spec file means a new spec version, a new hash here and a new trial row
NAN = float("nan")


@pytest.fixture(scope="module")
def spec():
    return sp.load_spec()


def cut(spec, rule, side):
    c = spec["rules"][rule]["sides"][side]
    return c["caution_cutoff"], c["stay_out_cutoff"]


def test_spec_validates(spec):
    assert spec["spec_version"] == "v0" and spec["combined_gate"] is False
    assert set(spec["rules"]) == {"R1_realized_volatility", "R4_price_cascade"}
    assert set(spec["not_used"]) == {"R2_funding_extreme", "R3_exchange_gap"}
    assert spec["described_for"] == {"horizon_h": 24, "threshold": 0.3, "lead_window_min": 60, "decision_grid_min": 5}
    kc = spec["paper_trading_kill_criteria"]
    assert kc["min_weeks"] == 8 and kc["stop_if_stay_out_share_above"] == 0.5 and kc["no_risk_episode_period_must_be_extended"] is True
    assert spec["development_data"]["decision_time_last_ms"] <= bs.fk.DEVELOPMENT_END_MS  # nothing at or after 2026-08-01 00:00 UTC


def test_spec_file_hash_has_not_changed():
    assert sp.sha256_of() == EXPECTED_SHA256
    doc = (REPO / "docs" / "frozen_gate_v0.md").read_text(encoding="utf-8")
    assert EXPECTED_SHA256 in doc  # the document and the test carry the same hash


def test_hash_ignores_line_endings(tmp_path):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_bytes(b'{"x": 1}\n')
    b.write_bytes(b'{"x": 1}\r\n')
    assert sp.sha256_of(a) == sp.sha256_of(b)


@pytest.mark.parametrize("mutate", [
    lambda s: s.update(combined_gate=True),
    lambda s: s.update(spec_version="v1"),
    lambda s: s["rules"].pop("R4_price_cascade"),
    lambda s: s["rules"]["R4_price_cascade"]["sides"]["long"].update(tail="high"),
    lambda s: s["rules"]["R1_realized_volatility"]["sides"]["short"].update(stay_out_cutoff=1.0),
    lambda s: s["rules"]["R4_price_cascade"]["sides"]["long"].update(stay_out_cutoff=NAN),
    lambda s: s["paper_trading_kill_criteria"].update(min_weeks=4),
])
def test_a_changed_spec_does_not_validate(spec, mutate):
    bad = copy.deepcopy(spec)
    mutate(bad)
    with pytest.raises(sp.SpecError):
        sp.validate(bad)


def test_missing_file_is_a_clear_error(tmp_path):
    with pytest.raises(sp.SpecError, match="not found"):
        sp.load_spec(tmp_path / "nope.json")


def test_default_path_is_the_repo_config_whatever_the_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert sp.SPEC_PATH == REPO / "config" / "frozen_gate_v0.json" and sp.load_spec()


@pytest.mark.parametrize("tail,caution,stay,x,want", [
    ("high", 2.0, 3.0, 3.0, 2), ("high", 2.0, 3.0, 3.0000001, 2), ("high", 2.0, 3.0, 2.9999999, 1),
    ("high", 2.0, 3.0, 2.0, 1), ("high", 2.0, 3.0, 1.9999999, 0), ("high", 2.0, 3.0, 0.0, 0),
    ("low", -2.0, -3.0, -3.0, 2), ("low", -2.0, -3.0, -3.0000001, 2), ("low", -2.0, -3.0, -2.9999999, 1),
    ("low", -2.0, -3.0, -2.0, 1), ("low", -2.0, -3.0, -1.9999999, 0), ("low", -2.0, -3.0, 0.0, 0),
])
def test_state_function_at_and_around_the_cutoffs(tail, caution, stay, x, want):
    assert sp.state_from_cutoffs(x, tail, caution, stay) == want


@pytest.mark.parametrize("rule,side", [("R1_realized_volatility", "long"), ("R1_realized_volatility", "short"),
                                        ("R4_price_cascade", "long"), ("R4_price_cascade", "short")])
def test_each_side_and_tail_with_the_real_cutoffs(spec, rule, side):
    c = spec["rules"][rule]["sides"][side]
    ca, so, tail, feat = c["caution_cutoff"], c["stay_out_cutoff"], c["tail"], c["feature"]
    eps = 1e-9
    step = eps if tail == "high" else -eps  # moving toward the risky end
    probes = {"at stay-out": (so, 2), "just inside stay-out": (so + step, 2), "just short of stay-out": (so - step, 1),
              "at caution": (ca, 1), "just short of caution": (ca - step, 0), "far on the safe side": (0.0, 0)}
    base = {"rv_1h": 0.0, "drawdown_1h": 0.0, "runup_1h": 0.0}
    for name, (x, want) in probes.items():
        got = sp.gate_states(**{**base, feat: x}, spec=spec)[rule][side]
        assert got == want, f"{rule} {side} {name}: {got} != {want}"


def test_nan_gives_state_zero(spec):
    assert sp.gate_states(NAN, NAN, NAN, spec=spec) == {r: {"long": 0, "short": 0} for r in sp.RULES}
    assert sp.gate_states(None, math.inf, -math.inf, spec=spec) == {r: {"long": 0, "short": 0} for r in sp.RULES}
    # a NaN in one feature does not disturb the other gate
    s = sp.gate_states(NAN, -1.0, 1.0, spec=spec)
    assert s["R1_realized_volatility"] == {"long": 0, "short": 0} and s["R4_price_cascade"] == {"long": 2, "short": 2}


def test_r1_has_the_same_state_on_both_sides(spec):
    assert spec["rules"]["R1_realized_volatility"]["sides"]["long"] == spec["rules"]["R1_realized_volatility"]["sides"]["short"]
    for x in np.linspace(0.0, 0.02, 81):
        s = sp.gate_states(x, 0.0, 0.0, spec=spec)["R1_realized_volatility"]
        assert s["long"] == s["short"]


def test_r4_long_uses_the_low_tail_and_short_the_high_tail(spec):
    long_, short_ = spec["rules"]["R4_price_cascade"]["sides"]["long"], spec["rules"]["R4_price_cascade"]["sides"]["short"]
    assert (long_["feature"], long_["tail"]) == ("drawdown_1h", "low") and (short_["feature"], short_["tail"]) == ("runup_1h", "high")
    assert long_["stay_out_cutoff"] < long_["caution_cutoff"] < 0 < short_["caution_cutoff"] < short_["stay_out_cutoff"]
    # a big fall is a long-side alarm only; a big rise is a short-side alarm only
    fall = sp.gate_states(0.0, long_["stay_out_cutoff"] - 0.01, 0.0, spec=spec)["R4_price_cascade"]
    rise = sp.gate_states(0.0, 0.0, short_["stay_out_cutoff"] + 0.01, spec=spec)["R4_price_cascade"]
    assert fall == {"long": 2, "short": 0} and rise == {"long": 0, "short": 2}


def test_the_two_gates_are_separate_not_combined(spec):
    s = sp.gate_states(1.0, 0.0, 0.0, spec=spec)  # huge volatility only
    assert s["R1_realized_volatility"] == {"long": 2, "short": 2} and s["R4_price_cascade"] == {"long": 0, "short": 0}


def test_cutoffs_equal_the_percentiles_recomputed_from_the_development_features(spec):
    data = REPO / "data" / "raw" / "binance_TACUSDT_1m.csv"
    if not data.exists():
        pytest.skip(f"development klines {data} are absent: the cut-offs could not be recomputed here")
    dev = bs.development_features(data.parent)
    assert int(dev["decision_ms"].max()) <= bs.fk.DEVELOPMENT_END_MS  # development rows only
    for rule, sides in spec["rules"].items():
        for side, c in sides["sides"].items():
            x = dev[c["feature"]].to_numpy(dtype="float64")
            x = x[np.isfinite(x)]
            hi, lo = (95, 90) if c["tail"] == "high" else (5, 10)
            assert c["stay_out_cutoff"] == float(np.percentile(x, hi))
            assert c["caution_cutoff"] == float(np.percentile(x, lo))
            assert c["n_rows"] == len(x)


def test_build_spec_refuses_to_overwrite(tmp_path, spec):
    out = tmp_path / "frozen.json"
    out.write_text(json.dumps(spec), encoding="utf-8")
    with pytest.raises(FileExistsError):
        bs.write_spec(spec, out)

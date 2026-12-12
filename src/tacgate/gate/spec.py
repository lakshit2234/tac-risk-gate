"""Loader and state function for the frozen gate specification config/frozen_gate_v0.json (docs/frozen_gate_v0.md).

Two separate gates, never combined: R1 realized_volatility (rv_1h, same state for long and short) and R4 price_cascade (long: drawdown_1h, low tail;
short: runup_1h, high tail). A state is 0 = clear, 1 = caution, 2 = stay out; a NaN feature gives 0. The cut-offs are plain numbers stored in the file and are
never recomputed here. The feature definitions are the ones in tacgate.phase2.features_klines (not copied: the names are checked against it).
Any change to the file needs a new spec version and a new trial row.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from tacgate.phase2 import features_klines as fk

SPEC_PATH = Path(__file__).resolve().parents[3] / "config" / "frozen_gate_v0.json"  # anchored to the repo root, not the working directory
SPEC_VERSION = "v0"
RULES = ("R1_realized_volatility", "R4_price_cascade")
SIDES = ("long", "short")
HIGH, LOW = "high", "low"
EXPECTED_FEATURES = {"R1_realized_volatility": {"long": ("rv_1h", HIGH), "short": ("rv_1h", HIGH)},
                     "R4_price_cascade": {"long": ("drawdown_1h", LOW), "short": ("runup_1h", HIGH)}}
KILL_FIELDS = ("min_weeks", "stop_if_stay_out_share_above", "no_risk_episode_period_must_be_extended", "no_real_money_before")


class SpecError(ValueError):
    """The frozen gate file is missing something or is not what the pre-registration says."""


def sha256_of(path: Path = SPEC_PATH) -> str:
    """SHA-256 of the file with line endings normalised to LF (so a Windows checkout with CRLF gives the same hash)."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def validate(spec: dict) -> dict:
    """Raise SpecError unless the spec is exactly the pre-registered shape; return it."""
    if not isinstance(spec, dict):
        raise SpecError("the spec must be a JSON object")
    if spec.get("spec_version") != SPEC_VERSION:
        raise SpecError(f"spec_version must be {SPEC_VERSION!r}, got {spec.get('spec_version')!r}")
    for k in ("created_utc", "development_data", "described_for", "rules", "paper_trading_kill_criteria", "not_used", "combined_gate"):
        if k not in spec:
            raise SpecError(f"missing key {k!r}")
    if spec["combined_gate"] is not False:
        raise SpecError("there is no combined gate: combined_gate must be false")
    if set(spec["rules"]) != set(RULES):
        raise SpecError(f"rules must be exactly {list(RULES)}, got {sorted(spec['rules'])}")
    df = spec["described_for"]
    if (df.get("horizon_h"), df.get("threshold"), df.get("lead_window_min"), df.get("decision_grid_min")) != (24, 0.3, 60, 5):
        raise SpecError("described_for must be 24 h, 0.3, lead 60 min, grid 5 min")
    for rule, sides in EXPECTED_FEATURES.items():
        got = spec["rules"][rule].get("sides", {})
        if set(got) != set(SIDES):
            raise SpecError(f"{rule}: sides must be {list(SIDES)}")
        for side, (feat, tail) in sides.items():
            c = got[side]
            if (c.get("feature"), c.get("tail")) != (feat, tail):
                raise SpecError(f"{rule} {side}: must use {feat} with the {tail} tail, got {c.get('feature')} / {c.get('tail')}")
            if feat not in fk.FEATURE_COLUMNS:
                raise SpecError(f"{feat} is not a feature in features_klines")
            so, ca = c.get("stay_out_cutoff"), c.get("caution_cutoff")
            if not (_finite(so) and _finite(ca)):
                raise SpecError(f"{rule} {side}: cut-offs must be finite numbers")
            if (tail == HIGH and not ca <= so) or (tail == LOW and not so <= ca):
                raise SpecError(f"{rule} {side}: the stay-out cut-off must lie beyond the caution cut-off")
            if not (isinstance(c.get("n_rows"), int) and c["n_rows"] > 0):
                raise SpecError(f"{rule} {side}: n_rows must be a positive integer")
    r1 = spec["rules"]["R1_realized_volatility"]["sides"]
    if r1["long"] != r1["short"]:
        raise SpecError("R1 must have the same feature and cut-offs for long and short")
    dd = spec["development_data"]
    if not all(k in dd for k in ("decision_time_first_utc", "decision_time_last_utc", "decision_time_last_ms")) or dd["decision_time_last_ms"] > fk.DEVELOPMENT_END_MS:
        raise SpecError("development_data must name its date range and end at or before 2026-07-31 00:00 UTC")
    kc = spec["paper_trading_kill_criteria"]
    if any(k not in kc for k in KILL_FIELDS) or kc["min_weeks"] < 8 or kc["stop_if_stay_out_share_above"] != 0.5:
        raise SpecError("paper_trading_kill_criteria are missing or weaker than the pre-registered ones")
    return spec


def load_spec(path: Path | None = None) -> dict:
    p = Path(path) if path is not None else SPEC_PATH
    try:
        spec = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SpecError(f"frozen gate file not found: {p}") from exc
    except json.JSONDecodeError as exc:
        raise SpecError(f"frozen gate file is not valid JSON: {exc}") from exc
    return validate(spec)


def state_from_cutoffs(x, tail: str, caution_cutoff: float, stay_out_cutoff: float) -> int:
    """0 clear, 1 caution, 2 stay out. High tail: at or above the cut-off; low tail: at or below it. NaN, None or infinity gives 0."""
    if x is None or not _finite(float(x)):
        return 0
    x = float(x)
    if tail == HIGH:
        return 2 if x >= stay_out_cutoff else 1 if x >= caution_cutoff else 0
    return 2 if x <= stay_out_cutoff else 1 if x <= caution_cutoff else 0


def gate_states(rv_1h, drawdown_1h, runup_1h, spec: dict | None = None) -> dict[str, dict[str, int]]:
    """The state of each gate and side: {"R1_realized_volatility": {"long": s, "short": s}, "R4_price_cascade": {...}}. The gates are evaluated separately."""
    spec = load_spec() if spec is None else spec
    values = {"rv_1h": rv_1h, "drawdown_1h": drawdown_1h, "runup_1h": runup_1h}
    out: dict[str, dict[str, int]] = {}
    for rule in RULES:
        out[rule] = {}
        for side in SIDES:
            c = spec["rules"][rule]["sides"][side]
            out[rule][side] = state_from_cutoffs(values[c["feature"]], c["tail"], c["caution_cutoff"], c["stay_out_cutoff"])
    return out

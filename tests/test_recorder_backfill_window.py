"""Backfill start clamp for the 30 day endpoints. Fake clock, fake session, no network."""
import csv
from urllib.parse import urlparse

import pytest
import requests

from tacgate.data import recorder as rec
from tacgate.data.binance_klines import IPBannedError

P = rec.PERIOD_MS
NOW = 1_797_065_100_000  # multiple of 5 minutes (2026-12-12 08:45 UTC)
DAY = 86_400_000
OI = rec.DATASETS[0]
HIST = {d.path: d for d in rec.DATASETS}


class Resp:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code, self._payload, self.text, self.headers = status, payload, text, {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error", response=self)


class Session:
    """Like Binance: 400 if startTime is older than now - 30 days; else rows in start..end."""

    def __init__(self, now, bad_paths=None):
        self.now, self.calls, self.bad_paths = now, [], dict(bad_paths or {})

    def get(self, url, params=None, timeout=None):
        path = urlparse(url).path
        self.calls.append((path, dict(params)))
        if path in self.bad_paths:
            return Resp(400, text=self.bad_paths[path])
        if params["startTime"] < self.now - rec.RETENTION_MS:
            return Resp(400, text='{"code":-1130,"msg":"startTime too old"}')
        ds = HIST[path]
        ts = range(params["startTime"] - params["startTime"] % P + P * (params["startTime"] % P > 0),
                   min(params["endTime"], self.now) + 1, P)
        recs = []
        for t in list(ts)[: params["limit"]]:
            d = {f: "1" for f in ds.fields}
            d["timestamp"] = t
            if "symbol" in d:
                d["symbol"] = "TACUSDT"
            recs.append(d)
        return Resp(200, recs)

    def starts(self, path):
        return [q["startTime"] for p, q in self.calls if p == path]


def write_rows(ds, data_dir, stamps):
    path = ds.csv_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(ds.columns)
        for t in stamps:
            row = ["TACUSDT" if c == "symbol" else "1" for c in ds.fields]
            row[ds.ts_index] = t
            w.writerow(row + [1])


def log_text(tmp_path):
    p = rec.errors_log_path(tmp_path)
    return p.read_text(encoding="utf-8") if p.exists() else ""


def test_constants_are_named():
    assert rec.RETENTION_MS == 30 * DAY
    assert rec.WINDOW_SAFETY_MARGIN_MS == 2 * 3_600_000


def test_empty_file_start_is_clamped_inside_the_window(tmp_path):
    api = Session(NOW)
    rec.backfill_dataset(tmp_path, OI, api, sleep=lambda s: None, clock=lambda: NOW)
    first = api.starts(OI.path)[0]
    assert first >= NOW - rec.RETENTION_MS + rec.WINDOW_SAFETY_MARGIN_MS  # not at the edge
    assert first - (NOW - rec.RETENTION_MS) < rec.WINDOW_SAFETY_MARGIN_MS + P  # and not needlessly far in
    assert first % P == 0


def test_the_old_exact_edge_start_is_what_binance_rejects():
    assert Session(NOW).get("https://x" + OI.path, {"startTime": NOW - rec.RETENTION_MS - 1, "endTime": NOW, "limit": 500}).status_code == 400


def test_recent_last_row_start_is_unchanged(tmp_path):
    last = NOW - 21 * DAY
    write_rows(OI, tmp_path, [last - P, last])
    api = Session(NOW)
    rec.backfill_dataset(tmp_path, OI, api, sleep=lambda s: None, clock=lambda: NOW)
    assert api.starts(OI.path)[0] == last + P
    assert "permanent gap" not in log_text(tmp_path)


def test_stored_row_older_than_window_logs_permanent_gap_and_continues(tmp_path):
    last = NOW - 40 * DAY
    write_rows(OI, tmp_path, [last])
    api = Session(NOW)
    n = rec.backfill_dataset(tmp_path, OI, api, sleep=lambda s: None, clock=lambda: NOW)  # must not raise
    floor = rec.window_start_ms(NOW)
    assert api.starts(OI.path)[0] == floor and n > 0
    text = log_text(tmp_path)
    assert "GAP" in text and "permanent gap" in text
    assert rec.utc_str(last + P) in text and rec.utc_str(floor - P) in text  # exact UTC start and end
    ts = [int(r["timestamp"]) for r in csv.DictReader(open(OI.csv_path(tmp_path)))]
    assert ts[0] == last and ts[1] >= floor  # nothing filled in


def test_400_on_one_dataset_does_not_stop_the_others_and_body_is_reported(tmp_path):
    body = '{"code":-1130,"msg":"Invalid data sent for parameter startTime."}'
    api = Session(NOW, bad_paths={OI.path: body})
    counts = rec.backfill(tmp_path, api, sleep=lambda s: None, clock=lambda: NOW)
    assert counts["open_interest"] is None
    assert all(counts[d.name] > 0 for d in rec.DATASETS[1:])
    text = log_text(tmp_path)
    assert "open_interest" in text and "status=400" in text and "Invalid data sent" in text


def test_main_exit_code_is_1_when_a_dataset_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(rec, "backfill", lambda d: {"open_interest": None, "taker_buy_sell": 3})
    assert rec.main(["backfill", "--data-dir", str(tmp_path)]) == 1


def test_ip_ban_still_stops_everything(tmp_path):
    class Ban:
        def get(self, url, params=None, timeout=None):
            r = Resp(418)
            r.headers = {"Retry-After": "60"}
            return r

    with pytest.raises(IPBannedError):
        rec.backfill(tmp_path, Ban(), sleep=lambda s: None, clock=lambda: NOW)


def test_default_data_dir_is_the_repo_data_raw_whatever_the_working_directory(tmp_path, monkeypatch):
    from pathlib import Path

    from tacgate.data import lag_analysis, quality_recorder

    repo = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(tmp_path)
    for mod in (rec, quality_recorder, lag_analysis):
        assert mod.DEFAULT_DIR.is_absolute()
        assert mod.DEFAULT_DIR == repo / "data" / "raw"
    assert (repo / "src" / "tacgate" / "data" / "recorder.py").exists()

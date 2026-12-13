"""Tests for the dashboard exporter and the static site. Offline: synthetic paper log in a temp folder; the real paper log is never read here."""
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tacgate.data.recorder import append_rows
from tacgate.gate import export_site as ex
from tacgate.gate import live
from tacgate.gate import spec as sp

REPO = Path(__file__).resolve().parents[1]
SITE = REPO / "site"
GRID = 300_000
SHA = sp.sha256_of()


def ms(text):
    return int(datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp() * 1000)


class Clock:
    def __init__(self, text):
        self.t = ms(text)

    def __call__(self):
        return self.t


def make_paper(tmp_path, n=0, now="2026-12-12 12:00:30", start_clock="2026-12-12 10:02:30", states=None, sha=SHA, complete=None, values=None):
    """paper_start at 10:05 and n logged rows from there. states(i) -> (r1, r4long, r4short); values(i) -> (rv, dd, ru)."""
    d = tmp_path / "paper"
    live.init(d, clock=Clock(start_clock), repo=tmp_path)
    s0 = live.read_start(d)["paper_start_ms"]
    rows = []
    for i in range(n):
        t = s0 + i * GRID
        a, b, c = states(i) if states else (0, 0, 0)
        rv, dd, ru = values(i) if values else (0.003, -0.01, 0.01)
        ok = "true" if (complete is None or complete(i)) else "false"
        rows.append([live.utc_str(t), repr(rv), a, repr(dd), b, repr(ru), c, ok, live.utc_str(t + 20_000), "20.000", sha])
    if rows:
        append_rows(d / "gate_states.csv", live.COLUMNS, rows)
    return d, Clock(now), s0


def build(d, clock, **kw):
    return ex.build_status(d, clock=clock, **kw)


# ----------------------------------------------------------------- exporter ---

def test_only_whitelisted_keys_at_every_level(tmp_path):
    d, clock, _ = make_paper(tmp_path, 30, states=lambda i: (i % 3, 2, 1))
    s = build(d, clock)
    assert set(s) == set(ex.TOP_KEYS)
    assert set(s["gates"]) == {"R1", "R4_long", "R4_short"}
    for g in s["gates"].values():
        assert set(g) == set(ex.GATE_KEYS) and set(g["shares"]) == set(ex.SHARE_KEYS) and set(g["shares"]["all"]) == set(ex.SHARE_VALUE_KEYS)
    assert set(s["kill_rule"]) == set(ex.KILL_KEYS) and set(s["kill_rule"]["triggered"]) == {"R1", "R4_long", "R4_short"}
    assert set(s["timeline"]) == {"R1", "R4_long", "R4_short"}
    for pts in s["timeline"].values():
        assert all(set(p) == set(ex.POINT_KEYS) for p in pts)
    text = json.dumps(s)
    for forbidden in ("holdout", "klines", "recorder", "data/raw", "data/processed", "depth"):
        assert forbidden not in text


def test_counts_shares_and_current_state(tmp_path):
    d, clock, s0 = make_paper(tmp_path, 24, states=lambda i: (2 if i < 6 else 1 if i < 12 else 0, 0, 2),
                              complete=lambda i: i != 3, values=lambda i: (0.001 * i, -0.0, 0.02))
    s = build(d, clock)  # now = 12:00:30 -> expected = (12:00 - 10:05) / 5 min + 1 = 24 rows
    assert (s["rows_logged"], s["rows_expected"], s["rows_missing"]) == (24, 24, 0)
    assert s["data_complete_share"] == round(23 / 24, 6)
    assert s["paper_start_utc"] == "2026-12-12 10:05:00" and s["earliest_end_utc"] == "2027-02-06 10:05:00" and s["target_weeks"] == 8
    assert s["last_decision_time_utc"] == "2026-12-12 12:00:00"
    r1 = s["gates"]["R1"]
    assert r1["state"] == 0 and r1["value"] == 0.023 and r1["shares"]["all"] == {"caution": 0.25, "stay_out": 0.25}
    assert s["gates"]["R4_short"]["state"] == 2 and s["gates"]["R4_short"]["shares"]["all"]["stay_out"] == 1.0
    assert s["gates"]["R1"]["caution_cutoff"] == 0.0038176246 and s["gates"]["R1"]["stay_out_cutoff"] == 0.0051837188
    assert s["spec_sha256"] == SHA
    assert "no rule fired" in r1["reason"] and "cut-off" in r1["reason"]


def test_missing_rows_are_counted(tmp_path):
    d, clock, s0 = make_paper(tmp_path, 10, now="2026-12-12 11:00:30")  # expected 12 rows (10:05 to 11:00), 10 logged
    s = build(d, clock)
    assert (s["rows_logged"], s["rows_expected"], s["rows_missing"]) == (10, 12, 2)


def test_rows_before_the_paper_start_are_never_exported(tmp_path):
    d, clock, s0 = make_paper(tmp_path, 3)
    append_rows(d / "gate_states.csv", live.COLUMNS, [[live.utc_str(s0 - 2 * GRID), "0.001", 0, "0", 0, "0", 0, "true", "x", "0", SHA]])
    s = build(d, clock)
    assert s["rows_logged"] == 3 and s["timeline"]["R1"][0]["hour_utc"] == "2026-12-12 10:00:00"


def test_hourly_downsample_takes_the_worst_state_and_the_last_value(tmp_path):
    # rows 10:05 ... : states in the 10:xx hour are 0,0,1,0,2,0,0,0,0,0,0 (11 rows 10:05 to 10:55); the 11:xx hour is all 1
    states = [0, 0, 1, 0, 2, 0, 0, 0, 0, 0, 0] + [1] * 13
    d, clock, _ = make_paper(tmp_path, len(states), states=lambda i: (states[i], 0, 0), values=lambda i: (0.001 * (i + 1), -0.0, 0.0))
    pts = build(d, clock)["timeline"]["R1"]
    assert [p["hour_utc"] for p in pts] == ["2026-12-12 10:00:00", "2026-12-12 11:00:00", "2026-12-12 12:00:00"]
    assert pts[0]["worst_state"] == 2 and pts[0]["last_value"] == 0.011  # last row of hour 10 is row 11 (10:55)
    assert pts[1]["worst_state"] == 1 and pts[1]["last_value"] == 0.023
    assert pts[2]["worst_state"] == 1  # 12:00 row only


def test_an_hour_without_rows_is_a_null_point(tmp_path):
    d, clock, s0 = make_paper(tmp_path, 2)
    append_rows(d / "gate_states.csv", live.COLUMNS, [[live.utc_str(ms("2026-12-12 12:00:00")), "0.003", 1, "-0.01", 0, "0.01", 0, "true", "x", "0", SHA]])
    pts = build(d, clock)["timeline"]["R1"]
    assert [p["worst_state"] for p in pts] == [0, None, 1] and pts[1]["last_value"] is None


def test_window_shares_are_null_until_the_period_spans_them(tmp_path):
    d, clock, _ = make_paper(tmp_path, 100)
    s = build(d, clock)
    assert s["gates"]["R1"]["shares"]["last_24h"] is None and s["gates"]["R1"]["shares"]["last_7d"] is None
    n = 8 * 288  # 8 days of rows
    d2, clock2, _ = make_paper(tmp_path / "b", n, now="2026-12-20 10:05:30", states=lambda i: (2 if i >= n - 72 else 0, 0, 0))
    s2 = build(d2, clock2)["gates"]["R1"]["shares"]
    assert s2["last_24h"]["stay_out"] == 0.25 and s2["last_7d"]["stay_out"] == round(72 / 2016, 6)
    assert s2["all"]["stay_out"] == round(72 / n, 6)


def test_window_share_is_null_if_the_window_has_too_few_rows(tmp_path):
    n = 8 * 288
    d, clock, _ = make_paper(tmp_path, n, now="2026-12-20 10:05:30", complete=None)
    # keep only every other row of the last day: coverage 50 percent
    df = live.read_log(d)
    keep = [i for i in range(n) if i < n - 288 or i % 2 == 0]
    (d / "gate_states.csv").unlink()
    append_rows(d / "gate_states.csv", live.COLUMNS, df.iloc[keep].values.tolist())
    assert build(d, clock)["gates"]["R1"]["shares"]["last_24h"] is None


def test_kill_rule_flag(tmp_path):
    d, clock, _ = make_paper(tmp_path, 20, states=lambda i: (2 if i < 11 else 0, 2 if i < 10 else 0, 1))
    k = build(d, clock)["kill_rule"]
    assert k["stay_out_share_threshold"] == 0.5
    assert k["triggered"] == {"R1": True, "R4_long": False, "R4_short": False}  # 11/20 above 50 percent; exactly 10/20 is not above


def test_empty_log_gives_a_valid_file_with_nulls(tmp_path):
    d, clock, _ = make_paper(tmp_path, 0)
    s = build(d, clock)
    assert s["rows_logged"] == 0 and s["last_decision_time_utc"] is None and s["data_complete_share"] is None
    for g in s["gates"].values():
        assert g["state"] is None and g["value"] is None and all(v is None for v in g["shares"].values()) and g["caution_cutoff"] is not None
    assert s["timeline"] == {"R1": [], "R4_long": [], "R4_short": []} and s["kill_rule"]["triggered"] == {"R1": False, "R4_long": False, "R4_short": False}
    out = tmp_path / "o" / "status.json"
    ex.write_atomic(s, out)
    assert json.loads(out.read_text())["rows_logged"] == 0


def test_a_missing_value_gives_null_and_a_plain_reason(tmp_path):
    d, clock, s0 = make_paper(tmp_path, 1)
    append_rows(d / "gate_states.csv", live.COLUMNS, [[live.utc_str(s0 + GRID), "", 0, "", 0, "", 0, "false", "x", "0", SHA]])
    g = build(d, clock)["gates"]["R4_long"]
    assert g["value"] is None and "missing" in g["reason"] and g["state"] == 0


def test_spec_hash_mismatch_refuses(tmp_path):
    spec_copy = tmp_path / "spec.json"
    shutil.copy(sp.SPEC_PATH, spec_copy)
    d = tmp_path / "paper"
    live.init(d, spec_path=spec_copy, clock=Clock("2026-12-12 10:02:30"), repo=tmp_path)
    spec_copy.write_text(spec_copy.read_text(encoding="utf-8").replace('"stay_out_cutoff": 0.005183718765719159', '"stay_out_cutoff": 0.005'), encoding="utf-8")
    with pytest.raises(ex.ExportError, match="hash mismatch"):
        ex.build_status(d, spec_copy, clock=Clock("2026-12-12 12:00:00"))


def test_a_logged_row_with_another_hash_refuses(tmp_path):
    d, clock, s0 = make_paper(tmp_path, 5)
    append_rows(d / "gate_states.csv", live.COLUMNS, [[live.utc_str(s0 + 5 * GRID), "0.003", 0, "-0.01", 0, "0.01", 0, "true", "x", "0", "0" * 64]])
    with pytest.raises(ex.ExportError, match="different spec hash"):
        build(d, clock)
    d2, clock2, s02 = make_paper(tmp_path / "x", 5, sha="1" * 64)  # all rows carry another hash
    with pytest.raises(ex.ExportError):
        build(d2, clock2)


def test_missing_files_refuse(tmp_path):
    with pytest.raises(ex.ExportError, match="missing file"):
        ex.build_status(tmp_path / "nothing", clock=Clock("2026-12-12 12:00:00"))
    d, clock, _ = make_paper(tmp_path, 0)
    with pytest.raises(ex.ExportError, match="missing file"):
        ex.build_status(d, tmp_path / "no_spec.json", clock=clock)
    assert ex.main(["--dir", str(tmp_path / "nothing"), "--out", str(tmp_path / "o.json")]) == 1
    assert not (tmp_path / "o.json").exists()


def test_output_is_deterministic_sorted_and_atomic(tmp_path):
    d, clock, _ = make_paper(tmp_path, 40, states=lambda i: (i % 3, i % 2, 0))
    out = tmp_path / "site" / "data" / "status.json"
    ex.write_atomic(build(d, clock), out)
    first = out.read_bytes()
    ex.write_atomic(build(d, clock), out)
    assert out.read_bytes() == first
    data = json.loads(first)
    assert json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n" == first.decode()
    assert [p.name for p in out.parent.iterdir()] == ["status.json"]  # no temp file left


def test_a_failed_write_leaves_no_temp_file_and_keeps_the_old_file(tmp_path, monkeypatch):
    out = tmp_path / "status.json"
    out.write_text("old\n")
    monkeypatch.setattr(ex.os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("boom")))
    with pytest.raises(OSError):
        ex.write_atomic({"a": 1}, out)
    assert out.read_text() == "old\n" and [p.name for p in tmp_path.iterdir()] == ["status.json"]


# --------------------------------------------------------------------- site ---

def read(name):
    return (SITE / name).read_text(encoding="utf-8")


def test_site_files_exist():
    for name in ("index.html", "styles.css", "app.js", "_headers"):
        assert (SITE / name).is_file(), name


def test_index_has_noindex_and_the_banner_and_no_inline_code_or_style():
    html = read("index.html")
    assert '<meta name="robots" content="noindex, nofollow">' in html
    assert "Prototype under paper validation. Not a validated gate. Not financial advice. It does not predict price. No real money is involved." in html
    assert "TAC Risk Gate" in html and "Prototype risk gate for TACUSDT perpetual futures, under paper validation" in html
    assert not re.search(r"<script(?![^>]*\bsrc=)", html) and " style=" not in html and "onclick" not in html.lower()
    for word in ("FAIL", "INCONCLUSIVE", "TOO RESTRICTIVE", "CONSISTENT WITH USEFULNESS, NOT PROVEN", "75 percent", "15 percent", "not validated", "docs/paper_success_criteria.md"):
        assert word in html
    assert "v0.1" in html and "What this page is not" in html
    assert not re.search(r"\b(buy now|sell now|go long|go short)\b", html, re.I) and not re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", html)


def test_no_external_urls_in_markup_or_css():
    html, css = read("index.html"), read("styles.css")
    for attr in re.findall(r'\b(?:src|href|action|data)="([^"]*)"', html):
        assert not re.match(r"(?i)(https?:)?//", attr), attr
    assert not re.search(r"https?://", html)
    assert not re.search(r"url\(\s*['\"]?(https?:)?//", css, re.I) and "@import" not in css and "@font-face" not in css


def test_app_js_is_safe():
    js = read("app.js")
    for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "document.write", "new Function", "setAttribute(\"style\"", "XMLHttpRequest", "WebSocket", "sendBeacon", "import("):
        assert bad not in js, bad
    assert re.findall(r"fetch\(([^,)]*)", js) == ["url"]  # one helper, called only with DATA_URL and LOCAL_URL
    assert re.findall(r"fetchJson\(([A-Z_]+)\)", js) == ["DATA_URL", "LOCAL_URL"]
    assert "textContent" in js


def test_headers_file_has_csp_noindex_and_the_rest():
    h = read("_headers")
    assert "X-Robots-Tag: noindex, nofollow" in h
    assert "Content-Security-Policy: default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self' https://raw.githubusercontent.com" in h
    assert "X-Content-Type-Options: nosniff" in h and "Referrer-Policy: no-referrer" in h


def test_generated_data_is_git_ignored_but_the_site_is_not():
    import subprocess
    ignored = lambda p: subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", p]).returncode == 0
    assert ignored("site/data/status.json")
    assert not ignored("site/index.html") and not ignored("site/app.js")


def test_no_generated_data_is_committed_in_the_site_folder():
    import subprocess
    tracked = subprocess.run(["git", "-C", str(REPO), "ls-files", "site"], capture_output=True, text=True).stdout.split()
    assert not any(t.startswith("site/data/") for t in tracked)


# ------------------------------------------------- readability and printing ---

CSS = (SITE / "styles.css").read_text(encoding="utf-8")


def css_vars(block: str) -> dict:
    return dict(re.findall(r"(--[a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\b", block))


def palettes():
    """{'light': vars, 'dark': vars, 'print': vars} parsed from the :root blocks of styles.css (dark and print override the light values)."""
    light_block = re.search(r":root\s*\{([^}]*)\}", CSS).group(1)
    dark_block = re.search(r"prefers-color-scheme:\s*dark\)\s*\{\s*:root\s*\{([^}]*)\}", CSS).group(1)
    print_block = re.search(r"@media print\s*\{\s*:root\s*\{([^}]*)\}", CSS).group(1)
    light = css_vars(light_block)
    return {"light": light, "dark": {**light, **css_vars(dark_block)}, "print": {**light, **css_vars(print_block)}}


def luminance(hex_color: str) -> float:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# (text colour variable, background variable, where it is used in styles.css)
TEXT_PAIRS = [
    ("--fg", "--bg", "body text, headings, banner, notice, list text"),
    ("--fg", "--card", "card text, table cells, facts"),
    ("--fg", "--clear-bg", "table header"),
    ("--muted", "--bg", ".note, .snapshot, .subtitle, footer, svg axis labels"),
    ("--muted", "--card", ".sub, .values, .foot, facts labels, gauge labels"),
    ("--clear", "--card", "Clear state word"),
    ("--caution", "--card", "Caution state word"),
    ("--stay", "--card", "Stay out state word, kill-rule triggered cell"),
    ("--clear", "--clear-bg", ".nodata message"),
    ("--caution", "--caution-bg", ".warn (stale snapshot)"),
]


@pytest.mark.parametrize("mode", ["light", "dark", "print"])
def test_every_text_colour_has_at_least_4_5_to_1_contrast(mode):
    pal = palettes()[mode]
    for fg, bg, where in TEXT_PAIRS:
        ratio = contrast(pal[fg], pal[bg])
        assert ratio >= 4.5, f"{mode}: {fg} {pal[fg]} on {bg} {pal[bg]} = {ratio:.2f} ({where})"
    assert contrast(pal["--focus"], pal["--bg"]) >= 3.0  # focus outline


def test_contrast_function_matches_known_values():
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=0.02)


def rule(selector: str) -> str:
    m = re.search(r"(?m)^" + re.escape(selector) + r"\s*\{([^}]*)\}", CSS)
    assert m, selector
    return m.group(1)


@pytest.mark.parametrize("selector,min_px", [(".banner", 4), (".notice", 3)])
def test_banner_and_notice_stand_on_their_own_without_colour(selector, min_px):
    r = rule(selector)
    border = re.search(r"border:\s*(\d+)px solid var\(--fg\)", r)
    assert border and int(border.group(1)) >= min_px  # thick solid border in the text colour
    assert "color: var(--fg)" in r and "var(--muted)" not in r and "background" not in r
    assert re.search(r"font-weight:\s*(700|800|900|bold)", r)
    assert "opacity" not in r


def test_the_banner_bar_has_only_the_plain_page_background():
    r = rule(".bannerbar")
    assert "background: var(--bg)" in r


def test_print_section_and_colour_adjust_and_break_rules():
    assert CSS.count("print-color-adjust: exact") >= 1 and "-webkit-print-color-adjust: exact" in CSS
    adj = re.search(r"([^{}]*)\{\s*-webkit-print-color-adjust: exact; print-color-adjust: exact;", CSS).group(1)
    for sel in (".sw", ".card", ".gauge", "#timelines svg", ".progress svg"):
        assert sel in adj, sel
    assert re.search(r"tr, \.card, \.tl \{ break-inside: avoid", CSS)
    printed = CSS[CSS.index("@media print"):]
    assert "size: A4" in printed and "break-inside: avoid" in printed and ".bannerbar { position: static" in printed
    assert "break-after: avoid" in printed


def test_legend_swatches_have_a_visible_border_and_a_text_label():
    assert re.search(r"\.sw \{[^}]*border: 2px solid var\(--fg\)", CSS)
    html = read("index.html")
    legend = re.search(r'<ul class="legend".*?</ul>', html, re.S).group(0)
    for label in ("Clear", "Caution", "Stay out", "No row"):
        assert re.search(r'<span class="sw s?[0-9n]"></span>' + label, legend), label
    assert "height of the bar" in html


def test_state_is_not_shown_by_colour_alone():
    js = read("app.js")
    assert "BAR_HEIGHT" in js and "STATE_NAMES" in js  # bar height and a state word, not just a colour class
    html = read("index.html")
    for state_word in ("Clear", "Caution", "Stay out"):
        assert state_word in html


def test_every_shares_row_carries_its_own_gate_and_side_label():
    js = read("app.js")
    assert 'el("th", null, g.label)' in js and 'i === 0 ? g.label' not in js

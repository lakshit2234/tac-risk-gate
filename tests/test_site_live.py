"""Static checks of the live-fetch page, plus the validation function run in Node when Node is available."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parents[1] / "site"
URL = "https://raw.githubusercontent.com/lakshit2234/tac-gate-live/main/status.json"
JS = (SITE / "app.js").read_text(encoding="utf-8")


def test_data_url_constant_present_exactly_once_at_top():
    assert JS.count(URL) == 1
    assert re.search(r'^var DATA_URL = "' + re.escape(URL) + '";$', JS, re.M)
    assert JS.index("DATA_URL =") < JS.index("(function")


def test_no_other_external_url_in_site_files():
    allowed = {URL, "https://raw.githubusercontent.com", "http://www.w3.org/2000/svg"}
    for name in ("app.js", "index.html", "styles.css", "_headers"):
        text = (SITE / name).read_text(encoding="utf-8")
        for u in re.findall(r"https?://[^\s\"')]+", text):
            assert u in allowed, (name, u)
    assert "raw.githubusercontent.com" not in (SITE / "index.html").read_text(encoding="utf-8")


def test_csp_connect_src_allows_exactly_self_and_raw_github():
    h = (SITE / "_headers").read_text(encoding="utf-8")
    csp = re.search(r"Content-Security-Policy: (.*)", h).group(1)
    assert "connect-src 'self' https://raw.githubusercontent.com" in csp
    assert csp.count("https://") == 1 and csp.count("raw.githubusercontent.com") == 1
    assert "'unsafe-inline'" not in csp and "'unsafe-eval'" not in csp and "script-src 'self';" in csp


def test_page_has_the_new_elements_and_note():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    for i in ("runner-stale", "updatefail", "stale", "nodata"):
        assert f'id="{i}"' in html
    assert "Updates automatically every minute; data is about 5 to 10 minutes behind." in html


def test_code_reads_no_innerhtml_and_uses_no_store_polling():
    assert "innerHTML" not in JS and "outerHTML" not in JS
    assert 'cache: "no-store"' in JS and "POLL_MS = 60000" in JS and "setInterval(load, POLL_MS)" in JS
    assert "has not logged for" in JS and "The laptop may be off or asleep." in JS
    assert "Update failed at" in JS and "showing data from" in JS and "RUNNER_STALE_MIN = 15" in JS and "STALE_MIN = 60" in JS


# ---- validation function in Node (skipped without Node; then only the static checks above ran) ----
node = shutil.which("node")


def good():
    g = lambda label: {"label": label, "feature": "rv_1h", "tail": "high", "state": 1, "value": 0.004, "caution_cutoff": 0.0038, "stay_out_cutoff": 0.0052,
                       "reason": "ok", "shares": {"all": {"caution": 0.1, "stay_out": 0.0}, "last_24h": None, "last_7d": None}}
    return {"generated_utc": "2026-12-12 12:00:30", "paper_start_utc": "2026-12-12 10:05:00", "target_weeks": 8, "earliest_end_utc": "2027-02-06 10:05:00",
            "days_elapsed": 0.1, "rows_logged": 24, "rows_expected": 24, "rows_missing": 0, "data_complete_share": 1.0, "last_decision_time_utc": "2026-12-12 12:00:00",
            "gates": {"R1": g("R1"), "R4_long": g("R4 long"), "R4_short": g("R4 short")},
            "kill_rule": {"stay_out_share_threshold": 0.5, "triggered": {"R1": False, "R4_long": False, "R4_short": False}},
            "timeline": {"R1": [{"hour_utc": "2026-12-12 10:00:00", "worst_state": 2, "last_value": 0.1}], "R4_long": [], "R4_short": []},
            "spec_sha256": "a" * 64, "unknown_extra": {"x": 1}}


def bad_cases():
    def mut(f):
        d = good()
        f(d)
        return d
    return {
        "not_object": [1, 2],
        "no_generated": mut(lambda d: d.pop("generated_utc")),
        "bad_generated": mut(lambda d: d.update(generated_utc="yesterday")),
        "long_string": mut(lambda d: d["gates"]["R1"].update(reason="x" * 5000)),
        "state_3": mut(lambda d: d["gates"]["R1"].update(state=3)),
        "state_str": mut(lambda d: d["gates"]["R1"].update(state="1")),
        "number_str": mut(lambda d: d["gates"]["R1"].update(value="0.1")),
        "missing_gate": mut(lambda d: d["gates"].pop("R4_short")),
        "gates_array": mut(lambda d: d.update(gates=[])),
        "share_bad": mut(lambda d: d["gates"]["R1"]["shares"].update(all={"caution": "a", "stay_out": 0})),
        "timeline_state": mut(lambda d: d["timeline"]["R1"].append({"hour_utc": "x", "worst_state": 9, "last_value": 0})),
        "timeline_huge": mut(lambda d: d["timeline"].update(R1=[{"hour_utc": "x", "worst_state": 0, "last_value": 0}] * 2001)),
        "weeks_zero": mut(lambda d: d.update(target_weeks=0)),
        "flag_bad": mut(lambda d: d["kill_rule"]["triggered"].update(R1="yes")),
    }


@pytest.mark.skipif(node is None, reason="Node is not installed; validateStatus was checked by reading the code only")
def test_validate_status_in_node(tmp_path):
    cases = {"good": good(), **bad_cases()}
    # Infinity/NaN cannot be written as JSON, so these two are built inside Node
    runner = tmp_path / "run.js"
    cases_file = tmp_path / "cases.json"
    cases_file.write_text(json.dumps(cases))
    runner.write_text(
        "const m = require(process.argv[2]); const c = JSON.parse(require('fs').readFileSync(process.argv[3], 'utf8'));\n"
        "const out = {}; for (const k in c) out[k] = m.validateStatus(c[k]);\n"
        "const g = JSON.parse(JSON.stringify(c.good)); g.gates.R1.value = Infinity; out.infinity = m.validateStatus(g);\n"
        "const h = JSON.parse(JSON.stringify(c.good)); h.rows_logged = NaN; out.nan = m.validateStatus(h);\n"
        "console.log(JSON.stringify({out, url: m.DATA_URL}));\n")
    r = subprocess.run([node, str(runner), str(SITE / "app.js"), str(cases_file)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    res = json.loads(r.stdout)
    assert res["out"]["good"] is None, res["out"]["good"]  # unknown keys are ignored
    for k, v in res["out"].items():
        if k != "good":
            assert isinstance(v, str) and v, f"{k} was accepted"
    assert res["url"] == URL

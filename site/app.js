/* TAC Risk Gate dashboard. Prototype under paper validation: it shows states and shares from a status file and claims nothing.
   Everything is drawn with textContent and the DOM API (never HTML strings). Requests: the remote status file below, and a one-time
   same-origin fallback to data/status.json. The remote file is untrusted: it is validated before anything is drawn. */
var DATA_URL = "https://raw.githubusercontent.com/lakshit2234/tac-gate-live/main/status.json";
(function () {
  "use strict";
  var SVG = "http://www.w3.org/2000/svg"; // XML namespace for inline SVG (not a request)
  var KEYS = ["R1", "R4_long", "R4_short"];
  var STATE_NAMES = { 0: "Clear", 1: "Caution", 2: "Stay out" };
  var STALE_MIN = 60;
  var RUNNER_STALE_MIN = 15;
  var POLL_MS = 60000;
  var LOCAL_URL = "data/status.json";
  var MAX_STR = 400;
  var MAX_POINTS = 2000;
  var MAX_BYTES = 2000000;
  var BAR_HEIGHT = { 0: 9, 1: 18, 2: 28 }; // timeline bar heights: clear low, caution medium, stay out tall
  var generatedMs = null;
  var runnerMs = null;
  var lastGood = null;

  function $(id) { return document.getElementById(id); }
  function field(root, name) { return root.querySelector('[data-field="' + name + '"]'); }
  function clear(node) { while (node.firstChild) { node.removeChild(node.firstChild); } }
  function setText(node, text) { if (node) { node.textContent = text; } }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) { n.className = cls; }
    if (text !== undefined && text !== null) { n.textContent = text; }
    return n;
  }
  function svg(tag, attrs, text) {
    var n = document.createElementNS(SVG, tag);
    var k;
    for (k in attrs) { if (Object.prototype.hasOwnProperty.call(attrs, k)) { n.setAttribute(k, String(attrs[k])); } }
    if (text !== undefined && text !== null) { n.textContent = text; }
    return n;
  }
  function isNum(x) { return typeof x === "number" && isFinite(x); }
  function num(x) { return isNum(x) ? String(Number(x.toPrecision(4))) : "none"; }
  function pct(x) { return isNum(x) ? (x * 100).toFixed(1) + "%" : "not enough rows"; }
  function stateClass(s) { return s === 0 || s === 1 || s === 2 ? "s" + s : "sn"; }
  function parseUtc(text) {
    if (typeof text !== "string") { return null; }
    var t = Date.parse(text.replace(" ", "T") + "Z");
    return isFinite(t) ? t : null;
  }

  /* ---- validation of the untrusted status file: shape, finite numbers, states 0/1/2, bounded strings. Unknown keys are ignored. ---- */
  function isObj(x) { return x !== null && typeof x === "object" && !Array.isArray(x); }
  function isNumOrNull(x) { return x === null || (typeof x === "number" && isFinite(x)); }
  function isStr(x) { return typeof x === "string" && x.length <= MAX_STR; }
  function isStrOrNull(x) { return x === null || isStr(x); }
  function isState(x) { return x === 0 || x === 1 || x === 2; }
  function validateStatus(d) {
    var KEYS_ = ["R1", "R4_long", "R4_short"], i, k, g, sh, w, ws, pts, j;
    if (!isObj(d)) { return "not an object"; }
    if (!isStr(d.generated_utc) || parseUtc(d.generated_utc) === null) { return "generated_utc missing or invalid"; }
    if (!isStrOrNull(d.paper_start_utc) || !isStrOrNull(d.earliest_end_utc) || !isStrOrNull(d.last_decision_time_utc) || !isStrOrNull(d.spec_sha256)) { return "a text field has the wrong type or is too long"; }
    if (typeof d.target_weeks !== "number" || !isFinite(d.target_weeks) || d.target_weeks < 1 || d.target_weeks > 52) { return "target_weeks invalid"; }
    if (!isNumOrNull(d.days_elapsed) || !isNumOrNull(d.data_complete_share)) { return "a number field is not finite"; }
    if (!isNumOrNull(d.rows_logged) || !isNumOrNull(d.rows_expected) || !isNumOrNull(d.rows_missing)) { return "a row count is not finite"; }
    if (!isObj(d.gates)) { return "gates missing"; }
    for (i = 0; i < KEYS_.length; i++) {
      k = KEYS_[i]; g = d.gates[k];
      if (!isObj(g)) { return "gate " + k + " missing"; }
      if (!isStr(g.label) || !isStrOrNull(g.feature) || !isStrOrNull(g.tail) || !isStrOrNull(g.reason)) { return "gate " + k + " has a bad text field"; }
      if (g.state !== null && g.state !== undefined && !isState(g.state)) { return "gate " + k + " state is not 0, 1 or 2"; }
      if (!isNumOrNull(g.value) || !isNumOrNull(g.caution_cutoff) || !isNumOrNull(g.stay_out_cutoff)) { return "gate " + k + " has a non-finite number"; }
      sh = g.shares;
      if (sh !== null && sh !== undefined) {
        if (!isObj(sh)) { return "gate " + k + " shares invalid"; }
        for (j = 0; j < 3; j++) {
          w = ["all", "last_24h", "last_7d"][j]; ws = sh[w];
          if (ws !== null && ws !== undefined && (!isObj(ws) || !isNumOrNull(ws.caution) || !isNumOrNull(ws.stay_out))) { return "gate " + k + " share " + w + " invalid"; }
        }
      }
    }
    if (d.kill_rule !== undefined && d.kill_rule !== null) {
      if (!isObj(d.kill_rule) || !isNumOrNull(d.kill_rule.stay_out_share_threshold)) { return "kill_rule invalid"; }
      if (d.kill_rule.triggered !== undefined && d.kill_rule.triggered !== null) {
        if (!isObj(d.kill_rule.triggered)) { return "kill_rule.triggered invalid"; }
        for (i = 0; i < KEYS_.length; i++) { if (d.kill_rule.triggered[KEYS_[i]] !== undefined && typeof d.kill_rule.triggered[KEYS_[i]] !== "boolean") { return "kill_rule flag invalid"; } }
      }
    }
    if (d.timeline !== undefined && d.timeline !== null) {
      if (!isObj(d.timeline)) { return "timeline invalid"; }
      for (i = 0; i < KEYS_.length; i++) {
        pts = d.timeline[KEYS_[i]];
        if (pts === undefined || pts === null) { continue; }
        if (!Array.isArray(pts) || pts.length > MAX_POINTS) { return "timeline " + KEYS_[i] + " invalid or too long"; }
        for (j = 0; j < pts.length; j++) {
          if (!isObj(pts[j]) || !isStr(pts[j].hour_utc) || !(pts[j].worst_state === null || isState(pts[j].worst_state)) || !isNumOrNull(pts[j].last_value)) { return "timeline " + KEYS_[i] + " has a bad point"; }
        }
      }
    }
    return null;
  }
  if (typeof document === "undefined") { module.exports = { validateStatus: validateStatus, DATA_URL: DATA_URL }; return; } // Node tests only

  /* ---- snapshot age ---- */
  function ageText(minutes) {
    if (minutes < 1) { return "less than a minute ago"; }
    if (minutes < 120) { return Math.floor(minutes) + " minutes ago"; }
    if (minutes < 48 * 60) { return Math.floor(minutes / 60) + " hours ago"; }
    return Math.floor(minutes / 1440) + " days ago";
  }
  function updateAge() {
    var box = $("snapshot");
    if (generatedMs === null) { return; }
    var minutes = Math.max(0, (Date.now() - generatedMs) / 60000);
    box.textContent = "Snapshot age: " + ageText(minutes) + " (generated " + new Date(generatedMs).toISOString().slice(0, 19).replace("T", " ") + " UTC).";
    $("stale").hidden = minutes <= STALE_MIN;
    var rs = $("runner-stale");
    if (runnerMs === null) { rs.hidden = true; return; }
    var rmin = Math.max(0, (Date.now() - runnerMs) / 60000);
    if (rmin > RUNNER_STALE_MIN) {
      rs.textContent = "The paper runner has not logged for " + Math.floor(rmin) + " minutes. The laptop may be off or asleep.";
      rs.hidden = false;
    } else { rs.hidden = true; }
  }

  /* ---- status cards ---- */
  function gauge(g) {
    var W = 300, H = 50, x0 = 10, w = 280;
    var so = g.stay_out_cutoff, ca = g.caution_cutoff, v = g.value;
    var root = svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": "Current value against the caution and stay-out cut-offs" });
    if (!isNum(so) || so === 0 || !isNum(ca)) { return root; }
    var scale = 1.5 * so; // risky end on the right for both tails (low tails have negative values)
    function X(val) { var r = val / scale; r = Math.max(0, Math.min(1, r)); return x0 + r * w; }
    var xc = X(ca), xs = X(so);
    root.appendChild(svg("rect", { "class": "track", x: x0, y: 14, width: w, height: 14, rx: 3 }));
    root.appendChild(svg("rect", { "class": "zone1", x: xc, y: 14, width: Math.max(0, xs - xc), height: 14 }));
    root.appendChild(svg("rect", { "class": "zone2", x: xs, y: 14, width: Math.max(0, x0 + w - xs), height: 14 }));
    root.appendChild(svg("line", { "class": "tick", x1: xc, x2: xc, y1: 10, y2: 32 }));
    root.appendChild(svg("line", { "class": "tick", x1: xs, x2: xs, y1: 10, y2: 32 }));
    root.appendChild(svg("text", { x: xc, y: 44, "text-anchor": "middle" }, "caution"));
    root.appendChild(svg("text", { x: xs, y: 44, "text-anchor": "middle" }, "stay out"));
    if (isNum(v)) { root.appendChild(svg("line", { "class": "mark", x1: X(v), x2: X(v), y1: 8, y2: 34 })); }
    return root;
  }
  function renderCard(key, g) {
    var card = $("card-" + key);
    if (!card || !g) { return; }
    card.className = "card " + stateClass(g.state);
    setText(field(card, "state"), g.state === 0 || g.state === 1 || g.state === 2 ? STATE_NAMES[g.state] : "No data yet");
    setText(field(card, "reason"), typeof g.reason === "string" ? g.reason : "");
    var gg = field(card, "gauge");
    clear(gg);
    gg.appendChild(gauge(g));
    setText(field(card, "values"), "Now " + num(g.value) + ". Caution cut-off " + num(g.caution_cutoff) + ". Stay-out cut-off " + num(g.stay_out_cutoff) + ".");
  }

  /* ---- paper progress ---- */
  function renderProgress(d) {
    var root = document;
    setText(field(root, "paper_start"), d.paper_start_utc || "-");
    setText(field(root, "days"), isNum(d.days_elapsed) ? d.days_elapsed.toFixed(2) + " of " + d.target_weeks * 7 : "-");
    setText(field(root, "earliest_end"), d.earliest_end_utc || "-");
    setText(field(root, "rows"), isNum(d.rows_logged) ? d.rows_logged + " logged of " + d.rows_expected + " expected (" + d.rows_missing + " missing)" : "-");
    setText(field(root, "complete"), isNum(d.data_complete_share) ? pct(d.data_complete_share) + " of logged rows have all candles" : "no rows yet");
    setText(field(root, "last_decision"), d.last_decision_time_utc || "-");
    var box = field(root, "progress");
    clear(box);
    var total = d.target_weeks * 7, frac = isNum(d.days_elapsed) ? Math.max(0, Math.min(1, d.days_elapsed / total)) : 0;
    var s = svg("svg", { viewBox: "0 0 600 34", role: "img", "aria-label": "Paper period progress: day " + (isNum(d.days_elapsed) ? d.days_elapsed.toFixed(1) : "0") + " of " + total });
    s.appendChild(svg("rect", { "class": "bar-bg", x: 0, y: 4, width: 600, height: 14, rx: 3 }));
    s.appendChild(svg("rect", { "class": "bar-fg", x: 0, y: 4, width: 600 * frac, height: 14, rx: 3 }));
    s.appendChild(svg("text", { x: 0, y: 32 }, "Day 0"));
    s.appendChild(svg("text", { x: 600, y: 32, "text-anchor": "end" }, "Day " + total + " (earliest end; a period with no risk episode must be extended)"));
    box.appendChild(s);
  }

  /* ---- timelines ---- */
  function renderTimelines(d) {
    var host = $("timelines");
    clear(host);
    var W = 1000, barY = 6, barH = 28;
    KEYS.forEach(function (key) {
      var g = d.gates && d.gates[key], pts = (d.timeline && d.timeline[key]) || [];
      var total = Math.max(d.target_weeks * 7 * 24, pts.length), bw = W / total;
      var wrap = el("div", "tl");
      wrap.appendChild(el("h3", null, g ? g.label : key));
      var s = svg("svg", { viewBox: "0 0 " + W + " 62", role: "img", "aria-label": (g ? g.label : key) + ": hourly worst state over the paper period (bar height: low clear, medium caution, tall stay out), " + pts.length + " hours so far" });
      s.appendChild(svg("rect", { "class": "bar sn", x: 0, y: barY, width: W, height: barH }));
      pts.forEach(function (p, i) {
        if (p.worst_state === 0 || p.worst_state === 1 || p.worst_state === 2) {
          var bh = BAR_HEIGHT[p.worst_state]; // the height also encodes the state, so it never depends on color alone
          s.appendChild(svg("rect", { "class": "bar " + stateClass(p.worst_state), x: (i * bw).toFixed(3), y: barY + barH - bh, width: Math.max(bw, 0.6).toFixed(3), height: bh, "shape-rendering": "crispEdges" }));
        }
      });
      var days = Math.floor(total / 24), step = days > 28 ? 14 : 7, dd;
      for (dd = 0; dd <= days; dd += step) {
        var x = Math.min(W, dd * 24 * bw);
        s.appendChild(svg("line", { "class": "axis", x1: x, x2: x, y1: barY + barH, y2: barY + barH + 6 }));
        s.appendChild(svg("text", { x: x, y: 55, "text-anchor": dd === 0 ? "start" : dd === days ? "end" : "middle" }, "Day " + dd));
      }
      wrap.appendChild(s);
      host.appendChild(wrap);
    });
  }

  /* ---- shares table ---- */
  function renderShares(d) {
    var body = $("shares-body");
    clear(body);
    var windows = [["all", "All rows"], ["last_7d", "Last 7 days"], ["last_24h", "Last 24 hours"]];
    KEYS.forEach(function (key) {
      var g = d.gates && d.gates[key];
      if (!g) { return; }
      windows.forEach(function (w, i) {
        var tr = el("tr");
        var sh = g.shares ? g.shares[w[0]] : null;
        tr.appendChild(el("th", null, g.label)); // every row carries its own gate and side name
        tr.lastChild.setAttribute("scope", "row");
        tr.appendChild(el("td", null, w[1]));
        tr.appendChild(el("td", null, sh ? pct(sh.caution) : "not enough rows"));
        tr.appendChild(el("td", null, sh ? pct(sh.stay_out) : "not enough rows"));
        var trig = d.kill_rule && d.kill_rule.triggered ? d.kill_rule.triggered[key] : null;
        var kc = el("td", trig ? "trig" : null, i === 0 ? (trig ? "TRIGGERED: stay-out share above 50 percent" : "Not triggered") : "");
        tr.appendChild(kc);
        body.appendChild(tr);
      });
    });
  }

  /* ---- whole page ---- */
  function showNoData(msg) {
    var n = $("nodata");
    n.textContent = msg;
    n.hidden = false;
    setText($("snapshot"), "No snapshot loaded.");
  }
  function render(d) {
    $("nodata").hidden = true;
    generatedMs = parseUtc(d.generated_utc);
    runnerMs = parseUtc(d.last_decision_time_utc);
    updateAge();
    KEYS.forEach(function (k) { renderCard(k, d.gates[k]); });
    renderProgress(d);
    renderTimelines(d);
    renderShares(d);
    setText(field(document, "spec_hash"), d.spec_sha256 || "-");
    setText(field(document, "generated"), d.generated_utc);
    if (!d.rows_logged) { showNoData("No data yet. The paper-trading log has no rows so far."); setText($("snapshot"), "Snapshot loaded, with no logged rows."); }
  }

  function hhmm() { return new Date().toISOString().slice(11, 19) + " UTC"; }
  function fetchJson(url) {
    return fetch(url, { cache: "no-store" })
      .then(function (r) { if (!r.ok) { throw new Error("HTTP " + r.status); } return r.text(); })
      .then(function (t) {
        if (!t.trim()) { throw new Error("empty file"); }
        if (t.length > MAX_BYTES) { throw new Error("file too large"); }
        var d = JSON.parse(t);
        var bad = validateStatus(d);
        if (bad) { throw new Error("invalid data: " + bad); }
        return d;
      });
  }
  function showFailure(reason) {
    if (lastGood) {
      var u = $("updatefail");
      u.textContent = "Update failed at " + hhmm() + "; showing data from " + lastGood.generated_utc + ".";
      u.hidden = false;
    } else { showNoData("No data: " + reason + "."); }
  }
  function accept(d) { lastGood = d; $("updatefail").hidden = true; render(d); }
  var usedFallback = false;
  function load() {
    fetchJson(DATA_URL).then(accept).catch(function (e1) {
      if (lastGood || usedFallback) { showFailure(String(e1 && e1.message || e1).slice(0, 80)); return; }
      usedFallback = true; // fall back once to the file that came with the page
      fetchJson(LOCAL_URL).then(accept).catch(function (e2) { showFailure(String(e2 && e2.message || e2).slice(0, 80)); });
    });
  }
  load();
  setInterval(load, POLL_MS);
  setInterval(updateAge, 30000);
}());

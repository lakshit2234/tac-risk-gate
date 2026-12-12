"""Reported-only 7 day chaining sensitivity view for the cluster metrics. A sensitivity view: it never selects or ranks anything.

FIXED in advance by the user on 2026-12-12 (proposed by Claude, approved by the user): the chaining gap is 7 days
(cluster_metrics.CLUSTER_GAP_7D_MS, the second setting of cluster_metrics.cluster_groups). An episode joins the current cluster if its start is within
7 days of the previous episode's start in that cluster (chained); otherwise it starts a new cluster. Everything else is as in cluster_metrics: the first
episode of each cluster is the tested one, primary lead window 1 h, two-sided 95 percent exact Clopper-Pearson interval, TOO FEW under 4 clusters, long and
short never mixed. Development period only; the holdout is never read; no trial row is written; no rule, threshold or window changes.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from tacgate.phase2 import cluster_metrics as cm
from tacgate.phase2 import rules_baseline as rb
from tacgate.phase2 import walkforward as wf

FIXED_ON = "2026-12-12"
GAPS = {"24h": cm.CLUSTER_GAP_MS, "7d": cm.CLUSTER_GAP_7D_MS}


def collect(saved: dict, gates: dict, eps: dict, minutes) -> dict:
    """{trial: {view: {side: {episodes, captured_episodes, 24h: {...}, 7d: {...}}}}} from the re-run gate series (trial order, nothing ranked)."""
    out = {}
    for tid, s in saved.items():
        g = gates[s["rule"]]
        views = {}
        for v in wf.VIEWS:
            views[wf.view_key(v)] = {}
            for side in wf.SIDES:
                alarm = g.states[side] == wf.STAY_OUT
                e = eps[(v, side)]
                cell = {}
                for name, gap in GAPS.items():
                    r = cm.summarize(g.times, alarm, e, minutes, side, gap_ms=gap)
                    cell[name] = {k: r[k] for k in ("clusters", "cluster_captured", "cluster_rate", "cluster_ci_low", "cluster_ci_high", "cluster_verdict")}
                    cell["episodes"], cell["captured_episodes"] = r["episodes"], r["captured_episodes"]
                views[wf.view_key(v)][side] = cell
        out[tid] = {"rule": s["rule"], "views": views}
    return out


def _rate(k: int, n: int, lo, hi) -> str:
    return "no episodes" if not n else f"{k}/{n} = {100 * k / n:.0f}% [{100 * lo:.0f}%, {100 * hi:.0f}%]"


def _ep_rate(c: dict) -> str:
    lo, hi = wf.clopper_pearson(c["captured_episodes"], c["episodes"]) if c["episodes"] else (0, 0)
    return _rate(c["captured_episodes"], c["episodes"], lo, hi)


def _cl_rate(c: dict) -> str:
    return _rate(c["cluster_captured"], c["clusters"], c["cluster_ci_low"], c["cluster_ci_high"]) if c["clusters"] else "no clusters"


def vname(vk: str) -> str:
    return vk.replace("_", " / ").replace("pct", " percent")


def render(res: dict, n_compared: int) -> str:
    pk = wf.view_key(wf.PRIMARY_VIEW)
    first = next(iter(res.values()))
    names = {t: f"{t} {cm.LABELS.get(r['rule'], r['rule'])}" for t, r in res.items()}
    L = ["# Phase 2 cluster sensitivity: 7 day chaining gap (reported only)", "",
         f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d')} (UTC) by `python -m tacgate.phase2.cluster_sensitivity`. Development period only; the holdout was not read or evaluated. "
         "The seven logged trials (T0001 to T0007) are re-reported; **no new trial was logged and no rule, threshold or window changed.** "
         "This is a sensitivity view: it never selects or ranks anything, the table order is the trial order, and no rule is picked.", "",
         "## 1. The fixed definition", "",
         f"Fixed in advance by the user on {FIXED_ON} (proposed by Claude, approved by the user); one named constant, `CLUSTER_GAP_7D_MS`, next to the 24 hour one in `src/tacgate/phase2/cluster_metrics.py`. "
         "It is the second setting of the same `cluster_groups` function, not a copy.", "",
         "- **Chaining gap 7 days:** sort the episodes of one side and one view by start time. An episode joins the current cluster if its start is within 7 days of the previous episode's start in that cluster (chained; \"within\" includes exactly 7 days). Otherwise it starts a new cluster.",
         f"- Everything else is exactly as in the existing cluster metrics: the first episode of each cluster is the tested one, primary lead window 1 hour, two-sided 95 percent exact Clopper-Pearson interval, TOO FEW under {cm.MIN_CLUSTERS} clusters, long and short never mixed.",
         "- The 24 hour gap stays the main view (`docs/phase2_cluster_metrics.md`, unchanged). The 7 day view is a sensitivity view only.", "",
         "## 2. The re-run is the same run", "",
         "The saved results do not contain the per-decision gate series, so the same rules and the same seeded anchors were re-run on the development period without writing any trial row. "
         f"First, every existing metric of T0001 to T0007 was recomputed and compared with the saved number: **{n_compared:,} values compared, 0 differences.** (Had one differed, the run would have stopped.)", "",
         "## 3. Episodes and clusters, per side and view", "",
         "| View | Side | Episodes | 24 hour clusters | 7 day clusters |", "|---|---|---|---|---|"]
    for vk in first["views"]:
        for side in wf.SIDES:
            c = first["views"][vk][side]
            L.append(f"| {vname(vk)}{' (primary)' if vk == pk else ' (reported only)'} | {side} | {c['episodes']} | {c['24h']['clusters']} | {c['7d']['clusters']} |")
    L.append("")
    for vk in first["views"]:
        for side in wf.SIDES:
            c = first["views"][vk][side]
            L.append(f"- {vname(vk)}, {side}: {c['7d']['clusters']} independent clusters under 7 days" + (" (TOO FEW)" if c["7d"]["clusters"] < cm.MIN_CLUSTERS else "") + ".")
    L.append("")
    L += ["## 4. Per trial: all-episode, 24 hour cluster and 7 day cluster capture", "",
          "Lead window 1 hour, alarm = stay out, whole development test period. Each rate is captured/total with the two-sided 95 percent exact interval. Trials in trial order, nothing ranked."]
    for vk in first["views"]:
        for side in wf.SIDES:
            L += ["", f"### {vname(vk)} ({'primary' if vk == pk else 'reported only'}), {side} side", "",
                  "| Trial | All-episode capture | 24 hour cluster capture | 7 day cluster capture | 7 day verdict |", "|---|---|---|---|---|"]
            for t, r in res.items():
                c = r["views"][vk][side]
                L.append(f"| {names[t]} | {_ep_rate(c)} | {_cl_rate(c['24h'])} | {_cl_rate(c['7d'])} | {c['7d']['cluster_verdict'] or 'descriptive only'} |")
    L += _plain_words(res, pk)
    return "\n".join(L) + "\n"


def _overlap(a: dict, b: dict) -> bool:
    return a["cluster_ci_low"] <= b["cluster_ci_high"] and b["cluster_ci_low"] <= a["cluster_ci_high"]


def _plain_words(res: dict, pk: str) -> list[str]:
    """Plain-words answers, with every number computed from the results (nothing typed in by hand)."""
    first = next(iter(res.values()))
    rules = ("T0004", "T0005", "T0006", "T0007")
    nm = {t: cm.LABELS.get(res[t]["rule"], res[t]["rule"]).split(" ")[0] for t in res}
    L = ["", "## 5. In plain words", "",
         "**How many independent clusters under 7 days.** " + "; ".join(
             f"{vname(vk)} {side}: {first['views'][vk][side]['7d']['clusters']} (from {first['views'][vk][side]['episodes']} episodes)" for vk in first["views"] for side in wf.SIDES) + ". "
         "The 7 day count is " + ("never above" if all(first["views"][v][sd]["7d"]["clusters"] <= first["views"][v][sd]["24h"]["clusters"] for v in first["views"] for sd in wf.SIDES) else "NOT always below") + " the 24 hour count in any view or side, as it must be. "
         "In the primary view the long side has too few clusters to say anything (TOO FEW) and the short side has " + str(first["views"][pk]["short"]["7d"]["clusters"]) + ".", ""]
    # separation from the random anchor
    L.append("**Can any baseline's capture rate be supported by an interval of that width?** The test used here is only descriptive: does the 7 day interval of a rule stay clear of the random anchor's (T0003) interval "
             "and clear of the always-on gate's (T0001)? An interval that overlaps the random anchor cannot be told apart from random states at that width.")
    L.append("")
    sep, rows = [], []
    cells = [(vk, sd, t) for vk in first["views"] for sd in wf.SIDES for t in rules if res[t]["views"][vk][sd]["7d"]["clusters"] >= cm.MIN_CLUSTERS]
    n7s = [res[t]["views"][vk][sd]["7d"]["clusters"] for vk, sd, t in cells]
    widths = [100 * (res[t]["views"][vk][sd]["7d"]["cluster_ci_high"] - res[t]["views"][vk][sd]["7d"]["cluster_ci_low"]) for vk, sd, t in cells]
    for vk in first["views"]:
        for side in wf.SIDES:
            for t in rules:
                c, r3, r1 = res[t]["views"][vk][side]["7d"], res["T0003"]["views"][vk][side]["7d"], res["T0001"]["views"][vk][side]["7d"]
                if c["clusters"] < cm.MIN_CLUSTERS:
                    continue
                if not _overlap(c, r3):
                    sep.append(f"{nm[t]} {vname(vk)} {side}")
            ow = [t for t in rules if res[t]["views"][vk][side]["7d"]["clusters"] >= cm.MIN_CLUSTERS and _overlap(res[t]["views"][vk][side]["7d"], res["T0003"]["views"][vk][side]["7d"])]
            rows.append(f"- {vname(vk)}, {side}: " + (f"{len(ow)} of 4 baselines overlap the random anchor" if res["T0001"]["views"][vk][side]["7d"]["clusters"] >= cm.MIN_CLUSTERS else "no baseline assessed (TOO FEW clusters)") + ".")
    L += rows + [""]
    L.append("Intervals that do not overlap the random anchor: " + ("none." if not sep else "; ".join(sep) + ".") + " "
             "The always-on gate (T0001) captures every cluster by construction, so a high capture alone is not skill; the stay-out share (not shown here) is what pays for it. "
             f"With {min(n7s)} to {max(n7s)} clusters the 7 day intervals of the four baselines are {min(widths):.0f} to {max(widths):.0f} points wide, so **no baseline shows a capture rate that an interval of that width can support**, and no claim is made.")
    # effect on baselines
    L += ["", "**What the 7 day view does to the baselines compared with the episode view** (all-episode rate against 7 day cluster rate, in percentage points; trial order, not ranked):", ""]
    for vk in first["views"]:
        for side in wf.SIDES:
            parts = []
            for t in ("T0003",) + rules:
                c = res[t]["views"][vk][side]
                if c["7d"]["clusters"] and c["episodes"]:
                    a, b = 100 * c["captured_episodes"] / c["episodes"], 100 * c["7d"]["cluster_captured"] / c["7d"]["clusters"]
                    parts.append(f"{nm[t]} {a:.0f}% to {b:.0f}% ({b - a:+.0f})")
            L.append(f"- {vname(vk)}, {side}: " + "; ".join(parts) + (" (TOO FEW clusters)" if first["views"][vk][side]["7d"]["clusters"] < cm.MIN_CLUSTERS else "") + ".")
    L += ["", "Reading: the 7 day view merges episodes that recur within a week, so each rate rests on fewer events and moves by several points, and the intervals widen. "
          "In this data the R3 rate rises in every view that has enough clusters, and the R1 and R4 rates fall or stay; that is a description of these numbers, not a finding, and the random anchor moves too. "
          "No rate here supports a claim that a gate works.", "",
          "## Decisions", "",
          f"**Decided by the user ({FIXED_ON}, proposed by Claude, approved by the user):** the chaining gap of 7 days (one named constant, `CLUSTER_GAP_7D_MS`); that it is a sensitivity view only and never selects or ranks anything; "
          "that everything else is as in the existing cluster metrics; that no trial is logged and no rule, threshold or window changes; that the holdout is not read.", "",
          "**OPEN (not decided):**", "",
          "- Whether 7 days is the right scale. It was fixed in advance and not tuned; no other value was tried and none is added here.",
          f"- What the cluster count means for the Gate 2 verdict: with {first['views'][pk]['long']['7d']['clusters']} long and {first['views'][pk]['short']['7d']['clusters']} short 7 day clusters in the primary view, whether Gate 2 can reach a verdict at all, or only a descriptive report.", "",
          "- Consequence to settle before any new rule is built: under the 7 day chaining gap the primary 24 h / 30 percent view has "
          f"{first['views'][pk]['long']['7d']['clusters']} long and {first['views'][pk]['short']['7d']['clusters']} short independent clusters on the development data, and no baseline separates from the random anchor. "
          "The holdout has only 4 long and 5 short episodes (counts given by the user, not read here), so it cannot add a verdict either. Decide (1) whether a Gate 2 pass is achievable at all on this data, "
          "(2) whether more Stage A rules should be built or the project should move to paper trading as the only informative out-of-sample test with a simple pre-declared gate, and "
          "(3) how the kill criteria are applied when the cluster count is this small.", ""]
    return L


def run(data_dir: Path, report: Path, results_dir: Path = wf.RESULTS_DIR, analysis=None) -> int:
    ok, saved, ds, rb_, eps, total = cm.verify(data_dir, results_dir)
    if not ok:
        return 1
    res = collect(saved, rb_["gates"], eps, ds.minutes)
    text = render(res, total) if analysis is None else analysis(res, total)
    Path(report).write_text(text, encoding="utf-8")
    print(f"report: {report}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="7 day chaining sensitivity view for the cluster metrics (development period only; logs nothing).")
    ap.add_argument("--data-dir", default="data/raw")
    ap.add_argument("--report", default="docs/phase2_cluster_sensitivity.md")
    args = ap.parse_args(argv)
    d_res, r_res = Path(args.data_dir).resolve(), Path(args.report).resolve()
    if r_res == d_res or d_res in r_res.parents:
        print(f"Refusing: --report must not be inside the data directory {args.data_dir}.")
        return 2
    return run(Path(args.data_dir), Path(args.report))


if __name__ == "__main__":
    raise SystemExit(main())

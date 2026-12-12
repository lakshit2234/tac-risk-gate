"""Tests for the 7 day chaining sensitivity setting. Synthetic data only; no data files, no network."""
import numpy as np
import pytest

from tacgate.phase2 import cluster_metrics as cm
from tacgate.phase2 import cluster_sensitivity as cs
from tacgate.phase2 import walkforward as wf
from tests.test_cluster_metrics import GRID, H, MIN, T0, alarm_on, ep, grid, mins

DAY_MIN = 24 * 60
D7 = 7 * DAY_MIN  # minutes


def starts(*days):
    return [ep(int(d * DAY_MIN), int(d * DAY_MIN) + 120) for d in days]


def sizes(groups):
    return [len(g) for g in groups]


def test_constants_are_fixed_and_named():
    assert cm.CLUSTER_GAP_7D_MS == 7 * 24 * H
    assert cm.CLUSTER_GAP_MS == 24 * H  # the main view is unchanged
    assert cs.GAPS == {"24h": 24 * H, "7d": 7 * 24 * H}


def test_within_7_days_chains_beyond_splits_boundary_is_inclusive():
    eps = starts(0, 6.9, 13.8, 20.7)  # every step 6.9 days: one chained cluster although 20.7 days in total
    assert sizes(cm.cluster_groups(eps, cm.CLUSTER_GAP_7D_MS)) == [4]
    eps = starts(0, 7.1)  # 7.1 days: split
    assert sizes(cm.cluster_groups(eps, cm.CLUSTER_GAP_7D_MS)) == [1, 1]
    eps = starts(0, 7.0, 14.0)  # exactly 7 days: "within" includes exactly 7 days
    assert sizes(cm.cluster_groups(eps, cm.CLUSTER_GAP_7D_MS)) == [3]
    just_over = [ep(0, 100), wf.Episode(T0 + D7 * MIN + 1, T0 + D7 * MIN + 2, 1, T0 + D7 * MIN + 100)]  # 1 ms over 7 days
    assert sizes(cm.cluster_groups(just_over, cm.CLUSTER_GAP_7D_MS)) == [1, 1]


def test_unsorted_input_and_sides_are_handled_like_the_24h_setting():
    eps = starts(14, 0, 7)
    g = cm.cluster_groups(eps, cm.CLUSTER_GAP_7D_MS)
    assert sizes(g) == [3] and [eps[i].start_ms for i in g[0]] == sorted(e.start_ms for e in eps)


@pytest.mark.parametrize("days", [(0, 0.5, 1.2, 3, 9, 9.5, 30), (0, 1, 2, 3, 4, 5), (0, 8, 16, 24), (2, 2.9, 3.9, 10.9, 11.5), ()])
def test_7_day_clusters_are_never_more_than_24_hour_clusters(days):
    eps = starts(*days)
    n24 = len(cm.cluster_groups(eps))
    n7 = len(cm.cluster_groups(eps, cm.CLUSTER_GAP_7D_MS))
    assert n7 <= n24 <= len(eps)
    # every 24 hour cluster lies inside exactly one 7 day cluster
    g7 = cm.cluster_groups(eps, cm.CLUSTER_GAP_7D_MS)
    for g in cm.cluster_groups(eps):
        assert sum(set(g) <= set(h) for h in g7) == 1


def test_first_in_cluster_capture_under_7_days_hand_made_case():
    n = 30 * DAY_MIN
    T = grid(n)
    m = mins(n=n)
    # episodes start at day 0, 3, 20; events 2 hours after each start. Alarm only inside the 1 h lead window of the day-3 event.
    eps = [ep(0, 120), ep(3 * DAY_MIN, 3 * DAY_MIN + 120), ep(20 * DAY_MIN, 20 * DAY_MIN + 120)]
    alarm = alarm_on(T, (3 * DAY_MIN + 60, 3 * DAY_MIN + 115))
    assert list(cm.episode_flags(T, alarm, eps)) == [False, True, False]
    r24 = cm.summarize(T, alarm, eps, m, "short")  # default = the 24 hour setting
    r7 = cm.summarize(T, alarm, eps, m, "short", gap_ms=cm.CLUSTER_GAP_7D_MS)
    assert (r24["clusters"], r24["cluster_captured"]) == (3, 1)  # day 3 is its own cluster at 24 h
    assert (r7["clusters"], r7["cluster_captured"]) == (2, 0)  # at 7 d day 3 joins day 0, whose FIRST episode is the one tested: missed
    assert r7["captured_episodes"] == r24["captured_episodes"] == 1  # the all-episode count does not depend on the gap
    assert r7["cluster_verdict"] == r24["cluster_verdict"] == "TOO FEW"
    # alarm on the first episode of the 7 day cluster instead: that cluster counts as captured
    alarm2 = alarm_on(T, (60, 115))
    r7b = cm.summarize(T, alarm2, eps, m, "short", gap_ms=cm.CLUSTER_GAP_7D_MS)
    assert (r7b["clusters"], r7b["cluster_captured"]) == (2, 1)


def test_24_hour_results_are_unchanged_regression():
    n = 12 * DAY_MIN
    T = grid(n)
    m = mins(n=n)
    eps = starts(0, 0.5, 1.4, 5, 5.9)
    alarm = alarm_on(T, (60, 115), (5 * DAY_MIN + 60, 5 * DAY_MIN + 115))
    assert cm.cluster_groups(eps) == cm.cluster_groups(eps, cm.CLUSTER_GAP_MS)
    assert cm.summarize(T, alarm, eps, m, "long") == cm.summarize(T, alarm, eps, m, "long", gap_ms=cm.CLUSTER_GAP_MS)
    assert sizes(cm.cluster_groups(eps)) == [3, 2]  # 0, 0.5, 1.4 chain (steps under 24 h); 5, 5.9 chain; 3.6 days apart splits

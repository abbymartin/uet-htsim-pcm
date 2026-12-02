#!/usr/bin/env python3
"""Tests for pcm_sweep.py's selection logic (part of ctest; no simulator runs)."""

import os
import subprocess
import sys
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pcm_sweep  # noqa: E402


def row(scenario, config, value, job="all", metric="jct_us", unfinished="0", status="ok"):
    return {"scenario": scenario, "algorithm": config, "job": job, metric: value,
            "unfinished": unfinished, "status": status}


JCT = lambda s: "jct_us"
ALL = lambda s: "all"


class Selection(unittest.TestCase):
    def test_grid_has_defaults_then_all_combinations(self):
        g = pcm_sweep.grid({"P_A": ["1", "2"], "P_B": ["x", "y"]})
        self.assertEqual(g[0], ("default", {}))
        self.assertEqual([v for _, v in g[1:]],
                         [{"P_A": "1", "P_B": "x"}, {"P_A": "1", "P_B": "y"},
                          {"P_A": "2", "P_B": "x"}, {"P_A": "2", "P_B": "y"}])

    def test_scores_average_seeds_and_reject_unfinished_runs(self):
        rows = [row("s", "default", "10"), row("s", "default", "20"),
                row("s", "c001", "5"), row("s", "c001", "6", unfinished="1"),
                row("s", "c002", "7", job="ai")]
        sc = pcm_sweep.scores(rows, JCT, ALL)
        self.assertEqual(sc[("s", "default")], 15)
        self.assertIsNone(sc[("s", "c001")])
        self.assertNotIn(("s", "c002"), sc)  # another job

    def test_choose_per_scenario_and_overall(self):
        configs = [("default", {}), ("c001", {}), ("c002", {})]
        sc = {("a", "default"): 100, ("a", "c001"): 50, ("a", "c002"): 90,
              ("b", "default"): 100, ("b", "c001"): 130, ("b", "c002"): 80}
        per, overall = pcm_sweep.choose(sc, ["a", "b"], configs, JCT)
        self.assertEqual(per, {"a": "c001", "b": "c002"})
        # Geometric means: c001 sqrt(0.5 * 1.3) = 0.81, c002 sqrt(0.9 * 0.8) = 0.85.
        self.assertEqual(overall, "c001")

    def test_larger_is_better_metrics_and_invalid_settings(self):
        configs = [("default", {}), ("c001", {}), ("c002", {})]
        sc = {("a", "default"): 0.9, ("a", "c001"): 0.95, ("a", "c002"): None}
        per, overall = pcm_sweep.choose(sc, ["a"], configs, lambda s: "jain")
        self.assertEqual(per["a"], "c001")
        self.assertEqual(overall, "c001")

    def test_one_at_a_time_varies_one_parameter(self):
        g = pcm_sweep.one_at_a_time({"P_A": ["1", "2"], "P_B": ["x"]})
        self.assertEqual([v for _, v in g], [{}, {"P_A": "1"}, {"P_A": "2"}, {"P_B": "x"}])

    def test_draw_is_reproducible_and_within_ranges(self):
        ranges = {"P_A": (1.0, 100.0, True, False), "P_B": (10.0, 20.0, False, True)}
        a = pcm_sweep.draw(ranges, 20, 7)
        self.assertEqual(a, pcm_sweep.draw(ranges, 20, 7))
        self.assertEqual(a[0], ("default", {}))
        for _, v in a[1:]:
            self.assertTrue(1 <= float(v["P_A"]) <= 100)
            self.assertTrue(10 <= int(v["P_B"]) <= 20)

    def test_shortlist_keeps_defaults_and_the_best(self):
        configs = [("default", {}), ("c001", {}), ("c002", {}), ("c003", {})]
        sc = {("a", "default"): 100, ("a", "c001"): 50, ("a", "c002"): 90, ("a", "c003"): 95,
              ("b", "default"): 100, ("b", "c001"): 130, ("b", "c002"): 80, ("b", "c003"): 99}
        kept = [n for n, _ in pcm_sweep.shortlist(sc, ["a", "b"], configs, JCT, 1)]
        self.assertEqual(kept, ["default", "c001", "c002"])

    def test_rejects_bad_ranges(self):
        for bad in ("P_X=5:1", "P_X=0:1:log", "P_X=1:2:cube", "X=1:2"):
            r = subprocess.run([sys.executable, os.path.join(HERE, "pcm_sweep.py"),
                                "--pcm", "x.yaml", "--random", "3", "--range", bad],
                               capture_output=True)
            self.assertEqual(r.returncode, 2, bad)

    def test_rejects_overlapping_seeds(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, "pcm_sweep.py"),
                            "--pcm", "x.yaml", "--param", "P_X=1",
                            "--tune-seeds", "1,2", "--test-seeds", "2,3"], capture_output=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()

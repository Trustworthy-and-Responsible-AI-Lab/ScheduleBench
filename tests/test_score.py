"""
Tests for score.py's rule check of a program's trace.

Run:  python -m unittest tests/test_score.py
"""

import unittest

from schedulebench import generate as g, oracle, score


def tasks(text):
    return oracle.parse_taskset(text.replace(";", "\n"))


def reference_trace(ts, algo):
    out, _ = g.render(ts, algo, True)
    return score.parse_output(out.encode())[1]


class RuleCheck(unittest.TestCase):
    CASES = ["T1,0,4,1,4; T2,0,6,2,6; T3,0,8,2,8",
             "T1,0,4,1,4; T2,0,5,2,5; T3,0,7,2,7",
             "T1,0,2,1,2; T2,0,4,3,4",          # miss at t = H, D = T
             "T1,3,12,6,12; T2,0,8,4,8",
             "T1,0,50,7,7; T3,0,80,1,1"]

    def test_reference_traces_are_valid(self):
        for text in self.CASES:
            for algo in ("rm", "edf"):
                with self.subTest(case=text, algo=algo):
                    ts = tasks(text)
                    self.assertIsNone(score.check_trace(
                        ts, algo, reference_trace(ts, algo)))

    def test_wrong_priority_is_caught(self):
        ts = tasks("T1,0,4,1,4; T2,0,6,2,6; T3,0,8,2,8")
        slots = reference_trace(ts, "rm")
        slots[0] = (0, "T3", [])            # T3 runs while T1 is ready
        self.assertIn("higher-priority", score.check_trace(ts, "rm", slots))

    def test_idle_with_ready_job_is_caught(self):
        ts = tasks("T1,0,4,1,4; T2,0,6,2,6")
        slots = reference_trace(ts, "edf")
        slots[0] = (0, None, [])
        self.assertIn("idle", score.check_trace(ts, "edf", slots))

    def test_missing_miss_report_is_caught(self):
        ts = tasks("T1,0,4,1,4; T2,0,5,2,5; T3,0,7,2,7")
        slots = reference_trace(ts, "rm")
        t, name, _ = slots[-1]
        slots[-1] = (t, name, [])
        self.assertIn("misses printed", score.check_trace(ts, "rm", slots))

    def test_tie_order_is_not_a_violation(self):
        ts = tasks("T1,0,4,1,4; T2,0,4,1,4; T3,0,8,2,8")
        slots = reference_trace(ts, "rm")
        slots[0], slots[1] = (0, "T2", []), (1, "T1", [])
        self.assertIsNone(score.check_trace(ts, "rm", slots))


if __name__ == "__main__":
    unittest.main()

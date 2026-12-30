"""
Unit tests for reference_sched.py, the reference implementation
every expected output comes from: its analyses agree with simulation,
and its output format matches the assignment's examples.

Run:  python -m unittest tests/test_reference_sched.py
"""

import unittest

from schedulebench import reference_sched as rs


def parse(text):
    return rs.parse_tasks_text(text)


def first_miss(tasks, algo):
    for t, (_, m) in enumerate(rs.simulate(tasks, algo, rs.hyperperiod(tasks))):
        if m:
            return t
    return None


class EdfDemandAnalysis(unittest.TestCase):
    def test_implicit_deadlines_use_utilization(self):
        self.assertTrue(rs.edf_schedulable(parse("T1, 0, 4, 2, 4\nT2, 0, 4, 2, 4\n")))
        self.assertFalse(rs.edf_schedulable(parse("T1, 0, 4, 3, 4\nT2, 0, 4, 2, 4\n")))

    def test_u_le_1_is_not_enough_with_constrained_deadlines(self):
        """U = 0.567, infeasible: T2 needs 16 units within 16 of release
        while T5 (D = 3) preempts."""
        ts = parse("T1, 0, 80, 6, 26\nT2, 0, 120, 16, 16\nT3, 0, 60, 8, 41\n"
                   "T4, 0, 120, 15, 112\nT5, 0, 20, 2, 3\n")
        self.assertLess(rs.utilization(ts), 0.6)
        self.assertFalse(rs.edf_schedulable(ts))
        self.assertEqual(first_miss(ts, "edf"), 16)

    def test_lowest_utilization_infeasible_case(self):
        """U = 0.3025: 8 units due within 7."""
        ts = parse("T1, 0, 50, 7, 7\nT2, 0, 80, 12, 15\nT3, 0, 80, 1, 1\n")
        self.assertFalse(rs.edf_schedulable(ts))
        self.assertEqual(rs.demand_bound(ts, 7), 8)

    def test_demand_bound_formula(self):
        ts = parse("T1, 0, 10, 2, 5\nT2, 0, 20, 4, 20\n")
        # at t=5: one T1 job (deadline 5) -> 2; T2 (deadline 20) none
        self.assertEqual(rs.demand_bound(ts, 5), 2)
        # at t=20: T1 jobs with deadline <= 20: releases 0,10 -> 2 jobs -> 4; T2 one -> 4
        self.assertEqual(rs.demand_bound(ts, 20), 8)

    def test_constrained_but_feasible(self):
        ts = parse("T1, 0, 10, 2, 5\nT2, 0, 20, 4, 20\n")
        self.assertTrue(rs.edf_schedulable(ts))
        self.assertIsNone(first_miss(ts, "edf"))


class RmResponseTime(unittest.TestCase):
    def test_compares_against_deadline_not_period(self):
        """R(T2) = 13 > D = 8 but < P = 100: must be NOT SCHEDULABLE."""
        ts = parse("T1, 0, 10, 4, 10\nT2, 0, 100, 5, 8\n")
        self.assertFalse(rs.rm_schedulable(ts))
        self.assertEqual(first_miss(ts, "rm"), 8)

    def test_public_taskset_1_is_schedulable_above_the_bound(self):
        ts = parse("T1, 0, 4, 1, 4\nT2, 0, 6, 2, 6\nT3, 0, 8, 2, 8\n")
        self.assertGreater(rs.utilization(ts), rs.rm_bound(3))
        self.assertTrue(rs.rm_schedulable(ts))

    def test_equal_periods_tie_by_input_order_not_name(self):
        """T2 listed before T10, equal periods: T2 has priority. By name,
        T10 < T2 would win."""
        ts = parse("T2, 0, 8, 4, 5\nT10, 0, 8, 3, 8\n")
        self.assertTrue(rs.rm_schedulable(ts))     # T2 first: R=4 <= 5, T10 R=7 <= 8
        tl = rs.simulate(ts, "rm", 8)
        self.assertEqual(tl[0][0], "T2")

    def test_priority_is_by_period_even_when_deadline_order_differs(self):
        """The open DM question, pinned as current behaviour: RM order is
        period order. T2 (P=20, D=1) is lowest priority and misses."""
        ts = parse("T1, 0, 10, 2, 10\nT2, 0, 20, 1, 1\n")
        self.assertFalse(rs.rm_schedulable(ts))
        self.assertEqual(first_miss(ts, "rm"), 1)


class Rendering(unittest.TestCase):
    def test_boundary_miss_line_and_crlf(self):
        """taskset.s4: three tasks C=P=D=1, H=1; the misses fall at t = H
        and are printed on a trailing line."""
        ts = parse("T1, 0, 1, 1, 1\nT2, 0, 1, 1, 1\nT3, 0, 1, 1, 1\n")
        out = rs.render(ts, "rm")
        self.assertTrue(out.endswith("\r\n"))
        lines = out.split("\r\n")
        self.assertEqual(lines[1], "NOT SCHEDULABLE")
        self.assertEqual(lines[-2], "1 T1  DEADLINE_MISS(T2) DEADLINE_MISS(T3) ")

    def test_phased_taskset_window_is_one_hyperperiod_from_zero(self):
        """Documents the window the reference simulates: [0, H) plus the
        boundary slot. For T1,3,12,6,12 / T2,0,8,4,8 that window is clean
        although the schedule misses at t = 27; the verdict (from RTA) is
        NOT SCHEDULABLE."""
        ts = parse("T1, 3, 12, 6, 12\nT2, 0, 8, 4, 8\n")
        self.assertFalse(rs.rm_schedulable(ts))
        self.assertIsNone(first_miss(ts, "rm"))
        self.assertEqual(len(rs.simulate(ts, "rm", 24)), 24)


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""
Tests for oracle.py, the exact schedulability oracle.

The oracle is the ground truth for every verdict, so it is checked
four independent ways:
  1. hand cases whose answer is known (assignment examples, the
     tasksets that expose common mistakes);
  2. agreement with reference_sched.py where the reference is exact
     (all phases 0, D <= P): RTA for RM, demand analysis for EDF, and
     the first-miss instant of its slot-by-slot simulation;
  3. theorems: EDF with implicit deadlines is feasible iff U <= 1 at
     any phasing (Liu & Layland 1973);
  4. agreement of the event-driven simulation with a slot-by-slot
     simulation with the reference's rules over a longer horizon, on
     random phased tasksets, plus the phase probes.

Run:  python -m unittest tests/test_oracle.py
"""

import glob
import json
import os
import random
import unittest
from fractions import Fraction

from schedulebench import oracle, paths, reference_sched as rs

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def parse(text):
    return oracle.parse_taskset(text.replace(";", "\n"))


def verdict(text, algo):
    return oracle.schedulable(parse(text), algo)


def with_index(tasks):
    return [dict(t, index=i) for i, t in enumerate(tasks)]


def ref_first_miss(tasks, algo):
    for t, (_, misses) in enumerate(rs.simulate(with_index(tasks), algo,
                                                rs.hyperperiod(tasks))):
        if misses:
            return t
    return None


def slot_first_miss(tasks, algo, T):
    """Slot-by-slot simulation with the reference's rules to horizon T."""
    jobs, jid = [], 0
    for idx, t in enumerate(tasks):
        r = t["phase"]
        while r <= T:
            jobs.append({"id": jid, "index": idx, "period": t["period"],
                         "release": r, "abs_deadline": r + t["deadline"],
                         "remaining": t["wcet"]})
            jid += 1
            r += t["period"]
    prev = None
    for now in range(T + 1):
        if any(j["remaining"] > 0 and j["abs_deadline"] == now for j in jobs):
            return now
        ready = [j for j in jobs if j["release"] <= now and j["remaining"] > 0]
        if not ready:
            prev = None
            continue
        if algo == "rm":
            ch = min(ready, key=lambda j: (j["period"], j["index"]))
        else:
            ch = min(ready, key=lambda j: (j["abs_deadline"],
                                           0 if j["id"] == prev else 1,
                                           j["release"], j["index"]))
        ch["remaining"] -= 1
        prev = ch["id"]
    return None


def all_taskset_files():
    """The hand tasksets on disk (course examples and diagnostics)."""
    return sorted(glob.glob(os.path.join(DATA, "*_tasksets",
                                         "taskset.*.txt")))


def probe_tasksets():
    """(family, tasks) for the probe families in tasksets/factorial/probes.json."""
    with open(os.path.join(paths.FACTORIAL, "probes.json")) as f:
        families = json.load(f)["families"]
    for family, spec in sorted(families.items()):
        for text in spec["tasksets"]:
            yield family, oracle.parse_taskset(text.replace(";", "\n"))


def load(path):
    with open(path) as f:
        return oracle.parse_taskset(f.read())


class KnownCases(unittest.TestCase):
    def test_assignment_example_1_is_schedulable(self):
        ts = "T1,0,4,1,4; T2,0,6,2,6; T3,0,8,2,8"
        for algo in oracle.ALGOS:
            self.assertTrue(verdict(ts, algo)["feasible"])

    def test_assignment_example_2_rm_misses_T3_at_7(self):
        r = verdict("T1,0,4,1,4; T2,0,5,2,5; T3,0,7,2,7", "rm")
        self.assertEqual((r["feasible"], r["first_miss"], r["missed"]),
                         (False, 7, ["T3"]))

    def test_low_utilization_constrained_edf_is_infeasible(self):
        # U = 0.153 < 1, but 8 units are due within the first 7.
        r = verdict("T1,0,50,7,7; T3,0,80,1,1", "edf")
        self.assertEqual((r["feasible"], r["first_miss"]), (False, 7))

    def test_rm_is_period_order_not_deadline_order(self):
        # T2 has the shortest deadline but the longer period: under RM it
        # runs second and misses at t=1, although deadline-monotonic order
        # would schedule the set.
        r = verdict("T1,0,10,2,10; T2,0,20,1,1", "rm")
        self.assertEqual((r["feasible"], r["first_miss"]), (False, 1))

    def test_offset_miss_after_one_hyperperiod(self):
        # Clean over [0, H=24], misses at 27.
        r = verdict("T1,3,12,6,12; T2,0,8,4,8", "rm")
        self.assertEqual((r["feasible"], r["first_miss"]), (False, 27))
        self.assertFalse(r["synchronous"])

    def test_miss_exactly_at_hyperperiod_is_seen(self):
        # H = 4; T2's first job still has one unit left at t = 4
        r = verdict("T1,0,2,1,2; T2,0,4,3,4", "rm")
        self.assertEqual((r["feasible"], r["first_miss"]), (False, 4))

    def test_rm_tie_rule_can_change_the_verdict(self):
        # equal periods: T1 first misses T2's deadline 3; T2 first is fine
        ts = parse("T1,0,10,3,10; T2,0,10,3,3")
        self.assertFalse(oracle.schedulable(ts, "rm")["feasible"])
        self.assertTrue(oracle.schedulable(ts, "rm", rm_tie="deadline")["feasible"])
        self.assertTrue(oracle.rm_tie_ambiguous(ts))

    def test_distinct_periods_are_never_tie_ambiguous(self):
        self.assertFalse(oracle.rm_tie_ambiguous(parse("T1,0,4,1,4; T2,0,5,2,5")))

    def test_tie_rules_agree_when_order_does_not_matter(self):
        ts = parse("T1,0,10,1,10; T2,0,10,1,10")
        self.assertFalse(oracle.rm_tie_ambiguous(ts))

    def test_arbitrary_deadline_is_out_of_scope(self):
        with self.assertRaises(oracle.OutOfScope):
            verdict("T1,0,5,2,5; T2,0,5,2,15", "rm")

    def test_simultaneous_misses_reported_in_input_order(self):
        # all due at 2; T2 runs first (input order), T10 and T1 both miss
        r = verdict("T2,0,4,2,2; T10,0,4,2,2; T1,0,4,1,2", "edf")
        self.assertEqual((r["first_miss"], r["missed"]), (2, ["T10", "T1"]))


class AgreesWithReferenceWhereReferenceIsExact(unittest.TestCase):
    """phases 0 and D <= P: RTA and demand analysis are exact."""

    def _cases(self):
        out = []
        for p in all_taskset_files():
            tasks = load(p)
            if all(t["phase"] == 0 and t["deadline"] <= t["period"] for t in tasks):
                out.append((os.path.relpath(p, DATA), tasks))
        for family, tasks in probe_tasksets():
            if all(t["phase"] == 0 for t in tasks):
                out.append((family, tasks))
        self.on_disk = len(out)
        rng = random.Random(20261001)
        for _ in range(1500):
            n = rng.randint(2, 6)
            tasks = []
            for i in range(n):
                p = rng.choice([4, 5, 6, 8, 10, 12, 15, 20, 24, 30, 40])
                c = rng.randint(1, max(1, p // 2))
                d = rng.randint(c, p)
                tasks.append({"name": f"T{i + 1}", "phase": 0, "period": p,
                              "wcet": c, "deadline": d})
            out.append((f"random_{len(out)}", tasks))
        return out

    def test_verdicts_and_first_miss(self):
        cases = self._cases()
        self.assertGreater(self.on_disk, 30)
        for name, tasks in cases:
            for algo in oracle.ALGOS:
                with self.subTest(case=name, algo=algo):
                    r = oracle.schedulable(tasks, algo)
                    ref = (rs.rm_schedulable(with_index(tasks)) if algo == "rm"
                           else rs.edf_schedulable(with_index(tasks)))
                    self.assertEqual(r["feasible"], ref)
                    self.assertEqual(r["first_miss"], ref_first_miss(tasks, algo))


class Theorems(unittest.TestCase):
    def test_edf_implicit_deadlines_feasible_iff_U_le_1_any_phasing(self):
        rng = random.Random(7)
        checked = 0
        while checked < 800:
            n = rng.randint(2, 5)
            tasks = []
            for i in range(n):
                p = rng.choice([4, 5, 6, 8, 10, 12, 15, 20, 24, 30])
                c = rng.randint(1, max(1, p // 2))
                tasks.append({"name": f"T{i + 1}", "phase": rng.randint(0, p),
                              "period": p, "wcet": c, "deadline": p})
            if oracle.hyperperiod(tasks) > 600:
                continue
            U = sum(Fraction(t["wcet"], t["period"]) for t in tasks)
            with self.subTest(tasks=tasks):
                self.assertEqual(oracle.schedulable(tasks, "edf")["feasible"],
                                 U <= 1)
            checked += 1


class EventDrivenMatchesSlotSimulation(unittest.TestCase):
    def test_random_phased_constrained(self):
        rng = random.Random(11)
        checked = 0
        while checked < 600:
            n = rng.randint(2, 5)
            tasks = []
            for i in range(n):
                p = rng.choice([4, 5, 6, 8, 10, 12, 15, 20, 24])
                c = rng.randint(1, max(1, p // 2))
                tasks.append({"name": f"T{i + 1}", "phase": rng.randint(0, 2 * p),
                              "period": p, "wcet": c,
                              "deadline": rng.randint(c, p)})
            H = oracle.hyperperiod(tasks)
            if H > 240:
                continue
            T = max(t["phase"] for t in tasks) + 3 * H
            for algo in oracle.ALGOS:
                with self.subTest(tasks=tasks, algo=algo):
                    r = oracle.schedulable(tasks, algo)
                    slow = slot_first_miss(tasks, algo, T)
                    self.assertEqual(r["first_miss"], slow)
                    # literature: any first miss lies in [0, max_phase + 2H]
                    if slow is not None:
                        self.assertLessEqual(slow, T - H)
            checked += 1

    def test_probes(self):
        expect = {  # family -> (algo, feasible, miss after one hyperperiod)
            "window_miss_rm_implicit": ("rm", False, True),
            "window_miss_rm_constrained": ("rm", False, True),
            "window_miss_edf": ("edf", False, True),
            "rta_pessimistic_rm_implicit": ("rm", True, None),
            "pda_pessimistic_edf": ("edf", True, None),
            "boundary_miss": ("rm", False, None),
        }
        seen = set()
        for family, tasks in probe_tasksets():
            algo, feasible, late = expect[family]
            seen.add(family)
            with self.subTest(family=family, tasks=tasks):
                r = oracle.schedulable(tasks, algo)
                self.assertEqual(r["feasible"], feasible)
                H = oracle.hyperperiod(tasks)
                if late:
                    self.assertGreater(r["first_miss"], H)
                if family == "boundary_miss":
                    self.assertEqual(r["first_miss"], H)
        self.assertEqual(seen, set(expect))


if __name__ == "__main__":
    unittest.main()

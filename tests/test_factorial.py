"""
Tests for generate.py.

The suite's expected traces come from generate.simulate, a fast
re-implementation of reference_sched.simulate; it must reproduce the
reference trace exactly. The drawing procedure must honour every design
constraint and be deterministic per cell.

Run:  python -m unittest tests/test_factorial.py
"""

import glob
import json
import os
import random
import unittest
from fractions import Fraction

from schedulebench import generate as g, paths, reference_sched as rs

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def disk_tasksets():
    """Hand tasksets on disk, then the probe families."""
    for p in sorted(glob.glob(os.path.join(DATA, "*_tasksets",
                                           "taskset.*.txt"))):
        with open(p) as f:
            yield os.path.basename(p), rs.parse_tasks_text(f.read())
    with open(os.path.join(paths.FACTORIAL, "probes.json")) as f:
        families = json.load(f)["families"]
    for family, spec in sorted(families.items()):
        for k, text in enumerate(spec["tasksets"]):
            yield f"{family}_{k}", rs.parse_tasks_text(text.replace(";", "\n"))


class TraceMatchesReference(unittest.TestCase):
    def test_disk_and_random_tasksets(self):
        cases = list(disk_tasksets())
        rng = random.Random(3)
        for k in range(400):
            n = rng.randint(2, 6)
            tasks = []
            for i in range(n):
                p = rng.choice([4, 5, 6, 8, 10, 12, 15, 20, 24])
                c = rng.randint(1, max(1, p // 2))
                tasks.append({"name": f"T{i + 1}", "index": i,
                              "phase": rng.randint(0, p),
                              "period": p, "wcet": c,
                              "deadline": rng.randint(c, p)})
            cases.append((f"random_{k}", tasks))
        for name, tasks in cases:
            H = rs.hyperperiod(tasks)
            if H > 2000:
                continue
            for algo in ("rm", "edf"):
                with self.subTest(case=name, algo=algo):
                    self.assertEqual(g.simulate(tasks, algo, H),
                                     rs.simulate(tasks, algo, H))

    def test_render_matches_reference_when_verdicts_agree(self):
        for name, tasks in disk_tasksets():
            if rs.hyperperiod(tasks) > 2000:
                continue
            for algo in ("rm", "edf"):
                verdict = (rs.rm_schedulable(tasks) if algo == "rm"
                           else rs.edf_schedulable(tasks))
                with self.subTest(case=name, algo=algo):
                    self.assertEqual(g.render(tasks, algo, verdict)[0],
                                     rs.render(tasks, algo))


class Drawing(unittest.TestCase):
    def test_periods_bound_the_hyperperiod(self):
        self.assertTrue(all(g.H_MAX % p == 0 for p in g.PERIODS))
        self.assertEqual((min(g.PERIODS), max(g.PERIODS)), (10, 900))

    def test_constraints_hold(self):
        rng = random.Random(5)
        for dl, ph, n, u in g.cells():
            got = 0
            for _ in range(5000):
                ts = g.draw(dl, ph, n, u, rng)
                if ts is None:
                    continue
                got += 1
                U = sum(Fraction(t["wcet"], t["period"]) for t in ts)
                with self.subTest(cell=g.cell_name(dl, ph, n, u)):
                    self.assertEqual(len(ts), n)
                    self.assertTrue(u - g.U_TOL <= U <= u)
                    self.assertEqual(g.H_MAX % rs.hyperperiod(ts), 0)
                    for t in ts:
                        self.assertTrue(1 <= t["wcet"] <= t["deadline"] <= t["period"])
                        if dl == "implicit":
                            self.assertEqual(t["deadline"], t["period"])
                        if dl == "mild":
                            self.assertGreaterEqual(2 * t["deadline"],
                                                    t["wcet"] + t["period"])
                        if ph == "sync":
                            self.assertEqual(t["phase"], 0)
                        else:
                            self.assertLess(t["phase"], t["period"])
                if got == 3:
                    break
            self.assertGreater(got, 0, g.cell_name(dl, ph, n, u))

    def test_cells_are_deterministic(self):
        import tempfile
        cell = ("wide", "phased", 8, Fraction(9, 10))
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            ra, _ = g.generate_cell((cell, 3, a))
            rb, _ = g.generate_cell((cell, 3, b))
            self.assertEqual(ra, rb)
            for f in sorted(os.listdir(os.path.join(a, g.cell_name(*cell),
                                                    "extended_tasksets"))):
                pa = os.path.join(a, g.cell_name(*cell), "extended_tasksets", f)
                pb = os.path.join(b, g.cell_name(*cell), "extended_tasksets", f)
                with open(pa, "rb") as x, open(pb, "rb") as y:
                    self.assertEqual(x.read(), y.read())


if __name__ == "__main__":
    unittest.main()

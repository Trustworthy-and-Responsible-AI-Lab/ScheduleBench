"""
Tests for the parts that let others reuse the benchmark: suites built
from any task sets (build_suite.py), programs scored without a
model (run.py --program), and scores released without raw
outputs (score_cache.json.gz).

Run:  python -m unittest tests/test_custom.py
"""

import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest

from schedulebench import build_suite, evaluate, paths, run as rb, score

# schedulable; U <= 1 but unschedulable under EDF; phased
SETS = {"easy": "T1, 0, 4, 1, 4\nT2, 0, 6, 2, 6\n",
        "sub/tight": "A, 0, 10, 4, 5\nB, 0, 10, 4, 5\n",
        "phased": "T1, 3, 12, 6, 12\nT2, 0, 8, 4, 8\n"}

# Prints what a scheduler that trusts U <= 1 and simulates nothing would.
PROGRAM = '''import sys
a = dict(zip(sys.argv[1::2], sys.argv[2::2]))
open(a["-o"], "w").write(a["-e"].upper() + "\\nSCHEDULABLE\\n\\n\\n\\n\\n")
'''


def write(root, files):
    for name, text in files.items():
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)


class Suite(unittest.TestCase):
    def test_ground_truth_and_files(self):
        with tempfile.TemporaryDirectory() as src, \
                tempfile.TemporaryDirectory(dir=paths.ROOT) as root:
            write(src, {f"{k}.txt": v for k, v in SETS.items()})
            rows = build_suite.build(build_suite.load(src, 1000), "mine", root)
            by_id = {r["id"]: r for r in rows}
            self.assertEqual(sorted(by_id),
                             ["mine_easy", "mine_phased", "mine_sub_tight"])
            tight = by_id["mine_sub_tight"]
            self.assertTrue(tight["analytic"]["edf_u_le_1"])
            self.assertFalse(tight["oracle"]["edf"]["feasible"])
            self.assertEqual((tight["deadline"], tight["phase"]),
                             ("constrained", "sync"))
            self.assertFalse(by_id["mine_phased"]["oracle"]["rm"]["feasible"])
            folder = os.path.join(root, "suite", "mine_000", "extended_tasksets")
            for index, _ in evaluate.find_inputs(folder):
                for algo in ("rm", "edf"):
                    self.assertTrue(evaluate.find_expected(folder, algo, index))

    def test_bad_input_is_refused(self):
        for text in ("T1, 0, 4, 1, 5\n",                    # D > T
                     "T1, 0, 4, 1\n",                       # a field missing
                     "T1, 0, 4, 1, 4\nT1, 0, 5, 1, 5\n",    # same name twice
                     "T1, 0, 997, 1, 997\nT2, 0, 991, 1, 991\n"):   # long H
            with self.subTest(text=text), tempfile.TemporaryDirectory() as src:
                write(src, {"a.txt": text})
                with self.assertRaises(SystemExit):
                    build_suite.load(src, 1000)


class Program(unittest.TestCase):
    def test_sources_skip_binaries_and_hidden_files(self):
        with tempfile.TemporaryDirectory() as d:
            write(d, {"sched.py": "print()\n", "src/a.h": "int a;\n",
                      ".env": "KEY=1\n", ".git/config": "x\n", "a.o": "x"})
            with open(os.path.join(d, "sched"), "wb") as f:
                f.write(b"\x7fELF binary")
            self.assertEqual(sorted(rb.program_sources(d)),
                             ["sched.py", "src/a.h"])

    def test_changed_program_drops_old_results(self):
        with tempfile.TemporaryDirectory() as d, \
                tempfile.TemporaryDirectory() as out:
            write(d, {"sched.py": "print(1)\n"})
            sample, _ = rb.import_program(d, "me", "v1", 0, out)
            old = os.path.join(sample, "metrics.csv")
            write(sample, {"metrics.csv": "x"})
            rb.import_program(d, "me", "v1", 0, out)
            self.assertTrue(os.path.exists(old))
            write(d, {"sched.py": "print(2)\n"})
            rb.import_program(d, "me", "v1", 0, out)
            self.assertFalse(os.path.exists(old))

    def test_end_to_end_on_a_custom_suite(self):
        """Build a suite, run a program that trusts U <= 1, score it."""
        with tempfile.TemporaryDirectory() as tmp, \
                tempfile.TemporaryDirectory(dir=paths.ROOT) as root:
            write(tmp, {f"in/{k}.txt": v for k, v in SETS.items()})
            write(tmp, {"prog/sched.py": PROGRAM})
            build_suite.build(build_suite.load(os.path.join(tmp, "in"), 1000),
                              "mine", root)
            out = os.path.join(tmp, "out")
            for cmd in (["run", "--program",
                         os.path.join(tmp, "prog"), "--label", "me", "--tasksets",
                         os.path.join(root, "suite"), "--out", out, "--host-build"],
                        ["score", out]):
                p = subprocess.run([sys.executable, "-m", "schedulebench"] + cmd,
                                   capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)
            with open(os.path.join(out, "scores.json")) as f:
                s = json.load(f)["labels"]["me__v1"]
            self.assertEqual((s["built"], s["cases"], s["ran"]), (1, 6, 1.0))
            self.assertEqual((s["unsafe"], s["pessimistic"]), (1.0, 0.0))


class ReleasedCache(unittest.TestCase):
    def test_gzipped_scores_need_no_metrics(self):
        with tempfile.TemporaryDirectory() as d:
            write(d, {"meta.json": "{}", "manifest.json":
                      json.dumps({"suite": "x", "tasksets": []})})
            manifest = os.path.join(d, "manifest.json")
            key = {"version": score.SCORE_VERSION,
                   "manifest": score._file_sha(manifest),
                   "metrics.csv": "sha of a file that is not here",
                   "meta.json": score._file_sha(os.path.join(d, "meta.json"))}
            with gzip.open(os.path.join(d, "score_cache.json.gz"), "wt") as f:
                json.dump({"key": key, "result": {"label": "x"}}, f)
            self.assertEqual(score.score_sample_cached((d, manifest)),
                             {"label": "x"})


if __name__ == "__main__":
    unittest.main()

"""
Tests for evaluate.py: running a program on a case, comparing
its output with the expected file, and classifying the difference.

Run:  python -m unittest tests/test_evaluate.py
"""

import os
import sys
import tempfile
import unittest

from schedulebench import evaluate

EXPECTED = (b"RM\r\nNOT SCHEDULABLE\r\nU = 0.936\r\nUB = 0.780\r\n"
            b"HYPERPERIOD = 140 \r\n\r\n0 T1 \r\n1 T2 \r\n"
            b"2 T3  DEADLINE_MISS(T3) \r\n")


class Classify(unittest.TestCase):
    def cats(self, mine):
        return evaluate.classify(mine, EXPECTED)

    def test_verdict(self):
        self.assertIn("schedulability_verdict_wrong", self.cats(
            EXPECTED.replace(b"NOT SCHEDULABLE", b"SCHEDULABLE")))

    def test_header_whitespace(self):
        self.assertEqual(self.cats(EXPECTED.replace(b"140 ", b"140")),
                         ["header_whitespace_line4"])

    def test_line_endings(self):
        self.assertIn("line_endings", self.cats(
            EXPECTED.replace(b"\r\n", b"\n").replace(b"0 T1", b"0 T2")))

    def test_did_not_stop_at_first_miss(self):
        self.assertIn("did_not_stop_at_first_miss",
                      self.cats(EXPECTED + b"3 T1 \r\n"))

    def test_trace_ends_before_miss_line(self):
        cut = EXPECTED[:EXPECTED.index(b"2 T3")]
        self.assertIn("trace_ends_before_miss_line", self.cats(cut))

    def test_different_task_in_a_slot(self):
        self.assertIn("schedule_divergence",
                      self.cats(EXPECTED.replace(b"1 T2", b"1 T1")))

    def test_trace_whitespace(self):
        self.assertEqual(self.cats(EXPECTED.replace(b"0 T1 ", b"0 T1")),
                         ["trace_whitespace"])


class RunCase(unittest.TestCase):
    def run_script(self, body):
        with tempfile.TemporaryDirectory() as d:
            prog = os.path.join(d, "sched.py")
            with open(prog, "w") as f:
                f.write("import sys\na = sys.argv\n"
                        "out = a[a.index('-o') + 1]\n" + body)
            exp = os.path.join(d, "expected.txt")
            with open(exp, "wb") as f:
                f.write(EXPECTED)
            inp = os.path.join(d, "taskset.x.txt")
            with open(inp, "w") as f:
                f.write("T1, 0, 4, 1, 4\n")
            return evaluate.run_case([sys.executable, prog], d, inp, "rm",
                                     exp, "out.txt")

    def test_identical_output_passes(self):
        r = self.run_script(f"open(out, 'wb').write({EXPECTED!r})\n")
        self.assertTrue(r["pass_raw"])
        self.assertEqual(r["output_file"], "out.txt")

    def test_lf_only_passes_normalized(self):
        lf = EXPECTED.replace(b"\r\n", b"\n")
        r = self.run_script(f"open(out, 'wb').write({lf!r})\n")
        self.assertFalse(r["pass_raw"])
        self.assertTrue(r["pass_normalized"])
        self.assertEqual(r["categories"], ["line_endings_only"])

    def test_no_output_file(self):
        r = self.run_script("pass\n")
        self.assertEqual(r["categories"], ["no_output_file"])
        self.assertIsNone(r["output_file"])


if __name__ == "__main__":
    unittest.main()

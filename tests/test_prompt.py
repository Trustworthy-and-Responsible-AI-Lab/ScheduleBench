"""
Tests for prompt.py: every model gets the same bytes, and spec
versions differ only in the spec text.

Run:  python -m unittest tests/test_prompt.py
"""

import os
import tempfile
import unittest

from schedulebench import paths, prompt


# the hashes printed in the paper's appendix
PAPER = {
    "v1": "0cd6e8efe0cc9c56c20bdf36e20e6e4ec8cd1bf3cf11fe7a9e57c7499a79a3b0",
    "v1p": "fd8b301913ab0b36b942e1eddc399b1aaa5705fbdf9e1ed16e9f9d7d1f5dc086",
    "v1n": "ede7d6905711018595d8793657334634aaebe21e9ad673debd921691dde14049",
}


class Prompt(unittest.TestCase):
    def test_prompts_are_the_ones_in_the_paper(self):
        for v, sha in PAPER.items():
            p = prompt.build_prompt(os.path.join(paths.SPECS, v))
            self.assertEqual(prompt.sha256(p), sha)
            self.assertNotIn("\r", p)

    def test_layout(self):
        p = prompt.build_prompt(os.path.join(paths.SPECS, "v1"))
        self.assertTrue(p.startswith(prompt.BASE_PROMPT))
        self.assertTrue(p.rstrip("\n").endswith(
            "taskset.2.txt:\nT1, 0, 4, 1, 4\nT2, 0, 5, 2, 5\nT3, 0, 7, 2, 7"))

    def test_versions_differ_only_in_the_spec_text(self):
        def without_readme(v):
            p = prompt.build_prompt(os.path.join(paths.SPECS, v))
            with open(os.path.join(paths.SPECS, v, "readme.md"), encoding="utf-8") as f:
                return p.replace(f.read(), "<README>")
        self.assertEqual(without_readme("v1"), without_readme("v1p"))
        self.assertEqual(without_readme("v1"), without_readme("v1n"))

    def test_save_writes_text_and_returns_hash(self):
        p = prompt.build_prompt(os.path.join(paths.SPECS, "v1"))
        with tempfile.TemporaryDirectory() as d:
            h = prompt.save(p, d)
            with open(os.path.join(d, "prompt.txt"), encoding="utf-8",
                      newline="") as f:
                self.assertEqual(f.read(), p)
        self.assertEqual(h, prompt.sha256(p))
        self.assertEqual(len(h), 64)


if __name__ == "__main__":
    unittest.main()

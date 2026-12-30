"""
Tests for extract.py: model response -> files.

The regression set is the released responses: extracting each again must
give exactly the source files that were built and scored.

Run:  python -m unittest tests/test_extract.py
"""

import glob
import json
import os
import tempfile
import unittest

from schedulebench import extract, paths

RESULTS = paths.RESULTS


def extract_text(text):
    with tempfile.TemporaryDirectory() as d:
        return {n: read(p) for n, p in extract.extract_files(text, d).items()}


def read(path):
    # as run_benchmark reads responses
    with open(path, encoding="utf-8", errors="replace", newline="") as f:
        return f.read()


class ReleasedResponses(unittest.TestCase):
    def test_reproduces_the_scored_programs(self):
        metas = [m for arm in ("v1", "v1p", "v1n") for model in
                 ("opus55", "gpt6astra", "gemini38flash", "kimik3",
                  "deepseekv41flash")
                 for m in glob.glob(os.path.join(
                     RESULTS, arm, f"{model}__{arm}", "sample_[0-4]", "meta.json"))]
        self.assertEqual(len(metas), 75)
        for path in metas:
            d = os.path.dirname(path)
            with self.subTest(sample=os.path.relpath(d, RESULTS)):
                with open(path) as f:
                    files = json.load(f)["files"]
                got = extract_text(read(os.path.join(d, "response.md")))
                self.assertEqual(sorted(got), sorted(files))
                for name in files:
                    self.assertEqual(got[name],
                                     read(os.path.join(d, "build", name)))


class Rules(unittest.TestCase):
    def test_file_name_alone_on_the_line_before_the_block(self):
        text = ("sched.c\n```\nint main(void){return 0;}\n```\n\n"
                "`Makefile`\n```\nsched: sched.c\n\tcc -o sched sched.c\n```\n")
        got = extract_text(text)
        self.assertEqual(sorted(got), ["Makefile", "sched.c"])

    def test_comment_inside_previous_block_does_not_name_next_block(self):
        text = ("```makefile\n# Makefile\nsched: sched.c\n\tcc -o sched sched.c\n```\n"
                "Expected output:\n```\n7 T3  DEADLINE_MISS(T3) \n```\n")
        got = extract_text(text)
        self.assertEqual(list(got), ["Makefile"])
        self.assertIn("sched: sched.c", got["Makefile"])

    def test_block_labelled_makefile_without_a_rule_is_ignored(self):
        text = ("Makefile\n```\nsched: sched.c\n\tcc -o sched sched.c\n```\n"
                "Makefile\n```\nRM\nSCHEDULABLE\n```\n")
        self.assertIn("sched: sched.c", extract_text(text)["Makefile"])

    def test_backticks_inside_code_do_not_close_the_block(self):
        # DeepSeek V4.1 Flash (v1, sample 0) put sample output in comments
        # as `// ````; the block used to end there and the program was cut
        text = ("sched.cpp\n```cpp\nint main() {\n"
                "    // ```\n    // 0 T1\n    // ```\n    return 0;\n}\n```\n")
        got = extract_text(text)["sched.cpp"]
        self.assertTrue(got.rstrip().endswith("return 0;\n}"))
        self.assertEqual(got.count("// ```"), 2)

    def test_fragment_after_complete_program_is_not_a_new_draft(self):
        text = ("sched.cpp\n```cpp\n#include <cstdio>\nint main() {\n"
                "    return 0;\n}\n```\nThe main loop:\n```cpp\n"
                "for (int t = 0; t < H; ++t) { step(t); }\n```\n")
        self.assertIn("int main()", extract_text(text)["sched.cpp"])

    def test_complete_redraft_still_replaces(self):
        text = ("```cpp\nint main() { return 1; }\n```\nRevised:\n"
                "```cpp\nint main() { return 0; }\n```\n")
        self.assertIn("return 0", extract_text(text)["sched.cpp"])

    def test_paths_outside_the_output_directory_are_not_used(self):
        text = "../evil.c\n```c\nint main(void){return 0;}\n```\n"
        self.assertEqual(list(extract_text(text)), ["sched.c"])

    def test_subdirectory_names_are_kept(self):
        text = "src/sched.cpp\n```cpp\nint main(){return 0;}\n```\n"
        self.assertEqual(list(extract_text(text)), ["src/sched.cpp"])


if __name__ == "__main__":
    unittest.main()

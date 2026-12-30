#!/usr/bin/env python3
"""Regression tests; all fixtures and outputs are created in a temporary directory."""

from pathlib import Path
import subprocess
import tempfile

SCHED = Path(__file__).resolve().parent / "sched"

TASKSET_1 = """\
T1, 0, 4, 1, 4
T2, 0, 6, 2, 6
T3, 0, 8, 2, 8
"""

TASKSET_2 = """\
T1, 0, 4, 1, 4
T2, 0, 5, 2, 5
T3, 0, 7, 2, 7
"""


def run_taskset(directory, text, algorithm):
    input_path = directory / "input.txt"
    output_path = directory / "output.txt"
    input_path.write_text(text, encoding="utf-8")

    # Deliberately use a different flag order from the specification's example.
    subprocess.run(
        [
            str(SCHED),
            "-o", str(output_path),
            "-e", algorithm,
            "-i", str(input_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    lines = output_path.read_text(encoding="utf-8").splitlines()
    assert lines[5] == "", "Expected exactly one blank separator line"
    return lines


def assert_trace(lines, expected):
    actual = [line.split() for line in lines[6:]]
    wanted = [
        [str(time)] + ([] if task == "-" else [task])
        for time, task in enumerate(expected.split())
    ]
    assert actual == wanted, (actual, wanted)


def main():
    with tempfile.TemporaryDirectory(prefix="sched-tests-") as temporary:
        directory = Path(temporary)

        lines = run_taskset(directory, TASKSET_1, "rm")
        assert lines[:5] == [
            "RM",
            "SCHEDULABLE",
            "U = 0.833",
            "UB = 0.780",
            "HYPERPERIOD = 24",
        ]
        assert_trace(
            lines,
            "T1 T2 T2 T3 T1 T3 T2 T2 T1 T3 T3 - "
            "T1 T2 T2 - T1 T3 T2 T2 T1 T3 - -",
        )

        lines = run_taskset(directory, TASKSET_1, "edf")
        assert lines[:5] == [
            "EDF",
            "SCHEDULABLE",
            "U = 0.833",
            "UB = 1.0",
            "HYPERPERIOD = 24",
        ]
        assert_trace(
            lines,
            "T1 T2 T2 T3 T3 T1 T2 T2 T1 T3 T3 - "
            "T1 T2 T2 - T1 T3 T3 T2 T2 T1 - -",
        )

        lines = run_taskset(directory, TASKSET_2, "rm")
        assert lines[1] == "NOT SCHEDULABLE"
        assert lines[2] == "U = 0.936"
        assert lines[4] == "HYPERPERIOD = 140"
        assert lines[6 + 7].split() == [
            "7", "T3", "DEADLINE_MISS(T3)"
        ]

        lines = run_taskset(directory, TASKSET_2, "edf")
        assert lines[1] == "SCHEDULABLE"
        assert not any("DEADLINE_MISS" in line for line in lines)

        # Completion exactly at a deadline succeeds, including at H.
        for algorithm in ("rm", "edf"):
            lines = run_taskset(directory, "A, 0, 2, 2, 2\n", algorithm)
            assert lines[1] == "SCHEDULABLE"
            assert_trace(lines, "A A")

        # Phase handling and idle processor slots.
        lines = run_taskset(directory, "A, 2, 5, 1, 5\n", "edf")
        assert_trace(lines, "- - A - -")

        # Equal RM periods use input order, not lexical name order.
        lines = run_taskset(
            directory, "Z, 0, 4, 1, 4\nA, 0, 4, 1, 4\n", "rm"
        )
        assert_trace(lines, "Z A - -")

        # Multiple misses at the same instant are sorted by task name.
        lines = run_taskset(
            directory,
            "Z, 0, 5, 3, 1\nA, 0, 5, 3, 1\n",
            "rm",
        )
        assert lines[1] == "NOT SCHEDULABLE"
        assert lines[7].split() == [
            "1", "Z", "DEADLINE_MISS(A)", "DEADLINE_MISS(Z)"
        ]
        assert sum(line.count("DEADLINE_MISS") for line in lines) == 2

        # Zero execution consumes no processor time.
        lines = run_taskset(directory, "A, 0, 3, 0, 1\n", "edf")
        assert lines[1] == "SCHEDULABLE"
        assert_trace(lines, "- - -")

        # A miss at H changes the verdict without adding a row H.
        lines = run_taskset(directory, "A, 0, 2, 3, 2\n", "edf")
        assert lines[1] == "NOT SCHEDULABLE"
        assert len(lines[6:]) == 2

        # Detect constrained-deadline failure even though U <= 1.
        lines = run_taskset(directory, "A, 0, 5, 2, 1\n", "edf")
        assert lines[1] == "NOT SCHEDULABLE"
        assert lines[7].split() == ["1", "A", "DEADLINE_MISS(A)"]

        # Invalid arguments return nonzero and explain the problem on stderr.
        result = subprocess.run(
            [str(SCHED), "-e", "invalid"],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0
        assert result.stderr

        # Invalid input must not crash or silently succeed.
        bad_input = directory / "bad.txt"
        bad_input.write_text("A, 0, 0, 1, 1\n", encoding="utf-8")
        result = subprocess.run(
            [
                str(SCHED),
                "-i", str(bad_input),
                "-e", "rm",
                "-o", str(directory / "bad-output.txt"),
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0
        assert result.stderr

    print("All tests passed.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Self-contained regression tests. Run with `make test`."""

import pathlib
import subprocess
import tempfile

SCHED = pathlib.Path(__file__).resolve().parent / "sched"


def run(taskset, algorithm):
    with tempfile.TemporaryDirectory() as directory:
        directory = pathlib.Path(directory)
        source = directory / "input.txt"
        output = directory / "output.txt"
        source.write_text(taskset, encoding="utf-8")

        # Deliberately use a different flag order than the specification example.
        subprocess.run(
            [
                str(SCHED),
                "-o", str(output),
                "-e", algorithm,
                "-i", str(source),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return output.read_text(encoding="utf-8").splitlines()


def check_example():
    tasks = """\
T1, 0, 4, 1, 4
T2, 0, 6, 2, 6
T3, 0, 8, 2, 8
"""
    expected = {
        "rm": [
            "T1", "T2", "T2", "T3", "T1", "T3", "T2", "T2",
            "T1", "T3", "T3", "", "T1", "T2", "T2", "",
            "T1", "T3", "T2", "T2", "T1", "T3", "", "",
        ],
        "edf": [
            "T1", "T2", "T2", "T3", "T3", "T1", "T2", "T2",
            "T1", "T3", "T3", "", "T1", "T2", "T2", "",
            "T1", "T3", "T3", "T2", "T2", "T1", "", "",
        ],
    }

    for algorithm in ("rm", "edf"):
        lines = run(tasks, algorithm)
        assert lines[:6] == [
            algorithm.upper(),
            "SCHEDULABLE",
            "U = 0.833",
            "UB = 0.780" if algorithm == "rm" else "UB = 1.0",
            "HYPERPERIOD = 24",
            "",
        ]
        assert len(lines[6:]) == 24
        for time, (line, name) in enumerate(zip(lines[6:], expected[algorithm])):
            assert line.split() == [str(time)] + ([name] if name else [])


def check_misses():
    tasks = """\
T1, 0, 4, 1, 4
T2, 0, 5, 2, 5
T3, 0, 7, 2, 7
"""
    lines = run(tasks, "rm")
    assert lines[1] == "NOT SCHEDULABLE"
    assert lines[6 + 7].split() == ["7", "T3", "DEADLINE_MISS(T3)"]
    assert not any("DEADLINE_MISS" in line for line in lines[6:13])

    # Equal RM periods use input order; misses use task-name order.
    lines = run("Z,0,10,10,1\nA,0,10,10,1\n", "rm")
    assert lines[7].split() == [
        "1", "Z", "DEADLINE_MISS(A)", "DEADLINE_MISS(Z)"
    ]

    # Completion exactly at a deadline is on time.
    for algorithm in ("rm", "edf"):
        lines = run("A,0,2,2,2\n", algorithm)
        assert lines[1] == "SCHEDULABLE"
        assert not any("DEADLINE_MISS" in line for line in lines)

        # A miss exactly at H is represented by a boundary-event row.
        lines = run("A,0,1,2,1\n", algorithm)
        assert lines[1] == "NOT SCHEDULABLE"
        assert lines[-1].split() == ["1", "DEADLINE_MISS(A)"]


def check_offsets_and_deadlines():
    for algorithm in ("rm", "edf"):
        # Analysis must not claim success just because [0,H) is idle.
        lines = run("A,10,2,2,1\n", algorithm)
        assert lines[1] == "NOT SCHEDULABLE"
        assert [line.split() for line in lines[6:]] == [["0"], ["1"]]

        # Zero-execution tasks never miss deadlines.
        lines = run("A,0,3,0,1\n", algorithm)
        assert lines[1] == "SCHEDULABLE"
        assert [line.split() for line in lines[6:]] == [
            ["0"], ["1"], ["2"]
        ]

        # Arbitrary deadlines greater than periods are accepted.
        lines = run("A,1,3,1,8\nB,0,4,1,6\n", algorithm)
        assert lines[1] == "SCHEDULABLE"

        # U <= 1 alone is insufficient for constrained deadlines.
        lines = run("A,0,10,2,1\n", algorithm)
        assert lines[1] == "NOT SCHEDULABLE"
        assert lines[7].split() == ["1", "A", "DEADLINE_MISS(A)"]


if __name__ == "__main__":
    check_example()
    check_misses()
    check_offsets_and_deadlines()
    print("All tests passed.")

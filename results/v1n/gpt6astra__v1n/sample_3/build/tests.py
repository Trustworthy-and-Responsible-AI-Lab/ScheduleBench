#!/usr/bin/env python3
"""Regression tests; run with make test. No third-party dependencies."""

from pathlib import Path
import subprocess
import tempfile

EXECUTABLE = Path(__file__).resolve().parent / "sched"


def simulate(text, algorithm):
    with tempfile.TemporaryDirectory() as directory:
        directory = Path(directory)
        input_file = directory / "input.txt"
        output_file = directory / "output.txt"
        input_file.write_text(text, encoding="utf-8")

        # Deliberately use a flag order different from the specification example.
        subprocess.run(
            [
                str(EXECUTABLE),
                "-o", str(output_file),
                "-e", algorithm,
                "-i", str(input_file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        lines = output_file.read_text(encoding="utf-8").splitlines()

    assert lines[5] == "", "Missing empty line after header"
    rows = {}
    for line in lines[6:]:
        fields = line.split()
        time = int(fields[0])
        assert time not in rows
        rows[time] = fields[1:]
    return lines[:5], rows


def main():
    sample = """\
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

    for algorithm, names in expected.items():
        header, rows = simulate(sample, algorithm)
        assert header == [
            algorithm.upper(),
            "SCHEDULABLE",
            "U = 0.833",
            "UB = 0.780" if algorithm == "rm" else "UB = 1.0",
            "HYPERPERIOD = 24",
        ]
        assert rows == {
            time: [name] if name else []
            for time, name in enumerate(names)
        }

    header, rows = simulate(
        "T1,0,4,1,4\nT2,0,5,2,5\nT3,0,7,2,7\n", "rm"
    )
    assert header[1] == "NOT SCHEDULABLE"
    assert header[2] == "U = 0.936"
    assert rows[7] == ["T3", "DEADLINE_MISS(T3)"]

    # Completion at the deadline is timely.
    header, rows = simulate("T,0,2,2,2\n", "edf")
    assert header[1] == "SCHEDULABLE"
    assert rows == {0: ["T"], 1: ["T"]}

    # A miss at H is a boundary notification, not execution beyond H.
    header, rows = simulate("T,0,2,3,2\n", "rm")
    assert header[1] == "NOT SCHEDULABLE"
    assert rows == {
        0: ["T"],
        1: ["T"],
        2: ["DEADLINE_MISS(T)"],
    }

    # Sort simultaneous misses lexicographically, independently of priorities.
    header, rows = simulate("Z,0,4,2,1\nA,0,4,2,1\n", "rm")
    assert header[1] == "NOT SCHEDULABLE"
    assert rows[1] == ["Z", "DEADLINE_MISS(A)", "DEADLINE_MISS(Z)"]

    # Equal-period RM priorities follow input order, not task-name order.
    header, rows = simulate("Z,0,4,1,4\nA,0,4,1,4\n", "rm")
    assert header[1] == "SCHEDULABLE"
    assert rows[0] == ["Z"]
    assert rows[1] == ["A"]

    # An offset beyond the first H must not hide future unschedulability.
    header, rows = simulate("Late,10,2,3,2\n", "edf")
    assert header[1] == "NOT SCHEDULABLE"
    assert rows == {0: [], 1: []}

    # Arbitrary relative deadlines: overload may miss only after the first H.
    header, rows = simulate("T,0,2,3,5\n", "edf")
    assert header[1] == "NOT SCHEDULABLE"
    assert rows == {0: ["T"], 1: ["T"]}

    # Zero execution and nonzero phases.
    header, rows = simulate("Zero,3,4,0,1\n", "rm")
    assert header[1] == "SCHEDULABLE"
    assert all(not row for row in rows.values())

    # Feasible constrained deadlines with asynchronous releases.
    for algorithm in ("rm", "edf"):
        header, _ = simulate("A,0,4,1,1\nB,1,4,1,1\n", algorithm)
        assert header[1] == "SCHEDULABLE"

    print("All tests passed.")


if __name__ == "__main__":
    main()

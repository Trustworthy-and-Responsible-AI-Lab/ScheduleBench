#!/usr/bin/env python3
"""Self-contained regression tests; run with `make test`."""

import pathlib
import subprocess
import tempfile

EXECUTABLE = pathlib.Path(__file__).resolve().parent / "sched"


def simulate(text, algorithm):
    with tempfile.TemporaryDirectory() as directory:
        directory = pathlib.Path(directory)
        source = directory / "input.txt"
        output = directory / "output.txt"
        source.write_text(text, encoding="utf-8")

        # Deliberately use an order different from the example invocation.
        subprocess.run(
            [
                str(EXECUTABLE),
                "-o", str(output),
                "-e", algorithm,
                "-i", str(source),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        lines = output.read_text(encoding="utf-8").splitlines()

    assert lines[0] == algorithm.upper()
    assert lines[5] == ""
    horizon = int(lines[4].split("=", 1)[1])
    rows = lines[6:]
    assert len(rows) == horizon

    names = []
    reports = []
    for time, row in enumerate(rows):
        fields = row.split()
        assert int(fields[0]) == time
        rest = fields[1:]
        if rest and not rest[0].startswith("DEADLINE_MISS("):
            names.append(rest.pop(0))
        else:
            names.append("")
        reports.append(rest)

    return lines[:5], names, reports


def test_public_example():
    text = """\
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
        header, names, reports = simulate(text, algorithm)
        assert header == [
            algorithm.upper(),
            "SCHEDULABLE",
            "U = 0.833",
            "UB = 0.780" if algorithm == "rm" else "UB = 1.0",
            "HYPERPERIOD = 24",
        ]
        assert names == expected[algorithm]
        assert not any(reports)


def test_public_miss():
    text = """\
T1, 0, 4, 1, 4
T2, 0, 5, 2, 5
T3, 0, 7, 2, 7
"""
    header, names, reports = simulate(text, "rm")
    assert header[1] == "NOT SCHEDULABLE"
    assert header[2] == "U = 0.936"
    assert names[:8] == ["T1", "T2", "T2", "T3", "T1", "T2", "T2", "T3"]
    assert not any(reports[:7])
    assert reports[7] == ["DEADLINE_MISS(T3)"]

    header, _, reports = simulate(text, "edf")
    assert header[1] == "SCHEDULABLE"
    assert not any(reports)


def test_deadline_semantics():
    for algorithm in ("rm", "edf"):
        # Completion exactly at a deadline is on time.
        header, names, reports = simulate("A,0,4,2,2\n", algorithm)
        assert header[1] == "SCHEDULABLE"
        assert names == ["A", "A", "", ""]
        assert not any(reports)

        # The miss is reported at t=1, not on the preceding execution row.
        header, names, reports = simulate("A,0,4,2,1\n", algorithm)
        assert header[1] == "NOT SCHEDULABLE"
        assert names == ["A", "A", "", ""]
        assert reports == [[], ["DEADLINE_MISS(A)"], [], []]

        # Misses at the excluded endpoint affect status, but add no row.
        header, names, reports = simulate("A,0,2,3,2\n", algorithm)
        assert header[1] == "NOT SCHEDULABLE"
        assert len(names) == 2
        assert not any(reports)


def test_sorted_simultaneous_misses():
    text = """\
Z,0,5,2,1
A,0,5,2,1
"""
    for algorithm in ("rm", "edf"):
        header, _, reports = simulate(text, algorithm)
        assert header[1] == "NOT SCHEDULABLE"
        assert reports[1] == ["DEADLINE_MISS(A)", "DEADLINE_MISS(Z)"]


def test_phases_and_long_deadlines():
    for algorithm in ("rm", "edf"):
        header, names, reports = simulate("A,10,4,1,1\n", algorithm)
        assert header[1] == "SCHEDULABLE"
        assert names == [""] * 4
        assert not any(reports)

        # Overlapping job windows: a relative deadline exceeds the period.
        header, _, reports = simulate("A,1,3,3,7\n", algorithm)
        assert header[1] == "SCHEDULABLE"
        assert not any(reports)

        # The first displayed hyperperiod succeeds, but a later release
        # makes the system infeasible. This requires checking beyond H.
        text = "A,0,4,2,2\nB,8,4,1,1\n"
        header, _, reports = simulate(text, algorithm)
        assert header[1] == "NOT SCHEDULABLE"
        assert not any(reports)


def test_zero_execution():
    for algorithm in ("rm", "edf"):
        header, names, reports = simulate("A,0,3,0,0\n", algorithm)
        assert header[1] == "SCHEDULABLE"
        assert names == ["", "", ""]
        assert not any(reports)


def test_invalid_input():
    with tempfile.TemporaryDirectory() as directory:
        directory = pathlib.Path(directory)
        source = directory / "bad.txt"
        output = directory / "output.txt"
        for text in (
            "",
            "A,0,0,1,1\n",
            "A,0,3,-1,3\n",
            "A,0,3,1\n",
            "A,0,3,1,3\nA,0,4,1,4\n",
        ):
            source.write_text(text, encoding="utf-8")
            result = subprocess.run(
                [
                    str(EXECUTABLE),
                    "-i", str(source),
                    "-e", "rm",
                    "-o", str(output),
                ],
                capture_output=True,
                text=True,
            )
            assert result.returncode != 0
            assert result.stderr


if __name__ == "__main__":
    test_public_example()
    test_public_miss()
    test_deadline_semantics()
    test_sorted_simultaneous_misses()
    test_phases_and_long_deadlines()
    test_zero_execution()
    test_invalid_input()
    print("All tests passed.")

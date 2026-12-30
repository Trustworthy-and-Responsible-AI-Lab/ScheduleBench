#!/usr/bin/env python3
"""Regression tests plus an independent, unit-step scheduling oracle."""

import math
import pathlib
import random
import subprocess
import tempfile


EXECUTABLE = pathlib.Path(__file__).resolve().parent / "sched"


def oracle(tasks, algorithm):
    h = math.lcm(*(task[2] for task in tasks))
    end = max(task[1] for task in tasks) + 2 * h
    jobs = []
    rows = []
    missed = False

    for now in range(end + 1):
        misses = []

        for job in jobs:
            if job["deadline"] == now and job["remaining"] > 0:
                missed = True
                misses.append(tasks[job["task"]][0])

        if now == end:
            break

        for index, (_, phase, period, execution, deadline) in enumerate(tasks):
            if execution and now >= phase and (now - phase) % period == 0:
                jobs.append({
                    "task": index,
                    "release": now,
                    "deadline": now + deadline,
                    "remaining": execution,
                })

        ready = [job for job in jobs if job["remaining"] > 0]

        def priority(job):
            index = job["task"]
            if algorithm == "rm":
                return tasks[index][2], index, job["release"]
            return job["deadline"], job["release"], index

        running = min(ready, key=priority) if ready else None

        if now < h:
            row = str(now) + " "
            if running:
                row += tasks[running["task"]][0]
            for name in sorted(misses):
                row += f" DEADLINE_MISS({name})"
            rows.append(row)

        if running:
            running["remaining"] -= 1

        # Finished jobs cannot produce any later misses.
        jobs = [job for job in jobs if job["remaining"] > 0]

    return not missed, rows, h


def run_case(directory, tasks, algorithm):
    input_file = directory / "input.txt"
    output_file = directory / "output.txt"

    input_file.write_text(
        "".join(", ".join(map(str, task)) + "\n" for task in tasks)
    )

    # Deliberately use a different flag order from the example.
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

    lines = output_file.read_text().splitlines()
    safe, expected_rows, h = oracle(tasks, algorithm)

    assert lines[0] == algorithm.upper()
    assert lines[1] == ("SCHEDULABLE" if safe else "NOT SCHEDULABLE"), (
        tasks, algorithm, lines[1], safe
    )
    assert lines[4] == f"HYPERPERIOD = {h}"
    assert lines[5] == ""
    assert lines[6:] == expected_rows, (tasks, algorithm)

    utilization = sum(task[3] / task[2] for task in tasks)
    assert abs(float(lines[2].split(" = ")[1]) - utilization) <= 0.000501

    if algorithm == "edf":
        assert lines[3] == "UB = 1.0"
    else:
        n = len(tasks)
        bound = n * math.expm1(math.log(2) / n)
        assert abs(float(lines[3].split(" = ")[1]) - bound) <= 0.000501

    return lines


def main():
    rng = random.Random(1847)

    cases = [
        # Supplied examples.
        [
            ("T1", 0, 4, 1, 4),
            ("T2", 0, 6, 2, 6),
            ("T3", 0, 8, 2, 8),
        ],
        [
            ("T1", 0, 4, 1, 4),
            ("T2", 0, 5, 2, 5),
            ("T3", 0, 7, 2, 7),
        ],
        # Constrained deadlines: U <= 1, but synchronous demand fails.
        [("A", 0, 5, 2, 2), ("B", 0, 5, 2, 2)],
        # The same demand test fails, but offsets make the set feasible.
        [("A", 0, 5, 2, 2), ("B", 2, 5, 2, 2)],
        # The entire displayed hyperperiod is idle; later jobs miss.
        [("A", 30, 5, 2, 2), ("B", 30, 5, 2, 2)],
        # Simultaneous misses must be sorted by task name.
        [
            ("Z", 0, 5, 2, 2),
            ("B", 0, 5, 2, 2),
            ("A", 0, 5, 2, 2),
        ],
        # Exact completion at the deadline; zero-execution tasks.
        [("Full", 0, 4, 4, 4)],
        [("Zero", 9, 3, 0, 0), ("Work", 1, 4, 1, 1)],
        [("Zero", 0, 3, 0, 0)],
        # Miss exactly at H must affect the verdict without an extra row.
        [("A", 0, 2, 2, 2), ("B", 0, 2, 1, 2)],
    ]

    for _ in range(100):
        tasks = []
        for index in range(rng.randint(1, 4)):
            period = rng.randint(1, 6)
            deadline = rng.randint(1, period)
            execution = rng.randint(0, deadline)
            phase = rng.randint(0, 15)
            tasks.append((f"T{index}", phase, period, execution, deadline))
        cases.append(tasks)

    with tempfile.TemporaryDirectory() as temporary:
        directory = pathlib.Path(temporary)
        for tasks in cases:
            for algorithm in ("rm", "edf"):
                lines = run_case(directory, tasks, algorithm)
                if tasks == cases[1] and algorithm == "rm":
                    assert lines[6 + 7] == "7 T3 DEADLINE_MISS(T3)"

    print(f"Passed {2 * len(cases)} scheduler tests.")


if __name__ == "__main__":
    main()

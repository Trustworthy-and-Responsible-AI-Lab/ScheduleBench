The solution below builds a native executable named `sched`, embedding the Python implementation so no source files are needed at runtime. Assumptions about ties, integer time, and overdue jobs are documented in comments.

Build and run:

```sh
make
./sched -i input.txt -e rm -o output.txt
```

Makefile
```makefile
CC = gcc
CFLAGS ?= -O2 -std=c11 -Wall -Wextra -Wpedantic
LDFLAGS ?=

.PHONY: all clean

all: sched

sched: launcher.c scheduler_embedded.h
	$(CC) $(CFLAGS) launcher.c -o $@ $(LDFLAGS)

scheduler_embedded.h: scheduler.py
	python3 -c 'from pathlib import Path; data = Path("scheduler.py").read_bytes(); text = "static const char scheduler_source[] = {\n" + ",".join(str(b) for b in data) + ",0\n};\n"; Path("scheduler_embedded.h").write_text(text, encoding="ascii")'

clean:
	rm -f sched scheduler_embedded.h
```

launcher.c
```c
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#include "scheduler_embedded.h"

/*
 * Compile the Python implementation into the executable. Python 3 is an
 * explicitly available runtime in the assignment environment. This avoids
 * depending on the working directory or on an external scheduler.py at runtime.
 */
int main(int argc, char **argv)
{
    char **args = calloc((size_t)argc + 3, sizeof(*args));
    if (args == NULL) {
        perror("sched: calloc");
        return EXIT_FAILURE;
    }

    args[0] = (char *)"python3";
    args[1] = (char *)"-c";
    args[2] = (char *)scheduler_source;

    for (int i = 1; i < argc; ++i) {
        args[i + 2] = argv[i];
    }
    args[argc + 2] = NULL;

    execvp(args[0], args);

    perror("sched: could not execute python3");
    free(args);
    return EXIT_FAILURE;
}
```

scheduler.py
```python
#!/usr/bin/env python3
"""
Single-core, fully preemptive RM and EDF scheduling simulator.

Assumptions resolving unspecified details:
* Time parameters are nonnegative integers, with a strictly positive period.
  Execution and relative deadline may be zero if C <= D <= P still holds.
* Task names are nonempty and unique; blank input lines are ignored.
* Scheduling, preemption, and context switching have zero overhead.
* RM ties use input order, producing fixed priorities even for equal periods.
* EDF ties use earlier release time, then input order. Thus an older job
  continues when a newly released job has the same absolute deadline.
* Multiple outstanding jobs of one task are separate jobs, executed FIFO
  when their scheduling priorities tie.
* Overdue jobs remain runnable. Each missed job is reported exactly once,
  at its absolute deadline, rather than being discarded.
* Row t describes execution during [t, t+1). Deadline checks at t occur
  before this execution; finishing exactly at a deadline is on time.
* The trace contains exactly rows 0 through H-1. Deadlines at H and later
  affect the verdict but cannot appear outside the requested trace.
"""

import argparse
import heapq
import math
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from fractions import Fraction
from typing import TextIO


@dataclass(frozen=True)
class Task:
    name: str
    phase: int
    period: int
    execution: int
    deadline: int
    index: int


@dataclass
class Job:
    task: Task
    number: int
    release: int
    absolute_deadline: int
    remaining: int


def read_tasks(path: str):
    tasks = []
    names = set()

    with open(path, "r", encoding="utf-8") as source:
        for line_number, raw in enumerate(source, 1):
            line = raw.strip()
            if not line:
                continue

            fields = [field.strip() for field in line.split(",")]
            if len(fields) != 5:
                raise ValueError(
                    f"{path}:{line_number}: expected five comma-separated fields"
                )

            name = fields[0]
            if not name:
                raise ValueError(f"{path}:{line_number}: empty task name")
            if name in names:
                raise ValueError(
                    f"{path}:{line_number}: duplicate task name {name!r}"
                )

            if any(re.fullmatch(r"[0-9]+", field) is None
                   for field in fields[1:]):
                raise ValueError(
                    f"{path}:{line_number}: time parameters must be "
                    "nonnegative integers"
                )

            phase, period, execution, deadline = map(int, fields[1:])
            if period <= 0 or not (0 <= execution <= deadline <= period):
                raise ValueError(
                    f"{path}:{line_number}: require period > 0 and "
                    "0 <= execution <= deadline <= period"
                )

            tasks.append(
                Task(name, phase, period, execution, deadline, len(tasks))
            )
            names.add(name)

    # An empty task set has no defined RM bound in the supplied formula.
    if not tasks:
        raise ValueError(f"{path}: task set must not be empty")

    return tasks


def hyperperiod(tasks):
    result = 1
    for task in tasks:
        result = result // math.gcd(result, task.period) * task.period
    return result


def utilization(tasks):
    # Exact rational arithmetic is used for all utilization decisions.
    return sum(
        (Fraction(task.execution, task.period) for task in tasks),
        Fraction(0, 1),
    )


def rm_response_time_test(tasks):
    """
    Always perform response-time analysis; never use the utilization bound
    as a replacement. This test is exact for synchronous constrained-deadline
    tasks and sufficient for tasks with nonzero offsets.
    """
    ordered = sorted(tasks, key=lambda task: (task.period, task.index))
    higher_priority = []
    all_pass = True

    for task in ordered:
        response = task.execution

        while True:
            if response > task.deadline:
                all_pass = False
                break

            next_response = task.execution
            for higher in higher_priority:
                interference_jobs = (
                    response + higher.period - 1
                ) // higher.period
                next_response += interference_jobs * higher.execution

                # Additional interference cannot reduce this value.
                if next_response > task.deadline:
                    break

            if next_response > task.deadline:
                all_pass = False
                break
            if next_response == response:
                break

            response = next_response

        # Even if an earlier task fails, analyze each remaining task too.
        higher_priority.append(task)

    return all_pass


def synchronous_busy_period(tasks):
    """
    Called only for U <= 1. Starting with the initial synchronous workload,
    iterate L = sum(ceil(L/P_i) * C_i) to its least fixed point.

    For integer periods and U <= 1, H is an upper bound for this monotone
    iteration, including the U == 1 case.
    """
    active = [task for task in tasks if task.execution > 0]
    length = sum(task.execution for task in active)

    while True:
        next_length = sum(
            ((length + task.period - 1) // task.period) * task.execution
            for task in active
        )
        if next_length == length:
            return length
        length = next_length


def edf_demand_test(tasks, total_utilization):
    """
    Exact for implicit deadlines irrespective of offsets.

    For constrained deadlines, use the synchronous processor-demand test.
    It is exact for zero offsets and sufficient otherwise.
    """
    if total_utilization > 1:
        return False

    if all(task.deadline == task.period for task in tasks):
        return True

    busy_period = synchronous_busy_period(tasks)
    if busy_period == 0:
        return True

    # Demand changes only at relative deadlines plus multiples of periods.
    # Merging those event streams avoids scanning every integer time.
    events = []
    for task in tasks:
        if task.execution > 0 and task.deadline <= busy_period:
            heapq.heappush(events, (task.deadline, task.index))

    demand = 0
    while events:
        time = events[0][0]

        # Include all demand arriving at the same deadline before checking.
        while events and events[0][0] == time:
            _, index = heapq.heappop(events)
            task = tasks[index]
            demand += task.execution

            next_deadline = time + task.period
            if next_deadline <= busy_period:
                heapq.heappush(events, (next_deadline, index))

        # Accumulated demand equals:
        # sum(max(0, floor((time-D_i)/P_i)+1) * C_i).
        if demand > time:
            return False

    return True


def ready_key(job, algorithm):
    task = job.task
    if algorithm == "rm":
        return (task.period, task.index, job.release, job.number)
    return (
        job.absolute_deadline,
        job.release,
        task.index,
        job.number,
    )


def write_trace_interval(trace, start, finish, task_name, misses):
    """
    No release, deadline, or completion occurs inside this interval.
    Only its first row can therefore contain deadline-miss annotations.
    """
    annotations = " ".join(
        f"DEADLINE_MISS({name})" for name in sorted(misses)
    )

    for time in range(start, finish):
        # An idle row keeps the task field blank, e.g. "11 ".
        line = f"{time} {task_name}"
        if time == start and annotations:
            line += " " + annotations
        trace.write(line + "\n")


def simulate(tasks, algorithm, h, end_time, trace: TextIO):
    """
    Simulate through end_time inclusively for deadline checks, but emit
    execution rows only for [0, H).

    Event-driven advancement keeps the hidden verification interval efficient.
    All execution rows in the visible interval are still printed individually.
    """
    releases = []
    for task in tasks:
        # Zero-execution jobs complete immediately and cannot miss deadlines.
        if task.execution > 0:
            heapq.heappush(
                releases, (task.phase, task.index, 0)
            )

    ready = []
    deadlines = []
    time = 0
    any_miss = False

    while True:
        misses = []

        # Previous execution has already been charged. Consequently a job
        # completing exactly now is not marked as late.
        while deadlines and deadlines[0][0] <= time:
            _, _, _, job = heapq.heappop(deadlines)
            if job.remaining > 0:
                any_miss = True
                misses.append(job.task.name)

        # Include deadline checks at the final boundary, but no execution there.
        if time == end_time:
            break

        # A witnessed miss settles the verdict. Once the visible trace is
        # complete there is no need to continue the hidden simulation.
        if any_miss and time >= h:
            break

        while releases and releases[0][0] <= time:
            release, index, number = heapq.heappop(releases)
            task = tasks[index]
            job = Job(
                task=task,
                number=number,
                release=release,
                absolute_deadline=release + task.deadline,
                remaining=task.execution,
            )

            heapq.heappush(ready, (ready_key(job, algorithm), job))
            heapq.heappush(
                deadlines,
                (job.absolute_deadline, index, number, job),
            )
            heapq.heappush(
                releases,
                (release + task.period, index, number + 1),
            )

        running = ready[0][1] if ready else None

        next_time = end_time
        if releases:
            next_time = min(next_time, releases[0][0])
        if deadlines:
            next_time = min(next_time, deadlines[0][0])
        if running is not None:
            next_time = min(next_time, time + running.remaining)

        # Make H an explicit event, permitting early termination after the
        # complete visible trace if an earlier miss was observed.
        if time < h:
            next_time = min(next_time, h)

        if next_time <= time:
            raise RuntimeError("internal error: simulation did not advance")

        if time < h:
            write_trace_interval(
                trace,
                time,
                next_time,
                running.task.name if running is not None else "",
                misses,
            )

        if running is not None:
            running.remaining -= next_time - time
            if running.remaining == 0:
                heapq.heappop(ready)
                # Its deadline event remains, and will see remaining == 0.

        time = next_time

    return any_miss


def solve(tasks, algorithm, output_path):
    h = hyperperiod(tasks)
    total_utilization = utilization(tasks)
    synchronous = all(task.phase == 0 for task in tasks)

    if algorithm == "rm":
        analysis_passes = rm_response_time_test(tasks)
    else:
        analysis_passes = edf_demand_test(tasks, total_utilization)

    # A failed sufficient test with offsets is not an impossibility proof.
    # U > 1 is impossible for any offsets; otherwise the tests are exact
    # for synchronous task sets under the stipulated task model.
    proven_unschedulable = (
        total_utilization > 1
        or (synchronous and not analysis_passes)
    )

    if analysis_passes or proven_unschedulable:
        verification_end = h
    else:
        # Use the supplied asynchronous verification bound, including deadline
        # checks at its endpoint. Only the first hyperperiod is printed.
        verification_end = max(task.phase for task in tasks) + 2 * h

    # Spool the trace to disk instead of retaining O(H) rows in memory.
    # The verdict must precede it, but might depend on hidden later execution.
    with tempfile.TemporaryFile(
        mode="w+", encoding="utf-8", newline="\n"
    ) as trace:
        observed_miss = simulate(
            tasks, algorithm, h, verification_end, trace
        )
        schedulable = not (proven_unschedulable or observed_miss)

        with open(output_path, "w", encoding="utf-8", newline="\n") as output:
            output.write(algorithm.upper() + "\n")
            output.write(
                "SCHEDULABLE\n" if schedulable else "NOT SCHEDULABLE\n"
            )
            output.write(f"U = {float(total_utilization):.3f}\n")

            if algorithm == "rm":
                n = len(tasks)
                bound = n * math.expm1(math.log(2.0) / n)
                # Always print the requested formula, even when constrained
                # deadlines make the utilization bound inapplicable.
                output.write(f"UB = {bound:.3f}\n")
            else:
                output.write("UB = 1.0\n")

            output.write(f"HYPERPERIOD = {h}\n\n")
            trace.seek(0)
            shutil.copyfileobj(trace, output)


def main():
    parser = argparse.ArgumentParser(
        prog="sched",
        description="Single-core RM/EDF real-time scheduling simulator",
        allow_abbrev=False,
    )
    parser.add_argument("-i", required=True, metavar="INPUT")
    parser.add_argument("-e", required=True, choices=("rm", "edf"))
    parser.add_argument("-o", required=True, metavar="OUTPUT")
    args = parser.parse_args()

    try:
        tasks = read_tasks(args.i)
        solve(tasks, args.e, args.o)
    except (OSError, UnicodeError, ValueError, RuntimeError) as error:
        print(f"sched: {error}", file=sys.stderr)
        return 1

    # An unschedulable task set is a valid simulation result, not a CLI error.
    return 0


if __name__ == "__main__":
    sys.exit(main())
```
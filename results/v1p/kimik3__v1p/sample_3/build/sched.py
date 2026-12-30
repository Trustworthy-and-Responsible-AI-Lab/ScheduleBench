#!/usr/bin/env python3
"""
sched -- simulator for Rate-Monotonic (RM) and Earliest-Deadline-First (EDF)
single-core, preemptive, discrete-time real-time scheduling.

Usage:
    ./sched -i <input file> -e <rm|edf> -o <output file>
    (flags may appear in any order)

Input file: one task per line:  name, phase, period, wcet, deadline

Resolved ambiguities in the spec (assumptions):
  * Time is slotted: each integer slot runs at most one task; a job released
    at time t may run in slot t; a job with absolute deadline d must finish
    in slots < d, so a miss is reported at slot d if work remains at the
    start of slot d (matches the spec's taskset.2 example: miss printed at
    slot 7 while the job still runs in that slot).
  * A job that misses its deadline is NOT dropped; it keeps executing.
  * RM tie (equal periods): task appearing earlier in the input file wins.
  * EDF tie (equal absolute deadlines): the job with the earlier release
    time wins, then input order. This matches the spec's EDF reference
    timeline exactly.
  * Multiple misses in one slot are printed on that slot's line, ordered by
    task name.
  * SCHEDULABLE verdict: exact simulation over [0, max(phase) + 2*H] -- the
    spec states the first possible deadline miss can occur as late as
    max(phi) + 2H. Additionally U > 1 is immediately NOT SCHEDULABLE
    (necessary for any scheduler). The printed timeline covers exactly one
    hyperperiod [0, H).
  * Output lines are whitespace-separated tokens
        <time> <task-name-or-empty> [DEADLINE_MISS(name) ...]
    The spec's own examples are inconsistent about exact spacing (e.g. a
    double space in one deadline-miss example vs. single spaces in the
    multiple-miss example), so token-based formatting is used.
"""

import sys
import math
from fractions import Fraction


class Task:
    __slots__ = ("idx", "name", "phase", "period", "cost", "deadline")

    def __init__(self, idx, name, phase, period, cost, deadline):
        self.idx = idx          # position in the input file (tie-breaker)
        self.name = name
        self.phase = phase      # phi_i: release time of the first job
        self.period = period    # p_i
        self.cost = cost        # c_i (WCET)
        self.deadline = deadline  # d_i (relative deadline)


def parse_args(argv):
    """Parse -i <file> -e <rm|edf> -o <file> given in any order."""
    opts = {}
    i = 1
    while i < len(argv):
        a = argv[i]
        if a in ("-i", "-e", "-o"):
            if i + 1 >= len(argv):
                sys.stderr.write("sched: flag %s requires a value\n" % a)
                sys.exit(2)
            opts[a] = argv[i + 1]
            i += 2
        else:
            sys.stderr.write("sched: unknown argument %s\n" % a)
            sys.exit(2)
    for f in ("-i", "-e", "-o"):
        if f not in opts:
            sys.stderr.write("sched: missing required flag %s\n" % f)
            sys.exit(2)
    return opts


def read_tasks(path):
    tasks = []
    with open(path, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split(",")]
            if len(parts) != 5:
                sys.stderr.write("sched: malformed task line: %r\n" % line)
                sys.exit(2)
            name = parts[0]
            phase, period, cost, deadline = (int(x) for x in parts[1:])
            tasks.append(Task(len(tasks), name, phase, period, cost, deadline))
    if not tasks:
        sys.stderr.write("sched: no tasks found in input file\n")
        sys.exit(2)
    return tasks


def lcm(a, b):
    return a // math.gcd(a, b) * b


def simulate(tasks, algo, hyperperiod, horizon):
    """
    Discrete-time preemptive simulation over slots [0, horizon].

    Returns (timeline, had_miss):
      timeline -- one entry per slot t in [0, hyperperiod):
                  (running_task_name_or_empty_string,
                   [names_of_tasks_missing_a_deadline_at_t])
      had_miss  -- True iff any deadline miss occurred anywhere in
                   [0, horizon] (used for the SCHEDULABLE verdict).
    """
    timeline = []
    had_miss = False
    active = []  # jobs: [task, release_time, abs_deadline, remaining_work]

    for t in range(horizon + 1):
        # 1) release jobs due at time t: job k of task i at phi_i + k*p_i
        for task in tasks:
            if t >= task.phase and (t - task.phase) % task.period == 0:
                active.append([task, t, t + task.deadline, task.cost])

        # 2) deadline misses at time t: unfinished jobs whose absolute
        #    deadline is t (reported in the same slot; job keeps running)
        misses = sorted(job[0].name for job in active
                        if job[2] == t and job[3] > 0)
        if misses:
            had_miss = True

        # 3) schedule the highest-priority ready job for one time unit
        running = ""
        if active:
            if algo == "rm":
                # fixed priority: shorter period = higher priority;
                # ties broken by input order; oldest job of a task first
                key = lambda j: (j[0].period, j[0].idx, j[1])
            else:
                # EDF: earliest absolute deadline; ties by earlier release,
                # then input order
                key = lambda j: (j[2], j[1], j[0].idx)
            job = min(active, key=key)
            job[3] -= 1
            running = job[0].name
            if job[3] == 0:
                active.remove(job)

        if t < hyperperiod:
            timeline.append((running, misses))

    return timeline, had_miss


def main(argv):
    opts = parse_args(argv)
    algo = opts["-e"].lower()
    if algo not in ("rm", "edf"):
        sys.stderr.write("sched: -e must be one of 'rm' or 'edf'\n")
        sys.exit(2)

    tasks = read_tasks(opts["-i"])
    n = len(tasks)

    # hyperperiod = LCM of all periods
    hyper = 1
    for t in tasks:
        hyper = lcm(hyper, t.period)

    # utilization: exact rational for the U <= 1 test, float for printing
    u_frac = sum((Fraction(t.cost, t.period) for t in tasks), Fraction(0))
    u = float(u_frac)

    # Verdict by exact simulation. The first possible deadline miss can
    # occur as late as max(phase) + 2*H (per the spec), so simulate that
    # far for the verdict while printing only one hyperperiod [0, H).
    # U > 1 is unschedulable for any scheduler.
    horizon = max(t.phase for t in tasks) + 2 * hyper
    timeline, had_miss = simulate(tasks, algo, hyper, horizon)
    schedulable = (u_frac <= 1) and (not had_miss)

    # ---- emit output (exact header format required by the spec) ----
    out = []
    out.append("RM" if algo == "rm" else "EDF")
    out.append("SCHEDULABLE" if schedulable else "NOT SCHEDULABLE")
    out.append("U = %.3f" % u)
    if algo == "rm":
        ub = n * (2.0 ** (1.0 / n) - 1.0)   # n*(2^(1/n) - 1)
        out.append("UB = %.3f" % ub)
    else:
        out.append("UB = 1.0")              # literal "1.0" for EDF
    out.append("HYPERPERIOD = %d" % hyper)
    out.append("")
    for t, (running, misses) in enumerate(timeline):
        parts = [str(t), running]  # running may be "" (idle slot)
        parts.extend("DEADLINE_MISS(%s)" % m for m in misses)
        out.append(" ".join(parts))

    with open(opts["-o"], "w") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main(sys.argv)

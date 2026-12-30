"""
Exact schedulability oracle: under the assignment's own definition of
schedulable ("all jobs of a task will meet their deadlines"), does the
taskset meet every deadline when scheduled by RM or EDF?

This is the ground truth the verdict line of a generated scheduler is
scored against. It decides by simulating the algorithm over a
feasibility interval, not by an analytic test, so it carries none of
the preconditions that U <= 1, the Liu-Layland bound or single-job RTA
need.

Model (the assignment's):
  - one processor, preemptive, independent periodic tasks,
    integer (phase, period, wcet, deadline), unit time slots;
  - RM: fixed priority by period; equal periods broken by input order;
  - EDF: earliest absolute deadline; ties go to the running job, then
    the earlier release, then input order;
  - a job misses at time t if its absolute deadline is t and it still
    has work at the start of slot t.

Scope: 0 <= phase, 1 <= wcet, deadline <= period (implicit or
constrained deadlines). D > P is rejected with OutOfScope: the
assignment's one-hyperperiod output cannot express it.

How far it simulates: releases repeat with period H once every task has
started (t >= max_phase). The oracle therefore compares the schedule
state (pending jobs, their remaining work and which one is running) at
max_phase + kH with the state one hyperperiod later. Equal states mean
the future repeats forever, so the taskset is proven feasible; a missed
deadline before that proves it infeasible. No interval theorem is
assumed; the tests cross-check the result against the literature's
bound that any first miss lies in [0, max_phase + 2H] (Leung & Whitehead
1982; Leung & Merrill 1980). For synchronous sets with D <= P the state
already repeats at t = H.

The simulation is event-driven: between consecutive releases,
completions and deadlines no priority can change, so it jumps from
event to event. It is independent of reference_sched.py on purpose;
the tests cross-check the two.

    schedulebench oracle taskset.txt              # both algorithms
    schedulebench oracle taskset.txt --algo edf
"""

import argparse
import json
import sys
from math import gcd

ALGOS = ("rm", "edf")


class OutOfScope(ValueError):
    pass


def parse_taskset(text):
    """Assignment input format: `name, phase, period, wcet, deadline` per line."""
    tasks = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        name, phase, period, wcet, deadline = [p.strip() for p in line.split(",")]
        tasks.append({"name": name, "phase": int(phase), "period": int(period),
                      "wcet": int(wcet), "deadline": int(deadline)})
    return tasks


def hyperperiod(tasks):
    h = 1
    for t in tasks:
        h = h * t["period"] // gcd(h, t["period"])
    return h


def check_scope(tasks):
    if not tasks:
        raise OutOfScope("empty taskset")
    for t in tasks:
        if t["period"] < 1 or t["wcet"] < 1 or t["deadline"] < 1 or t["phase"] < 0:
            raise OutOfScope(f"{t['name']}: parameters must be positive "
                             f"(phase >= 0)")
        if t["deadline"] > t["period"]:
            raise OutOfScope(f"{t['name']}: deadline {t['deadline']} > period "
                             f"{t['period']} (arbitrary deadlines are out of scope)")


# How RM orders jobs of equal period. The assignment's text (v1) leaves
# this open ("recall the policies for when tasks have same periods"); the
# oracle's default, "input", breaks ties by input order. The others are the
# rules generated programs were seen to use; rm_tie_ambiguous() asks
# whether the choice changes the verdict.
RM_TIES = {
    "input": lambda j, run: (j["index"],),
    "reverse": lambda j, run: (-j["index"],),
    "deadline": lambda j, run: (j["rel_deadline"], j["index"]),
    "release": lambda j, run: (j["release"], j["index"]),
    "release_reverse": lambda j, run: (j["release"], -j["index"]),
    "name": lambda j, run: (j["name"], j["index"]),
    "running": lambda j, run: (0 if j["id"] == run else 1, j["index"]),
}


def _priority(algo, job, running_id, rm_tie="input"):
    if algo == "rm":
        return (job["period"],) + RM_TIES[rm_tie](job, running_id)
    return (job["abs_deadline"], 0 if job["id"] == running_id else 1,
            job["release"], job["index"])


MAX_HYPERPERIODS = 1000   # safety cap; real tasksets certify within a few


def _state(active, t, running_id, track_running):
    """Schedule state relative to time t. The running job matters only to
    a tie-break that prefers it, so it is part of the state only then."""
    return sorted((j["index"], j["release"] - t, j["remaining"],
                   track_running and j["id"] == running_id) for j in active)


def schedulable(tasks, algo, rm_tie="input"):
    """Decide feasibility of `tasks` under `algo`. Returns a dict:

        feasible    True iff no deadline is ever missed
        first_miss  time of the first miss, or None
        missed      names of the tasks missing at first_miss (input order)
        horizon     time up to which the schedule was simulated (the
                    first miss, or the instant periodicity was proven)
        synchronous True iff every phase is 0
    """
    if algo not in ALGOS:
        raise ValueError(f"algo must be one of {ALGOS}")
    if rm_tie not in RM_TIES:
        raise ValueError(f"rm_tie must be one of {sorted(RM_TIES)}")
    check_scope(tasks)
    track_running = algo == "edf" or rm_tie == "running"

    H = hyperperiod(tasks)
    base = max(t["phase"] for t in tasks)
    synchronous = base == 0
    limit = base + MAX_HYPERPERIODS * H
    next_check = base           # state compared at base, base + H, ...
    prev_state = None

    next_release = [t["phase"] for t in tasks]
    active = []
    next_id, running_id, t = 0, None, 0

    while True:
        for i, task in enumerate(tasks):
            if next_release[i] == t:
                active.append({"id": next_id, "index": i, "name": task["name"],
                               "period": task["period"], "release": t,
                               "rel_deadline": task["deadline"],
                               "abs_deadline": t + task["deadline"],
                               "remaining": task["wcet"]})
                next_id += 1
                next_release[i] += task["period"]

        # a deadline is always an event, so none is skipped
        missed = [j for j in active if j["abs_deadline"] == t]
        if missed:
            names = [j["name"] for j in sorted(missed, key=lambda j: j["index"])]
            return {"feasible": False, "first_miss": t, "missed": names,
                    "horizon": t, "synchronous": synchronous}

        if t == next_check:
            state = _state(active, t, running_id, track_running)
            if state == prev_state:
                return {"feasible": True, "first_miss": None, "missed": [],
                        "horizon": t, "synchronous": synchronous}
            prev_state = state
            next_check += H
            if next_check > limit:
                raise RuntimeError(f"no periodic state within "
                                   f"{MAX_HYPERPERIODS} hyperperiods")

        if not active:
            running_id = None
            t = min(min(next_release), next_check)
            continue

        job = min(active, key=lambda j: _priority(algo, j, running_id, rm_tie))
        next_event = min(min(next_release),
                         t + job["remaining"],
                         min(j["abs_deadline"] for j in active),
                         next_check)
        job["remaining"] -= next_event - t
        running_id = job["id"]
        if job["remaining"] == 0:
            active.remove(job)
            running_id = None
        t = next_event


def rm_tie_ambiguous(tasks):
    """True if the RM verdict depends on how equal-period jobs are ordered
    (over the rules in RM_TIES). Under a spec that does not fix the rule,
    such a taskset has no single correct RM verdict."""
    periods = [t["period"] for t in tasks]
    if len(periods) == len(set(periods)):
        return False
    return len({schedulable(tasks, "rm", tie)["feasible"] for tie in RM_TIES}) > 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("taskset")
    ap.add_argument("--algo", choices=ALGOS + ("both",), default="both")
    args = ap.parse_args()
    with open(args.taskset) as f:
        tasks = parse_taskset(f.read())
    algos = ALGOS if args.algo == "both" else (args.algo,)
    try:
        out = {a: schedulable(tasks, a) for a in algos}
    except OutOfScope as e:
        out = {"out_of_scope": str(e)}
    json.dump(out, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Real-time scheduling simulator (RM / EDF), single core.

Usage: ./sched -i input.txt -e rm|edf -o output.txt   (flags in any order)

Assumptions / judgment calls (ambiguities in the spec):
  * Task parameters are integers.
  * RM priority: shorter period = higher priority. Ties are broken by input
    order (earlier line = higher priority).
  * EDF priority: earlier absolute deadline first. Ties are broken in this
    order:
      1. the currently running job (avoids needless preemption),
      2. the earlier release time,
      3. input order.
    This reproduces the public EDF example.
  * RM schedulability: SCHEDULABLE if U < UB. Otherwise, response-time
    analysis is run (hp(i) = tasks with higher RM priority). The task set is
    schedulable if every R_i <= d_i.
  * EDF schedulability: U <= 1.
  * A deadline miss is detected at the start of time unit t, when a job with
    absolute deadline <= t still has remaining work. The miss is reported on
    line t. The missed job is dropped.
  * As in the public taskset.2 RM example (which ends at the line of the
    first miss), the simulation STOPS after printing the first line that
    contains deadline miss(es).
  * Miss line formatting follows the public example exactly:
    "7 T3  DEADLINE_MISS(T3) ". Multiple misses are space separated and
    ordered by task name.
"""
import sys
import math
from functools import reduce


def parse_args(argv):
    args = {}
    i = 1
    while i < len(argv):
        a = argv[i]
        if a in ("-i", "-e", "-o") and i + 1 < len(argv):
            args[a] = argv[i + 1]
            i += 2
        else:
            i += 1
    if "-i" not in args or "-e" not in args or "-o" not in args:
        sys.stderr.write("usage: sched -i <input> -e <rm|edf> -o <output>\n")
        sys.exit(1)
    return args["-i"], args["-e"].strip().lower(), args["-o"]


def to_int(s):
    s = s.strip()
    try:
        return int(s)
    except ValueError:
        return int(round(float(s)))


def read_tasks(path):
    tasks = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 5:
                continue
            name = parts[0]
            phase, period, wcet, dl = (to_int(x) for x in parts[1:5])
            tasks.append({"idx": len(tasks), "name": name, "phase": phase,
                          "period": period, "wcet": wcet, "deadline": dl})
    return tasks


def lcm(a, b):
    return a * b // math.gcd(a, b)


def rta_schedulable(tasks):
    order = sorted(tasks, key=lambda t: (t["period"], t["idx"]))
    for i, ti in enumerate(order):
        hp = order[:i]
        r = ti["wcet"] + sum(t["wcet"] for t in hp)
        while True:
            nr = ti["wcet"] + sum(math.ceil(r / t["period"]) * t["wcet"]
                                  for t in hp)
            if nr > ti["deadline"]:
                return False
            if nr == r:
                break
            r = nr
        if r > ti["deadline"]:
            return False
    return True


def main():
    inp, alg, outp = parse_args(sys.argv)
    if alg not in ("rm", "edf"):
        sys.stderr.write("algorithm must be rm or edf\n")
        sys.exit(1)
    tasks = read_tasks(inp)
    n = len(tasks)
    U = sum(t["wcet"] / t["period"] for t in tasks)
    hyper = reduce(lcm, [t["period"] for t in tasks], 1) if tasks else 0

    out = []
    if alg == "rm":
        ub = n * (2 ** (1.0 / n) - 1) if n > 0 else 1.0
        sched = (U < ub) or rta_schedulable(tasks)
        out.append("RM")
        out.append("SCHEDULABLE" if sched else "NOT SCHEDULABLE")
        out.append("U = %.3f" % U)
        out.append("UB = %.3f" % ub)
    else:
        sched = U <= 1.0 + 1e-12
        out.append("EDF")
        out.append("SCHEDULABLE" if sched else "NOT SCHEDULABLE")
        out.append("U = %.3f" % U)
        out.append("UB = 1.0")
    out.append("HYPERPERIOD = %d " % hyper)
    out.append("")

    # Each job is [task, release, abs_deadline, remaining].
    jobs = []
    running = None
    for t in range(hyper):
        # 1. Detect deadline misses.
        missed = [j for j in jobs if j[2] <= t and j[3] > 0]
        if missed:
            jobs = [j for j in jobs if not (j[2] <= t and j[3] > 0)]
            if running is not None and running in missed:
                running = None
        # 2. Release new jobs.
        for tk in tasks:
            if t >= tk["phase"] and (t - tk["phase"]) % tk["period"] == 0:
                jobs.append([tk, t, t + tk["deadline"], tk["wcet"]])
        # 3. Pick a job.
        ready = [j for j in jobs if j[3] > 0]
        chosen = None
        if ready:
            if alg == "rm":
                chosen = min(ready, key=lambda j: (j[0]["period"],
                                                   j[0]["idx"], j[1]))
            else:
                chosen = min(ready, key=lambda j: (j[2],
                                                   0 if j is running else 1,
                                                   j[1], j[0]["idx"]))
        name = ""
        if chosen is not None:
            chosen[3] -= 1
            name = chosen[0]["name"]
            if chosen[3] == 0:
                jobs.remove(chosen)
                running = None
            else:
                running = chosen
        else:
            running = None
        line = "%d %s " % (t, name)
        if missed:
            names = sorted(j[0]["name"] for j in missed)
            line += " " + " ".join("DEADLINE_MISS(%s)" % s for s in names) + " "
        out.append(line)
        if missed:
            break  # stop at first deadline miss (see assumptions)

    with open(outp, "w") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()

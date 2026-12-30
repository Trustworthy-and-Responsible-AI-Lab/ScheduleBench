The solution is a Python 3 simulator. The Makefile turns it into an executable named `sched`.

**Assumptions** (these are also documented in the code):

1. **Schedulability decision.** It is based on simulation, not on the bound UB.
   - In example 1, RM gives U = 0.833, which is above UB = 0.780, yet the expected answer is `SCHEDULABLE`. So the bound test alone cannot be what decides it.
   - The task set is reported `SCHEDULABLE` only if no job misses its deadline.
   - The check runs over `max_phase + 2·H`, so jobs whose deadlines fall after the first hyperperiod are also checked. Only `[0, H)` is printed.
2. **Stopping on a deadline miss.** Printing stops after the first time unit that contains a deadline miss. This matches the `taskset.2` example, which ends at time 7. Every job that misses in that same unit is listed on that line.
3. **Tie-breaking.** I inferred the following from the expected EDF output at t = 4, 18 and 20:
   - **RM:** order by period, then prefer the currently running job, then the earliest release, then input order.
   - **EDF:** order by absolute deadline, then prefer the currently running job, then the earliest release, then input order.
4. **Output format.** Spacing copies the concrete examples exactly:
   - Each line is `"<t> <task> "`.
   - Each deadline miss adds `" DEADLINE_MISS(X)"`, followed by one trailing space.
   - This reproduces the line `7 T3  DEADLINE_MISS(T3) `.
   - The header line `HYPERPERIOD = <H> ` also has a trailing space.

Makefile
```makefile
# Builds an executable named `sched` from the Python source.
all: sched

sched: sched.py
	cp sched.py sched
	chmod +x sched

clean:
	rm -f sched

.PHONY: all clean
```

sched.py
```python
#!/usr/bin/env python3
"""
Real-time scheduling simulator (RM / EDF), single core.

Usage: ./sched -i input.txt -e rm|edf -o output.txt   (flags in any order)

Assumptions / judgment calls:
 * Schedulability is decided by simulation (exact for the simulated window):
   the example RM taskset.1 has U=0.833 > UB=0.780 yet is SCHEDULABLE, so the
   UB test alone is not what decides it. We simulate max_phase + 2*H units to
   also catch misses of jobs whose deadlines lie beyond the first hyperperiod;
   only [0, H) is printed.
 * Printing stops after the first time unit that contains a deadline miss
   (matches the taskset.2 example output, which ends at time 7). All jobs that
   miss in that same unit are listed on that line, ordered by task name.
 * A miss is detected at time t when a job's absolute deadline == t and it
   still has remaining execution. Release happens before miss detection,
   which happens before the scheduling decision at each unit.
 * Tie breaking (inferred from the EDF example at t=4, 18, 20):
     RM : (period, prefer running job, earlier release, input order)
     EDF: (abs deadline, prefer running job, earlier release, input order)
 * Line format copies the examples exactly: "<t> <task> " followed by
   " DEADLINE_MISS(X)" per miss and one trailing space if any miss occurred,
   giving e.g. "7 T3  DEADLINE_MISS(T3) ".
"""
import sys
from math import gcd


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
    alg = args["-e"].strip().lower()
    if alg not in ("rm", "edf"):
        sys.stderr.write("algorithm must be rm or edf\n")
        sys.exit(1)
    return args["-i"], alg, args["-o"]


def num(s):
    s = s.strip()
    try:
        return int(s)
    except ValueError:
        f = float(s)
        return int(f) if f == int(f) else f


def parse_tasks(path):
    tasks = []
    with open(path) as f:
        for line in f:
            line = line.strip().strip("<>").strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 5:
                continue
            name = parts[0]
            phase, period, wcet, dl = (num(x) for x in parts[1:5])
            tasks.append({"name": name, "phase": phase, "period": period,
                          "wcet": wcet, "dl": dl, "idx": len(tasks)})
    return tasks


def lcm(a, b):
    return a * b // gcd(a, b)


def simulate(tasks, alg, length):
    """Returns list of (time, running_name_or_empty, [missed names]) and
    stops after the first unit with a miss."""
    jobs = []  # each: dict(task, release, deadline, rem)
    running = None
    out = []
    for t in range(length):
        # releases
        for tk in tasks:
            if t >= tk["phase"] and (t - tk["phase"]) % tk["period"] == 0:
                jobs.append({"task": tk, "release": t,
                             "deadline": t + tk["dl"], "rem": tk["wcet"]})
        # deadline misses
        misses = sorted(j["task"]["name"] for j in jobs
                        if j["deadline"] == t and j["rem"] > 0)
        # schedule
        ready = [j for j in jobs if j["rem"] > 0]
        chosen = None
        if ready:
            if alg == "rm":
                key = lambda j: (j["task"]["period"], 0 if j is running else 1,
                                 j["release"], j["task"]["idx"])
            else:
                key = lambda j: (j["deadline"], 0 if j is running else 1,
                                 j["release"], j["task"]["idx"])
            chosen = min(ready, key=key)
            chosen["rem"] -= 1
        running = chosen if (chosen is not None and chosen["rem"] > 0) else None
        jobs = [j for j in jobs if j["rem"] > 0]
        out.append((t, chosen["task"]["name"] if chosen else "", misses))
        if misses:
            break
    return out


def main():
    inp, alg, outp = parse_args(sys.argv)
    tasks = parse_tasks(inp)
    if not tasks:
        with open(outp, "w") as f:
            f.write("%s\nSCHEDULABLE\nU = 0.000\nUB = %s\nHYPERPERIOD = 0 \n\n"
                    % (alg.upper(), "0.000" if alg == "rm" else "1.0"))
        return

    n = len(tasks)
    U = sum(tk["wcet"] / tk["period"] for tk in tasks)
    H = 1
    for tk in tasks:
        H = lcm(H, int(tk["period"]))
    max_phase = max(tk["phase"] for tk in tasks)

    # extended run for schedulability decision
    ext_len = int(max_phase + 2 * H)
    ext = simulate(tasks, alg, max(ext_len, H))
    schedulable = not any(m for (_, _, m) in ext)
    if U > 1.0 + 1e-12:
        schedulable = False

    trace = [e for e in ext if e[0] < H]

    lines = []
    lines.append(alg.upper())
    lines.append("SCHEDULABLE" if schedulable else "NOT SCHEDULABLE")
    lines.append("U = %.3f" % U)
    if alg == "rm":
        lines.append("UB = %.3f" % (n * (2 ** (1.0 / n) - 1)))
    else:
        lines.append("UB = 1.0")
    lines.append("HYPERPERIOD = %d " % H)
    lines.append("")
    for (t, name, misses) in trace:
        s = "%d %s " % (t, name)
        if misses:
            s += "".join(" DEADLINE_MISS(%s)" % m for m in misses) + " "
        lines.append(s)

    with open(outp, "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
```
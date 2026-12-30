The program is a Python 3 script. The Makefile copies it to an executable named `sched` with a `python3` shebang.

**Decisions on unclear points** (each is also noted in a comment in the code):
- **Simulation stops after a deadline miss.** The public `taskset.2` output ends at the cycle where the first miss occurs, so the simulation ends after that line.
- **SCHEDULABLE / NOT SCHEDULABLE comes from the simulation.** The verdict is SCHEDULABLE only if no deadline is missed during one hyperperiod (and U ≤ 1). Utilization tests alone are not exact for RM, or when deadlines differ from periods.
- **When misses are detected.** At the start of each time unit `t`, any unfinished job whose absolute deadline is ≤ `t` is a miss and is reported on line `t`. This matches `7 T3  DEADLINE_MISS(T3)` in the example.
- **A late job is not dropped.** It may still execute in the cycle where its miss is reported.
- **Deadline equal to the hyperperiod.** A miss of exactly this kind is reported on an extra line `H` with no task name. This line is printed only when such a miss happens.
- **RM tie-break.** Equal periods are broken by input order.
- **EDF tie-break.** Equal deadlines go to the job released earlier, then input order. This reproduces the public EDF output (time 4 picks T3, time 18 picks T3, time 19 picks T2).
- **Spacing.** Trailing spaces copy the samples: `"HYPERPERIOD = 24 "`, `"0 T1 "`, `"7 T3  DEADLINE_MISS(T3) "`.

Makefile
```makefile
# Builds an executable named `sched` (a python3 script with a shebang).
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
Real-time scheduling simulator: RM and EDF on a single core.

Usage: ./sched -i input.txt -e rm|edf -o output.txt   (flags in any order)

Assumptions (judgment calls on ambiguities):
  * Times are integers (values like "4.0" are accepted and truncated to int).
  * Deadline misses are detected at the START of time unit t: any unfinished
    job whose absolute deadline <= t has missed and is reported on line t.
    The late job is not dropped (it may still execute in that cycle), which
    matches the public example "7 T3  DEADLINE_MISS(T3)".
  * As in the public taskset.2 example, the simulation stops right after the
    first time unit in which a deadline miss is reported.
  * A miss whose deadline equals the hyperperiod is reported on an extra line
    "H" (no task name). This line is printed only when such a miss happens.
  * SCHEDULABLE iff U <= 1 and no deadline miss occurs during the simulated
    hyperperiod (utilization tests alone are not exact for RM or for
    deadlines != periods).
  * RM: priority by period (shorter = higher); ties broken by input order.
  * EDF: priority by absolute deadline; ties broken by earlier release time,
    then input order (this reproduces the public EDF example output).
  * Multiple misses on one line are ordered by task name (natural order, so
    T2 < T10).
"""
import sys
import re
from math import gcd


def natural_key(s):
    return [int(p) if p.isdigit() else p for p in re.split(r'(\d+)', s)]


def parse_args(argv):
    args = {}
    i = 1
    while i < len(argv):
        a = argv[i]
        if a in ('-i', '-e', '-o') and i + 1 < len(argv):
            args[a] = argv[i + 1]
            i += 2
        else:
            i += 1
    if '-i' not in args or '-e' not in args or '-o' not in args:
        sys.stderr.write("usage: sched -i <input> -e <rm|edf> -o <output>\n")
        sys.exit(1)
    alg = args['-e'].strip().lower()
    if alg not in ('rm', 'edf'):
        sys.stderr.write("algorithm must be rm or edf\n")
        sys.exit(1)
    return args['-i'], alg, args['-o']


def to_int(x):
    x = x.strip()
    try:
        return int(x)
    except ValueError:
        return int(float(x))


def read_tasks(path):
    tasks = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = [p.strip() for p in line.split(',')]
            if len(parts) < 5:
                continue
            name = parts[0]
            phase, period, wcet, dl = (to_int(p) for p in parts[1:5])
            tasks.append({'name': name, 'phase': phase, 'period': period,
                          'wcet': wcet, 'deadline': dl, 'idx': len(tasks)})
    return tasks


def lcm(a, b):
    return a // gcd(a, b) * b


def main():
    inp, alg, outp = parse_args(sys.argv)
    tasks = read_tasks(inp)

    U = sum(t['wcet'] / t['period'] for t in tasks) if tasks else 0.0
    n = len(tasks)
    if alg == 'rm':
        UB = n * (2 ** (1.0 / n) - 1) if n > 0 else 1.0
        ub_str = "%.3f" % UB
    else:
        ub_str = "1.0"

    H = 1
    for t in tasks:
        H = lcm(H, t['period'])
    if not tasks:
        H = 0

    jobs = []          # active jobs: dict(task, release, abs_dl, rem, reported)
    lines = []
    miss_any = False

    def priority(j):
        t = j['task']
        if alg == 'rm':
            return (t['period'], t['idx'], j['release'])
        return (j['abs_dl'], j['release'], t['idx'])

    def detect_misses(now):
        missed = []
        for j in jobs:
            if j['rem'] > 0 and j['abs_dl'] <= now and not j['reported']:
                j['reported'] = True
                missed.append(j['task']['name'])
        missed.sort(key=natural_key)
        return missed

    def fmt_line(now, name, missed):
        s = "%d %s " % (now, name)
        for m in missed:
            s += " DEADLINE_MISS(%s)" % m
        if missed:
            s += " "
        return s

    for now in range(H):
        missed = detect_misses(now)

        # releases
        for t in tasks:
            if now >= t['phase'] and (now - t['phase']) % t['period'] == 0:
                if t['wcet'] > 0:
                    jobs.append({'task': t, 'release': now,
                                 'abs_dl': now + t['deadline'],
                                 'rem': t['wcet'], 'reported': False})

        ready = [j for j in jobs if j['rem'] > 0]
        name = ""
        if ready:
            j = min(ready, key=priority)
            j['rem'] -= 1
            name = j['task']['name']
            if j['rem'] == 0:
                jobs.remove(j)

        lines.append(fmt_line(now, name, missed))
        if missed:
            miss_any = True
            break

    if not miss_any and H > 0:
        missed = detect_misses(H)
        if missed:
            miss_any = True
            lines.append(fmt_line(H, "", missed))

    schedulable = (not miss_any) and U <= 1.0 + 1e-12

    out = []
    out.append("RM" if alg == 'rm' else "EDF")
    out.append("SCHEDULABLE" if schedulable else "NOT SCHEDULABLE")
    out.append("U = %.3f" % U)
    out.append("UB = %s" % ub_str)
    out.append("HYPERPERIOD = %d " % H)
    out.append("")
    out.extend(lines)

    with open(outp, 'w') as f:
        f.write("\n".join(out) + "\n")


if __name__ == '__main__':
    main()
```
The schedulers are written in Python. The Makefile copies `sched.py` to an executable named `sched`, so `make` produces `./sched` as required. Wherever the spec is ambiguous, I made a choice and noted it in a comment at the top of `sched.py`.

sched.py
```python
#!/usr/bin/env python3
"""
Real-time scheduler simulator: RM and EDF on a single core.

Usage: ./sched -i input.txt -e rm|edf -o output.txt   (flags in any order)

Assumptions (judgment calls on ambiguities):
  * Time is discrete; slot t covers [t, t+1). The simulation runs over one
    hyperperiod, i.e. slots 0 .. H-1, where H = LCM of all periods.
  * Job k of task i is released at phi_i + k*p_i. Its absolute deadline is
    release + d_i.
  * A deadline miss is reported in slot t when a job with absolute deadline t
    still has remaining work at time t. This matches taskset.2 (T3 misses at 7).
  * Late jobs are NOT dropped. They keep executing and are reported only once.
  * The simulation continues after a miss for the whole hyperperiod.
  * RM priority order: shorter period, then earlier release, then file order.
  * EDF priority order: earlier absolute deadline, then earlier release, then
    file order. This reproduces the EDF example, e.g. T3 runs at slot 4.
  * RM SCHEDULABLE/NOT SCHEDULABLE comes from response-time analysis. The
    test is R_i <= d_i, with hp(i) = tasks earlier in RM order. U > 1 always
    means NOT SCHEDULABLE.
  * EDF is SCHEDULABLE iff U <= 1, as the spec states.
  * Multiple misses in one slot are sorted by task name (plain string sort).
  * Line formats follow the published examples exactly:
    "t NAME ", an idle slot is "t ", and misses are appended as
    " DEADLINE_MISS(X) DEADLINE_MISS(Y) ".
"""
import sys
import math
from fractions import Fraction


def parse_num(s):
    s = s.strip()
    try:
        return int(s)
    except ValueError:
        f = float(s)
        if f.is_integer():
            return int(f)
        return f


def read_tasks(path):
    tasks = []
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            # tolerate optional angle brackets
            line = line.strip('<>').strip()
            parts = [x.strip() for x in line.split(',')]
            parts = [x for x in parts if x != '']
            if len(parts) < 4:
                continue
            name = parts[0]
            phase = parse_num(parts[1])
            period = parse_num(parts[2])
            wcet = parse_num(parts[3])
            deadline = parse_num(parts[4]) if len(parts) > 4 else period
            tasks.append({'name': name, 'phase': phase, 'period': period,
                          'wcet': wcet, 'deadline': deadline,
                          'idx': len(tasks)})
    return tasks


def lcm(a, b):
    return a * b // math.gcd(a, b)


def rta_schedulable(tasks_rm_order):
    for i, t in enumerate(tasks_rm_order):
        hp = tasks_rm_order[:i]
        c = t['wcet']
        d = t['deadline']
        r = c + sum(h['wcet'] for h in hp)
        while True:
            if r > d:
                return False
            nr = c + sum(math.ceil(Fraction(r) / Fraction(h['period'])) * h['wcet']
                         for h in hp)
            if nr == r:
                break
            r = nr
        if r > d:
            return False
    return True


def simulate(tasks, algo, H):
    jobs = []  # each: [task, release, abs_deadline, remaining, missed]
    lines = []
    for t in range(H):
        # releases
        for task in tasks:
            ph, p = task['phase'], task['period']
            if t >= ph and (t - ph) % p == 0:
                jobs.append([task, t, t + task['deadline'], task['wcet'], False])
        # deadline misses at this instant
        misses = []
        for j in jobs:
            if j[3] > 0 and not j[4] and j[2] <= t:
                j[4] = True
                misses.append(j[0]['name'])
        misses.sort()
        # pick job
        ready = [j for j in jobs if j[3] > 0]
        name = ''
        if ready:
            if algo == 'rm':
                key = lambda j: (j[0]['period'], j[1], j[0]['idx'])
            else:
                key = lambda j: (j[2], j[1], j[0]['idx'])
            sel = min(ready, key=key)
            sel[3] -= 1
            name = sel[0]['name']
        jobs = [j for j in jobs if j[3] > 0]
        line = "%d " % t
        if name:
            line += name + " "
        if misses:
            line += " " + " ".join("DEADLINE_MISS(%s)" % m for m in misses) + " "
        lines.append(line)
    return lines


def main():
    args = sys.argv[1:]
    inp = out = algo = None
    i = 0
    while i < len(args):
        a = args[i]
        if a in ('-i', '-e', '-o') and i + 1 < len(args):
            v = args[i + 1]
            if a == '-i':
                inp = v
            elif a == '-e':
                algo = v.strip().lower()
            else:
                out = v
            i += 2
        else:
            i += 1
    if inp is None or algo not in ('rm', 'edf'):
        sys.stderr.write("usage: sched -i input -e rm|edf -o output\n")
        sys.exit(1)

    tasks = read_tasks(inp)
    n = len(tasks)
    U = sum(Fraction(t['wcet']) / Fraction(t['period']) for t in tasks) if n else Fraction(0)
    Uf = float(U)

    H = 1
    for t in tasks:
        H = lcm(H, int(t['period']))

    if algo == 'rm':
        order = sorted(tasks, key=lambda t: (t['period'], t['idx']))
        ub = n * (2 ** (1.0 / n) - 1) if n else 1.0
        sched = (U <= 1) and rta_schedulable(order)
        header = ["RM",
                  "SCHEDULABLE" if sched else "NOT SCHEDULABLE",
                  "U = %.3f" % Uf,
                  "UB = %.3f" % ub]
    else:
        sched = U <= 1
        header = ["EDF",
                  "SCHEDULABLE" if sched else "NOT SCHEDULABLE",
                  "U = %.3f" % Uf,
                  "UB = 1.0"]
    header.append("HYPERPERIOD = %d " % H)
    header.append("")

    body = simulate(tasks, algo, H) if n else []
    text = "\n".join(header + body) + "\n"
    if out:
        with open(out, 'w') as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)


if __name__ == '__main__':
    main()
```

Makefile
```makefile
all: sched

sched: sched.py
	cp sched.py sched
	chmod +x sched

clean:
	rm -f sched

.PHONY: all clean
```
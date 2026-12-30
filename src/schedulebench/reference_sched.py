"""
Reference scheduler - verified implementation used to generate expected
outputs for new tasksets. Reproduces all four original reference files
byte-for-byte (RM/EDF taskset.1, RM taskset.2 deadline-miss case), and
the official boundary-miss convention (RM/EDF taskset.4): a miss that
occurs at exactly t=H is printed on an extra trailing line at t=H.
"""

from math import gcd, ceil


def lcm(a, b):
    return a * b // gcd(a, b)


def hyperperiod(tasks):
    h = 1
    for t in tasks:
        h = lcm(h, t["period"])
    return h


def utilization(tasks):
    return sum(t["wcet"] / t["period"] for t in tasks)


def rm_bound(n):
    return n * (2 ** (1.0 / n) - 1)


def rm_schedulable(tasks):
    """Response-time analysis under rate-monotonic priority order.

    The response time is compared against ti["deadline"], not against
    ti["period"]: the two agree only when deadlines are implicit.

    Priority order is by PERIOD (rate-monotonic), as the assignment
    specifies. For D < P, deadline-monotonic order is the optimal
    fixed-priority assignment and rate-monotonic is not, so this can
    report NOT SCHEDULABLE for a taskset that a DM scheduler would meet.
    """
    # Equal periods are broken by input order, never by the name string
    # ("T10" < "T2"), as in simulate() below.
    # Tasks carry "index" when parsed by parse_tasks_text(); fall back to
    # list position for callers that build task dicts themselves.
    ordered = [t for _, t in sorted(
        enumerate(tasks),
        key=lambda kv: (kv[1]["period"], kv[1].get("index", kv[0])))]
    for idx, ti in enumerate(ordered):
        higher = ordered[:idx]
        R = ti["wcet"]
        while True:
            interference = sum(ceil(R / tj["period"]) * tj["wcet"] for tj in higher)
            new_R = ti["wcet"] + interference
            if new_R == R:
                break
            R = new_R
            if R > ti["deadline"]:
                break
        if R > ti["deadline"]:
            return False
    return True


def demand_bound(tasks, t):
    """Processor demand in [0, t]: the total execution of every job that
    is both released at or after 0 and has its absolute deadline at or
    before t, under a synchronous arrival sequence (all phases treated
    as 0, which is the worst case for EDF).

        dbf(t) = sum_i max(0, floor((t - D_i) / P_i) + 1) * C_i
    """
    total = 0
    for task in tasks:
        d, per, c = task["deadline"], task["period"], task["wcet"]
        if t >= d:
            total += ((t - d) // per + 1) * c
    return total


def pda_horizon(tasks):
    """How far the demand test has to be checked.

    The synchronous busy period L (least fixed point of
    L = sum_i ceil(L / P_i) * C_i) is a valid bound for D <= P. It
    diverges when U = 1, so it is capped at the hyperperiod, beyond
    which the arrival pattern repeats and nothing new can be learned.
    """
    H = hyperperiod(tasks)
    L = sum(t["wcet"] for t in tasks)
    while True:
        new_L = sum(ceil(L / t["period"]) * t["wcet"] for t in tasks)
        if new_L == L or new_L > H:
            break
        L = new_L
    return min(max(L, max(t["deadline"] for t in tasks)), H)


def edf_schedulable(tasks):
    """EDF feasibility.

    WHY U <= 1 IS NOT ENOUGH HERE. "EDF is schedulable iff U <= 1" is a
    theorem about IMPLICIT deadlines (D_i = P_i). With a CONSTRAINED
    deadline (D_i < P_i) a task must finish well before its next
    release, so the same utilization buys less slack and U <= 1 is only
    NECESSARY, not sufficient. Applying it anyway declares infeasible
    tasksets SCHEDULABLE.

    So:
      * every D_i >= P_i  ->  U <= 1 is exact, use it (phases do not
        matter: for implicit deadlines EDF is optimal regardless of
        offsets).
      * any D_i < P_i     ->  processor demand analysis: U <= 1 is
        still necessary, and additionally dbf(t) <= t must hold at
        every absolute-deadline instant up to the busy-period bound.

    Caveat, deliberately conservative: demand_bound() assumes a
    synchronous arrival sequence. For a taskset that has BOTH non-zero
    phases AND constrained deadlines, that is the worst case, so this
    test is sufficient but not exact - it may report NOT SCHEDULABLE
    for a taskset whose offsets happen to make it feasible.
    Exact analysis of asynchronous constrained-deadline sets is
    intractable in general, which is why the conservative direction was
    chosen.
    """
    if utilization(tasks) > 1.0 + 1e-9:
        return False
    if all(t["deadline"] >= t["period"] for t in tasks):
        return True
    L = pda_horizon(tasks)
    for task in tasks:
        t = task["deadline"]
        while t <= L:
            if demand_bound(tasks, t) > t:
                return False
            t += task["period"]
    return True


def simulate(tasks, algo, H):
    # Jobs released at exactly t=H are included: the official convention
    # (rm/edf.taskset.4) prints a trailing line at t=H when a deadline
    # miss falls on the boundary, and that line shows the newly released
    # job scheduled at t=H.
    #
    # Tie-breaks use the task's position in the input file ("index"),
    # never the name string — lexicographic name order diverges from
    # input order once a taskset has ten or more tasks ("T10" < "T2").
    jobs = []
    jid = 0
    for idx, t in enumerate(tasks):
        r = t["phase"]
        while r <= H:
            jobs.append({
                "id": jid, "name": t["name"], "index": idx,
                "period": t["period"],
                "release": r, "abs_deadline": r + t["deadline"],
                "remaining": t["wcet"], "missed": False,
            })
            jid += 1
            r += t["period"]

    timeline = []
    prev_running = None

    for t in range(H + 1):
        misses = []
        for j in jobs:
            if not j["missed"] and j["remaining"] > 0 and j["abs_deadline"] == t:
                j["missed"] = True
                misses.append(j["name"])
        misses.sort()

        # A job that has missed its deadline is dropped from contention:
        # official edf.taskset.4 schedules the fresh T1 job at t=1, not
        # the expired T2 job whose absolute deadline (1) would win EDF.
        ready = [j for j in jobs
                 if j["release"] <= t and j["remaining"] > 0 and not j["missed"]]

        if ready:
            if algo == "rm":
                chosen = min(ready, key=lambda j: (j["period"], j["index"]))
            else:
                chosen = min(ready, key=lambda j: (
                    j["abs_deadline"],
                    0 if j["id"] == prev_running else 1,
                    j["release"], j["index"],
                ))
            chosen["remaining"] -= 1
            prev_running = chosen["id"]
            timeline.append((chosen["name"], misses))
        else:
            prev_running = None
            timeline.append((None, misses))

        if misses:
            break

    # The t=H slot exists only to catch a miss on the boundary; a
    # miss-free run still ends at t=H-1.
    if len(timeline) == H + 1 and not timeline[-1][1]:
        timeline.pop()

    return timeline


def render(tasks, algo):
    U = utilization(tasks)
    H = hyperperiod(tasks)

    if algo == "rm":
        UB = rm_bound(len(tasks))
        sched = rm_schedulable(tasks)
        ub_line = f"UB = {UB:.3f}"
    else:
        sched = edf_schedulable(tasks)
        ub_line = "UB = 1.0"

    timeline = simulate(tasks, algo, H)

    lines = []
    lines.append("RM" if algo == "rm" else "EDF")
    lines.append("SCHEDULABLE" if sched else "NOT SCHEDULABLE")
    lines.append(f"U = {U:.3f}")
    lines.append(ub_line)
    lines.append(f"HYPERPERIOD = {H} ")
    lines.append("")

    for t, (name, misses) in enumerate(timeline):
        core = str(t)
        if name:
            core += " " + name
        line = core + " "
        if misses:
            line += " " + " ".join(f"DEADLINE_MISS({m})" for m in misses) + " "
        lines.append(line)

    return "\r\n".join(lines) + "\r\n"


def parse_tasks_text(text):
    tasks = []
    for raw in text.strip().splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(",")]
        tasks.append({
            "name": parts[0], "index": len(tasks),
            "phase": int(parts[1]), "period": int(parts[2]),
            "wcet": int(parts[3]), "deadline": int(parts[4]),
        })
    return tasks

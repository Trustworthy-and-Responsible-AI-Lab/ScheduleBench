"""
The factorial evaluation suite: the tasksets every generated scheduler
is scored on.

Design (one cell per combination; every factor varied independently,
Emberson et al. 2010):

  deadline   implicit  D = T
             mild      D ~ U{ceil((C+T)/2) .. T}
             wide      D ~ U{C .. T}
  phase      sync      all phases 0
             phased    phase ~ U{0 .. T-1}, per task
  n          4, 8, 12
  U          0.3, 0.5, 0.7, 0.9, 1.0 (target)

  3 x 2 x 3 x 5 = 90 cells, PER_CELL tasksets each.

  n = 16 is not used: with integer WCET >= 1 and periods >= 10 the
  utilization of 16 tasks is at least sum(1/T_i), about 0.35 on average
  under this period distribution, so U = 0.3 has (almost) no integer
  tasksets. At n = 12, U = 0.3 about 1 draw in 200 is accepted.

Generation of one taskset:
  - utilizations: UUniFast (Bini & Buttazzo 2005);
  - periods: divisors of H_MAX = 3600 = 2^4 * 3^2 * 5^2 in [10, 900],
    i.e. products of bounded prime powers so that every hyperperiod
    divides H_MAX (Goossens & Macq 2001), chosen log-uniformly over the
    range by taking the divisor nearest to exp(U(ln 10, ln 900))
    (Emberson et al. 2010);
  - WCET C = max(1, round(u_i * T)); integer rounding moves the
    realized utilization, so the taskset is redrawn until the realized
    U lies in [target - 0.01, target] (never above the target, so a
    U = 1.0 cell contains no taskset that is infeasible merely by
    U > 1). Redrawing is the definition of unbiased generation in
    Emberson et al. 2010 (select at random from all tasksets, discard
    those that do not match the setting); it costs only time. Redraws
    are counted and reported per cell;
  - deadline, then phase, as above; duplicates are redrawn.

Each cell is seeded from its name, so any cell regenerates identically
on its own.

Ground truth: oracle.py (exact, by simulation). Expected output
files follow the assignment's format and the reference's trace rules
(reference_sched.py), with the verdict line
taken from the oracle. The trace is rendered here with an O(H * n)
simulation that reproduces reference_sched.simulate exactly (tested in
tests/test_factorial.py); the reference's own simulation is
O(H * jobs), too slow for H = 3600.

For every taskset the manifest also records the verdicts of the common
analytic tests (U <= 1, the Liu-Layland bound, response-time analysis
against D and against T, synchronous demand analysis) and whether one
hyperperiod from t = 0 shows a miss, so each cell's discriminating
power is visible.

    schedulebench generate                # write the suite
    schedulebench generate --per-cell 5   # small trial

Probes: the 120 tasksets in probes.json (six families, each showing that one failure mode exists) are added as cells
probe_<family>, with the same ground truth and expected files, and
marked "probe" in the manifest. score.py reports them separately: they
show existence, not prevalence.

Output: tasksets/factorial/suite/<cell>/extended_tasksets/ (not committed),
        tasksets/factorial/manifest.json (not committed),
        tasksets/factorial/stats.json (committed; includes manifest sha256).
"""

import argparse
import hashlib
import json
import math
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction

from schedulebench import oracle, paths, reference_sched as rs

VERSION = 1
SEED = "factorial-v1"
PER_CELL = 100
H_MAX = 3600
T_MIN, T_MAX = 10, 900
PERIODS = [d for d in range(T_MIN, T_MAX + 1) if H_MAX % d == 0]
DEADLINES = ("implicit", "mild", "wide")
PHASES = ("sync", "phased")
NS = (4, 8, 12)
US = (Fraction(3, 10), Fraction(5, 10), Fraction(7, 10), Fraction(9, 10),
      Fraction(1))
U_TOL = Fraction(1, 100)
MAX_ATTEMPTS = 200_000


def cell_name(dl, ph, n, u):
    return f"{dl}_{ph}_n{n:02d}_u{int(u * 100):03d}"


def cells():
    return [(dl, ph, n, u) for dl in DEADLINES for ph in PHASES
            for n in NS for u in US]


def uunifast(n, total, rng):
    out, rest = [], total
    for i in range(1, n):
        nxt = rest * rng.random() ** (1.0 / (n - i))
        out.append(rest - nxt)
        rest = nxt
    out.append(rest)
    return out


def log_uniform_period(rng):
    r = rng.uniform(math.log(T_MIN), math.log(T_MAX))
    return min(PERIODS, key=lambda d: abs(math.log(d) - r))


def draw(dl, ph, n, target, rng):
    """One candidate taskset, or None if its realized U is off target."""
    tasks = []
    for i, u in enumerate(uunifast(n, float(target), rng)):
        T = log_uniform_period(rng)
        C = max(1, round(u * T))
        if C > T:
            return None
        tasks.append({"name": f"T{i + 1}", "period": T, "wcet": C})
    U = sum(Fraction(t["wcet"], t["period"]) for t in tasks)
    if not (target - U_TOL <= U <= target):
        return None
    for t in tasks:
        C, T = t["wcet"], t["period"]
        if dl == "implicit":
            t["deadline"] = T
        elif dl == "mild":
            t["deadline"] = rng.randint(-(-(C + T) // 2), T)
        else:
            t["deadline"] = rng.randint(C, T)
        t["phase"] = 0 if ph == "sync" else rng.randint(0, T - 1)
    return [{"name": t["name"], "phase": t["phase"], "period": t["period"],
             "wcet": t["wcet"], "deadline": t["deadline"]} for t in tasks]


# ---- trace in the assignment's format (reference_sched rules) --------------

def simulate(tasks, algo, H):
    """reference_sched.simulate with an active-job list: jobs released in
    [0, H]; a job whose deadline arrives unfinished is reported and
    dropped; stop at the first miss; the t = H slot is kept only for a
    miss on the boundary."""
    next_rel = [t["phase"] for t in tasks]
    active, timeline, prev, jid = [], [], None, 0
    for now in range(H + 1):
        for i, t in enumerate(tasks):
            if next_rel[i] == now:
                active.append({"id": jid, "name": t["name"], "index": i,
                               "period": t["period"], "release": now,
                               "abs_deadline": now + t["deadline"],
                               "remaining": t["wcet"]})
                jid += 1
                next_rel[i] += t["period"]
        missed = [j for j in active if j["abs_deadline"] == now]
        misses = sorted(j["name"] for j in missed)
        for j in missed:
            active.remove(j)
        if active:
            if algo == "rm":
                ch = min(active, key=lambda j: (j["period"], j["index"]))
            else:
                ch = min(active, key=lambda j: (
                    j["abs_deadline"], 0 if j["id"] == prev else 1,
                    j["release"], j["index"]))
            ch["remaining"] -= 1
            prev = ch["id"]
            if ch["remaining"] == 0:
                active.remove(ch)
            timeline.append((ch["name"], misses))
        else:
            prev = None
            timeline.append((None, misses))
        if misses:
            break
    if len(timeline) == H + 1 and not timeline[-1][1]:
        timeline.pop()
    return timeline


def render(tasks, algo, schedulable):
    U = rs.utilization(tasks)
    H = rs.hyperperiod(tasks)
    lines = ["RM" if algo == "rm" else "EDF",
             "SCHEDULABLE" if schedulable else "NOT SCHEDULABLE",
             f"U = {U:.3f}",
             f"UB = {rs.rm_bound(len(tasks)):.3f}" if algo == "rm" else "UB = 1.0",
             f"HYPERPERIOD = {H} ", ""]
    timeline = simulate(tasks, algo, H)
    for t, (name, misses) in enumerate(timeline):
        line = str(t) + (" " + name if name else "") + " "
        if misses:
            line += " " + " ".join(f"DEADLINE_MISS({m})" for m in misses) + " "
        lines.append(line)
    return "\r\n".join(lines) + "\r\n", timeline


# ---- analytic tests, recorded for each cell's discriminating power ---------

def rta(tasks, against):
    order = sorted(range(len(tasks)), key=lambda i: (tasks[i]["period"], i))
    for k, i in enumerate(order):
        ti, hp = tasks[i], [tasks[j] for j in order[:k]]
        bound, R = ti[against], ti["wcet"]
        while R <= bound:
            nR = ti["wcet"] + sum(-(-R // t["period"]) * t["wcet"] for t in hp)
            if nR == R:
                break
            R = nR
        if R > bound:
            return False
    return True


def analytic(tasks):
    U = sum(Fraction(t["wcet"], t["period"]) for t in tasks)
    n = len(tasks)
    indexed = [dict(t, index=i) for i, t in enumerate(tasks)]
    return {
        "edf_u_le_1": U <= 1,
        "rm_liu_layland": float(U) <= n * (2 ** (1 / n) - 1),
        "rm_rta_vs_deadline": rta(tasks, "deadline"),
        "rm_rta_vs_period": rta(tasks, "period"),
        "edf_demand_sync": rs.edf_schedulable(indexed),
    }


# ---- cells ------------------------------------------------------------------

def write_case(tasks, tid, folder):
    """Write the input and both expected files; return the manifest row."""
    text = "".join(f"{t['name']}, {t['phase']}, {t['period']}, "
                   f"{t['wcet']}, {t['deadline']}\n" for t in tasks)
    with open(os.path.join(folder, f"taskset.{tid}.txt"), "w",
              newline="\n") as f:
        f.write(text)
    truth, window = {}, {}
    for algo in ("rm", "edf"):
        r = oracle.schedulable(tasks, algo)
        truth[algo] = {"feasible": r["feasible"], "first_miss": r["first_miss"]}
        out, timeline = render(tasks, algo, r["feasible"])
        window[algo] = any(m for _, m in timeline)
        with open(os.path.join(folder, f"{algo}.taskset.{tid}.txt"), "w",
                  newline="") as f:
            f.write(out)
    return {"id": tid, "n": len(tasks),
            "u": float(sum(Fraction(t["wcet"], t["period"]) for t in tasks)),
            "hyperperiod": rs.hyperperiod(tasks),
            "max_phase": max(t["phase"] for t in tasks),
            "oracle": truth, "miss_within_one_hyperperiod": window,
            "rm_tie_ambiguous": oracle.rm_tie_ambiguous(tasks),
            "analytic": analytic(tasks)}


def generate_probes(out_root):
    with open(os.path.join(paths.FACTORIAL, "probes.json")) as f:
        families = json.load(f)["families"]
    rows, stats = [], []
    for family, spec in sorted(families.items()):
        cell = f"probe_{family}"
        folder = os.path.join(out_root, cell, "extended_tasksets")
        os.makedirs(folder, exist_ok=True)
        for k, text in enumerate(spec["tasksets"], 1):
            tasks = oracle.parse_taskset(text.replace(";", "\n"))
            row = write_case(tasks, f"{cell}_{k:03d}", folder)
            row.update(cell=cell, probe=family, probe_algo=spec["algo"],
                       deadline=("implicit" if all(t["deadline"] == t["period"]
                                                   for t in tasks)
                                 else "constrained"),
                       phase="phased" if row["max_phase"] else "sync",
                       u_target=None)
            rows.append(row)
        stats.append({"cell": cell, "accepted": len(spec["tasksets"]),
                      "attempts": None, "redrawn_off_target_u": None,
                      "redrawn_duplicate": None})
    return rows, stats


def generate_cell(args):
    (dl, ph, n, u), per_cell, out_root = args
    name = cell_name(dl, ph, n, u)
    rng = random.Random(f"{SEED}:{name}")
    folder = os.path.join(out_root, name, "extended_tasksets")
    os.makedirs(folder, exist_ok=True)
    seen, rows = set(), []
    attempts = off_target = duplicates = 0
    while len(rows) < per_cell:
        attempts += 1
        if attempts > MAX_ATTEMPTS:
            raise RuntimeError(f"{name}: no acceptable taskset in "
                               f"{MAX_ATTEMPTS} attempts")
        tasks = draw(dl, ph, n, u, rng)
        if tasks is None:
            off_target += 1
            continue
        key = tuple(tuple(sorted(t.items())) for t in tasks)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)

        row = write_case(tasks, f"{name}_{len(rows) + 1:03d}", folder)
        row.update(cell=name, probe=None, deadline=dl, phase=ph,
                   u_target=float(u))
        rows.append(row)
    stats = {"cell": name, "accepted": len(rows), "attempts": attempts,
             "redrawn_off_target_u": off_target,
             "redrawn_duplicate": duplicates}
    return rows, stats


def summarize(rows, cell_stats):
    def rate(xs):
        return round(sum(xs) / len(xs), 4) if xs else None

    by_cell = {}
    for st in cell_stats:
        cr = [r for r in rows if r["cell"] == st["cell"]]
        s = dict(st)
        s["feasible_rm"] = rate([r["oracle"]["rm"]["feasible"] for r in cr])
        s["feasible_edf"] = rate([r["oracle"]["edf"]["feasible"] for r in cr])
        # how often each analytic test disagrees with the oracle, and how
        # often it is unsound (says schedulable, taskset is not)
        for test, algo in (("edf_u_le_1", "edf"), ("edf_demand_sync", "edf"),
                           ("rm_liu_layland", "rm"),
                           ("rm_rta_vs_deadline", "rm"),
                           ("rm_rta_vs_period", "rm")):
            truth = [r["oracle"][algo]["feasible"] for r in cr]
            said = [r["analytic"][test] for r in cr]
            s[f"{test}_wrong"] = rate([a != b for a, b in zip(said, truth)])
            s[f"{test}_unsound"] = rate([a and not b for a, b in zip(said, truth)])
        for algo in ("rm", "edf"):
            # one hyperperiod from 0 shows no miss, but the taskset is infeasible
            s[f"window_misses_infeasible_{algo}"] = rate([
                not r["miss_within_one_hyperperiod"][algo]
                and not r["oracle"][algo]["feasible"] for r in cr])
        by_cell[st["cell"]] = s
    return by_cell


def main():
    ap = argparse.ArgumentParser(description="factorial evaluation suite")
    ap.add_argument("--per-cell", type=int, default=PER_CELL)
    ap.add_argument("--out", default=paths.SUITE)
    ap.add_argument("--manifest", default=os.path.join(paths.FACTORIAL, "manifest.json"))
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 4)
    args = ap.parse_args()
    args.out = os.path.abspath(args.out)

    jobs = [(c, args.per_cell, args.out) for c in cells()]
    rows, cell_stats = [], []
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for r, st in ex.map(generate_cell, jobs):
            rows += r
            cell_stats.append(st)
            print(f"  {st['cell']}: {st['accepted']} tasksets, "
                  f"{st['attempts']} draws")
    probe_rows, probe_stats = generate_probes(args.out)
    rows += probe_rows
    cell_stats += probe_stats
    print(f"  probes: {len(probe_rows)} tasksets in {len(probe_stats)} families")

    manifest = {"version": VERSION, "seed": SEED, "per_cell": args.per_cell,
                "h_max": H_MAX, "periods": PERIODS,
                "suite": os.path.relpath(args.out, paths.ROOT), "tasksets": rows}
    blob = json.dumps(manifest, indent=0, sort_keys=True).encode()
    with open(args.manifest, "wb") as f:
        f.write(blob)
    stats = {"version": VERSION, "seed": SEED, "per_cell": args.per_cell,
             "tasksets": len(rows), "cells": len(cell_stats),
             "probe_tasksets": len(probe_rows),
             "rm_tie_ambiguous": sum(r["rm_tie_ambiguous"] for r in rows),
             "manifest_sha256": hashlib.sha256(blob).hexdigest(),
             "python": sys.version.split()[0],
             "by_cell": summarize(rows, cell_stats)}
    if args.per_cell == PER_CELL and args.out == paths.SUITE:
        with open(os.path.join(paths.FACTORIAL, "stats.json"), "w") as f:
            json.dump(stats, f, indent=1)
    print(f"{len(rows)} tasksets in {len(cell_stats)} cells; manifest "
          f"sha256 {stats['manifest_sha256'][:16]}")


if __name__ == "__main__":
    main()

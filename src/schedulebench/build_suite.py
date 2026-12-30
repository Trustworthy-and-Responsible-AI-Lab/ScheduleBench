"""
Turn your own task sets into an evaluation suite.

    schedulebench build-suite my_tasksets/ --name mine
    schedulebench run --spec v1 --tasksets tasksets/mine/suite

Every *.txt file under the input directory is one task set, one task per
line: `name, phase, period, wcet, deadline` (integers). For each it writes
the input and the expected RM and EDF outputs, and records the exact
decision of oracle.py in tasksets/<name>/manifest.json, which
score.py scores against.

Scope: one processor, preemptive, deadline <= period, any phase. The
output format prints one line per time unit of a hyperperiod, so task
sets with a hyperperiod above --max-hyperperiod are refused.
"""

import argparse
import glob
import json
import os
import re
import shutil

from schedulebench import generate, oracle, paths

PER_SHARD = 100          # a shard is the unit run.py runs in parallel
RESERVED = {"factorial"}


def load(directory, max_hyperperiod):
    """[(id suffix, tasks)] of a directory; stops at the first bad file."""
    out, seen = [], {}
    for path in sorted(glob.glob(os.path.join(directory, "**", "*.txt"),
                                 recursive=True)):
        rel = os.path.relpath(path, directory)
        tid = re.sub(r"[^A-Za-z0-9]+", "_", rel[: -len(".txt")]).strip("_")
        if tid in seen:
            raise SystemExit(f"{rel} and {seen[tid]} map to the same id {tid}")
        seen[tid] = rel
        try:
            with open(path, encoding="utf-8") as f:
                tasks = oracle.parse_taskset(f.read())
            oracle.check_scope(tasks)
        except ValueError as e:         # includes oracle.OutOfScope
            raise SystemExit(f"{rel}: {e}")
        names = [t["name"] for t in tasks]
        if len(names) != len(set(names)):
            raise SystemExit(f"{rel}: task names must be unique")
        H = oracle.hyperperiod(tasks)
        if H > max_hyperperiod:
            raise SystemExit(f"{rel}: hyperperiod {H} > {max_hyperperiod} "
                             f"(--max-hyperperiod)")
        out.append((tid, tasks))
    if not out:
        raise SystemExit(f"no *.txt files under {directory}")
    return out


def build(tasksets, name, root):
    """Write root/suite and root/manifest.json; return the manifest rows."""
    suite = os.path.join(root, "suite")
    shutil.rmtree(suite, ignore_errors=True)
    rows = []
    for k, (tid, tasks) in enumerate(tasksets):
        cell = f"{name}_{k // PER_SHARD:03d}"
        folder = os.path.join(suite, cell, "extended_tasksets")
        os.makedirs(folder, exist_ok=True)
        row = generate.write_case(tasks, f"{name}_{tid}", folder)
        implicit = all(t["deadline"] == t["period"] for t in tasks)
        row.update(cell=cell, probe=None, u_target=None,
                   deadline="implicit" if implicit else "constrained",
                   phase="phased" if row["max_phase"] else "sync")
        rows.append(row)
    with open(os.path.join(root, "manifest.json"), "w") as f:
        json.dump({"suite": os.path.relpath(suite, paths.ROOT), "tasksets": rows},
                  f, indent=0, sort_keys=True)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("directory")
    ap.add_argument("--name", required=True, help="writes tasksets/<name>/")
    ap.add_argument("--max-hyperperiod", type=int, default=100_000)
    args = ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.name) \
            or args.name in RESERVED:
        raise SystemExit("--name must be a new name of letters, digits, _ and -")
    root = os.path.join(paths.TASKSETS, args.name)
    if os.path.isdir(root) and not os.path.exists(os.path.join(root, "manifest.json")):
        raise SystemExit(f"{root} exists and is not a suite")
    if os.path.commonpath([os.path.abspath(args.directory),
                           os.path.join(root, "suite")]) == os.path.join(root, "suite"):
        raise SystemExit("the input directory must be outside the suite")
    rows = build(load(args.directory, args.max_hyperperiod), args.name, root)
    n = len(rows)
    print(f"{n} task sets in {os.path.relpath(root, paths.ROOT)}/")
    for algo in ("rm", "edf"):
        print(f"  {algo.upper():3s} schedulable: "
              f"{sum(r['oracle'][algo]['feasible'] for r in rows)} of {n}")
    wrong = sum(r["analytic"]["edf_u_le_1"] and not r["oracle"]["edf"]["feasible"]
                for r in rows)
    print(f"  accepted by U <= 1 but unschedulable under EDF: {wrong}")
    if not wrong:
        print("  note: this suite cannot expose a program that relies on U <= 1")


if __name__ == "__main__":
    main()

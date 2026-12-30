"""
Compare two scored runs (two spec arms), model by model.

    schedulebench compare results/v1 results/v1p

Run score.py on both first. For every model present in both runs it
prints the change in verdict accuracy, unsafe and pessimistic rates
(overall and by deadline model / phase), the probe results, and how the
programs distribute over failure signatures: programs that use the same
schedulability test fail on the same set of cases, so the size of a
program's unsafe EDF / RM sets identifies its method (e.g. 1,492 EDF
cases = plain U <= 1 on the current suite). Writes <B>/compare_<A>.md.
"""

import argparse
import collections
import json
import os

from schedulebench import score


def load(run):
    with open(os.path.join(run, "scores.json")) as f:
        scores = json.load(f)
    spec = os.path.basename(os.path.normpath(run))
    labels = {l[: -len(f"__{spec}")] if l.endswith(f"__{spec}") else l: v
              for l, v in scores["labels"].items()}
    signatures = collections.defaultdict(collections.Counter)
    for r in score.cached_results(run):
        model = r["label"][: -len(f"__{spec}")] if r["label"].endswith(f"__{spec}") else r["label"]
        if not r["built"]:
            signatures[model]["build failed"] += 1
            continue
        size = {a: sum(1 for c in r["cases"] if not c["probe"] and c["algo"] == a
                       and c["outcome"] == "unsafe") for a in ("edf", "rm")}
        signatures[model][f"EDF {size['edf']} / RM {size['rm']}"] += 1
    return spec, labels, signatures


def pct(x):
    return "  –  " if x is None else f"{100 * x:5.1f}"


def delta(a, b):
    if a is None or b is None:
        return "  –  "
    return f"{100 * (b - a):+5.1f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_a")
    ap.add_argument("run_b")
    args = ap.parse_args()
    sa, A, sigA = load(args.run_a)
    sb, B, sigB = load(args.run_b)
    models = sorted(set(A) & set(B))
    out = [f"# {sa} → {sb}\n", "Rates in %; Δ = percentage points.\n",
           f"| model | verdict ok {sa} | {sb} | Δ | unsafe {sa} | {sb} | Δ | "
           f"pessimistic {sa} | {sb} | Δ |", "|---|" + "---|" * 9]
    for m in models:
        a, b = A[m], B[m]
        out.append(f"| {m} | {pct(a['verdict_correct'])} | {pct(b['verdict_correct'])} | "
                   f"{delta(a['verdict_correct'], b['verdict_correct'])} | "
                   f"{pct(a['unsafe'])} | {pct(b['unsafe'])} | {delta(a['unsafe'], b['unsafe'])} | "
                   f"{pct(a['pessimistic'])} | {pct(b['pessimistic'])} | "
                   f"{delta(a['pessimistic'], b['pessimistic'])} |")
    cells = list(next(iter(A.values()))["unsafe_by_cell"]) if A else []
    out += ["", f"Unsafe rate by deadline model / phase ({sa} → {sb}):", "",
            "| model | " + " | ".join(cells) + " |", "|---|" + "---|" * len(cells)]
    for m in models:
        out.append(f"| {m} | " + " | ".join(
            f"{pct(A[m]['unsafe_by_cell'][c]).strip()} → {pct(B[m]['unsafe_by_cell'][c]).strip()}"
            for c in cells) + " |")
    fams = sorted(next(iter(A.values()))["probes"]) if A else []
    out += ["", f"Probes, verdict correct % ({sa} → {sb}):", "",
            "| model | " + " | ".join(fams) + " |", "|---|" + "---|" * len(fams)]
    for m in models:
        out.append(f"| {m} | " + " | ".join(
            f"{pct(A[m]['probes'][f]['verdict_correct']).strip()} → "
            f"{pct(B[m]['probes'][f]['verdict_correct']).strip()}" for f in fams) + " |")
    out += ["", "Failure signatures (programs per unsafe-set size; same size = same "
            "method, same failing cases):", ""]
    for m in models:
        out.append(f"- **{m}** {sa}: " + ", ".join(f"{k} ×{v}" for k, v in sorted(sigA[m].items()))
                   + f"  |  {sb}: " + ", ".join(f"{k} ×{v}" for k, v in sorted(sigB[m].items())))
    text = "\n".join(out) + "\n"
    with open(os.path.join(args.run_b, f"compare_{sa}.md"), "w") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()

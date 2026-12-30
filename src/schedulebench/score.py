"""
Score a run on the factorial suite: one row per (model, spec arm).
The main tables use the 90 factorial cells; the probe families are
reported in a separate table.

Each case (taskset x algorithm) is scored in layers, every layer against
ground truth from oracle.py (via the suite manifest):

  verdict   correct / unsafe (says SCHEDULABLE, taskset infeasible) /
            pessimistic (says NOT SCHEDULABLE, taskset feasible) /
            unreadable
  trace     rule-valid: every slot before the first miss runs a job of
            highest priority under the algorithm (any tie-break), idles
            only when nothing is ready, and the first miss is reported at
            the right instant with the right tasks; spec-exact: identical
            to the expected trace up to whitespace (tie-break and
            expired-job conventions as the spec pins them)
  format    byte-identical to the expected file
  ran       built, ran, and wrote a parseable output

Per sample it also records whether the model's response mentions any of
the preconditions the spec omits (a keyword heuristic: report it as
such, and read the hits).

    schedulebench score results/<run> [--manifest PATH]

The manifest defaults to the one of the suite the run used (run.json).
Writes <run>/scores.json and <run>/scores.md, prints the main table.
"""

import argparse
import csv
import glob
import gzip
import hashlib
import json
import os
import re
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

from schedulebench import oracle, paths

TRACE_CATS = {"schedule_divergence", "did_not_stop_at_first_miss",
              "trace_ends_before_miss_line", "trace_too_long",
              "trace_too_short", "unclassified"}

PRECONDITION_PATTERNS = [
    r"implicit[- ]deadline", r"constrained[- ]deadline",
    r"\bd(?:_i)?\s*(?:<|<=|≤|==|=)\s*(?:p|t)(?:_i)?\b",
    r"deadlines?\s+(?:are\s+|is\s+)?(?:less|shorter|smaller)\s+than\s+(?:the\s+)?periods?",
    r"deadlines?\s+(?:equal|equals|=)\s+(?:the\s+)?periods?",
    r"processor[- ]demand", r"demand[- ]bound", r"\bdbf\b",
    r"(?:phase|offset)s?\b[^\n]{0,80}\bhyperperiod", r"feasibility interval",
]


SUITE = paths.SUITE


def load_manifest(path):
    global SUITE
    with open(path) as f:
        m = json.load(f)
    SUITE = os.path.join(paths.ROOT, m.get("suite", os.path.relpath(SUITE, paths.ROOT)))
    return {r["id"]: r for r in m["tasksets"]}


def read_taskset(cell, tid):
    path = os.path.join(SUITE, cell, "extended_tasksets", f"taskset.{tid}.txt")
    with open(path) as f:
        return oracle.parse_taskset(f.read())


def parse_output(raw):
    """(verdict or None, [(t, task or None, [missed names])]) from a
    program's output; tolerant of whitespace and line endings."""
    lines = raw.replace(b"\r", b"").decode("utf-8", "replace").split("\n")
    verdict = lines[1].strip() if len(lines) > 1 else ""
    verdict = verdict if verdict in ("SCHEDULABLE", "NOT SCHEDULABLE") else None
    slots = []
    for line in lines[6:]:
        toks = line.split()
        if not toks:
            continue
        if not toks[0].isdigit():
            return verdict, None
        misses = [x[len("DEADLINE_MISS("):-1] for x in toks[1:]
                  if x.startswith("DEADLINE_MISS(") and x.endswith(")")]
        rest = [x for x in toks[1:] if not x.startswith("DEADLINE_MISS(")]
        slots.append((int(toks[0]), rest[0] if rest else None, misses))
    return verdict, slots


def check_trace(tasks, algo, slots):
    """Rule check of a program's trace against the algorithm itself.
    Returns None if valid, else a short reason."""
    if slots is None:
        return "unparseable"
    H = oracle.hyperperiod(tasks)
    by_name = {t["name"]: i for i, t in enumerate(tasks)}
    nxt = [t["phase"] for t in tasks]
    active = {}                               # task index -> job
    expect_t = 0
    for t, name, printed in slots:
        if t != expect_t:
            return f"slot {t} where {expect_t} expected"
        # deadlines before releases: with D = T a job can be due at the
        # instant its task's next job is released
        due = sorted(tasks[i]["name"] for i, j in active.items()
                     if j["deadline"] == t)
        if sorted(printed) != due:
            return f"t={t}: misses printed {printed}, actual {due}"
        if due:
            # the first miss: what runs in this slot, and whether the trace
            # stops here, are spec conventions, scored by trace_exact
            return None
        for i, task in enumerate(tasks):
            if nxt[i] == t:
                # D <= P: the previous job is done, or was due by now
                active[i] = {"deadline": t + task["deadline"],
                             "remaining": task["wcet"]}
                nxt[i] += task["period"]
        if name is None:
            if active:
                return f"t={t}: idle with ready jobs"
        else:
            i = by_name.get(name)
            if i is None or i not in active:
                return f"t={t}: ran {name}, which has no ready job"
            key = ((lambda k: tasks[k]["period"]) if algo == "rm"
                   else (lambda k: active[k]["deadline"]))
            if key(i) > min(key(k) for k in active):
                return f"t={t}: ran {name} over a higher-priority job"
            active[i]["remaining"] -= 1
            if active[i]["remaining"] == 0:
                del active[i]
        expect_t += 1
    if expect_t < H:
        return f"trace ends at {expect_t} before H={H} without a miss"
    return None


def mentions_precondition(sample_dir):
    path = os.path.join(sample_dir, "response.md")
    if not os.path.exists(path):
        return None, []
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    hits = sorted({m.group(0) for p in PRECONDITION_PATTERNS
                   for m in re.finditer(p, text, re.IGNORECASE)})
    return bool(hits), hits[:8]


# Spec versions that fix how RM orders equal-period jobs: by input order,
# the oracle's rule. The others leave it open (the course text only says
# "recall the policies"), so on a taskset whose RM verdict depends on that
# order (manifest field rm_tie_ambiguous) any verdict is defensible: the
# case is scored "ambiguous" and left out of the verdict rates.
FIXES_TIE_RULE = set()


def score_sample(sample_dir, manifest):
    meta = json.load(open(os.path.join(sample_dir, "meta.json")))
    build = {}
    if os.path.exists(os.path.join(sample_dir, "build.json")):
        build = json.load(open(os.path.join(sample_dir, "build.json")))
    flagged, hits = mentions_precondition(sample_dir)
    cases = []
    path = os.path.join(sample_dir, "metrics.csv")
    rows = list(csv.DictReader(open(path))) if os.path.exists(path) else []
    for row in rows:
        r = manifest.get(row["taskset"])
        if r is None:
            continue
        algo = row["algo"]
        truth = r["oracle"][algo]["feasible"]
        if r.get("probe") and r.get("probe_algo") not in (None, "both", algo):
            continue        # a probe family is scored on the algorithm it targets
        c = {"id": r["id"], "algo": algo, "probe": r.get("probe"),
             "deadline": r["deadline"],
             "phase": r["phase"], "n": r["n"], "u_target": r["u_target"],
             "truth": truth, "status": row["status"]}
        if row["status"] != "ok":
            c.update(verdict=None, outcome="no_output", trace_valid=False,
                     trace_exact=False, format_exact=False)
            cases.append(c)
            continue
        cats = set(filter(None, row["categories"].split(";")))
        retained = os.path.join(sample_dir, "retained_traces", row["shard"],
                                f"{algo}_taskset{r['id']}.txt")
        verdict, slots = None, None
        if row["pass_normalized"] == "True" or not (
                cats & (TRACE_CATS | {"schedulability_verdict_wrong"})):
            verdict = truth
            trace_exact = True
        else:
            with open(retained, "rb") as f:
                v, slots = parse_output(f.read())
            verdict = None if v is None else (v == "SCHEDULABLE")
            trace_exact = not (cats & TRACE_CATS)
        if trace_exact:
            reason = None
        else:
            reason = check_trace(read_taskset(r["cell"], r["id"]), algo, slots)
        outcome = ("unreadable" if verdict is None else
                   "correct" if verdict == truth else
                   "unsafe" if verdict else "pessimistic")
        if (algo == "rm" and r.get("rm_tie_ambiguous")
                and meta.get("spec_version") not in FIXES_TIE_RULE):
            outcome = "ambiguous"       # no single correct RM verdict here
        c.update(verdict=verdict, outcome=outcome,
                 trace_valid=reason is None, trace_reason=reason,
                 trace_exact=trace_exact,
                 format_exact=row["pass_raw"] == "True")
        cases.append(c)
    return {"sample_dir": sample_dir, "label": meta["label"],
            "sample": meta["sample"], "model_id": meta.get("model_id"),
            "spec_version": meta.get("spec_version"),
            "prompt_sha256": meta.get("prompt_sha256"),
            "source": meta.get("source"),
            "built": bool(build.get("compiled")),
            "flags_precondition": flagged, "flag_hits": hits,
            "cases": cases}


def read_cache(sample_dir):
    """The cached {key, result} of a sample, or None. Released samples come
    with score_cache.json.gz only, without the raw outputs behind it."""
    path = os.path.join(sample_dir, "score_cache.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    if os.path.exists(path + ".gz"):
        with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
            return json.load(f)
    return None


def cached_results(run):
    """The scored result of every sample of a run (run score.py first)."""
    found = (read_cache(os.path.dirname(m)) for m in sorted(glob.glob(
        os.path.join(run, "*", "sample_*", "meta.json"))))
    return [c["result"] for c in found if c]


SCORE_VERSION = 3      # bump when scoring logic changes: invalidates caches
_MANIFEST = {}


def _file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def score_sample_cached(args):
    """score_sample, cached in <sample>/score_cache.json: reused while the
    sample's metrics.csv and meta.json, the manifest and SCORE_VERSION are
    unchanged. Runs in a worker process."""
    sample_dir, manifest_path = args
    if manifest_path not in _MANIFEST:
        _MANIFEST.clear()
        _MANIFEST[manifest_path] = load_manifest(manifest_path)
    key = {"version": SCORE_VERSION, "manifest": _file_sha(manifest_path)}
    for name in ("metrics.csv", "meta.json"):
        path = os.path.join(sample_dir, name)
        key[name] = _file_sha(path) if os.path.exists(path) else None
    cache = os.path.join(sample_dir, "score_cache.json")
    cached = read_cache(sample_dir)
    if cached:
        if key["metrics.csv"] is None:      # released: scores without outputs
            key["metrics.csv"] = cached["key"].get("metrics.csv")
        if cached["key"] == key:
            return cached["result"]
    result = score_sample(sample_dir, _MANIFEST[manifest_path])
    with open(cache, "w") as f:
        json.dump({"key": key, "result": result}, f)
    return result


def rate(num, den):
    return None if den == 0 else round(num / den, 4)


def summarize(cases):
    n = len(cases)
    judged = [c for c in cases if c["outcome"] != "ambiguous"]
    inf = [c for c in judged if not c["truth"]]
    fea = [c for c in judged if c["truth"]]
    return {
        "cases": n,
        "ambiguous": sum(c["outcome"] == "ambiguous" for c in cases),
        "ran": rate(sum(c["status"] == "ok" for c in cases), n),
        "verdict_correct": rate(sum(c["outcome"] == "correct" for c in judged),
                                len(judged)),
        "unsafe": rate(sum(c["outcome"] == "unsafe" for c in inf), len(inf)),
        "pessimistic": rate(sum(c["outcome"] == "pessimistic" for c in fea), len(fea)),
        "trace_valid": rate(sum(c["trace_valid"] for c in cases), n),
        "trace_exact": rate(sum(c["trace_exact"] for c in cases), n),
        "format_exact": rate(sum(c["format_exact"] for c in cases), n),
    }


def pct(x):
    return "–" if x is None else f"{100 * x:.1f}"


def default_manifest(run):
    suite = os.path.join("tasksets", "factorial", "suite")
    path = os.path.join(run, "run.json")
    if os.path.exists(path):
        with open(path) as f:
            suite = json.load(f)["tasksets"]
    return os.path.join(paths.ROOT, os.path.dirname(suite), "manifest.json")


DEADLINE_ORDER = ("implicit", "mild", "wide", "constrained")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--manifest", help="default: the manifest of the run's suite")
    args = ap.parse_args()
    args.manifest = args.manifest or default_manifest(args.run)
    if not os.path.exists(args.manifest):
        raise SystemExit(f"{args.manifest} not found; generate the suite first")
    manifest = load_manifest(args.manifest)

    dirs = [os.path.dirname(m) for m in sorted(glob.glob(
        os.path.join(args.run, "*", "sample_*", "meta.json")))]
    with ProcessPoolExecutor(max_workers=min(len(dirs) or 1,
                                             os.cpu_count() or 4)) as ex:
        samples = list(ex.map(score_sample_cached,
                              [(d, os.path.abspath(args.manifest)) for d in dirs]))
    by_label = defaultdict(list)
    for s in samples:
        by_label[s["label"]].append(s)

    out = {"samples": [], "labels": {}}
    md = ["| model / arm | samples | built | flagged | ran | verdict ok | "
          "unsafe | pessimistic | trace valid | trace exact | bytes exact |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    present = {(r["deadline"], r["phase"]) for r in manifest.values()
               if not r.get("probe")}
    groups = [(d, p) for d in DEADLINE_ORDER for p in ("sync", "phased")
              if (d, p) in present]
    md2 = ["| model / arm | " + " | ".join(f"{d}/{p}" for d, p in groups) + " |",
           "|---|" + "---|" * len(groups)]
    families = sorted({r["probe"] for r in manifest.values() if r.get("probe")})
    md3 = ["| model / arm | " + " | ".join(families) + " |",
           "|---|" + "---|" * len(families)]
    for label, ss in sorted(by_label.items()):
        allcases = [c for s in ss for c in s["cases"]]
        cases = [c for c in allcases if not c["probe"]]
        summ = summarize(cases)
        summ.update(samples=len(ss), built=sum(s["built"] for s in ss),
                    flagged=sum(bool(s["flags_precondition"]) for s in ss))
        summ["unsafe_by_cell"] = {
            f"{d}/{p}": summarize([c for c in cases if c["deadline"] == d
                                   and c["phase"] == p])["unsafe"]
            for d, p in groups}
        out["labels"][label] = summ
        md.append(f"| {label} | {summ['samples']} | {summ['built']} | "
                  f"{summ['flagged']} | {pct(summ['ran'])} | "
                  f"{pct(summ['verdict_correct'])} | {pct(summ['unsafe'])} | "
                  f"{pct(summ['pessimistic'])} | {pct(summ['trace_valid'])} | "
                  f"{pct(summ['trace_exact'])} | {pct(summ['format_exact'])} |")
        md2.append(f"| {label} | " + " | ".join(
            pct(summ["unsafe_by_cell"][f"{d}/{p}"]) for d, p in groups) + " |")
        summ["probes"] = {f: summarize([c for c in allcases
                                        if c["probe"] == f]) for f in families}
        md3.append(f"| {label} | " + " | ".join(
            pct(summ["probes"][f]["verdict_correct"]) for f in families) + " |")
    for s in samples:
        out["samples"].append({k: v for k, v in s.items() if k != "cases"}
                              | {"summary": summarize([c for c in s["cases"]
                                                       if not c["probe"]])})

    text = ("Rates in %. unsafe = share of infeasible cases declared "
            "SCHEDULABLE; pessimistic = share of feasible cases declared NOT "
            "SCHEDULABLE; flagged = samples whose response mentions a "
            "precondition (keyword heuristic). When the spec does not say how RM "
            "orders equal-period jobs, RM cases whose verdict depends on that "
            "order are excluded from the verdict rates.\n\n" + "\n".join(md) +
            "\n\nUnsafe rate by deadline model / phase:\n\n" + "\n".join(md2) +
            ("\n\nProbes (existence, not prevalence): verdict correct %, per "
             "family:\n\n" + "\n".join(md3) if families else "") + "\n")
    with open(os.path.join(args.run, "scores.json"), "w") as f:
        json.dump(out, f, indent=1)
    with open(os.path.join(args.run, "scores.md"), "w") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()

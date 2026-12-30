"""
Run a built scheduler against every taskset in a suite folder, compare
its output with the expected file, and classify the difference.

  - pass_raw / pass_normalized: byte-identical, and identical after
    CRLF -> LF (so a line-ending convention never masquerades as a logic
    failure);
  - categories: why the output differs (verdict line, header values,
    whitespace, trace length, a different task in some slot).

Whether a differing trace still follows the scheduling algorithm, and
whether the verdict is right, is decided in score.py against the oracle.
"""

import os
import re
import subprocess

MISS = re.compile(r"DEADLINE_MISS\(")


def _norm(b):
    return b.replace(b"\r\n", b"\n")


def find_inputs(folder):
    """taskset.N.txt -> [(index, path)]. Skips rm./edf. expected files."""
    out = []
    if not os.path.isdir(folder):
        return out
    for f in sorted(os.listdir(folder)):
        if f.startswith("taskset.") and f.endswith(".txt"):
            parts = f.split(".")
            if len(parts) == 3:
                out.append((parts[1], os.path.join(folder, f)))
    return out


def find_expected(folder, algo, index):
    """Handles the taskset/tastkset typo that exists in the repo."""
    for spelling in ("taskset", "tastkset"):
        p = os.path.join(folder, f"{algo}.{spelling}.{index}.txt")
        if os.path.exists(p):
            return p
    return None


def classify(mine, theirs):
    """
    Work out WHY two outputs differ. Returns a list of category strings —
    a case can have more than one problem at once.
    """
    cats = []

    m_lines = _norm(mine).split(b"\n")
    t_lines = _norm(theirs).split(b"\n")

    # --- header comparison (first 5 lines) ---
    m_head, t_head = m_lines[:5], t_lines[:5]

    for i, (a, b) in enumerate(zip(m_head, t_head)):
        if a == b:
            continue
        if a.strip() == b.strip():
            cats.append(f"header_whitespace_line{i}")
        elif i == 1:
            cats.append("schedulability_verdict_wrong")
        elif i == 2:
            cats.append("utilization_value_wrong")
        elif i == 3:
            cats.append("bound_value_wrong")
        elif i == 4:
            cats.append("hyperperiod_value_wrong")
        else:
            cats.append(f"header_content_line{i}")

    # --- line ending mismatch (only visible pre-normalization) ---
    if (b"\r\n" in mine) != (b"\r\n" in theirs):
        cats.append("line_endings")

    # --- trace length ---
    m_body = [l for l in m_lines[6:] if l.strip() != b""]
    t_body = [l for l in t_lines[6:] if l.strip() != b""]

    if len(m_body) > len(t_body):
        # did the reference stop at a miss that we ran past?
        if t_body and MISS.search(t_body[-1].decode("utf8", "replace")):
            cats.append("did_not_stop_at_first_miss")
        else:
            cats.append("trace_too_long")
    elif len(m_body) < len(t_body):
        if t_body and MISS.search(t_body[-1].decode("utf8", "replace")):
            cats.append("trace_ends_before_miss_line")
        else:
            cats.append("trace_too_short")

    # --- per-line differences within the common prefix ---
    sched_diverge = 0
    space_only = 0
    for a, b in zip(m_body, t_body):
        if a == b:
            continue
        if a.split() == b.split():
            space_only += 1
        else:
            sched_diverge += 1

    if space_only:
        cats.append("trace_whitespace")
    if sched_diverge:
        cats.append("schedule_divergence")

    return cats or ["unclassified"]


def run_case(run_prefix, workdir, input_file, algo, expected_file, out_rel):
    """
    Run one (taskset, algo) case. Returns a result dict. The program's
    output stays at <workdir>/<out_rel> for the caller to keep or drop.
    """
    out_path = os.path.join(workdir, out_rel)

    res = {
        "algo": algo,
        "ran": False,
        "exit_code": None,
        "pass_raw": False,
        "pass_normalized": False,
        "categories": [],
        "stderr": "",
        "output_file": None,
    }

    try:
        proc = subprocess.run(
            run_prefix + ["-i", input_file, "-e", algo, "-o", out_path],
            cwd=workdir, capture_output=True, text=True, timeout=60,
        )
        res["ran"] = True
        res["exit_code"] = proc.returncode
        res["stderr"] = proc.stderr[-1500:]
    except subprocess.TimeoutExpired:
        res["categories"] = ["timeout"]
        res["stderr"] = "timed out after 60s (possible infinite loop)"
        if os.path.exists(out_path):     # keep a partial trace
            res["output_file"] = out_rel.replace(os.sep, "/")
        return res
    except Exception as e:
        res["categories"] = ["crashed"]
        res["stderr"] = str(e)[:1500]
        return res

    if not os.path.exists(out_path):
        res["categories"] = ["no_output_file"]
        return res
    res["output_file"] = out_rel.replace(os.sep, "/")

    with open(out_path, "rb") as f:
        mine = f.read()
    with open(expected_file, "rb") as f:
        theirs = f.read()

    res["pass_raw"] = mine == theirs
    res["pass_normalized"] = _norm(mine) == _norm(theirs)

    if not res["pass_normalized"]:
        res["categories"] = classify(mine, theirs)
    elif not res["pass_raw"]:
        # The schedule is exactly right; ONLY the CRLF/LF convention
        # differs. Distinct from "line_endings", which classify() emits
        # alongside real content failures.
        res["categories"] = ["line_endings_only"]
    return res


def evaluate_all(run_prefix, workdir, taskset_root):
    """
    Walk the public / extended taskset folders and run everything.
    Returns (rows, summary).
    """
    rows = []
    os.makedirs(os.path.join(workdir, "outputs"), exist_ok=True)

    for label in ("public_tasksets", "extended_tasksets"):
        folder = os.path.join(taskset_root, label)
        for index, input_path in find_inputs(folder):
            for algo in ("rm", "edf"):
                expected = find_expected(folder, algo, index)
                if not expected:
                    continue
                r = run_case(run_prefix, workdir, input_path, algo,
                             expected,
                             os.path.join("outputs", f"{algo}_taskset{index}.txt"))
                r["set"] = label.replace("_tasksets", "")
                r["taskset"] = index
                rows.append(r)

    total = len(rows)
    summary = {
        "total": total,
        "passed_raw": sum(1 for r in rows if r["pass_raw"]),
        "passed_normalized": sum(1 for r in rows if r["pass_normalized"]),
        "by_category": {},
        "by_set": {},
    }

    for r in rows:
        for c in r["categories"]:
            # count over raw failures, so line_endings_only (which still
            # passes normalized) is visible in the histogram
            if not r["pass_raw"]:
                summary["by_category"][c] = summary["by_category"].get(c, 0) + 1
        s = r["set"]
        b = summary["by_set"].setdefault(
            s, {"total": 0, "passed": 0, "passed_raw": 0})
        b["total"] += 1
        if r["pass_normalized"]:
            b["passed"] += 1    # kept name: normalized, as before
        if r["pass_raw"]:
            b["passed_raw"] += 1

    return rows, summary

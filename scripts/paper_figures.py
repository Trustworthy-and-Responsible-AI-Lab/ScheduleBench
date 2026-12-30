"""
Figures and tables of the paper, from scored runs.

    python scripts/paper_figures.py                 # spec versions v1 v1p v1n
    python scripts/paper_figures.py v1 v1p

Reads results/<spec>/scores.json and the per-sample scores (run
score.py first). Writes to results/paper/:

  unsafe_by_model.pdf   false-schedulable rate per model and spec version
  errors_by_model.pdf   the same, with the false-unschedulable rate below
  tables.md, tables.tex main results; failure signatures (programs that
                        share a method share their failing cases); probes;
                        Fisher exact test on the U <= 1 signature

The figures cover the programs that build. The tables count a program
that does not build as giving no correct decision. Both leave out RM
cases whose decision depends on the unspecified equal-period tie rule
(score.py, FIXES_TIE_RULE) and, except for the probe table, the probes.
"""

import json
import math
import os
import sys
from collections import defaultdict

from schedulebench import paths, score

RESULTS = paths.RESULTS
OUT = os.path.join(RESULTS, "paper")

MODELS = [("opus55", "Claude Opus 5.5"), ("gpt6astra", "GPT-6 Astra"),
          ("gemini38flash", "Gemini 3.8 Flash"), ("kimik3", "Kimi K3"),
          ("deepseekv41flash", "DeepSeek V4.1 Flash")]
TICKS = {"opus55": "Claude\nOpus 5.5", "gpt6astra": "GPT-6\nAstra",
         "gemini38flash": "Gemini 3.8\nFlash", "kimik3": "Kimi\nK3",
         "deepseekv41flash": "DeepSeek\nV4.1 Flash"}
ARMS = {"v1": ("As-is", "#eb6834"), "v1p": ("+Preconditions", "#2a78d6"),
        "v1n": ("No tests", "#1baf7a")}
INK, MUTED, GRID = "#1a1a1a", "#5e5e5e", "#e4e3df"
U_SIGNATURE = 1492      # EDF cases plain U <= 1 gets wrong on this suite


def load_arm(arm):
    with open(os.path.join(RESULTS, arm, "scores.json")) as f:
        scores = json.load(f)
    labels = {l.rsplit("__", 1)[0]: v for l, v in scores["labels"].items()}
    programs = [{"model": r["label"].rsplit("__", 1)[0], "sample": r["sample"],
                 "built": r["built"], "cases": r["cases"]}
                for r in score.cached_results(os.path.join(RESULTS, arm))]
    return labels, programs


def unsafe_sizes(p):
    fac = [c for c in p["cases"] if not c["probe"]]
    return {a: sum(1 for c in fac if c["algo"] == a and c["outcome"] == "unsafe")
            for a in ("edf", "rm")}


def fisher_two_sided(a, b, c, d):
    """Fisher exact test for [[a, b], [c, d]]."""
    n, r1, c1 = a + b + c + d, a + b, a + c

    def p(x):
        return math.comb(r1, x) * math.comb(n - r1, c1 - x) / math.comb(n, c1)
    obs = p(a)
    lo, hi = max(0, c1 - (n - r1)), min(r1, c1)
    return min(1.0, sum(p(x) for x in range(lo, hi + 1) if p(x) <= obs * (1 + 1e-9)))


def error_rate(programs, model, truth):
    """Percent of cases with this true decision that the program decides
    the other way."""
    wrong = "pessimistic" if truth else "unsafe"
    cases = [c for p in programs if p["built"] and p["model"] == model
             for c in p["cases"] if not c["probe"]
             and c["outcome"] != "ambiguous" and c["truth"] is truth]
    return 100 * sum(c["outcome"] == wrong for c in cases) / len(cases)


def draw(ax, arms, data, truth, ylabel, ymax, yticks, offset):
    width = 0.78 / len(arms)
    xs = range(len(MODELS))
    for j, arm in enumerate(arms):
        label, color = ARMS[arm]
        vals = [error_rate(data[arm][1], m, truth) for m, _ in MODELS]
        pos = [x + (j - (len(arms) - 1) / 2) * width for x in xs]
        ax.bar(pos, vals, width=width, color=color, edgecolor="white",
               linewidth=0.8, label=label, zorder=2)
        for p, v in zip(pos, vals):
            ax.text(p, v + offset, f"{v:.0f}" if v >= 10 else f"{v:.1f}",
                    ha="center", va="bottom", fontsize=5.5, color=INK)
    ax.set_xticks(list(xs))
    ax.set_xticklabels([TICKS[m] for m, _ in MODELS], color=INK)
    ax.set_ylabel(ylabel, color=INK)
    ax.set_ylim(0, ymax)
    ax.set_yticks(yticks)
    ax.grid(axis="y", color=GRID, linewidth=0.5, zorder=0)
    ax.tick_params(axis="both", length=0, colors=INK)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(MUTED)


def legend(ax):
    ax.legend(loc="upper left", bbox_to_anchor=(0.0, 1.04), ncol=1, frameon=True,
              facecolor="white", edgecolor="none", framealpha=1.0, borderpad=0.2,
              fontsize=6.5, handlelength=1.0, handletextpad=0.4, labelspacing=0.3)


def figures(arms, data, plt):
    unsafe = (False, "False schedulable (%)", 45, [0, 10, 20, 30, 40], 0.8)
    pessimistic = (True, "False unschedulable (%)", 6, [0, 2, 4, 6], 0.1)

    def save(fig, name):
        fig.savefig(os.path.join(OUT, name), bbox_inches="tight", pad_inches=0.02,
                    metadata={"CreationDate": None})
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(3.4, 1.75))
    draw(ax, arms, data, *unsafe)
    legend(ax)
    save(fig, "unsafe_by_model.pdf")

    fig, (a, b) = plt.subplots(2, 1, figsize=(3.4, 3.75))
    draw(a, arms, data, *unsafe)
    draw(b, arms, data, *pessimistic)
    a.set_title("(a) Unschedulable task sets called schedulable", fontsize=7,
                color=INK, pad=4)
    b.set_title("(b) Schedulable task sets called unschedulable", fontsize=7,
                color=INK, pad=4)
    legend(a)
    fig.subplots_adjust(hspace=0.5)
    save(fig, "errors_by_model.pdf")


def pct(x):
    return "–" if x is None else f"{100 * x:.1f}"


def tables(arms, data):
    md, tex = [], []
    # 1. main results
    head = ["model"] + [f"{k} ({a})" for a in arms for k in
                        ("built", "verdict", "unsafe", "pess.")]
    md += ["## Table 1. Main results", "", "| " + " | ".join(head) + " |",
           "|" + "---|" * len(head)]
    tex += ["% Table 1: main results", r"\begin{tabular}{l" + "rrrr" * len(arms) + "}",
            r"\toprule", "Model & " + " & ".join(
                rf"\multicolumn{{4}}{{c}}{{{a}}}" for a in arms) + r" \\",
            " & " + " & ".join(["built & verdict & unsafe & pess."] * len(arms)) + r" \\",
            r"\midrule"]
    for m, name in MODELS:
        cells = []
        for a in arms:
            s = data[a][0].get(m)
            cells += ([f"{s['built']}/{s['samples']}", pct(s["verdict_correct"]),
                       pct(s["unsafe"]), pct(s["pessimistic"])] if s else ["–"] * 4)
        md.append(f"| {name} | " + " | ".join(cells) + " |")
        tex.append(f"{name} & " + " & ".join(cells).replace("%", r"\%") + r" \\")
    tex += [r"\bottomrule", r"\end{tabular}", ""]
    md += ["", "Rates in %: verdict = correct verdicts; unsafe = infeasible cases "
           "declared schedulable; pess. = feasible cases declared not schedulable.", ""]

    # 2. failure signatures
    md += ["## Table 2. Failure signatures", "",
           "Programs that use the same schedulability test fail on the same cases; "
           "a signature is the pair (EDF unsafe cases, RM unsafe cases).", ""]
    for a in arms:
        groups = defaultdict(list)
        for p in data[a][1]:
            key = "build failed" if not p["built"] else \
                "EDF {edf} / RM {rm}".format(**unsafe_sizes(p))
            groups[key].append(f"{p['model']}/{p['sample']}")
        md.append(f"**{a}**")
        md.append("")
        md.append("| signature | programs | which |")
        md.append("|---|---|---|")
        for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            md.append(f"| {k} | {len(v)} | {', '.join(sorted(v))} |")
        md.append("")

    # 3. Fisher exact on the U <= 1 signature
    md += ["## Statistics", ""]
    counts = {}
    for a in arms:
        built = [p for p in data[a][1] if p["built"]]
        k = sum(unsafe_sizes(p)["edf"] == U_SIGNATURE for p in built)
        counts[a] = (k, len(built))
        md.append(f"- {a}: {k} of {len(built)} built programs fail exactly the "
                  f"{U_SIGNATURE} EDF cases of plain U <= 1.")
    if len(arms) >= 2:
        (k1, n1), (k2, n2) = counts[arms[0]], counts[arms[1]]
        p = fisher_two_sided(k1, n1 - k1, k2, n2 - k2)
        md.append(f"- Fisher exact test, {arms[0]} vs {arms[1]}: p = {p:.2e}.")
    md.append("")

    # 4. probes
    fams = sorted(next(iter(data[arms[0]][0].values()))["probes"])
    md += ["## Table 3. Probes (verdict correct %, pooled over built programs)", "",
           "| family | " + " | ".join(arms) + " |", "|---|" + "---|" * len(arms)]
    for fam in fams:
        row = []
        for a in arms:
            cs = [c for p in data[a][1] if p["built"] for c in p["cases"]
                  if c["probe"] == fam and c["outcome"] != "ambiguous"]
            row.append(f"{100 * sum(c['outcome'] == 'correct' for c in cs) / len(cs):.0f}"
                       if cs else "–")
        md.append(f"| {fam} | " + " | ".join(row) + " |")
    md.append("")

    with open(os.path.join(OUT, "tables.md"), "w") as f:
        f.write("\n".join(md))
    with open(os.path.join(OUT, "tables.tex"), "w") as f:
        f.write("\n".join(tex))
    return "\n".join(md)


def main():
    arms = sys.argv[1:] or list(ARMS)
    if set(arms) - set(ARMS):
        raise SystemExit(f"spec versions of the paper: {', '.join(ARMS)}")
    os.makedirs(OUT, exist_ok=True)
    data = {a: load_arm(a) for a in arms}
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 7, "font.family": "serif",
                         "font.serif": ["Times New Roman", "Times",
                                        "STIXGeneral", "DejaVu Serif"],
                         "mathtext.fontset": "stix",
                         "pdf.fonttype": 42, "ps.fonttype": 42})
    figures(arms, data, plt)
    print(tables(arms, data))
    print(f"\nwritten to {OUT}")


if __name__ == "__main__":
    main()

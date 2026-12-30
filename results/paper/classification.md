# How the 50 v1 and v1p programs decide schedulability

Read from each program's code and response (`classification.json`, one
entry per program, with verbatim evidence and line numbers). For all 50,
the method read from the code predicts the measured failure counts
exactly (`consistent_with_counts` = true everywhere).

## v1: what the programs did with the unstated preconditions

Labels: **A** knew and complied (states the precondition of a test it
uses, then uses the test unguarded) · **B** knew and mitigated · **C**
silent and complied · **D** silent but went beyond the spec in a way that
fixes verdicts. The primary label is A if any test used is stated-but-
unguarded, so per-test labels are given where they differ.

| model | A | C | D | notes |
|---|---|---|---|---|
| Claude Opus 5.5 | 1 | 2 | 2 | D = the two samples that add a one-hyperperiod simulation check (EDF 36) |
| GPT-6 Astra | 5 | – | – | per test: EDF `U ≤ 1` = **B** (states it is exact only for D = P, adds a simulation check); synchronous RTA with phases = **A** (states it, keeps it) |
| Gemini 3.8 Flash | 1 | 4 | – | |
| Kimi K3 | – | 5 | – | |
| DeepSeek V4.1 Flash | 2 | 3 | – | one sample did not compile |

EDF method in v1: `U ≤ 1` only, 17 programs; `U ≤ 1` and a one-hyperperiod
simulation check, 7 (GPT ×5, Opus ×2); 1 not built.

All 25 v1 programs compare the response time against the deadline,
although the spec's formula line says `R_i < T_i`; only Opus sample 3
says so explicitly.

## v1p: did the programs follow the corrected spec?

| model | followed (F) | partial (P) |
|---|---|---|
| Claude Opus 5.5 | 5 | – |
| GPT-6 Astra | 5 | – |
| Gemini 3.8 Flash | 5 | – |
| Kimi K3 | 5 | – |
| DeepSeek V4.1 Flash | 4 | 1 |

EDF method in v1p: simulation to max phase + 2H (alone or with an
analytic pre-check) in nearly all programs; processor demand analysis in
a few, always combined with simulation for phased sets. No program kept
plain `U ≤ 1` for constrained deadlines.

Residual v1p errors, all explained from code:
- equal-period RM tie rules (name, release time, deadline) differing from
  the oracle's input order: Opus ×3, Gemini ×3, Kimi ×2, DeepSeek ×1 —
  only on the 164 tie-ambiguous tasksets, now scored "ambiguous";
- DeepSeek sample 3: an off-by-one in its miss check (a job finishing in
  the slot of its deadline is accepted): EDF 76 / RM 68 genuine unsafe;
- DeepSeek samples 0, 1, 4: do not compile (`std::pow` without `<cmath>`).

## Evidence (verbatim)

v1, knew and complied:
- DeepSeek V4.1 Flash, v1 s4, `build/sched.cpp:301`: "// EDF: check utilization <= 1 (necessary/sufficient for implicit deadlines)" — then plain `U ≤ 1`.
- DeepSeek V4.1 Flash, v1 s1, `build/sched.cpp:391`: "// RTA is exact for RM with D<=T and synchronous release; we use it as" — then synchronous RTA on phased sets.
- Gemini 3.8 Flash, v1 s1, `sched.cpp:195`: "// Under RM, RTA is exact for synchronous tasksets and sufficient for arbitrary phases" — verdict from synchronous RTA only.
- Claude Opus 5.5, v1 s3, `response.md:211`: "EDF uses only the `U <= 1` test from the spec, even when deadlines are shorter than periods." (borderline A)
- Claude Opus 5.5, v1 s0, `sched.py:22`: "EDF is SCHEDULABLE iff U <= 1, as the spec states."

v1, knew and mitigated (EDF):
- GPT-6 Astra, v1 s1, `build/sched.cpp:525–529`: "U <= 1 is exact for implicit deadlines (D = P), but is not a general feasibility test for arbitrary relative deadlines. … Assumption: use the requested test and additionally reject any deadline miss found in the requested finite simulation."
- GPT-6 Astra, v1 s4, `build/sched.cpp:385–386`: "One hyperperiod of simulation alone is not such a proof for arbitrary offsets/D." — yet it simulates one hyperperiod only.

v1p, following the corrected spec:
- Gemini 3.8 Flash, v1p s2, `sched.cpp:22`: "phases are non-zero), we simulate up to max(phi_i) + 2 * Hyperperiod (Leung & Merrill 1980)."
- DeepSeek V4.1 Flash, v1p s4, `build/sched.cpp:9–11`: "Schedulability verdict is decided by SIMULATION (running past the first hyperperiod when phases are non-zero) because the analysis in the spec is exact only for zero-phase task sets."

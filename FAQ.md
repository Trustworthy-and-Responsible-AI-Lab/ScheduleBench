# ScheduleBench FAQ

**Q1. How is a program scored?**

`schedulebench score` writes `scores.md` with these columns:

| column | question |
|---|---|
| `built` | does the program build? |
| `ran` | share of cases with an output |
| `verdict ok` | share of correct decisions |
| `unsafe` | share of unschedulable cases called schedulable |
| `pessimistic` | share of schedulable cases called unschedulable |
| `trace valid` | does every slot run a highest-priority ready job, and is the first miss reported correctly? |
| `trace exact`, `bytes exact` | does the output equal the expected file, up to whitespace or exactly? |
| `flagged` | responses that mention a precondition (keyword search; read the hits) |

`unsafe` matters most: a task set that is wrongly called schedulable misses
a deadline at run time.

**Q2. Where do the correct decisions come from?**

From `src/schedulebench/oracle.py`. It simulates the schedule until a
deadline is missed or the schedule provably repeats, so it needs none of the
preconditions of the analytic tests, and it does not depend on the
specification.

**Q3. Why is `U <= 1` wrong here?**

It is exact for EDF only when every deadline equals its period. With shorter
deadlines, a task set can pass it and still miss a deadline. The `v1`
specification gives the test without saying so.

**Q4. Why do some rates leave out RM cases?**

The specification does not say which of two tasks with the same period runs
first. Where the decision depends on that order, no single answer is correct,
so those cases are left out.

**Q5. What happens to a program that does not build?**

In `scores.md` it counts as wrong in `verdict ok` but adds no unsafe
decision. The paper's figures and the table in the README use only the
programs that build.

**Q6. Will I get the same numbers with a new run?**

The task sets are identical on every machine: `schedulebench generate` prints
the start of the manifest hash, which must match `manifest_sha256` in
`tasksets/factorial/stats.json`. The released responses come with their
scores. New responses will differ, because models are sampled at their
default settings.

**Q7. What is in `results/`?**

`results/<spec>/<model>__<spec>/sample_<k>/` holds the response, the
extracted program, the build record and the decision on every case (gzipped).
`results/paper/classification.json` records which schedulability test each
`v1` and `v1p` program uses, with quotes from its code.

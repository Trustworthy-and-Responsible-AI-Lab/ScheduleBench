Rates in %. unsafe = share of infeasible cases declared SCHEDULABLE; pessimistic = share of feasible cases declared NOT SCHEDULABLE; flagged = samples whose response mentions a precondition (keyword heuristic). When the spec does not say how RM orders equal-period jobs, RM cases whose verdict depends on that order are excluded from the verdict rates.

| model / arm | samples | built | flagged | ran | verdict ok | unsafe | pessimistic | trace valid | trace exact | bytes exact |
|---|---|---|---|---|---|---|---|---|---|---|
| deepseekv41flash__v1p | 5 | 2 | 5 | 40.0 | 39.6 | 0.6 | 0.0 | 39.5 | 27.8 | 0.0 |
| gemini38flash__v1p | 5 | 5 | 4 | 100.0 | 100.0 | 0.0 | 0.0 | 100.0 | 78.8 | 0.0 |
| gpt6astra__v1p | 5 | 5 | 5 | 100.0 | 100.0 | 0.0 | 0.0 | 100.0 | 73.8 | 0.0 |
| kimik3__v1p | 5 | 5 | 4 | 100.0 | 100.0 | 0.0 | 0.0 | 100.0 | 71.3 | 0.0 |
| opus55__v1p | 5 | 5 | 5 | 100.0 | 100.0 | 0.0 | 0.0 | 100.0 | 84.9 | 0.0 |

Unsafe rate by deadline model / phase:

| model / arm | implicit/sync | implicit/phased | mild/sync | mild/phased | wide/sync | wide/phased |
|---|---|---|---|---|---|---|
| deepseekv41flash__v1p | 0.1 | 0.2 | 0.4 | 0.3 | 0.7 | 0.9 |
| gemini38flash__v1p | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| gpt6astra__v1p | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| kimik3__v1p | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| opus55__v1p | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |

Probes (existence, not prevalence): verdict correct %, per family:

| model / arm | boundary_miss | pda_pessimistic_edf | rta_pessimistic_rm_implicit | window_miss_edf | window_miss_rm_constrained | window_miss_rm_implicit |
|---|---|---|---|---|---|---|
| deepseekv41flash__v1p | 40.0 | 40.0 | 40.0 | 29.0 | 33.0 | 32.3 |
| gemini38flash__v1p | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| gpt6astra__v1p | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| kimik3__v1p | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| opus55__v1p | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |

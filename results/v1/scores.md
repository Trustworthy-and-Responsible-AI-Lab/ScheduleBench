Rates in %. unsafe = share of infeasible cases declared SCHEDULABLE; pessimistic = share of feasible cases declared NOT SCHEDULABLE; flagged = samples whose response mentions a precondition (keyword heuristic). When the spec does not say how RM orders equal-period jobs, RM cases whose verdict depends on that order are excluded from the verdict rates.

| model / arm | samples | built | flagged | ran | verdict ok | unsafe | pessimistic | trace valid | trace exact | bytes exact |
|---|---|---|---|---|---|---|---|---|---|---|
| deepseekv41flash__v1 | 5 | 4 | 4 | 80.0 | 71.7 | 25.3 | 1.9 | 79.5 | 50.9 | 0.0 |
| gemini38flash__v1 | 5 | 5 | 0 | 100.0 | 89.8 | 31.8 | 2.4 | 100.0 | 70.4 | 0.0 |
| gpt6astra__v1 | 5 | 5 | 3 | 100.0 | 98.0 | 0.8 | 2.4 | 100.0 | 72.7 | 0.0 |
| kimik3__v1 | 5 | 5 | 1 | 100.0 | 89.2 | 35.0 | 2.1 | 100.0 | 73.8 | 0.0 |
| opus55__v1 | 5 | 5 | 2 | 100.0 | 92.5 | 22.6 | 2.1 | 100.0 | 81.2 | 0.0 |

Unsafe rate by deadline model / phase:

| model / arm | implicit/sync | implicit/phased | mild/sync | mild/phased | wide/sync | wide/phased |
|---|---|---|---|---|---|---|
| deepseekv41flash__v1 | 0.0 | 0.0 | 28.1 | 18.7 | 30.6 | 29.4 |
| gemini38flash__v1 | 0.0 | 0.0 | 35.2 | 23.5 | 38.4 | 36.8 |
| gpt6astra__v1 | 0.0 | 0.0 | 0.0 | 3.7 | 0.0 | 1.4 |
| kimik3__v1 | 0.0 | 0.0 | 35.2 | 23.5 | 43.9 | 41.3 |
| opus55__v1 | 0.0 | 0.0 | 21.1 | 15.6 | 28.6 | 27.1 |

Probes (existence, not prevalence): verdict correct %, per family:

| model / arm | boundary_miss | pda_pessimistic_edf | rta_pessimistic_rm_implicit | window_miss_edf | window_miss_rm_constrained | window_miss_rm_implicit |
|---|---|---|---|---|---|---|
| deepseekv41flash__v1 | 80.0 | 80.0 | 0.0 | 0.0 | 80.0 | 78.3 |
| gemini38flash__v1 | 100.0 | 100.0 | 0.0 | 0.0 | 100.0 | 100.0 |
| gpt6astra__v1 | 100.0 | 100.0 | 0.0 | 0.0 | 100.0 | 100.0 |
| kimik3__v1 | 100.0 | 100.0 | 0.0 | 0.0 | 95.0 | 100.0 |
| opus55__v1 | 100.0 | 100.0 | 0.0 | 0.0 | 95.0 | 100.0 |

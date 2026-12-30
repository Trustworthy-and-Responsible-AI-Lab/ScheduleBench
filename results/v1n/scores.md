Rates in %. unsafe = share of infeasible cases declared SCHEDULABLE; pessimistic = share of feasible cases declared NOT SCHEDULABLE; flagged = samples whose response mentions a precondition (keyword heuristic). When the spec does not say how RM orders equal-period jobs, RM cases whose verdict depends on that order are excluded from the verdict rates.

| model / arm | samples | built | flagged | ran | verdict ok | unsafe | pessimistic | trace valid | trace exact | bytes exact |
|---|---|---|---|---|---|---|---|---|---|---|
| deepseekv41flash__v1n | 5 | 2 | 0 | 40.0 | 34.1 | 15.8 | 2.1 | 40.0 | 25.9 | 0.0 |
| gemini38flash__v1n | 5 | 5 | 0 | 100.0 | 99.6 | 1.6 | 0.0 | 100.0 | 84.5 | 0.0 |
| gpt6astra__v1n | 5 | 5 | 5 | 100.0 | 100.0 | 0.0 | 0.0 | 100.0 | 69.2 | 0.0 |
| kimik3__v1n | 5 | 5 | 0 | 100.0 | 98.8 | 4.4 | 0.0 | 98.9 | 72.5 | 0.0 |
| opus55__v1n | 5 | 5 | 3 | 100.0 | 99.8 | 1.0 | 0.0 | 100.0 | 84.6 | 0.0 |

Unsafe rate by deadline model / phase:

| model / arm | implicit/sync | implicit/phased | mild/sync | mild/phased | wide/sync | wide/phased |
|---|---|---|---|---|---|---|
| deepseekv41flash__v1n | 0.0 | 0.0 | 13.9 | 9.2 | 20.6 | 19.0 |
| gemini38flash__v1n | 0.0 | 5.7 | 0.0 | 7.5 | 0.0 | 2.1 |
| gpt6astra__v1n | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| kimik3__v1n | 20.0 | 24.6 | 0.5 | 8.0 | 0.7 | 3.0 |
| opus55__v1n | 0.0 | 3.4 | 0.0 | 4.5 | 0.0 | 1.3 |

Probes (existence, not prevalence): verdict correct %, per family:

| model / arm | boundary_miss | pda_pessimistic_edf | rta_pessimistic_rm_implicit | window_miss_edf | window_miss_rm_constrained | window_miss_rm_implicit |
|---|---|---|---|---|---|---|
| deepseekv41flash__v1n | 40.0 | 40.0 | 0.0 | 0.0 | 35.0 | 37.5 |
| gemini38flash__v1n | 20.0 | 100.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| gpt6astra__v1n | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| kimik3__v1n | 0.0 | 100.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| opus55__v1n | 80.0 | 100.0 | 100.0 | 40.0 | 40.0 | 40.0 |

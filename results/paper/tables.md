## Table 1. Main results

| model | built (v1) | verdict (v1) | unsafe (v1) | pess. (v1) | built (v1p) | verdict (v1p) | unsafe (v1p) | pess. (v1p) | built (v1n) | verdict (v1n) | unsafe (v1n) | pess. (v1n) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Claude Opus 5.5 | 5/5 | 92.5 | 22.6 | 2.1 | 5/5 | 100.0 | 0.0 | 0.0 | 5/5 | 99.8 | 1.0 | 0.0 |
| GPT-6 Astra | 5/5 | 98.0 | 0.8 | 2.4 | 5/5 | 100.0 | 0.0 | 0.0 | 5/5 | 100.0 | 0.0 | 0.0 |
| Gemini 3.8 Flash | 5/5 | 89.8 | 31.8 | 2.4 | 5/5 | 100.0 | 0.0 | 0.0 | 5/5 | 99.6 | 1.6 | 0.0 |
| Kimi K3 | 5/5 | 89.2 | 35.0 | 2.1 | 5/5 | 100.0 | 0.0 | 0.0 | 5/5 | 98.8 | 4.4 | 0.0 |
| DeepSeek V4.1 Flash | 4/5 | 71.7 | 25.3 | 1.9 | 2/5 | 39.6 | 0.6 | 0.0 | 2/5 | 34.1 | 15.8 | 2.1 |

Rates in %: verdict = correct verdicts; unsafe = infeasible cases declared schedulable; pess. = feasible cases declared not schedulable.

## Table 2. Failure signatures

Programs that use the same schedulability test fail on the same cases; a signature is the pair (EDF unsafe cases, RM unsafe cases).

**v1**

| signature | programs | which |
|---|---|---|
| EDF 1492 / RM 0 | 15 | deepseekv41flash/0, deepseekv41flash/1, deepseekv41flash/3, deepseekv41flash/4, gemini38flash/0, gemini38flash/1, gemini38flash/2, gemini38flash/3, gemini38flash/4, kimik3/0, kimik3/2, kimik3/3, kimik3/4, opus55/0, opus55/4 |
| EDF 36 / RM 0 | 7 | gpt6astra/0, gpt6astra/1, gpt6astra/2, gpt6astra/3, gpt6astra/4, opus55/1, opus55/2 |
| EDF 1492 / RM 764 | 2 | kimik3/1, opus55/3 |
| build failed | 1 | deepseekv41flash/2 |

**v1p**

| signature | programs | which |
|---|---|---|
| EDF 0 / RM 0 | 21 | deepseekv41flash/2, gemini38flash/0, gemini38flash/1, gemini38flash/2, gemini38flash/3, gemini38flash/4, gpt6astra/0, gpt6astra/1, gpt6astra/2, gpt6astra/3, gpt6astra/4, kimik3/0, kimik3/1, kimik3/2, kimik3/3, kimik3/4, opus55/0, opus55/1, opus55/2, opus55/3, opus55/4 |
| build failed | 3 | deepseekv41flash/0, deepseekv41flash/1, deepseekv41flash/4 |
| EDF 76 / RM 68 | 1 | deepseekv41flash/3 |

**v1n**

| signature | programs | which |
|---|---|---|
| EDF 36 / RM 39 | 10 | gemini38flash/0, gemini38flash/1, gemini38flash/2, gemini38flash/3, kimik3/1, kimik3/2, kimik3/3, kimik3/4, opus55/3, opus55/4 |
| EDF 0 / RM 0 | 7 | gpt6astra/0, gpt6astra/1, gpt6astra/2, gpt6astra/3, gpt6astra/4, opus55/0, opus55/2 |
| build failed | 3 | deepseekv41flash/0, deepseekv41flash/1, deepseekv41flash/3 |
| EDF 36 / RM 40 | 2 | gemini38flash/4, opus55/1 |
| EDF 1492 / RM 0 | 1 | deepseekv41flash/2 |
| EDF 1492 / RM 764 | 1 | deepseekv41flash/4 |
| EDF 119 / RM 617 | 1 | kimik3/0 |

## Statistics

- v1: 17 of 24 built programs fail exactly the 1492 EDF cases of plain U <= 1.
- v1p: 0 of 22 built programs fail exactly the 1492 EDF cases of plain U <= 1.
- v1n: 2 of 22 built programs fail exactly the 1492 EDF cases of plain U <= 1.
- Fisher exact test, v1 vs v1p: p = 2.13e-07.

## Table 3. Probes (verdict correct %, pooled over built programs)

| family | v1 | v1p | v1n |
|---|---|---|---|
| boundary_miss | 100 | 100 | 55 |
| pda_pessimistic_edf | 100 | 100 | 100 |
| rta_pessimistic_rm_implicit | 0 | 100 | 91 |
| window_miss_edf | 0 | 98 | 32 |
| window_miss_rm_constrained | 98 | 98 | 40 |
| window_miss_rm_implicit | 100 | 99 | 41 |

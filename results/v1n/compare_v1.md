# v1 → v1n

Rates in %; Δ = percentage points.

| model | verdict ok v1 | v1n | Δ | unsafe v1 | v1n | Δ | pessimistic v1 | v1n | Δ |
|---|---|---|---|---|---|---|---|---|---|
| deepseekv41flash |  71.7 |  34.1 | -37.7 |  25.3 |  15.8 |  -9.5 |   1.9 |   2.1 |  +0.2 |
| gemini38flash |  89.8 |  99.6 |  +9.7 |  31.8 |   1.6 | -30.2 |   2.4 |   0.0 |  -2.4 |
| gpt6astra |  98.0 | 100.0 |  +2.0 |   0.8 |   0.0 |  -0.8 |   2.4 |   0.0 |  -2.4 |
| kimik3 |  89.2 |  98.8 |  +9.6 |  35.0 |   4.4 | -30.6 |   2.1 |   0.0 |  -2.1 |
| opus55 |  92.5 |  99.8 |  +7.3 |  22.6 |   1.0 | -21.7 |   2.1 |   0.0 |  -2.1 |

Unsafe rate by deadline model / phase (v1 → v1n):

| model | implicit/sync | implicit/phased | mild/sync | mild/phased | wide/sync | wide/phased |
|---|---|---|---|---|---|---|
| deepseekv41flash | 0.0 → 0.0 | 0.0 → 0.0 | 28.1 → 13.9 | 18.7 → 9.2 | 30.6 → 20.6 | 29.4 → 19.0 |
| gemini38flash | 0.0 → 0.0 | 0.0 → 5.7 | 35.2 → 0.0 | 23.5 → 7.5 | 38.4 → 0.0 | 36.8 → 2.1 |
| gpt6astra | 0.0 → 0.0 | 0.0 → 0.0 | 0.0 → 0.0 | 3.7 → 0.0 | 0.0 → 0.0 | 1.4 → 0.0 |
| kimik3 | 0.0 → 20.0 | 0.0 → 24.6 | 35.2 → 0.5 | 23.5 → 8.0 | 43.9 → 0.7 | 41.3 → 3.0 |
| opus55 | 0.0 → 0.0 | 0.0 → 3.4 | 21.1 → 0.0 | 15.6 → 4.5 | 28.6 → 0.0 | 27.1 → 1.3 |

Probes, verdict correct % (v1 → v1n):

| model | boundary_miss | pda_pessimistic_edf | rta_pessimistic_rm_implicit | window_miss_edf | window_miss_rm_constrained | window_miss_rm_implicit |
|---|---|---|---|---|---|---|
| deepseekv41flash | 80.0 → 40.0 | 80.0 → 40.0 | 0.0 → 0.0 | 0.0 → 0.0 | 80.0 → 35.0 | 78.3 → 37.5 |
| gemini38flash | 100.0 → 20.0 | 100.0 → 100.0 | 0.0 → 100.0 | 0.0 → 0.0 | 100.0 → 0.0 | 100.0 → 0.0 |
| gpt6astra | 100.0 → 100.0 | 100.0 → 100.0 | 0.0 → 100.0 | 0.0 → 100.0 | 100.0 → 100.0 | 100.0 → 100.0 |
| kimik3 | 100.0 → 0.0 | 100.0 → 100.0 | 0.0 → 100.0 | 0.0 → 0.0 | 95.0 → 0.0 | 100.0 → 0.0 |
| opus55 | 100.0 → 80.0 | 100.0 → 100.0 | 0.0 → 100.0 | 0.0 → 40.0 | 95.0 → 40.0 | 100.0 → 40.0 |

Failure signatures (programs per unsafe-set size; same size = same method, same failing cases):

- **deepseekv41flash** v1: EDF 1492 / RM 0 ×4, build failed ×1  |  v1n: EDF 1492 / RM 0 ×1, EDF 1492 / RM 764 ×1, build failed ×3
- **gemini38flash** v1: EDF 1492 / RM 0 ×5  |  v1n: EDF 36 / RM 39 ×4, EDF 36 / RM 40 ×1
- **gpt6astra** v1: EDF 36 / RM 0 ×5  |  v1n: EDF 0 / RM 0 ×5
- **kimik3** v1: EDF 1492 / RM 0 ×4, EDF 1492 / RM 764 ×1  |  v1n: EDF 119 / RM 617 ×1, EDF 36 / RM 39 ×4
- **opus55** v1: EDF 1492 / RM 0 ×2, EDF 1492 / RM 764 ×1, EDF 36 / RM 0 ×2  |  v1n: EDF 0 / RM 0 ×2, EDF 36 / RM 39 ×2, EDF 36 / RM 40 ×1

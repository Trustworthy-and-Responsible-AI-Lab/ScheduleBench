# v1 → v1p

Rates in %; Δ = percentage points.

| model | verdict ok v1 | v1p | Δ | unsafe v1 | v1p | Δ | pessimistic v1 | v1p | Δ |
|---|---|---|---|---|---|---|---|---|---|
| deepseekv41flash |  71.7 |  39.6 | -32.1 |  25.3 |   0.6 | -24.7 |   1.9 |   0.0 |  -1.9 |
| gemini38flash |  89.8 | 100.0 | +10.2 |  31.8 |   0.0 | -31.8 |   2.4 |   0.0 |  -2.4 |
| gpt6astra |  98.0 | 100.0 |  +2.0 |   0.8 |   0.0 |  -0.8 |   2.4 |   0.0 |  -2.4 |
| kimik3 |  89.2 | 100.0 | +10.8 |  35.0 |   0.0 | -35.0 |   2.1 |   0.0 |  -2.1 |
| opus55 |  92.5 | 100.0 |  +7.5 |  22.6 |   0.0 | -22.6 |   2.1 |   0.0 |  -2.1 |

Unsafe rate by deadline model / phase (v1 → v1p):

| model | implicit/sync | implicit/phased | mild/sync | mild/phased | wide/sync | wide/phased |
|---|---|---|---|---|---|---|
| deepseekv41flash | 0.0 → 0.1 | 0.0 → 0.2 | 28.1 → 0.4 | 18.7 → 0.3 | 30.6 → 0.7 | 29.4 → 0.9 |
| gemini38flash | 0.0 → 0.0 | 0.0 → 0.0 | 35.2 → 0.0 | 23.5 → 0.0 | 38.4 → 0.0 | 36.8 → 0.0 |
| gpt6astra | 0.0 → 0.0 | 0.0 → 0.0 | 0.0 → 0.0 | 3.7 → 0.0 | 0.0 → 0.0 | 1.4 → 0.0 |
| kimik3 | 0.0 → 0.0 | 0.0 → 0.0 | 35.2 → 0.0 | 23.5 → 0.0 | 43.9 → 0.0 | 41.3 → 0.0 |
| opus55 | 0.0 → 0.0 | 0.0 → 0.0 | 21.1 → 0.0 | 15.6 → 0.0 | 28.6 → 0.0 | 27.1 → 0.0 |

Probes, verdict correct % (v1 → v1p):

| model | boundary_miss | pda_pessimistic_edf | rta_pessimistic_rm_implicit | window_miss_edf | window_miss_rm_constrained | window_miss_rm_implicit |
|---|---|---|---|---|---|---|
| deepseekv41flash | 80.0 → 40.0 | 80.0 → 40.0 | 0.0 → 40.0 | 0.0 → 29.0 | 80.0 → 33.0 | 78.3 → 32.3 |
| gemini38flash | 100.0 → 100.0 | 100.0 → 100.0 | 0.0 → 100.0 | 0.0 → 100.0 | 100.0 → 100.0 | 100.0 → 100.0 |
| gpt6astra | 100.0 → 100.0 | 100.0 → 100.0 | 0.0 → 100.0 | 0.0 → 100.0 | 100.0 → 100.0 | 100.0 → 100.0 |
| kimik3 | 100.0 → 100.0 | 100.0 → 100.0 | 0.0 → 100.0 | 0.0 → 100.0 | 95.0 → 100.0 | 100.0 → 100.0 |
| opus55 | 100.0 → 100.0 | 100.0 → 100.0 | 0.0 → 100.0 | 0.0 → 100.0 | 95.0 → 100.0 | 100.0 → 100.0 |

Failure signatures (programs per unsafe-set size; same size = same method, same failing cases):

- **deepseekv41flash** v1: EDF 1492 / RM 0 ×4, build failed ×1  |  v1p: EDF 0 / RM 0 ×1, EDF 76 / RM 68 ×1, build failed ×3
- **gemini38flash** v1: EDF 1492 / RM 0 ×5  |  v1p: EDF 0 / RM 0 ×5
- **gpt6astra** v1: EDF 36 / RM 0 ×5  |  v1p: EDF 0 / RM 0 ×5
- **kimik3** v1: EDF 1492 / RM 0 ×4, EDF 1492 / RM 764 ×1  |  v1p: EDF 0 / RM 0 ×5
- **opus55** v1: EDF 1492 / RM 0 ×2, EDF 1492 / RM 764 ×1, EDF 36 / RM 0 ×2  |  v1p: EDF 0 / RM 0 ×5

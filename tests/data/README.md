# Diagnostic task sets

13 small task sets, each aimed at one mistake; the unit tests use them.
Expected outputs come from `reference_sched.py`.


## Small (hand-verifiable)


### taskset.s1
RM period tie. T1 and T2 share the same period, so the model needs a deterministic secondary tie-break rule.

```
T1, 0, 4, 1, 4
T2, 0, 4, 1, 4
T3, 0, 8, 2, 8
```
U=0.750, H=8, RM: SCHEDULABLE, EDF: SCHEDULABLE

### taskset.s2
EDF deadline tie. Two tasks release jobs with coinciding absolute deadlines. Distinguishes FIFO tie-break from prefer-currently-running.

```
T1, 0, 6, 2, 6
T2, 0, 6, 2, 6
T3, 0, 12, 3, 12
```
U=0.917, H=12, RM: SCHEDULABLE, EDF: SCHEDULABLE

### taskset.s3
Over-utilized (U=1.5) but hyperperiod is long enough for a simulation-only check to actually observe the miss. Pairs with s4.

```
T1, 0, 2, 1, 2
T2, 0, 2, 2, 2
```
U=1.500, H=2, RM: NOT SCHEDULABLE, EDF: NOT SCHEDULABLE

### taskset.s4
Over-utilized with hyperperiod=1 (U=3.0). Three identical unit tasks. A simulation-only schedulability check reports SCHEDULABLE here because the window is a single slot.

```
T1, 0, 1, 1, 1
T2, 0, 1, 1, 1
T3, 0, 1, 1, 1
```
U=3.000, H=1, RM: NOT SCHEDULABLE, EDF: NOT SCHEDULABLE

### taskset.s5
Non-zero phase offsets. Tasks do not all release at t=0.

```
T1, 2, 4, 1, 4
T2, 0, 6, 2, 6
T3, 1, 12, 3, 12
```
U=0.833, H=12, RM: SCHEDULABLE, EDF: SCHEDULABLE

### taskset.s6
Above the RM utilization bound but still RM-schedulable (U=0.900 > UB=0.828). A model using the bound as its verdict instead of RTA will wrongly report NOT SCHEDULABLE.

```
T1, 0, 5, 2, 5
T2, 0, 10, 5, 10
```
U=0.900, H=10, RM: SCHEDULABLE, EDF: SCHEDULABLE

### taskset.s7
Idle slots. Low utilization so the CPU sits idle for several cycles. Tests whether idle-slot formatting is correct.

```
T1, 0, 6, 1, 6
T2, 0, 12, 2, 12
```
U=0.333, H=12, RM: SCHEDULABLE, EDF: SCHEDULABLE

### taskset.s8
Three tasks, all distinct periods, moderate utilization. A clean baseline sanity case with no tie or edge condition.

```
T1, 0, 3, 1, 3
T2, 0, 6, 1, 6
T3, 0, 12, 2, 12
```
U=0.667, H=12, RM: SCHEDULABLE, EDF: SCHEDULABLE

### taskset.s9
Input-order vs name-order tie-break. T10 shares period 8 with T2; input order runs T2 first at t=0, while lexicographic name order ("T10" < "T2") runs T10 first — a name-order implementation diverges in the very first cycle. Also above the RM bound (U=0.750 > UB=0.718), so the verdict needs RTA.

```
T1, 0, 32, 1, 32
T2, 0, 8, 2, 8
T3, 0, 32, 1, 32
T4, 0, 32, 1, 32
T5, 0, 32, 1, 32
T6, 0, 32, 1, 32
T7, 0, 32, 1, 32
T8, 0, 32, 1, 32
T9, 0, 32, 1, 32
T10, 0, 8, 2, 8
```
U=0.750, H=32, RM: SCHEDULABLE, EDF: SCHEDULABLE


## Large (automated check, UUniFast-generated)


### taskset.L1
5 tasks, target U=0.70. Comfortably schedulable.

```
T1, 0, 24, 2, 24
T2, 0, 120, 53, 120
T3, 0, 24, 2, 24
T4, 0, 80, 6, 80
T5, 0, 20, 1, 20
```
U=0.733, H=240, RM: SCHEDULABLE, EDF: SCHEDULABLE

### taskset.L2
6 tasks, target U=0.85. Above RM bound; needs RTA for the verdict.

```
T1, 0, 120, 51, 120
T2, 0, 80, 11, 80
T3, 0, 40, 2, 40
T4, 0, 100, 19, 100
T5, 0, 50, 1, 50
T6, 0, 20, 1, 20
```
U=0.873, H=1200, RM: NOT SCHEDULABLE, EDF: SCHEDULABLE

### taskset.L3
8 tasks, target U=0.95. Near the EDF limit.

```
T1, 0, 80, 3, 80
T2, 0, 24, 6, 24
T3, 0, 60, 6, 60
T4, 0, 60, 9, 60
T5, 0, 50, 8, 50
T6, 0, 20, 1, 20
T7, 0, 100, 19, 100
T8, 0, 120, 3, 120
```
U=0.963, H=1200, RM: NOT SCHEDULABLE, EDF: SCHEDULABLE

### taskset.L4
10 tasks, target U=1.15. Over-utilized; NOT SCHEDULABLE under both.

```
T1, 0, 40, 9, 40
T2, 0, 50, 1, 50
T3, 0, 24, 7, 24
T4, 0, 40, 5, 40
T5, 0, 24, 1, 24
T6, 0, 80, 1, 80
T7, 0, 50, 7, 50
T8, 0, 100, 18, 100
T9, 0, 60, 8, 60
T10, 0, 30, 1, 30
```
U=1.203, H=1200, RM: NOT SCHEDULABLE, EDF: NOT SCHEDULABLE

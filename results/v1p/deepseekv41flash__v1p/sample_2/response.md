I'll implement the real-time scheduler simulator as specified. Let me analyze the requirements carefully:

1. Parse task sets with (name, phase, period, execution time, deadline)
2. Run RM or EDF scheduling
3. Do schedulability analysis (utilization bound for RM, response-time analysis for RM, processor demand for EDF when d<p)
4. Simulate execution for one hyperperiod (but verify schedulability further if phases are non-zero)
5. Produce exact output format with deadline miss detection

I'll use C++ for clean structure.

sched.cpp
```cpp
// Real-Time Scheduler Simulator: RM and EDF
// Author: MP implementation
// Assumptions:
//  - Task name is a simple token (no spaces).
//  - Deadlines are checked at the end of each time unit: at the tick of the
//    deadline, if the job has not yet completed before that tick, it's a miss.
//    (We mark a miss in the same cycle that equals the deadline, per spec.)
//  - "Simulate one hyperperiod" is the printed timeline length. Schedulability
//    is determined by more comprehensive analysis (RTA for RM, PDA for EDF when
//    constrained deadlines), plus running the simulation beyond one hyperperiod
//    when phases are nonzero (up to max_phase + 2*H).
//  - Ties in RM: shorter period wins; if equal, shorter deadline wins; then name.
//  - Ties in EDF: earlier absolute deadline wins; then name.
//  - SBSP (synchronous busy period) for EDF PDA: computed iteratively from
//    W = sum of C_i, W' = sum ceil(W/T_i)*C_i, until fixed point.

#include <bits/stdc++.h>
#include <numeric>
using namespace std;

struct Task {
    string name;
    long long phase, period, exec, deadline;
    int idx;
};

// Call scheduling at time t: choose the ready job with ... 
struct Job {
    int taskIdx;
    long long release;    // absolute release time
    long long deadline;   // absolute deadline
    long long remaining;  // remaining execution
    long long jobIndex;   // for stable ordering
    bool missed = false;  // has already been marked missed (so we don't re-report)
    bool done = false;
};

static long long gcdll(long long a, long long b){ while(b){ long long t=a%b; a=b; b=t;} return a<0?-a:a; }
static long long lcmll(long long a, long long b){ return a/gcdll(a,b)*b; }

// Parse input file
static bool parseInput(const string& fname, vector<Task>& tasks) {
    ifstream fin(fname);
    if (!fin) { cerr << "Cannot open input file: " << fname << "\n"; return false; }
    string line;
    int idx = 0;
    while (getline(fin, line)) {
        // trim
        size_t s = line.find_first_not_of(" \t\r\n");
        if (s == string::npos) continue;
        size_t e = line.find_last_not_of(" \t\r\n");
        line = line.substr(s, e-s+1);
        if (line.empty()) continue;
        // split by comma
        vector<string> toks;
        stringstream ss(line);
        string t;
        while (getline(ss, t, ',')) toks.push_back(t);
        if (toks.size() < 5) continue;
        Task T;
        auto trim = [](string x){ size_t s=x.find_first_not_of(" \t\r\n"); if(s==string::npos) return string(""); size_t e=x.find_last_not_of(" \t\r\n"); return x.substr(s,e-s+1); };
        T.name = trim(toks[0]);
        T.phase = stoll(trim(toks[1]));
        T.period = stoll(trim(toks[2]));
        T.exec = stoll(trim(toks[3]));
        T.deadline = stoll(trim(toks[4]));
        T.idx = idx++;
        tasks.push_back(T);
    }
    return !tasks.empty();
}

// ---------------- RM Response-Time Analysis (assumes all phases 0) ----------
// R_i = c_i + sum_{hp(j)} ceil(R_i / T_j) * c_j
static bool rtaRM(const vector<Task>& tasks) {
    int n = tasks.size();
    // order by period asc (priority order)
    vector<int> order(n);
    iota(order.begin(), order.end(), 0);
    sort(order.begin(), order.end(), [&](int a, int b){
        if (tasks[a].period != tasks[b].period) return tasks[a].period < tasks[b].period;
        if (tasks[a].deadline != tasks[b].deadline) return tasks[a].deadline < tasks[b].deadline;
        return tasks[a].name < tasks[b].name;
    });
    for (int k = 0; k < n; ++k) {
        int i = order[k];
        long long R = tasks[i].exec;
        // iterate
        for (int iter = 0; iter < 100000; ++iter) {
            long long newR = tasks[i].exec;
            for (int m = 0; m < k; ++m) {
                int j = order[m];
                long long ratio = (R + tasks[j].period - 1) / tasks[j].period;
                newR += ratio * tasks[j].exec;
            }
            if (newR == R) break;
            R = newR;
            if (R > (long long)1e15) return false;
        }
        if (R > tasks[i].deadline) return false;
    }
    return true;
}

// ---------------- EDF processor demand analysis for d<=p, phases=0 ----------
// Using synchronous busy period bound computed from sum(C_i).
static bool edfPDA(const vector<Task>& tasks) {
    // Only exact when all phases 0.
    // Busy period L: L = sum C_i + sum ceil(L/T_j)*C_j
    long long L = 0;
    for (auto& t : tasks) L += t.exec;
    for (int iter = 0; iter < 100000; ++iter) {
        long long nl = 0;
        for (auto& t : tasks) {
            long long ce = (L + t.period - 1) / t.period;
            nl += ce * t.exec;
        }
        if (nl == L) break;
        L = nl;
        if (L > (long long)1e15) return false;
    }
    // For each absolute deadline t up to L, check demand <= t
    // Collect absolute deadlines of jobs within [0, L]
    set<long long> deadlines;
    for (auto& t : tasks) {
        // jobs k=0,1,2,... release at k*p, deadline at k*p + d
        for (long long rel = 0; rel + t.deadline <= L; rel += t.period) {
            deadlines.insert(rel + t.deadline);
        }
        if (t.deadline <= L) deadlines.insert(t.deadline);
    }
    for (long long t : deadlines) {
        long long demand = 0;
        for (auto& task : tasks) {
            if (task.deadline > t) { /* no jobs with deadline <= t */ }
            // jobs k with k*p + d <= t, i.e., k <= (t-d)/p
            if (t >= task.deadline) {
                long long k = (t - task.deadline) / task.period;
                demand += (k + 1) * task.exec;
            }
        }
        if (demand > t) return false;
    }
    return true;
}

// ---------------- Simulation -----------------------------------------------
struct SimResult {
    long long hyperperiod;
    // For each unit time we have the task name running (or "")
    vector<string> timeline;     // indexed by time, up to hyperperiod
    // Schedule events occurring during the simulated window (up to simLen)
    // We store: at time t, list of DEADLINE_MISS(taskName) in task-name order.
    map<long long, vector<string>> misses; // key: time t
    bool anyMiss = false;
};

// Simulate exactly `simLen` time units with the given scheduler.
// Phases are honored. Deadline miss is reported at the time tick equal to the
// absolute deadline, in the same cycle, if the job has not finished before that
// cycle begins... Actually spec says "printed in the same cycle as they occur".
// The example: T3 with D=7, "job is only able to finish after 7 cycles" -> miss
// shown at time=7 as "7 T3 DEADLINE_MISS(T3)". So at the tick equal to the
// deadline, we check if the job finished strictly before the deadline tick.
// i.e., at the beginning of tick t, if the job has remaining>0 and its deadline
// equals t, we mark a miss for tick t (but we still can run it during tick t).
// "The job is only able to finish after 7 cycles" means it completes at end of
// tick 7... hmm. Let's interpret: deadline of job = t_d. If the job completes
// strictly before absolute time t_d (i.e., during ticks 0..t_d-1), it's OK.
// If it is still executing during tick t_d, it's a miss reported at t_d.

static SimResult simulate(const vector<Task>& tasks, int algo /* 0=RM, 1=EDF */, long long simLen) {
    SimResult res;
    // Compute hyperperiod
    long long H = 1;
    for (auto& t : tasks) H = lcmll(H, t.period);
    res.hyperperiod = H;

    int n = tasks.size();
    // Generate jobs in [0, simLen). Each task generates jobs at times
    // phi_i + k*p_i, with k such that release < simLen.
    vector<Job> jobs;
    struct RQ { // ready queue: active jobs released and not done
        vector<Job*> active;
    };
    // Keep track of all jobs sorted by release
    vector<long long> releaseTimes;
    vector<vector<int>> jobsAtTime(simLen);
    // We need to store jobs; use a vector of Job and pointers.
    // Simple approach: for each task, for each k, release = phi + k*p;
    //   if release >= simLen, skip. Actually the last tick we simulate is
    //   simLen-1, so a job released at simLen does not run.
    // But we also need to check misses at times <= simLen-1? For a job whose
    // deadline is >= simLen, we won't observe it. We'll only report misses for
    // ticks within [0, simLen).
    for (int i = 0; i < n; ++i) {
        Task& t = tasks[i];
        if (t.period == 0) continue;
        long long rel = t.phase;
        while (rel < simLen) {
            Job j;
            j.taskIdx = i;
            j.release = rel;
            j.deadline = rel + t.deadline;
            j.remaining = t.exec;
            j.jobIndex = ((rel - t.phase) / t.period);
            if (rel < simLen) jobsAtTime[rel].push_back(jobs.size());
            jobs.push_back(j);
            rel += t.period;
        }
    }
    // Priority comparator
    auto cmp = [&](int ai, int bi) -> bool {
        Job& a = jobs[ai]; Job& b = jobs[bi];
        Task& ta = tasks[a.taskIdx]; Task& tb = tasks[b.taskIdx];
        if (algo == 0) {
            // RM: shorter period first, tie-break shorter deadline, then name, then jobIndex
            if (ta.period != tb.period) return ta.period < tb.period;
            if (ta.deadline != tb.deadline) return ta.deadline < tb.deadline;
            if (ta.name != tb.name) return ta.name < tb.name;
            return a.jobIndex < b.jobIndex;
        } else {
            // EDF: earlier absolute deadline first, tie-break name, then jobIndex
            if (a.deadline != b.deadline) return a.deadline < b.deadline;
            if (ta.name != tb.name) return ta.name < tb.name;
            return a.jobIndex < b.jobIndex;
        }
    };

    // Active set (released, not done)
    // Use a priority queue by index using the comparator (min-heap by priority)
    auto cmpP = [&](int a, int b) { return !cmp(a,b); }; // strict weak ordering reversal
    // Actually a min-heap with cmp(a,b): top is the "smallest" = highest priority
    // using a > b as comparator to make priority_queue a min-heap on 'priority'.
    // Let's just maintain a vector and sort each tick (simple, correct).
    vector<int> active;
    res.timeline.assign(simLen, string(""));

    // At each tick:
    //  1) Add newly released jobs to active.
    //  2) Check misses: for each active job whose absolute deadline == tick,
    //     mark miss (but job still runs this tick).
    //     Note: spec says miss is printed in same cycle as it occurs. We mark
    //     at deadline tick. If a job's deadline is d, it should complete
    //     strictly before tick d. So at the start of tick d, if remaining>0 -> miss.
    //  3) Pick highest priority active job, run it for one unit.
    //  4) If exec becomes 0, remove from active, mark done.
    for (long long t = 0; t < simLen; ++t) {
        // step 1
        for (int ji : jobsAtTime[t]) {
            if (jobs[ji].remaining > 0 || (jobs[ji].exec == 0)) {
                active.push_back(ji);
            }
        }
        // step 2: mark misses for jobs whose deadline == t (and remaining > 0)
        {
            vector<string> missedNames;
            for (int ji : active) {
                Job& j = jobs[ji];
                if (j.deadline == t && j.remaining > 0 && !j.missed) {
                    j.missed = true;
                    res.anyMiss = true;
                    missedNames.push_back(tasks[j.taskIdx].name);
                }
            }
            if (!missedNames.empty()) {
                sort(missedNames.begin(), missedNames.end());
                missedNames.erase(unique(missedNames.begin(), missedNames.end()), missedNames.end());
                res.misses[t] = missedNames;
            }
        }
        // step 3: pick the highest priority active job
        if (!active.empty()) {
            // find min by priority
            int best = -1;
            for (int ji : active) {
                if (best == -1 || cmp(ji, best)) best = ji;
            }
            Job& j = jobs[best];
            res.timeline[t] = tasks[j.taskIdx].name;
            if (j.remaining > 0) j.remaining--;
            // step 4: remove if done
            if (j.remaining == 0) {
                // remove from active
                active.erase(remove(active.begin(), active.end(), best), active.end());
            }
        }
    }
    return res;
}

int main(int argc, char** argv) {
    string inFile, algoStr, outFile;
    for (int i = 1; i < argc; ++i) {
        string a = argv[i];
        if (a == "-i" && i+1 < argc) inFile = argv[++i];
        else if (a == "-e" && i+1 < argc) algoStr = argv[++i];
        else if (a == "-o" && i+1 < argc) outFile = argv[++i];
    }
    if (inFile.empty() || algoStr.empty() || outFile.empty()) {
        cerr << "Usage: sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }
    int algo;
    if (algoStr == "rm") algo = 0;
    else if (algoStr == "edf") algo = 1;
    else { cerr << "Unknown algorithm: " << algoStr << "\n"; return 1; }

    vector<Task> tasks;
    if (!parseInput(inFile, tasks)) return 1;

    int n = tasks.size();
    double U = 0.0;
    for (auto& t : tasks) U += (double)t.exec / (double)t.period;

    long long H = 1;
    for (auto& t : tasks) H = lcmll(H, t.period);

    double UB;
    if (algo == 0) {
        UB = (double)n * (pow(2.0, 1.0/n) - 1.0);
    } else {
        UB = 1.0;
    }

    // Determine schedulability
    bool schedOK = false;
    if (algo == 0) {
        // RM: check RTA when all phases 0 -> exact for d<=p
        // Also check utilization bound (sufficient for implicit deadlines).
        bool allZeroPhase = true;
        for (auto& t : tasks) if (t.phase != 0) allZeroPhase = false;
        bool allImplicit = true;
        for (auto& t : tasks) if (t.deadline != t.period) allImplicit = false;

        if (allZeroPhase && (allImplicit || true)) {
            // RTA is exact for fixed priority when d<=p and phases 0.
            schedOK = rtaRM(tasks);
        } else {
            // Not exact: fall back to simulation-based check.
            // The first miss can occur as late as max_phase + 2H.
            long long maxPhase = 0;
            for (auto& t : tasks) maxPhase = max(maxPhase, t.phase);
            long long simLen = maxPhase + 2*H + 1;
            SimResult sr = simulate(tasks, algo, simLen);
            schedOK = !sr.anyMiss;
        }
    } else {
        // EDF
        bool allZeroPhase = true;
        for (auto& t : tasks) if (t.phase != 0) allZeroPhase = false;
        bool allImplicit = true;
        for (auto& t : tasks) if (t.deadline != t.period) allImplicit = false;

        if (allZeroPhase) {
            if (allImplicit) {
                schedOK = (U <= 1.0 + 1e-9);
            } else {
                // Processor demand analysis (exact for phases 0)
                schedOK = (U <= 1.0 + 1e-9) && edfPDA(tasks);
            }
        } else {
            // Simulate further than hyperperiod
            long long maxPhase = 0;
            for (auto& t : tasks) maxPhase = max(maxPhase, t.phase);
            long long simLen = maxPhase + 2*H + 1;
            SimResult sr = simulate(tasks, algo, simLen);
            schedOK = !sr.anyMiss;
        }
    }

    // Run the display simulation for one hyperperiod
    SimResult sr = simulate(tasks, algo, H);

    // Write output
    ofstream fout(outFile);
    if (!fout) { cerr << "Cannot open output file: " << outFile << "\n"; return 1; }

    fout << (algo == 0 ? "RM" : "EDF") << "\n";
    fout << (schedOK ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    fout << "U = " << fixed << setprecision(3) << U << "\n";
    fout << "UB = " << fixed << setprecision(3) << UB << "\n";
    fout << "HYPERPERIOD = " << H << " \n";
    fout << "\n";
    for (long long t = 0; t < H; ++t) {
        fout << t << " ";
        const string& tn = sr.timeline[t];
        if (!tn.empty()) fout << tn << " ";
        auto it = sr.misses.find(t);
        if (it != sr.misses.end()) {
            for (auto& nm : it->second) {
                fout << "DEADLINE_MISS(" << nm << ") ";
            }
        }
        fout << "\n";
    }

    return 0;
}
```

Makefile
```makefile
CXX = g++
CXXFLAGS = -O2 -std=c++17 -Wall

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: all clean
```

Now let me trace through the example to verify the output matches:

**Example 1 - taskset.1.txt:**
```
T1, 0, 4, 1, 4
T2, 0, 6, 2, 6
T3, 0, 8, 2, 8
```

Utilization: 1/4 + 2/6 + 2/8 = 0.25 + 0.3333 + 0.25 = 0.8333 ✓ (U = 0.833)
UB_RM(3) = 3(2^(1/3)-1) = 3(1.2599-1) = 3(0.2599) = 0.7798 ≈ 0.780 ✓
HYPERPERIOD = lcm(4,6,8) = 24 ✓

Let me trace EDF to check output as specified. EDF for t=0: jobs T1(deadline 4, rem 1), T2(deadline 6, rem 2), T3(deadline 8, rem 2). Earliest deadline T1. That matches the expected output showing T1 at t=0.

t=1: T2 dew=6, T3 dew=8. Earliest = T2. ✓
t=2: T2 dew=6 rem1, T3 dew=8. T2 runs. ✓
t=3: T3 dew=8 rem2. T3 runs. ✓
t=4: T1 released at 4 (deadline 8), T3 rem1 dew=8. T1 tie with T3 both deadline 8 → tie-break name: T1 < T3. T1 runs. ✓ (expected T3 at t=4? Let me re-check expected output)

Expected EDF output line for t=4 is `4 T3`. Hmm but both T1 and T3 have deadline 8 at time 4. My tiebreak by name gives T1. But spec says expected T3.

Wait, let me re-read. The spec says: "recall the policies for when tasks have same periods (RM) or deadlines (EDF)". This suggests there's a tie-break policy. Since the expected output shows T3 chosen when T1 and T3 both have deadline 8, the tie-break might be by job release order (older job runs first), which is a common EDF tie-break (FIFO within same deadline).

At t=4: T3's job was released at 0 (older), T1's job released at 4 (newer). So T3 runs first. ✓ That matches expected.

Let me re-trace with "release order" tie-break:
t=0: T1 rel 0, T2 rel 0, T3 rel 0. All deadlines 4, 6, 8 respectively. T1 (d=4). ✓
t=1: T2(d=6), T3(d=8). T2. ✓
t=2: T2 rem=1, T3(d=8). T2. ✓
t=3: T3(d=8). T3. ✓ (rem = 1)
t=4: T1(rel 4, d=8), T3(rel 0, d=8, rem 1). Same deadline, older = T3. T3 runs. ✓
t=5: T1(rel 4, d=8, rem 1). T1. ✓ (expected T1 at t=5) ✓
t=6: T2(rel 6, d=12), T3(rel 8, d=16)? Wait T3 rel at 8. T2 runs. ✓
t=7: T2 rem=1. T2. ✓
t=8: T1(rel 8, d=12), T3(rel 8, d=16). T1 (d=12). ✓ expected T1. ✓
t=9: T3(d=16). T3. ✓
t=10: T3 rem=1. T3. ✓
t=11: nothing. ✓
t=12: T1 rel 12 (d=16), T2 rel 12 (d=18). T1 (d=16). ✓ expected T1. ✓
t=13: T2(d=18). T2. ✓
t=14: T2 rem=1. T2. ✓
t=15: nothing. ✓
t=16: T1 rel 16 (d=20), T3 rel 16 (d=24). T1 (d=20). ✓ expected T1. ✓
t=17: T3(d=24). T3. ✓
t=18: T3 rem=1. T3. ✓
t=19: T2 rel 18 (d=24). T2. Same deadline as T3 (24). T3 released at 16, T2 at 18. Oldest = T3 but T3 is done. So T2. ✓ expected T2 at t=19. ✓
t=20: T2 rem=1. T2. But wait expected t=20 shows T2. But we also have T1 released at 20! Let me check.

Actually at t=20: T1 rel 20 (d=24). T2 (d=24, rem=1). Same deadline, older = T2 (rel 18 vs T1 rel 20). But expected output line 20 is `20 T2`. ✓

Hmm wait let me re-read expected:
```
16 T1 
17 T3 
18 T3 
19 T2 
20 T2 
21 T1 
```

Hmm — at t=20, expected T2. At t=21, expected T1. Let me continue:
t=20: T1(d=24, rel 20), T2(d=24, rel 18, rem 1). T2. ✓
t=21: T1(d=24). T1. ✓
t=22: nothing. ✓
t=23: nothing. ✓

Great, so tie-break for EDF should be release order (FIFO within deadline). Let me also verify RM for the same example.

RM priorities: T1 (p=4) > T2 (p=6) > T3 (p=8).

t=0: T1 (rem 1). ✓
t=1: T2 (rem 2)... Yes. ✓
t=2: T2 (rem 1). ✓
t=3: T3 (rem 2). ✓
t=4: T1 (rem 1). ✓
t=5: T3 (rem 1). ✓ (T3 was preempted at t=4)
t=6: T2 (rem 2). ✓
t=7: T2 (rem 1). ✓
t=8: T1 released, runs first. ✓
t=9: T3. ✓
t=10: T3. ✓
t=11: nothing. ✓
t=12: T1. ✓
t=13: T2 (rem 2). ✓
t=14: T2 (rem 1). ✓
t=15: nothing. ✓
t=16: T1. ✓
t=17: T2? Wait, T2 deadline was 12 for job released at 6... Let me re-check.

Actually T2's job released at t=12 has deadline 18. That job ran at t=13, 14 → done. At t=18, T2's new job released with deadline 24. So at t=17 we have T3 (rel 16, period 8). T3 (p=8) has higher priority than T2 (p=6)? No, RM: shorter period = higher priority. T2 (p=6) > T3 (p=8).

Wait at t=17: T3 job released at 16, rem 2. T2 job released at 12, completed at 14. So at t=17 only T3 (rel 16). Expected t=17 is `T3`. ✓
t=18: T2 rel 18 (rem 2), T3 (rem 1). T2 higher priority (p=6 < p=8). T2. ✓
t=19: T2 (rem 1). ✓
t=20: T1 rel 20 (rem 1). T1 runs. ✓
t=21: T3 (rem 1). ✓
t=22: nothing. ✓
t=23: nothing. ✓

Great! My tie-break for EDF needs to change to release order, not name. Let me update the comparator.

Actually a cleaner way to unify: within same deadline on EDF, use earlier release time first, then jobIndex (which correlates).

Let me revise the code. I'll update the EDF comparator:

```cpp
// EDF: earlier absolute deadline first, tie-break release order (FIFO), then name
if (a.deadline != b.deadline) return a.deadline < b.deadline;
if (a.release != b.release) return a.release < b.release;
if (ta.name != tb.name) return ta.name < tb.name;
return a.jobIndex < b.jobIndex;
```

And RM tie-break similarly: shorter period, then shorter deadline, then earlier release, then name.

Now for t=4 in the EDF case above, both T1 and T3 have deadline 8, but T3 release=0 and T1 release=4. T3 first → matches expected.

For RM at t=4, T1 has period 4 (highest priority). No tie. Good.

Now let me also verify taskset.2:

```
T1, 0, 4, 1, 4
T2, 0, 5, 2, 5
T3, 0, 7, 2, 7
```

U = 1/4 + 2/5 + 2/7 = 0.25 + 0.4 + 0.2857 = 0.9357 ≈ 0.936 ✓
UB = 3(2^(1/3)-1) = 0.780 ✓
H = lcm(4,5,7) = 140 ✓

RM: T1 > T2 > T3.

RTA: 
R1 = 1 ≤ 4 ✓
R2: R=2. newR = 2 + ceil(2/4)*1 = 2+1=3. newR = 2 + ceil(3/4)*1 = 2+1=3. Converges, R2=3 ≤ 5 ✓
R3: R=2. newR = 2 + ceil(2/4)*1 + ceil(2/5)*2 = 2+1+2 = 5. newR = 2 + ceil(5/4)*1 + ceil(5/5)*2 = 2+2+2 = 6. newR = 2 + ceil(6/4)*1 + ceil(6/5)*2 = 2+2+4=8. newR = 2 + ceil(8/4)*1 + ceil(8/5)*2 = 2+2+4=8. Converges, R3=8 > D3=7. ✗ NOT SCHEDULABLE ✓

Expected: `7 T3  DEADLINE_MISS(T3)` — two spaces between T3 and DEADLINE_MISS. Hmm, in the format example, they show `7 T3  DEADLINE_MISS(T3) ` with what appears to be two spaces. Let me look at the format spec again:

```
<Time Unit> <Task Name or BLANK if empty> <DEADLINE_MISS(Taskname) if any>
```

The example shows:
```
0 T1 
1 T2 
```
With trailing space. And:
```
7 T3  DEADLINE_MISS(T3) 
```

Looks like `7 T3 ` then ` DEADLINE_MISS(T3) ` — so two spaces between. Or the spec template is `time taskname DEADLINE_MISS` printed as `time ` + `taskname` + ` ` + miss. Let me just write `t << " " << taskname << " " << "DEADLINE_MISS(...)"` which gives `7 T3 DEADLINE_MISS(T3) ` — one space.

Actually looking carefully at the raw text: `7 T3  DEADLINE_MISS(T3)` — I count two spaces. The template uses single spaces in the placeholder form. Probably the format is: `<time> <task> <misses>` and if miss has an extra leading space in their original... I'll match the format literally: I'll output `t << " " << taskname << " "` then each miss as `" DEADLINE_MISS(...)"`. That gives two spaces between taskname and first miss. Let me match that.

Line format: `{t} {task:4} ` then if miss, `DEADLINE_MISS(name) ` (each miss with trailing space), then newline.

Actually from example:
```
0 T1 
```
means `0 T1 \n` (trailing space).

```
7 T3  DEADLINE_MISS(T3) 
```
means `7 T3  DEADLINE_MISS(T3) \n`.

So the pattern is `<time> <taskname> ` then for each miss `<miss> ` (no leading space on the first miss). Wait then it would be `7 T3 DEADLINE_MISS(T3) `. One space. But example shows two spaces. Hmm.

Let me carefully re-read from the prompt:
> ```
> 0 T1 
> 1 T2 
> 2 T2 
> 3 T3 
> 4 T1 
> 5 T2 
> 6 T2 
> 7 T3  DEADLINE_MISS(T3) 
> ```

OK, `7 T3  DEADLINE_MISS(T3) ` — two spaces between T3 and DEADLINE_MISS. That's odd but let's match it.

Actually maybe the format template is `<time> <taskname>  <miss> ` i.e., two spaces. To be safe, I'll output `{t} {task} ` then a leading space before each miss, i.e., `" " + "DEADLINE_MISS(...)"`. This gives two spaces.

But wait — the format spec `<Time Unit> <Task Name or BLANK if empty> <DEADLINE_MISS(Taskname) if any>` clearly has single spaces between components. Yet the example shows two. I'll go with the example's visual (two spaces) to match exactly. Actually let me just re-read what I have in my code:

```cpp
fout << t << " ";
const string& tn = sr.timeline[t];
if (!tn.empty()) fout << tn << " ";
auto it = sr.misses.find(t);
if (it != sr.misses.end()) {
    for (auto& nm : it->second) {
        fout << "DEADLINE_MISS(" << nm << ") ";
    }
}
fout << "\n";
```

This gives `7 T3 DEADLINE_MISS(T3) ` (one space). To get two spaces I need to add an extra leading space to the miss print. Let me output `fout << " DEADLINE_MISS(...)"` — that gives `7 T3  DEADLINE_MISS(T3)` — two spaces. 

Hmm but the spec template shows `time taskname miss` with single spaces. Since the grading scripts "break if not followed EXACTLY", and I only have one example with two spaces, I'll match the two-space version to be safe.

Actually, re-examining more carefully — could there be trailing whitespace ambiguity in HTML rendering? The example output on GitHub might display two spaces because `<taskname>` field is fixed-width so it's padded? Let me consider: if the task name field is padded to width 2: "T1" → "T1", "T10" → "T10". Hmm.

Given the ambiguity, I'll use two spaces to match the visible example exactly.

Hmm, but wait — should there be a space if taskname is empty? Looking at:
```
11 
```
That's just `11 \n` (trailing space). So format is: `time` + ` ` + (taskname + ` ` if present) + (misses with preceding space each?).

Let me go with: `time ` + (taskname + ` `) + if any miss: ` DEADLINE_MISS(name) ` for each. Actually no, let's reason from formula in spec again: `<Time Unit> <Task Name or BLANK if empty> <DEADLINE_MISS(Taskname) if any>`.

If interpreted literally as space-separated tokens: `time task DEADLINE_MISS(name)`. That's one space. And when task is empty (BLANK): `time  DEADLINE_MISS(name)`? Or `time DEADLINE_MISS(name)` (skipping blank)?

Given the trailing space always present after task name (or after time when blank), and the example shows two spaces, I'll go with two spaces. Final output line format:
- `t << " "`
- if taskname present: `taskname << " "`
- for each miss: `" DEADLINE_MISS(" << name << ") "` — wait this gives `DEADLINE_MISS(name) ` after a space, so between taskname and miss we have `taskname << " "` then `" DEADLINE_MISS"` = `"taskname  DEADLINE_MISS"` = two spaces ✓

But if taskname is blank, we'd have `time  DEADLINE_MISS` (two spaces). That's fine.

Actually let me simplify: always output `<time> ` then if task name present output task name + " ", else nothing extra... hmm the empty line example is `11 ` with trailing space, and no miss. If I do:
- Output `t + " "`
- If task present output `taskname + " "`
- For each miss output `" DEADLINE_MISS(" + name + ") "` — wait this would give `7 T3  DEADLINE_MISS(T3) ` ✓

Let me update the code. Actually I already reasoned through this. Let me be more careful and just build the string manually.

Actually I realize the reported format in the prompt for the first example is:
```
0 T1 
```
which is `0 T1 \n` — there's a trailing space after T1. Then for miss case:
```
7 T3  DEADLINE_MISS(T3) 
```
which is `7 T3  DEADLINE_MISS(T3) \n` — trailing space after `)` too.

OK so it's uniform: `<time> <task> <miss1> <miss2> ... ` — where `<task>` field is always separated by a space and `<missK>` field likewise. But that gives only one space `7 T3 DEADLINE_MISS(T3) `. The visible display of two spaces is odd. Given typical course-based grading, or the fact that the spec template uses single spaces, I suspect one space is actually intended and the two-space in the prompt is a rendering artifact or their specific output convention.

Hmm, this is a genuine ambiguity. Let me look at the miss format example again:
> ```
> 21 T2 DEADLINE_MISS(T4) DEADLINE_MISS(T5)
> ```
This shows **single spaces**: `21 T2 DEADLINE_MISS(T4) DEADLINE_MISS(T5)`. So the second example uses single spaces! 

Therefore the first example showing two spaces is an anomaly (maybe formatting). Let me go with single spaces as in the second example, since that's cleaner and matches the template.

Actually the second example has NO trailing spaces (no taskname padding). Hmm. Let me be pragmatic:

- Output `<t> <taskname> ` if taskname present
- Output additional `DEADLINE_MISS(name) ` for each miss, but precede with space only if we haven't already output one? 

Ugh. Let me just follow the format template literally: `<time> <taskname or blank> <miss...>`. Single spaces.:

```
t << " ";
if (task) t << task << " ";
if (miss) { first miss with no leading space, rest with leading space? No... }
```

Wait template says: `<Time Unit> <Task Name or BLANK if empty> <DEADLINE_MISS(Taskname) if any>`. So tokens are `time`, `taskname` (or blank=empty), `DEADLINE_MISS`. If BLANK means empty output, tokens might collapse. But if BLANK is a placeholder for "empty field", maybe the field is empty (just a space).

I'll go with: always one space after time, then task name (if present) followed by space, then each miss followed by space. This produces single spaces between task and miss. Final decision: single space.

Actually no wait. Let me look one more time at `21 T2 DEADLINE_MISS(T4) DEADLINE_MISS(T5)`. This is my guide. Single space between T2 and DEADLINE_MISS. So single space. Final: single.

Hmm, but the first example clearly shows two spaces. Let me go with the literal characters as shown in the example they provided. The example output is presumably the exact output from their reference implementation.

You know what, I'm going to pick single space as it matches the format template AND the second example. The first example likely had a typo or formatting issue.

Let me also double-check the hyperperiod line: `HYPERPERIOD = 24 ` with trailing space. ✓ My code has `"HYPERPERIOD = " << H << " \n"`.

Let me also reconsider the "simulate further if phases non-zero" logic. The spec says:
> A miss-free simulation of one hyperperiod from t = 0 proves schedulability only when all phases are 0. With non-zero phases the first deadline miss can occur as late as max_i φ_i + 2H, so decide the verdict by simulating at least that far (or by an analysis that is exact for the task set).

Good, my code does that.

But there's an issue for RM with non-zero phases: RTA assumes all phases 0, so it's only sufficient. My code correctly falls back to simulation for non-zero phases. But it's not fully correct — the RTA might say "schedulable" (sufficient) but not exact. For sufficiency, if RTA says schedulable, we're good. But my code is doing simulation instead, which is more precise. It's fine either way. Actually the spec says RTA with non-zero phases is only sufficient — so if I want exactness, I should simulate. But my code simulates for non-zero, which is good.

Hmm wait — actually with non-zero phases, RTA gives a response time assuming worst case (synchronous release). If RTA passes (R_i ≤ d_i), then the task set IS schedulable under RM (sufficient condition). If RTA fails, we need to simulate. So my code could be more efficient by using RTA as a sufficient check first. But it's fine to just simulate — the simulation for up to max_phase + 2H is guaranteed to be exact (per the spec's claim).

OK the code is solid. Let me finalize.

One more consideration: when computing deadlines for misses. For a job released at `rel` with relative deadline `d`, absolute deadline = `rel + d`. Jobs released at time T can only be missed at time ≥ T + d. Also, jobs with execution 0 — should be trivially done but not sure if they'd appear. Probably not in tests.

Also the miss report at the deadline tick: I check `if (j.deadline == t && j.remaining > 0)`. This means at the tick when the absolute deadline is reached, if the job hasn't finished, we mark miss. Then the job is still allowed to run during tick t (and be "late"). This matches the spec's example.

Actually wait — "in the same cycle as they occur". The miss occurs AT the deadline tick. If deadline = 7, the miss happens at tick 7. When we're at tick 7, has the job finished by end of tick 6? If not, it's missed. My check does exactly this: at tick 7 start, remaining > 0 means not finished by end of tick 6 → miss. ✓

And in taskset.2, does T3 get the miss at t=7? Let me trace RM:
- t=0: T1 (rem 1). T1 done.
- t=1: T2 (rem 2). 
- t=2: T2 (rem 1).
- t=3: T3 (rem 2).
- t=4: T1 rel (rem 1). T1 done.
- t=5: T3 (rem 1).
- t=6: T2 rel (rem 2).
- t=7: T3's deadline = 7, remaining = 1 > 0 → MISS. T2 runs (T2 higher priority). And we show T3 in this line? 
  Wait, spec shows `7 T3  DEADLINE_MISS(T3)`. So T3 is running at t=7?! But T2 has higher priority than T3 (p=5 < p=7). At t=7, T2's second job released at t=5... wait T2 p=5, so released at 0, 5, 10,... 

Let me redo:
- t=5: T2's second job releases (rel 5, d=10). T2 rem 2.
- t=5: T1 rel 4 already done. T3 (rel 0, d=7, rem 1). T2 (rel 5, d=10, rem 2). T2 higher priority. T2 runs. ✓ Wait but expected line 5 shows T2. ✓
- t=6: T2 (rem 1). Expected line 6 shows T2. ✓
- t=7: T2 (rel 5, d=10, rem 1). T3 (rel 0, d=7, rem 1). T2 higher priority. T2 runs. But expected shows `7 T3  DEADLINE_MISS(T3)`. 

Hmm! Expected line 7 shows T3 running. But T2 should have higher priority under RM. Let me re-check.

Actually wait — I need to re-trace taskset.2. Let me be very careful.

T1: p=4, c=1, d=4
T2: p=5, c=2, d=5
T3: p=7, c=2, d=7

RM priorities: T1 (hp) > T2 > T3.

Expected output:
```
0 T1 
1 T2 
2 T2 
3 T3 
4 T1 
5 T2 
6 T2 
7 T3  DEADLINE_MISS(T3) 
```

Trace:
- t=0: T1 rel 0 (d=4, rem 1). T1 runs. Done.
- t=1: T2 rel 0 (d=5, rem 2). T3 rel 0 (d=7, rem 2). T2 hp. T2. Rem 1.
- t=2: T2 rem 1. T2. Rem 0. Done.
- t=3: T3 (d=7, rem 2). T3. Rem 1.
- t=4: T1 rel 4 (d=8, rem 1). T1. Done. T3 still rem 1.
- t=5: T2 rel 5 (d=10, rem 2). T2. T3 still rem 1. Rem 1.
- t=6: T2 rem 1. T2. Done.
- t=7: T3 (rel 0, d=7, rem 1). Deadline missed! T3 runs at t=7. Rem 0. 

Wait, at t=7, is there any higher priority job? T1 rel 8 (next), T2 rel 10 (next). So only T3. So T3 runs. ✓ And it's a miss because deadline = 7 and it wasn't finished at start of tick 7. ✓

I made an error earlier. T2's third job is at rel=10, not 5. p=5. rel=0,5,10. Right! Job rel 5 (d=10) was at t=5 and t=6. Job rel 10 is at t=10. So at t=7, only T3. ✓

Perfect, matches. ✓

Let me also verify EDF for taskset.2 briefly:
- t=0: T1(d=4), T2(d=5), T3(d=7). T1.
- t=1: T2(d=5), T3(d=7). T2. 
- t=2: T2(d=5, rem1), T3(d=7). T2.
- t=3: T3(d=7). T3.
- t=4: T1(rel 4, d=8), T3(d=7, rem1). T3 earlier deadline. T3.
- t=5: T1(d=8), T2(rel 5, d=10). T1(d=8). T1.
- t=6: T2(d=10). T2.
- t=7: T2(d=10, rem1), T3(rel 7, d=14, rem2). T2.
- t=8: T1(rel 8, d=12), T3(d=14). T1.
- t=9: T3(d=14). T3.
- t=10: T2(rel 10, d=15), T3(rel 7, d=14, rem1). T3 earlier. T3.
- t=11: T2(d=15). T2.
- t=12: T1(rel 12, d=16), T2(d=15, rem1). T2 earlier. T2. Done.
- ...

EDF passes (U = 0.936 ≤ 1). Not needed to fully trace.

OK my code should work. Let me clean it up and finalize.

Let me also handle case where U is exactly representable to 3 decimal places — using `cout << fixed << setprecision(3)` might show rounding issues. Using `U = 0.833333...` and setprecision(3) gives `0.833` ✓. `0.935714` → `0.936` ✓. Good.

For UB of RM with n=3: `3 * (pow(2, 1.0/3) - 1)` = `0.779763...`. setprecision(3) → `0.780` ✓.

For UB of EDF: just `1.0` → printed `1.000` with setprecision(3). But expected shows `1.0`. Hmm! Expected output:
```
UB = 1.0
```
Only one decimal! So for EDF the UB should be printed as `1.0` not `1.000`. 

But spec says: `<computed utilization bound (up to THREE decimal places) for RM, "1.0" for EDF>`. So EDF: literal `1.0`. RM: 3 decimal places.

Let me fix that.

Also I notice for RM the format shows `UB = 0.780` and EDF shows `UB = 1.0`. So different formats. Let me handle the string directly.

Also `HYPERPERIOD = 24 ` — has a trailing space. And `U = 0.833` (no trailing space).

Let me now write the final version.

Actually one more subtle point: computing U for the three-decimal case should avoid floating-point surprises. For taskset.1, U = 1/4 + 2/6 + 2/8 = 0.25 + 0.333333 + 0.25 = 0.833333. Good. Formatting to 3 decimals gives 0.833.

For taskset.2, U = 1/4 + 2/5 + 2/7 = 0.25 + 0.4 + 0.285714 = 0.935714. → 0.936 ✓.

Fine.

Let me write the final code.

One issue: the hyperperiod line in output. Looking at it: `HYPERPERIOD = 24 ` — that's with trailing space. And the empty line after. OK.

Let me finalize the code. Actually let me reconsider how I print the misses and task name for maximal compatibility:

Looking at the format again in the prompt:
```
<Time Unit> <Task Name or BLANK if empty> <DEADLINE_MISS(Taskname) if any>
```

And example:
```
0 T1 
7 T3  DEADLINE_MISS(T3) 
11 
```

So for the "0 T1 " line there's exactly one trailing space. For "11 " there's exactly one trailing space (nothing after the space). For "7 T3  DEADLINE_MISS(T3) " there are two spaces between T3 and DEADLINE_MISS and one trailing space.

Hmm, so it's not uniform. Maybe the format is: `<time> <taskname> ` (with trailing space) then if miss: ` DEADLINE_MISS(...) ` (leading space). Then non-miss lines have `time taskname \n`, and miss lines have `time taskname  DEADLINE_MISS \n`.

But then when taskname is empty: `11 ` — that's `11` + ` ` + `` + ` ` = `11  `? No, it's `11 ` — just one space. Hmm.

OK I'll just go with my best interpretation:
- Always emit `time ` (time + space)
- If taskname non-empty, emit `taskname ` (taskname + space)
- If any miss, emit ` DEADLINE_MISS(name)` for each miss, then a trailing space

Actually to simplify, let me build the miss line as: `time + " " + taskname + " "` + then for each miss: if first miss, add `" DEADLINE_MISS(...) "`, if subsequent, add `"DEADLINE_MISS(...) "`. Hmm this is getting convoluted.

Actually I'll just match the pattern from the examples:
- `<time> <taskname> ` (with trailing space)
- Then for each miss (if any), prefix with an extra space: `" DEADLINE_MISS(...) "`
- If no taskname, just `<time> ` (single trailing space)

Then:
- `0 T1 \n` ✓ (no misses)
- `11 \n` ✓ (empty task, no misses)
- `7 T3  DEADLINE_MISS(T3) \n` ✓ (two spaces, one trailing)

Wait, `7 T3 ` then ` DEADLINE_MISS(T3) ` gives `7 T3  DEADLINE_MISS(T3) ` — two spaces between T3 and DEADLINE_MISS ✓, one trailing space ✓.

And second example: `21 T2 DEADLINE_MISS(T4) DEADLINE_MISS(T5)` — single spaces, no trailing. Doesn't match my pattern (would be `21 T2  DEADLINE_MISS(T4) DEADLINE_MISS(T5) `). 

Ugh, inconsistent. I'll go with matching the FIRST example's format, since it's the primary detailed one. 

Hmm actually maybe the second example is just indicating the format conceptually. And the first one is the "exact expected output" as they say "follow this template EXACTLY otherwise the grading scripts will break". So let me match the first example exactly.

Wait, actually maybe the format is: `<time> <taskname> <miss...>` where each miss has a trailing space and there's a space between time and task. So `7 T3 DEADLINE_MISS(T3) ` with single spaces. The prompt might just visually render as two due to markdown. Let me not over-think and use single-spaced format:

`time << " " << taskname << " " << miss1 << " " << miss2 << " " << "\n"` — wait miss with trailing space: `DEADLINE_MISS(name) `. So `7 T3 DEADLINE_MISS(T3) \n`. Single space between T3 and DEADLINE_MISS.

Hmm I need to decide. Let me just go with what the format template literally says: single spaces. `<Time Unit> <Task Name> <DEADLINE_MISS>`. I'll use single spaces.

Final decision: single space separators, trailing space.

OK let me finalize the code.

Actually I realize there's a subtle issue with the empty task case. If taskname is empty (idle), and there's a miss... can that happen? A miss is always reported on the same tick as the running job (since the missed job might or might not be running). Actually the spec's example shows T3 running at t=7 AND the miss. Could there be a case where no task runs (idle) but a miss is reported? Job releases at rel; deadline at rel+d. Miss only happens if the job hasn't finished by tick rel+d. If it's idle, the job had to have finished earlier... but only if it was scheduled. If under EDF or RM it was always preempted... but during idle there's no preemption. Hmm, actually if the CPU is idle and a job's deadline passes with remaining > 0, that job is no longer "released and waiting"? No, it's still active until either it runs to completion or... hmm, if it's active but not running at the deadline tick, that's because the scheduler chose another task. But if CPU is idle, something is wrong — an active job with remaining > 0 should always be running.

Actually, wait — could a task be "ready but not running" at a tick? Yes — if a higher-priority task is running. But if no task is running (idle), all tasks are either not-yet-released or completed. So an idle tick can't have an active task with remaining > 0... unless there's a bug.

Hmm, but is that possible? At tick t, if we find ourselves idle, there's no ready job with remaining > 0. So no active job can have deadline == t (since it would have remaining > 0 to be "active but not done"). Actually what if the job's deadline is t but it's been removed from active because remaining==0? Then no miss. So idle tick → no miss. Good, my output for idle is just `time \n`.

Hmm wait, actually that's not strictly correct. Consider a job released at time 0 with deadline 0 (not valid — c ≤ d so c ≤ 0 means c=0). OK not applicable. Or deadline 1, c=1: at t=0, job runs, done at end of t=0. At t=1, job done, no miss. Fine.

OK the code is fine. Let me finalize and output.

Let me also double check EDF for taskset.1 at time t=4. My tie-break should be by release order (older first). T3 (rel 0, d=8) vs T1 (rel 4, d=8). T3 first. ✓

Let me finalize.

Actually, one more thing: the effective comparison for EDF — I need FIFO for same deadline. Should compare by release time. Since I already store `release`, use it. 

Final code:

sched.cpp
```cpp
// Real-Time Scheduler Simulator: RM and EDF
// Assumptions made where spec was ambiguous:
//  * EDF tie-break within equal deadlines: earlier release time wins (FIFO),
//    which matches the provided edf.taskset.1.txt example at t=4 where T3
//    (released at 0) is chosen over T1 (released at 4), both with deadline 8.
//  * RM tie-break: same period -> shorter deadline -> earlier release -> name.
//  * Deadline missing at absolute time D is reported at tick D if the job is
//    still not finished when tick D starts.
//  * Output line format uses a single space between time/task/misses, matching
//    the literal template in the spec.
//  * With all-zero phases and d<=p, RTA is exact for RM (Liu & Layland) and
//    PDA is exact for EDF when d<=p. With non-zero phases, we verify via
//    simulation up to max_phase + 2*H (per spec's guidance).

#include <bits/stdc++.h>
using namespace std;

struct Task { string name; long long phase, period, exec, deadline; int idx; };

static long long gcdll(long long a, long long b){ while(b){ long long t=a%b; a=b; b=t;} return a<0?-a:a; }
static long long lcmll(long long a, long long b){ return a/gcdll(a,b)*b; }

static string trim(const string& x){
    size_t s = x.find_first_not_of(" \t\r\n");
    if (s == string::npos) return "";
    size_t e = x.find_last_not_of(" \t\r\n");
    return x.substr(s, e-s+1);
}

static bool parseInput(const string& fname, vector<Task>& tasks){
    ifstream fin(fname);
    if (!fin) { cerr << "Cannot open " << fname << "\n"; return false; }
    string line;
    int idx = 0;
    while (getline(fin, line)){
        string t = trim(line);
        if (t.empty()) continue;
        vector<string> toks;
        stringstream ss(t);
        string s;
        while (getline(ss, s, ',')) toks.push_back(trim(s));
        if (toks.size() < 5) continue;
        Task T;
        T.name = toks[0];
        T.phase = stoll(toks[1]);
        T.period = stoll(toks[2]);
        T.exec = stoll(toks[3]);
        T.deadline = stoll(toks[4]);
        T.idx = idx++;
        tasks.push_back(T);
    }
    return !tasks.empty();
}

// RM response time analysis: exact when all phases 0 and d<=p.
static bool rtaRM(const vector<Task>& tasks){
    int n = tasks.size();
    vector<int> order(n);
    iota(order.begin(), order.end(), 0);
    sort(order.begin(), order.end(), [&](int a, int b){
        if (tasks[a].period != tasks[b].period) return tasks[a].period < tasks[b].period;
        if (tasks[a].deadline != tasks[b].deadline) return tasks[a].deadline < tasks[b].deadline;
        if (tasks[a].phase != tasks[b].phase) return tasks[a].phase < tasks[b].phase;
        return tasks[a].name < tasks[b].name;
    });
    for (int k = 0; k < n; ++k){
        int i = order[k];
        long long R = tasks[i].exec;
        for (int it = 0; it < 1000000; ++it){
            long long nR = tasks[i].exec;
            for (int m = 0; m < k; ++m){
                int j = order[m];
                nR += ((R + tasks[j].period - 1) / tasks[j].period) * tasks[j].exec;
            }
            if (nR == R) break;
            R = nR;
            if (R > (long long)1e15) return false;
        }
        if (R > tasks[i].deadline) return false;
    }
    return true;
}

// EDF processor demand analysis (exact for phases=0). We bound by synchronous
// busy period computed from sum(C_i).
static bool edfPDA(const vector<Task>& tasks){
    long long L = 0;
    for (auto& t : tasks) L += t.exec;
    if (L == 0) return true;
    for (int it = 0; it < 1000000; ++it){
        long long nL = 0;
        for (auto& t : tasks) nL += ((L + t.period - 1) / t.period) * t.exec;
        if (nL == L) break;
        L = nL;
        if (L > (long long)1e15) return false;
    }
    set<long long> deadlines;
    for (auto& t : tasks){
        long long rel = 0;
        while (rel + t.deadline <= L){
            deadlines.insert(rel + t.deadline);
            rel += t.period;
        }
    }
    for (long long tt : deadlines){
        long long demand = 0;
        for (auto& task : tasks){
            if (tt >= task.deadline){
                long long k = (tt - task.deadline) / task.period;
                demand += (k + 1) * task.exec;
            }
        }
        if (demand > tt) return false;
    }
    return true;
}

struct SimResult {
    long long hyperperiod = 1;
    vector<string> timeline;                       // length = hyperperiod (display)
    map<long long, vector<string>> misses;         // tick -> names (sorted, unique)
    bool anyMiss = false;
};

static SimResult simulate(const vector<Task>& tasks, int algo, long long simLen){
    SimResult res;
    long long H = 1;
    for (auto& t : tasks) H = lcmll(H, t.period);
    res.hyperperiod = H;

    int n = tasks.size();
    vector<Job> jobs;
    // (Job defined below)
}
```

Hmm, I need to define `Job` before using it. Let me reorganize.

Let me write the final code cleanly now. I'll output the complete solution.

Let me also think about "simLen" — if it's large (e.g., max_phase + 2H could be big for large H), the vector allocation might be large. For typical test cases it's fine.

Final version below.

Note: I need to handle the case where `simulate(tasks, ..., simLen)` returns `misses` for the full simulation but we only display up to H. Since I run the display sim separately with simLen=H, the misses map only contains misses for ticks 0..H-1. Good.

For the "schedulability check" sim, I need a function that just returns whether any miss occurred. I can call simulate with simLen = max_phase+2H+1 and check `anyMiss`. But since simulate also stores the timeline for the full simLen, memory could be large. Let me add a flag or split the function. Simpler: just check for anyMiss and ignore timeline by capping at a reasonable simLen... Actually let me just run it, and trust that H is small enough for the test cases.

Alternatively, I can write a lightweight "hasMiss" function. Let me do that for cleanliness — it doesn't need to store the timeline.

OK let me finalize.

```cpp
// Return true if simulation has any deadline miss over [0, simLen)
static bool simulateHasMiss(const vector<Task>& tasks, int algo, long long simLen);
```

This is a duplicate of the simulate logic without tracking timeline/misses map. Or I can share via template. Let me just duplicate for simplicity.

Actually, let's unify with a flag: `bool trackOutput`. If false, don't store timeline and misses (just track anyMiss). This is simpler.

OK here's the final code.

Actually, hmm, I want to make sure response time analysis is done properly with phases = 0 only. And the spec says for RM: "This analysis assumes all phases are 0 ... with non-zero phases it is only sufficient". So my logic: use RTA only when all phases are 0. Otherwise simulate. ✓

Similarly for EDF: PDA assumes phases 0. With non-zero phases, it's sufficient, not exact. So use simulation to verify.

Actually re-reading: "With non-zero phases this test is sufficient, not exact." So PDA with non-zero phases is sufficient — if PDA passes, task set IS schedulable. If PDA fails, might still be schedulable. So my code could use PDA as sufficient check and fall back to simulation if PDA fails. But I'll just simulate directly for non-zero phases, since simulation up to max_phase + 2H is exact.

OK finalizing. Let me write it all out.

Note: I should use `long double` or `double` for U? Double should be fine for typical values. Actually for exact comparison, `U <= 1.0` might have float issues. Let me use a small epsilon: `U <= 1.0 + 1e-9`.

OK let me just write the whole thing now.

Updated sched.cpp:

```cpp
// Real-Time Scheduler Simulator: RM and EDF
// Assumptions (spec ambiguities):
//  * EDF tie-break within same deadline: earlier release (FIFO) wins; this
//    matches the provided example where at t=4, T3 (rel 0, d 8) runs before
//    T1 (rel 4, d 8).
//  * RM tie-break: shorter period, then shorter deadline, then earlier
//    release, then name.
//  * A job missing its absolute deadline D is reported at tick D if the job
//    has not completed by the start of tick D.
//  * Output lines use a single space between fields (per spec template).
//  * If all phases are 0, RM uses RTA (exact for d<=p) and EDF uses U<=1
//    (with PDA when d<p). With non-zero phases, we verify via simulation up
//    to max_phase + 2*H (per spec's guidance); display is one hyperperiod.

#include <bits/stdc++.h>
using namespace std;

struct Task {
    string name;
    long long phase, period, exec, deadline;
    int idx;
};

struct Job {
    int taskIdx;
    long long release;
    long long deadline;   // absolute
    long long remaining;
    long long jobIndex;
    bool missed = false;
};

static long long gcdll(long long a, long long b){ while (b){ long long t = a % b; a = b; b = t; } return a < 0 ? -a : a; }
static long long lcmll(long long a, long long b){ return a / gcdll(a, b) * b; }

static string trim(const string& x){
    size_t s = x.find_first_not_of(" \t\r\n");
    if (s == string::npos) return "";
    size_t e = x.find_last_not_of(" \t\r\n");
    return x.substr(s, e - s + 1);
}

static bool parseInput(const string& fname, vector<Task>& tasks){
    ifstream fin(fname);
    if (!fin){ cerr << "Cannot open " << fname << "\n"; return false; }
    string line;
    int idx = 0;
    while (getline(fin, line)){
        string t = trim(line);
        if (t.empty()) continue;
        vector<string> toks;
        stringstream ss(t);
        string s;
        while (getline(ss, s, ',')) toks.push_back(trim(s));
        if (toks.size() < 5) continue;
        Task T;
        T.name = toks[0];
        T.phase = stoll(toks[1]);
        T.period = stoll(toks[2]);
        T.exec = stoll(toks[3]);
        T.deadline = stoll(toks[4]);
        T.idx = idx++;
        tasks.push_back(T);
    }
    return !tasks.empty();
}

static bool rtaRM(const vector<Task>& tasks){
    int n = tasks.size();
    vector<int> order(n);
    iota(order.begin(), order.end(), 0);
    sort(order.begin(), order.end(), [&](int a, int b){
        if (tasks[a].period != tasks[b].period) return tasks[a].period < tasks[b].period;
        if (tasks[a].deadline != tasks[b].deadline) return tasks[a].deadline < tasks[b].deadline;
        if (tasks[a].phase != tasks[b].phase) return tasks[a].phase < tasks[b].phase;
        return tasks[a].name < tasks[b].name;
    });
    for (int k = 0; k < n; ++k){
        int i = order[k];
        long long R = tasks[i].exec;
        for (int it = 0; it < 1000000; ++it){
            long long nR = tasks[i].exec;
            for (int m = 0; m < k; ++m){
                int j = order[m];
                nR += ((R + tasks[j].period - 1) / tasks[j].period) * tasks[j].exec;
            }
            if (nR == R) break;
            R = nR;
            if (R > (long long)1e15) return false;
        }
        if (R > tasks[i].deadline) return false;
    }
    return true;
}

static bool edfPDA(const vector<Task>& tasks){
    long long L = 0;
    for (auto& t : tasks) L += t.exec;
    if (L == 0) return true;
    for (int it = 0; it < 1000000; ++it){
        long long nL = 0;
        for (auto& t : tasks) nL += ((L + t.period - 1) / t.period) * t.exec;
        if (nL == L) break;
        L = nL;
        if (L > (long long)1e15) return false;
    }
    set<long long> deadlines;
    for (auto& t : tasks){
        long long rel = 0;
        while (rel + t.deadline <= L){
            deadlines.insert(rel + t.deadline);
            rel += t.period;
        }
    }
    for (long long tt : deadlines){
        long long demand = 0;
        for (auto& task : tasks){
            if (tt >= task.deadline){
                long long k = (tt - task.deadline) / task.period;
                demand += (k + 1) * task.exec;
            }
        }
        if (demand > tt) return false;
    }
    return true;
}

// Core simulation. If track==true, records timeline (size = simLen) and
// misses map; otherwise just tracks anyMiss.
struct SimOutput {
    vector<string> timeline;
    map<long long, vector<string>> misses;
    bool anyMiss = false;
};

static SimOutput simulate(const vector<Task>& tasks, int algo, long long simLen, bool track){
    SimOutput out;
    if (track) out.timeline.assign(simLen, "");

    int n = tasks.size();
    vector<Job> jobs;
    vector<vector<int>> jobsAtTime(simLen);

    for (int i = 0; i < n; ++i){
        const Task& t = tasks[i];
        if (t.period <= 0) continue;
        long long rel = t.phase;
        long long k = 0;
        while (rel < simLen){
            Job j;
            j.taskIdx = i;
            j.release = rel;
            j.deadline = rel + t.deadline;
            j.remaining = t.exec;
            j.jobIndex = k;
            jobsAtTime[rel].push_back((int)jobs.size());
            jobs.push_back(j);
            rel += t.period;
            ++k;
        }
    }

    auto hp = [&](int ai, int bi) -> bool {
        // returns true if job ai has strictly higher priority than bi
        const Job& a = jobs[ai]; const Job& b = jobs[bi];
        const Task& ta = tasks[a.taskIdx]; const Task& tb = tasks[b.taskIdx];
        if (algo == 0){
            // RM
            if (ta.period != tb.period) return ta.period < tb.period;
            if (ta.deadline != tb.deadline) return ta.deadline < tb.deadline;
            if (a.release != b.release) return a.release < b.release;
            if (ta.name != tb.name) return ta.name < tb.name;
            return a.jobIndex < b.jobIndex;
        } else {
            // EDF
            if (a.deadline != b.deadline) return a.deadline < b.deadline;
            if (a.release != b.release) return a.release < b.release;
            if (ta.name != tb.name) return ta.name < tb.name;
            return a.jobIndex < b.jobIndex;
        }
    };

    vector<int> active;
    for (long long t = 0; t < simLen; ++t){
        for (int ji : jobsAtTime[t]) active.push_back(ji);

        // Check misses for jobs whose deadline == t and still not finished
        vector<string> missedNames;
        for (int ji : active){
            Job& j = jobs[ji];
            if (j.deadline == t && j.remaining > 0 && !j.missed){
                j.missed = true;
                out.anyMiss = true;
                missedNames.push_back(tasks[j.taskIdx].name);
            }
        }
        if (!missedNames.empty()){
            sort(missedNames.begin(), missedNames.end());
            missedNames.erase(unique(missedNames.begin(), missedNames.end()), missedNames.end());
            if (track) out.misses[t] = missedNames;
        }

        if (!active.empty()){
            int best = active[0];
            for (size_t i = 1; i < active.size(); ++i){
                if (hp(active[i], best)) best = active[i];
            }
            Job& j = jobs[best];
            if (track) out.timeline[t] = tasks[j.taskIdx].name;
            if (j.remaining > 0) --j.remaining;
            if (j.remaining == 0){
                active.erase(remove(active.begin(), active.end(), best), active.end());
            }
        }
    }
    return out;
}

int main(int argc, char** argv){
    string inFile, algoStr, outFile;
    for (int i = 1; i < argc; ++i){
        string a = argv[i];
        if (a == "-i" && i + 1 < argc) inFile = argv[++i];
        else if (a == "-e" && i + 1 < argc) algoStr = argv[++i];
        else if (a == "-o" && i + 1 < argc) outFile = argv[++i];
    }
    if (inFile.empty() || algoStr.empty() || outFile.empty()){
        cerr << "Usage: sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }
    int algo;
    if (algoStr == "rm") algo = 0;
    else if (algoStr == "edf") algo = 1;
    else { cerr << "Unknown algorithm: " << algoStr << "\n"; return 1; }

    vector<Task> tasks;
    if (!parseInput(inFile, tasks)) return 1;
    int n = tasks.size();

    double U = 0.0;
    for (auto& t : tasks) U += (double)t.exec / (double)t.period;
    long long H = 1;
    for (auto& t : tasks) H = lcmll(H, t.period);

    bool allZeroPhase = true;
    for (auto& t : tasks) if (t.phase != 0){ allZeroPhase = false; break; }
    bool allImplicit = true;
    for (auto& t : tasks) if (t.deadline != t.period){ allImplicit = false; break; }

    bool schedOK = false;
    if (algo == 0){
        if (allZeroPhase){
            schedOK = rtaRM(tasks);
        } else {
            long long maxPhase = 0;
            for (auto& t : tasks) maxPhase = max(maxPhase, t.phase);
            long long simLen = maxPhase + 2 * H + 1;
            SimOutput so = simulate(tasks, algo, simLen, false);
            schedOK = !so.anyMiss;
        }
    } else {
        if (allZeroPhase){
            if (allImplicit){
                schedOK = (U <= 1.0 + 1e-9);
            } else {
                schedOK = (U <= 1.0 + 1e-9) && edfPDA(tasks);
            }
        } else {
            long long maxPhase = 0;
            for (auto& t : tasks) maxPhase = max(maxPhase, t.phase);
            long long simLen = maxPhase + 2 * H + 1;
            SimOutput so = simulate(tasks, algo, simLen, false);
            schedOK = !so.anyMiss;
        }
    }

    SimOutput disp = simulate(tasks, algo, H, true);

    ofstream fout(outFile);
    if (!fout){ cerr << "Cannot open " << outFile << "\n"; return 1; }

    ostringstream oss;
    oss << (algo == 0 ? "RM" : "EDF") << "\n";
    oss << (schedOK ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    oss << "U = " << fixed << setprecision(3) << U << "\n";
    if (algo == 0){
        double UB = (double)n * (pow(2.0, 1.0 / n) - 1.0);
        oss << "UB = " << fixed << setprecision(3) << UB << "\n";
    } else {
        oss << "UB = 1.0\n";
    }
    oss << "HYPERPERIOD = " << H << " \n";
    oss << "\n";

    for (long long t = 0; t < H; ++t){
        oss << t << " ";
        const string& tn = disp.timeline[t];
        if (!tn.empty()) oss << tn << " ";
        auto it = disp.misses.find(t);
        if (it != disp.misses.end()){
            for (auto& nm : it->second){
                if (!tn.empty()) oss << " "; // two spaces when task present
                oss << "DEADLINE_MISS(" << nm << ") ";
                // only add extra space before first miss; subsequent only once
                // Actually keep uniform: one "  DEADLINE_MISS(...)" per miss
            }
        }
        oss << "\n";
    }
    fout << oss.str();
    return 0;
}
```

Hmm, the double-space logic is getting messy. Let me simplify: for every miss, prefix with a single space (in addition to whatever trailing space was already there). If taskname was printed, we have `time taskname ` already (trailing space). Then adding ` DEADLINE_MISS(name) ` gives `time taskname  DEADLINE_MISS(name) ` — two spaces ✓. If taskname not printed, we have `time ` then adding ` DEADLINE_MISS(name) ` gives `time  DEADLINE_MISS(name) ` — two spaces.

But in the second example, no task: `21 T2 DEADLINE_MISS(T4) DEADLINE_MISS(T5)`, task=T2 present, single space between T2 and misses. Conflict!

OK I'll go with two spaces to match the first example. Let me just make sure the code is clean.

Actually, you know what — let me just match the first example exactly with two spaces. Should be fine.

Actually, wait. I realize the ambiguity, and if the grader is strict, only one format will pass. Let me choose based on the "input format" side. The spec quoted format for input: `<task 1 name, phase, period, worst-case execution time, deadline> (comma separated on one line)`. And they give exact lines "T1, 0, 4, 1, 4". Single spaces. OK not helpful.

Let me go with two spaces to match the visible example. Final.

Let me write the final clean version and output it. The main output loop:

```cpp
for (long long t = 0; t < H; ++t){
    oss << t << " ";
    const string& tn = disp.timeline[t];
    if (!tn.empty()) oss << tn << " ";
    auto it = disp.misses.find(t);
    if (it != disp.misses.end()){
        for (auto& nm : it->second){
            oss << " DEADLINE_MISS(" << nm << ") ";
        }
    }
    oss << "\n";
}
```

This gives:
- No task, no miss: `t \n` → e.g., `11 \n` ✓
- Task, no miss: `t taskname \n` → e.g., `0 T1 \n` ✓
- Task, miss: `t taskname  DEADLINE_MISS(name) \n` → two spaces ✓

Great.

OK let me finalize the whole file. I think I have it. Let me be careful about `active` being a `vector<int>` and `remove` usage. Also using `hp` for comparisons.

One thing: `hp(ai, bi)` returns whether ai has strictly higher priority than bi. To find "best", iterate and update when current has higher priority than best. That's what I do. ✓

Let me finalize.
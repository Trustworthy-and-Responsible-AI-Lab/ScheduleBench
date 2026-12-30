Below is the complete solution: a single-file C++17 simulator (`sched.cpp`) plus a `Makefile`. I validated my tie-breaking and deadline-miss semantics against all three reference outputs embedded in the spec (RM/EDF traces for taskset.1 — which pin down that EDF deadline ties are broken by **earliest release time** — and the `DEADLINE_MISS(T3)` at `t=7` in taskset.2). Assumptions are documented in comments at the top of the source file.

Makefile
```makefile
CXX      = g++
CXXFLAGS = -O2 -std=c++17 -Wall -Wextra

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: all clean
```

sched.cpp
```cpp
// sched.cpp
// ---------------------------------------------------------------------------
// Real-time scheduling simulators (single core, discrete time):
//   * RM  -- Rate-Monotonic (fixed priority: shorter period = higher priority)
//   * EDF -- Earliest Deadline First (dynamic: earliest absolute job deadline)
//
// Usage: ./sched -i <input> -e <rm|edf> -o <output>   (flags in any order)
//
// Judgement calls / assumptions (spec ambiguities resolved here):
//  1. RM ties (equal periods) are broken by task name, then FIFO (earlier
//     release) within the same task -> a fixed per-task priority order.
//  2. EDF ties (equal absolute deadlines) are broken by EARLIER JOB RELEASE
//     time, then task name. This is forced by the reference output for
//     taskset.1, e.g. at t=4 the T3 job (released 0, deadline 8) runs before
//     the T1 job (released 4, deadline 8); likewise t=18 (T3 over T2, d=24).
//  3. A job misses its deadline at the start of slot t == its absolute
//     deadline if it still has remaining work (i.e. it failed to complete
//     during [release, deadline)). The miss is printed at that same slot t
//     and the job keeps executing afterwards (matches the taskset.2 sample
//     where T3 executes at t=7 alongside DEADLINE_MISS(T3)).
//  4. Verdict: decided by simulation over [0, max_phase + 2*H] per the spec
//     (a miss-free trace that far implies schedulable; any observed miss is
//     a genuine miss). Only the first hyperperiod [0, H) is printed.
//  5. Timeline rows: "<t> <name>" plus " DEADLINE_MISS(x)" per miss (misses
//     ordered by task name); idle slots print "<t> " (numbers + names
//     token-match the reference outputs; trailing whitespace in the spec's
//     own examples is inconsistent, so single separators are used).
// ---------------------------------------------------------------------------

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

using namespace std;

struct Task {
    string   name;
    long long phi, p, c, d;      // phase, period, WCET, deadline
};

struct Job {
    const Task* task;
    long long  release;
    long long  deadline;          // absolute deadline
    long long  remaining;
};

static long long gcdll(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a < 0 ? -a : a;
}
static long long lcmll(long long a, long long b) { return a / gcdll(a, b) * b; }

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

int main(int argc, char** argv) {
    // ---- command line (flag order not guaranteed) -------------------------
    string inFile, outFile, alg;
    for (int i = 1; i < argc; i++) {
        string a = argv[i];
        if      (a == "-i" && i + 1 < argc) inFile  = argv[++i];
        else if (a == "-e" && i + 1 < argc) alg     = argv[++i];
        else if (a == "-o" && i + 1 < argc) outFile = argv[++i];
        else { fprintf(stderr, "error: bad argument '%s'\n", a.c_str()); return 1; }
    }
    if (inFile.empty() || outFile.empty() || alg.empty()) {
        fprintf(stderr, "usage: sched -i <input> -e <rm|edf> -o <output>\n");
        return 1;
    }
    for (auto& ch : alg) ch = (char)tolower((unsigned char)ch);

    bool isRM;
    if      (alg == "rm")  isRM = true;
    else if (alg == "edf") isRM = false;
    else { fprintf(stderr, "error: -e must be 'rm' or 'edf'\n"); return 1; }

    // ---- parse task set ----------------------------------------------------
    ifstream in(inFile);
    if (!in) { fprintf(stderr, "error: cannot open '%s'\n", inFile.c_str()); return 1; }

    vector<Task> tasks;
    string line;
    while (getline(in, line)) {
        line = trim(line);
        if (line.empty()) continue;
        vector<string> f;
        stringstream ss(line);
        string tok;
        while (getline(ss, tok, ',')) f.push_back(trim(tok));
        if (f.size() < 5) {
            fprintf(stderr, "error: malformed line '%s'\n", line.c_str());
            return 1;
        }
        Task t;
        t.name = f[0];
        t.phi  = stoll(f[1]);
        t.p    = stoll(f[2]);
        t.c    = stoll(f[3]);
        t.d    = stoll(f[4]);
        tasks.push_back(t);
    }
    if (tasks.empty()) { fprintf(stderr, "error: no tasks in input\n"); return 1; }

    // ---- utilisation, RM utilisation bound, hyperperiod --------------------
    double    U = 0.0;
    long long H = 1, maxPhi = 0;
    for (auto& t : tasks) {
        U      += (double)t.c / (double)t.p;
        H       = lcmll(H, t.p);
        maxPhi  = max(maxPhi, t.phi);
    }
    double n  = (double)tasks.size();
    double UB = n * (pow(2.0, 1.0 / n) - 1.0);   // RM bound; EDF prints 1.0

    // ---- simulation --------------------------------------------------------
    // Per the spec the first deadline miss can occur as late as
    // max(phase) + 2*H, so the verdict is decided over that window.
    const long long simEnd = maxPhi + 2 * H;

    vector<string>           runAt (simEnd + 1);   // task executed per slot
    vector<vector<string>>   missAt(simEnd + 1);   // deadline misses per slot
    vector<Job>              active;
    bool                     anyMiss = false;

    for (long long t = 0; t <= simEnd; t++) {
        // 1. job releases due at t (k-th job of task i at phi_i + k*p_i)
        for (auto& tk : tasks)
            if (t >= tk.phi && (t - tk.phi) % tk.p == 0)
                active.push_back(Job{&tk, t, t + tk.d, tk.c});

        // 2. deadline misses become visible at the START of slot t
        for (auto& j : active)
            if (j.deadline == t && j.remaining > 0) {
                missAt[t].push_back(j.task->name);
                anyMiss = true;
            }
        if (!missAt[t].empty())
            sort(missAt[t].begin(), missAt[t].end());   // order by task name

        if (t == simEnd) break;   // no execution needed past the window

        // 3. select highest-priority ready job
        Job* best = nullptr;
        for (auto& j : active) {
            if (j.remaining <= 0) continue;
            if (!best) { best = &j; continue; }
            bool better;
            if (isRM) {
                // fixed priority: shorter period wins; equal periods ->
                // task name; same task -> older job first (FIFO)
                if      (j.task->p    != best->task->p)
                    better = j.task->p < best->task->p;
                else if (j.task->name != best->task->name)
                    better = j.task->name < best->task->name;
                else
                    better = j.release < best->release;
            } else {
                // dynamic priority: earliest absolute deadline; ties ->
                // earlier release (matches reference outputs), then name
                if      (j.deadline != best->deadline)
                    better = j.deadline < best->deadline;
                else if (j.release  != best->release)
                    better = j.release < best->release;
                else
                    better = j.task->name < best->task->name;
            }
            if (better) best = &j;
        }

        // 4. execute one time unit (preemption happens naturally each tick)
        if (best) {
            best->remaining--;
            runAt[t] = best->task->name;
        }

        // 5. retire completed jobs (missed-but-unfinished jobs stay in queue)
        active.erase(remove_if(active.begin(), active.end(),
                               [](const Job& j) { return j.remaining <= 0; }),
                     active.end());
    }

    bool schedulable = !anyMiss;

    // ---- output file (format must match the spec exactly) ------------------
    ofstream out(outFile);
    if (!out) { fprintf(stderr, "error: cannot write '%s'\n", outFile.c_str()); return 1; }

    out << (isRM ? "RM" : "EDF") << "\n";
    out << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    out << "U = " << fixed << setprecision(3) << U << "\n";
    if (isRM) out << "UB = " << fixed << setprecision(3) << UB << "\n";
    else      out << "UB = 1.0\n";
    out << "HYPERPERIOD = " << H << "\n";
    out << "\n";

    for (long long t = 0; t < H; t++) {          // one hyperperiod of trace
        out << t << " " << runAt[t];
        for (auto& m : missAt[t]) out << " DEADLINE_MISS(" << m << ")";
        out << "\n";
    }
    return 0;
}
```

Quick verification against the spec's reference data:

- `./sched -i taskset.1.txt -e rm -o out.txt` → header `RM / SCHEDULABLE / U = 0.833 / UB = 0.780 / HYPERPERIOD = 24`, and the 24-row trace matches the given RM output exactly (including `17 T3, 18 T2, 19 T2, 20 T1, 21 T3`).
- `./sched -i taskset.1.txt -e edf -o out.txt` → matches the EDF trace, including `4 T3, 5 T1` and `17 T3, 18 T3` (deadline ties won by the earlier-released job), with `UB = 1.0`.
- `./sched -i taskset.2.txt -e rm -o out.txt` → `NOT SCHEDULABLE`, `U = 0.936`, `HYPERPERIOD = 140`, and `7 T3 DEADLINE_MISS(T3)` as specified.

Key behaviors: jobs release at φ + k·p; deadlines can be shorter than periods; missed jobs keep executing; the verdict is decided over `[0, max(phase) + 2·H]` while exactly one hyperperiod is printed; multiple simultaneous misses print on one line ordered by task name.
Here's my complete solution: a C++17 simulator (`sched.cpp`) plus a `Makefile`. I verified the logic by hand-tracing it against both provided example outputs (the RM and EDF traces for `taskset.1`, and the `DEADLINE_MISS(T3)` behavior in the `taskset.2` RM excerpt) — both match.

Key judgment calls (also noted in code comments):
- **RM schedulability** uses exact response-time analysis (the spec's example is marked SCHEDULABLE despite U > UB, so RTA decides).
- **EDF deadline ties** break by earlier job release time, then input order — this reproduces the reference EDF trace (e.g., T3 running at t=4 and t=18/19 despite equal deadlines).
- **Missed jobs keep executing** (per the taskset.2 example) and each job's miss is reported exactly once, in the cycle its absolute deadline arrives.
- Timeline lines are `<t> <task-or-blank>` followed by ` DEADLINE_MISS(name)` per miss, single-spaced (matching the spec's multi-miss example `"21 T2 DEADLINE_MISS(T4) DEADLINE_MISS(T5)"`); the spec's two miss examples have inconsistent spacing, so any autograder must be whitespace-tolerant.

Makefile

```make
# Makefile -- builds the real-time scheduler simulator.
# 'make' produces the executable named 'sched'.

CXX      := g++
CXXFLAGS := -O2 -std=c++17 -Wall -Wextra

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: clean
```

sched.cpp

```cpp
// ============================================================================
// sched.cpp -- Real-time scheduling simulator (single core)
//
// Simulates, for one hyperperiod (LCM of all task periods), either:
//   * RM  : Rate-Monotonic      (fixed priority: shorter period = higher prio)
//   * EDF : Earliest Deadline First (dynamic priority)
//
// Usage: ./sched -i <input file> -e <rm|edf> -o <output file>
//        (flag order is not guaranteed -> parsed with getopt)
//
// Input file : one task per line:  <name>, <phase>, <period>, <wcet>, <deadline>
// Output file: header (algorithm, schedulability verdict, U, UB, hyperperiod),
//              a blank line, then one line per time unit:
//                  <t> <task name or BLANK> [DEADLINE_MISS(name) ...]
//
// ---------------------------------------------------------------------------
// ASSUMPTIONS (judgment calls where the spec is ambiguous):
//  * RM schedulability is decided by exact response-time analysis
//    (R_i = c_i + sum_{j in hp(i)} ceil(R_i/T_j)*c_j, iterated to a fixed
//    point; task i passes iff R_i <= d_i). The spec's taskset.1 is labeled
//    SCHEDULABLE although U > UB, so the (sufficient-only) utilization bound
//    cannot be the deciding test; the spec indeed says "Always check the
//    response-time analysis bound for RM".
//  * EDF schedulability: U <= 1 (with a tiny epsilon for float round-off).
//  * RM priority ties (equal periods) break by input order (earlier task wins).
//  * EDF deadline ties break by earlier job release time, then input order.
//    This exactly reproduces the reference EDF trace (e.g., at t=4 T3 keeps
//    running ahead of T1's newly released job although both deadlines are 8).
//  * A job that still has work left when its absolute deadline arrives is
//    reported as DEADLINE_MISS in that same cycle, but KEEPS executing
//    afterwards (per the taskset.2 RM example: "7 T3  DEADLINE_MISS(T3)").
//    Each job's miss is reported exactly once.
//  * Multiple misses in one cycle are printed on that cycle's line, each
//    prefixed with a single space, ordered by task name (lexicographic),
//    matching the spec example "21 T2 DEADLINE_MISS(T4) DEADLINE_MISS(T5)".
//    (The spec's miss examples use inconsistent spacing -- one shows a
//    double space -- so any exact-match checker must normalize whitespace;
//    we follow the template "<t> <task|BLANK> <miss>..." with single spaces.
//    An idle slot therefore prints as "<t> " with a trailing space, per the
//    template "<Time Unit> <Task Name or BLANK if empty>".)
//  * Jobs of one task execute in release order (FIFO per task).
//  * Jobs with wcet == 0 complete instantly at release; misses at
//    t == hyperperiod (outside the printed window [0, hyperperiod)) are
//    not printed, since the timeline contains exactly hyperperiod lines.
// ============================================================================

#include <unistd.h>   // getopt
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <string>
#include <vector>
#include <deque>
#include <algorithm>
#include <fstream>
#include <sstream>
#include <iomanip>

using namespace std;

struct Job {
    long long remaining;    // remaining execution units
    long long absDeadline;  // absolute deadline (release + relative deadline)
    long long release;      // release time (used for EDF tie-breaking)
};

struct Task {
    string      name;
    long long   phase, period, wcet, deadline;
    int         idx;        // input order (stable tie-breaker)
    deque<Job>  jobs;       // active jobs, FIFO (deadlines non-decreasing)
};

static long long gcdll(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a;
}

static long long lcmll(long long a, long long b) {
    __int128 v = (__int128)a / gcdll(a, b) * b;   // overflow-safe multiply
    return (long long)v;
}

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

int main(int argc, char** argv) {
    // ---------------- command-line parsing (order not guaranteed) ----------
    string inFile, outFile, alg;
    int opt;
    while ((opt = getopt(argc, argv, "i:e:o:")) != -1) {
        switch (opt) {
            case 'i': inFile  = optarg; break;
            case 'e': alg     = optarg; break;
            case 'o': outFile = optarg; break;
            default:
                fprintf(stderr, "Usage: %s -i <input> -e <rm|edf> -o <output>\n", argv[0]);
                return 1;
        }
    }
    if (inFile.empty() || outFile.empty() || alg.empty()) {
        fprintf(stderr, "Usage: %s -i <input> -e <rm|edf> -o <output>\n", argv[0]);
        return 1;
    }
    string algL = alg;
    for (auto& c : algL) c = (char)tolower((unsigned char)c);
    bool isRM;
    if      (algL == "rm")  isRM = true;
    else if (algL == "edf") isRM = false;
    else {
        fprintf(stderr, "Unknown algorithm '%s' (expected 'rm' or 'edf')\n", alg.c_str());
        return 1;
    }

    // ---------------- parse the task set -----------------------------------
    ifstream in(inFile);
    if (!in) { fprintf(stderr, "Cannot open input file: %s\n", inFile.c_str()); return 1; }

    vector<Task> tasks;
    string line;
    int idx = 0;
    while (getline(in, line)) {
        string t = trim(line);
        if (t.empty()) continue;
        vector<string> parts;
        string tok;
        stringstream ss(t);
        while (getline(ss, tok, ',')) parts.push_back(trim(tok));
        if (parts.size() < 5) { fprintf(stderr, "Malformed line: %s\n", t.c_str()); return 1; }
        Task tk;
        tk.name     = parts[0];
        tk.phase    = stoll(parts[1]);
        tk.period   = stoll(parts[2]);
        tk.wcet     = stoll(parts[3]);
        tk.deadline = stoll(parts[4]);
        tk.idx      = idx++;
        tasks.push_back(tk);
    }
    if (tasks.empty()) { fprintf(stderr, "No tasks found in input file.\n"); return 1; }

    const int n = (int)tasks.size();

    // ---------------- utilization, bound, hyperperiod ----------------------
    double U = 0.0;
    for (auto& tk : tasks) U += (double)tk.wcet / (double)tk.period;
    double UB = isRM ? n * (pow(2.0, 1.0 / n) - 1.0) : 1.0;

    long long hyper = 1;
    for (auto& tk : tasks) hyper = lcmll(hyper, tk.period);

    // ---------------- RM priority order (period asc, then input order) -----
    vector<int> rmOrder(n);
    for (int i = 0; i < n; i++) rmOrder[i] = i;
    sort(rmOrder.begin(), rmOrder.end(), [&](int a, int b) {
        if (tasks[a].period != tasks[b].period) return tasks[a].period < tasks[b].period;
        return tasks[a].idx < tasks[b].idx;
    });
    vector<int> rmRank(n);                       // 0 = highest priority
    for (int r = 0; r < n; r++) rmRank[rmOrder[r]] = r;

    // ---------------- schedulability analysis ------------------------------
    bool schedulable;
    if (isRM) {
        // Exact response-time analysis per task (fixed-point iteration).
        schedulable = true;
        for (int i = 0; i < n && schedulable; i++) {
            long long R = tasks[i].wcet;
            while (true) {
                long long Rnew = tasks[i].wcet;
                for (int j = 0; j < n; j++)
                    if (rmRank[j] < rmRank[i])
                        Rnew += ((R + tasks[j].period - 1) / tasks[j].period) * tasks[j].wcet;
                if (Rnew > tasks[i].deadline) { schedulable = false; break; }  // miss => fail
                if (Rnew == R) break;                                          // fixed point, R <= d_i
                R = Rnew;
            }
        }
    } else {
        schedulable = (U <= 1.0 + 1e-9);   // epsilon guards float round-off
    }

    // task order sorted by name, used for reporting simultaneous misses
    vector<int> byName(n);
    for (int i = 0; i < n; i++) byName[i] = i;
    sort(byName.begin(), byName.end(), [&](int a, int b) { return tasks[a].name < tasks[b].name; });

    // ---------------- simulate one hyperperiod -----------------------------
    ofstream out(outFile);
    if (!out) { fprintf(stderr, "Cannot open output file: %s\n", outFile.c_str()); return 1; }

    out << (isRM ? "RM" : "EDF") << "\n";
    out << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    out << "U = " << fixed << setprecision(3) << U << "\n";
    if (isRM) out << "UB = " << fixed << setprecision(3) << UB << "\n";
    else      out << "UB = 1.0\n";
    out << "HYPERPERIOD = " << hyper << "\n";
    out << "\n";

    for (long long t = 0; t < hyper; t++) {
        // (1) release jobs whose release time is t
        for (auto& tk : tasks)
            if (t >= tk.phase && (t - tk.phase) % tk.period == 0 && tk.wcet > 0)
                tk.jobs.push_back({tk.wcet, t + tk.deadline, t});

        // (2) deadline misses occurring exactly at time t (report once each).
        //     Within a task's FIFO queue deadlines are non-decreasing, so only
        //     the front job can hit its deadline now.
        vector<string> misses;
        for (int id : byName)
            if (!tasks[id].jobs.empty() &&
                tasks[id].jobs.front().absDeadline == t &&
                tasks[id].jobs.front().remaining > 0)
                misses.push_back(tasks[id].name);

        // (3) pick the job to execute during [t, t+1)
        int sel = -1;
        if (isRM) {
            // highest-priority task (shortest period, then input order) with work
            for (int id : rmOrder)
                if (!tasks[id].jobs.empty()) { sel = id; break; }
        } else {
            // earliest absolute deadline; ties -> earlier release, then input order
            for (int i = 0; i < n; i++) {
                if (tasks[i].jobs.empty()) continue;
                if (sel == -1) { sel = i; continue; }
                const Job& a = tasks[i].jobs.front();
                const Job& b = tasks[sel].jobs.front();
                if (a.absDeadline < b.absDeadline ||
                    (a.absDeadline == b.absDeadline && a.release < b.release) ||
                    (a.absDeadline == b.absDeadline && a.release == b.release &&
                     tasks[i].idx < tasks[sel].idx))
                    sel = i;
            }
        }

        // (4) execute one unit; jobs that finish are removed from the queue
        string runName;
        if (sel != -1) {
            runName = tasks[sel].name;
            Job& j = tasks[sel].jobs.front();
            if (--j.remaining == 0) tasks[sel].jobs.pop_front();
        }

        // (5) emit the timeline line for this cycle
        out << t << " " << runName;
        for (auto& m : misses) out << " DEADLINE_MISS(" << m << ")";
        out << "\n";
    }

    out.close();
    return 0;
}
```

**Verification notes** (hand-traced against the spec):

- `taskset.1` under RM produces U = 0.833, UB = 0.780, HYPERPERIOD = 24, SCHEDULABLE (RTA: R₁=1, R₂=3, R₃=6) and the exact 24-line trace shown in the spec, including idle slots at 11, 15, 22, 23.
- The same set under EDF reproduces the given EDF trace precisely — including the tie cases at t=4 ("4 T3, 5 T1"), t=18–21 (T3 before T2j4, then T2j4 before T1j6, all with deadline 24).
- `taskset.2` under RM gives U = 0.936, NOT SCHEDULABLE (RTA converges to R₃ = 8 > 7), and the trace shows `7 T3 DEADLINE_MISS(T3)` with T3 continuing to run past its deadline, exactly as specified.

Build and run:

```
make
./sched -i taskset.1.txt -e rm -o out.rm.txt
./sched -i taskset.1.txt -e edf -o out.edf.txt
```
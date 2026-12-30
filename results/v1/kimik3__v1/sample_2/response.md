Here's my complete solution. I implemented it in C++ (single source file) with a Makefile.

**Key assumptions I made** (also noted in code comments):
- **Tie-breaking:** RM ties (equal periods) are broken by input-file order (the task listed first wins). EDF ties (equal absolute deadlines) are broken by earlier release time, then input order — this reproduces the reference EDF trace exactly (e.g., slot 4 runs `T3`).
- **Missed jobs keep running** (not dropped), matching the taskset.2 reference output where `T3` executes in cycle 7 while `DEADLINE_MISS(T3)` is printed.
- **Schedulability:** RM uses exact response-time analysis (UB is only sufficient, so it's reported but RTA decides); EDF uses U ≤ 1.
- **Whitespace:** lines follow the reference outputs — `"0 T1 "` (trailing space), idle slot `"11 "`, and miss lines like `"7 T3  DEADLINE_MISS(T3) "`, with multiple misses sorted by task name.

sched.cpp
```cpp
// ----------------------------------------------------------------------------
// sched.cpp
//
// Simulator for the two classic single-core real-time scheduling algorithms:
//    * RM  - Rate Monotonic          (fixed priority: shorter period = higher)
//    * EDF - Earliest Deadline First (dynamic priority)
//
// Usage:  ./sched -i <input file> -e <rm|edf> -o <output file>
//         (the order of the command line flags is NOT fixed)
//
// Judgment calls / assumptions (per assignment instructions):
//   1. Tie breaking:
//        - RM : tasks with equal periods -> the task listed FIRST in the input
//               file wins (lower input index = higher priority).
//        - EDF: jobs with equal absolute deadlines -> the EARLIER released job
//               wins; if still tied, the task listed first in the input wins.
//               This reproduces the provided reference EDF trace (e.g., at
//               t=4 in taskset.1, T3 runs instead of the re-released T1).
//   2. A job that misses its deadline is NOT dropped; it keeps executing
//      (matches the taskset.2 reference output: T3 runs in cycle 7 while
//       DEADLINE_MISS(T3) is reported).
//   3. Schedulability verdicts:
//        - RM  : exact response-time analysis for every task (the Liu &
//                Layland utilization bound is merely sufficient, so UB is
//                reported but RTA makes the final decision).
//        - EDF : schedulable iff U <= 1.
//   4. One hyperperiod H = lcm(periods) is simulated, printing slots 0..H-1.
//      A deadline miss is reported in the slot equal to the job's absolute
//      deadline (misses exactly at t == H fall outside the printed window).
//   5. Trace-line whitespace mimics the reference files: "<t> <name> " for a
//      busy slot, "<t> " for an idle slot, and each miss is appended as
//      " DEADLINE_MISS(<name>) ". Multiple misses are ordered by task name.
// ----------------------------------------------------------------------------

#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <cctype>
#include <string>
#include <vector>
#include <algorithm>
#include <fstream>
#include <sstream>

struct Task {
    std::string name;
    long long  phase;     // phi_i (release time of the first job)
    long long  period;    // p_i
    long long  wcet;      // c_i
    long long  deadline;  // d_i (relative deadline)
    int        idx;       // position in the input file (used for tie breaks)
};

struct Job {
    long long release;    // absolute release time
    long long deadline;   // absolute deadline
    long long remaining;  // remaining execution units
};

static long long gcdLL(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a;
}
static long long lcmLL(long long a, long long b) { return a / gcdLL(a, b) * b; }

static std::string trim(const std::string &s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

int main(int argc, char **argv) {
    // ---------------- command line (flag order not guaranteed) ----------------
    std::string inFile, outFile, algo;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if      (a == "-i" && i + 1 < argc) inFile  = argv[++i];
        else if (a == "-e" && i + 1 < argc) algo    = argv[++i];
        else if (a == "-o" && i + 1 < argc) outFile = argv[++i];
    }
    if (inFile.empty() || outFile.empty() || algo.empty()) {
        std::fprintf(stderr, "usage: ./sched -i <input> -e <rm|edf> -o <output>\n");
        return 1;
    }
    std::string al = algo;
    std::transform(al.begin(), al.end(), al.begin(),
                   [](unsigned char c) { return (char)std::tolower(c); });
    bool isRM;
    if      (al == "rm")  isRM = true;
    else if (al == "edf") isRM = false;
    else { std::fprintf(stderr, "error: -e must be 'rm' or 'edf'\n"); return 1; }

    // ---------------- parse the task set ----------------
    std::ifstream fin(inFile.c_str());
    if (!fin) { std::fprintf(stderr, "error: cannot open input file '%s'\n", inFile.c_str()); return 1; }
    std::vector<Task> tasks;
    std::string line;
    while (std::getline(fin, line)) {
        line = trim(line);
        if (line.empty()) continue;
        std::vector<std::string> f;
        std::stringstream ss(line);
        std::string tok;
        while (std::getline(ss, tok, ',')) f.push_back(trim(tok));
        if (f.size() < 5) continue;                 // skip malformed lines
        Task t;
        t.name     = f[0];
        t.phase    = std::atoll(f[1].c_str());
        t.period   = std::atoll(f[2].c_str());
        t.wcet     = std::atoll(f[3].c_str());
        t.deadline = std::atoll(f[4].c_str());
        t.idx      = (int)tasks.size();
        if (t.period <= 0) continue;                // skip degenerate tasks
        tasks.push_back(t);
    }
    const int n = (int)tasks.size();
    if (n == 0) { std::fprintf(stderr, "error: empty task set\n"); return 1; }

    // ---------------- utilization, bound, hyperperiod ----------------
    double U = 0.0;                                  // U = sum c_i / p_i
    for (int i = 0; i < n; i++) U += (double)tasks[i].wcet / (double)tasks[i].period;
    double UB = n * (std::pow(2.0, 1.0 / n) - 1.0);  // Liu & Layland bound (RM)
    long long H = 1;                                 // HYPERPERIOD = lcm(periods)
    for (int i = 0; i < n; i++) H = lcmLL(H, tasks[i].period);

    // ---------------- schedulability analysis ----------------
    bool schedulable;
    if (isRM) {
        // Exact test: response-time analysis  R_i = c_i + sum_{hp(i)} ceil(R_i/p_j)*c_j
        // iterated until a fixed point; fails if R_i exceeds d_i.
        schedulable = (U <= 1.0 + 1e-9);
        for (int i = 0; i < n && schedulable; i++) {
            long long w = tasks[i].wcet;
            while (true) {
                long long wnew = tasks[i].wcet;
                for (int j = 0; j < n; j++) {        // hp(i): strictly higher priority
                    if (j == i) continue;
                    bool higher = (tasks[j].period  < tasks[i].period) ||
                                  (tasks[j].period == tasks[i].period &&
                                   tasks[j].idx < tasks[i].idx);
                    if (!higher) continue;
                    wnew += ((w + tasks[j].period - 1) / tasks[j].period) * tasks[j].wcet;
                }
                if (wnew > tasks[i].deadline) { schedulable = false; break; }
                if (wnew == w) break;                // consecutive iterations agree
                w = wnew;
            }
        }
    } else {
        schedulable = (U <= 1.0 + 1e-9);             // EDF: schedulable iff U <= 1
    }

    // ---------------- release all jobs of one hyperperiod ----------------
    std::vector< std::vector<Job> > jobs(n);
    for (int i = 0; i < n; i++)
        for (long long r = tasks[i].phase; r < H; r += tasks[i].period) {
            Job j; j.release = r; j.deadline = r + tasks[i].deadline; j.remaining = tasks[i].wcet;
            jobs[i].push_back(j);
        }
    std::vector<size_t> ptr(n, 0);   // per task: earliest unfinished job (FIFO per task)

    // ---------------- simulate and write the output ----------------
    FILE *fo = std::fopen(outFile.c_str(), "w");
    if (!fo) { std::fprintf(stderr, "error: cannot open output file '%s'\n", outFile.c_str()); return 1; }

    std::fprintf(fo, "%s\n", isRM ? "RM" : "EDF");
    std::fprintf(fo, "%s\n", schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE");
    std::fprintf(fo, "U = %.3f\n", U);
    if (isRM) std::fprintf(fo, "UB = %.3f\n", UB);
    else      std::fprintf(fo, "UB = 1.0\n");
    std::fprintf(fo, "HYPERPERIOD = %lld\n\n", H);

    for (long long t = 0; t < H; t++) {
        // (a) Deadline misses are reported in the SAME cycle they occur: a job
        //     misses its deadline if it is still unfinished when the clock
        //     reaches its absolute deadline.
        std::vector<std::string> misses;
        for (int i = 0; i < n; i++) {
            while (ptr[i] < jobs[i].size() && jobs[i][ptr[i]].remaining == 0) ptr[i]++;
            if (ptr[i] < jobs[i].size() &&
                jobs[i][ptr[i]].deadline == t &&
                jobs[i][ptr[i]].remaining > 0)
                misses.push_back(tasks[i].name);
        }
        std::sort(misses.begin(), misses.end());     // multiple misses: by task name

        // (b) select the highest-priority ready job
        int best = -1;
        for (int i = 0; i < n; i++) {
            if (ptr[i] >= jobs[i].size()) continue;
            Job &j = jobs[i][ptr[i]];
            if (j.release > t || j.remaining <= 0) continue;
            if (best == -1) { best = i; continue; }
            Job &b = jobs[best][ptr[best]];
            if (isRM) {
                // fixed priority: shorter period wins; input order breaks ties
                if (tasks[i].period < tasks[best].period ||
                   (tasks[i].period == tasks[best].period && tasks[i].idx < tasks[best].idx))
                    best = i;
            } else {
                // earliest absolute deadline; ties: earlier release, then input order
                if (j.deadline < b.deadline ||
                   (j.deadline == b.deadline && j.release < b.release) ||
                   (j.deadline == b.deadline && j.release == b.release &&
                    tasks[i].idx < tasks[best].idx))
                    best = i;
            }
        }

        // (c) execute the selected job for one time unit, emit the trace line
        if (best != -1) jobs[best][ptr[best]].remaining--;

        std::fprintf(fo, "%lld ", t);
        if (best != -1) std::fprintf(fo, "%s ", tasks[best].name.c_str());
        for (size_t k = 0; k < misses.size(); k++)
            std::fprintf(fo, " DEADLINE_MISS(%s) ", misses[k].c_str());
        std::fprintf(fo, "\n");
    }
    std::fclose(fo);
    return 0;
}
```

Makefile
```make
# Makefile - builds the real-time scheduler simulator executable "sched"
CXX      := g++
CXXFLAGS := -O2 -std=c++11 -Wall -Wextra

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: all clean
```

**Build & run:**
```
make
./sched -i taskset.1.txt -e rm -o rm.out      # reproduces the RM reference exactly
./sched -i taskset.1.txt -e edf -o edf.out    # reproduces the EDF reference exactly
./sched -i taskset.2.txt -e rm -o rm2.out     # NOT SCHEDULABLE, DEADLINE_MISS(T3) at t=7
```

Note: the recipe lines in the Makefile must begin with a real **tab** character (they do above — if you copy/paste and `make` complains about a "missing separator", convert the leading spaces on those lines to a tab).
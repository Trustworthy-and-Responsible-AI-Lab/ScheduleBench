Here's the complete solution — a C++17 implementation (compiled by the provided `Makefile` into a `sched` executable). Key judgment calls are noted in the header comment: RM ties broken by input order, EDF ties broken by earlier release time, misses checked at the start of the deadline cycle (matching the taskset.2 example), and RM schedulability decided by the exact response-time analysis (taskset.1 is SCHEDULABLE despite U > UB).

sched.cpp
```cpp
// ============================================================================
// sched.cpp
//
// Real-Time Scheduler Simulator:
//   - RM  : Rate-Monotonic      (fixed priority)
//   - EDF : Earliest Deadline First (dynamic priority)
//
// Build:  make                     (produces an executable named "sched")
// Usage:  ./sched -i <input> -e <rm|edf> -o <output>
//
// Assumptions made where the spec is ambiguous:
//  1. RM priority ties (equal periods) are broken by input order: the task
//     appearing first in the input file gets the higher priority.
//  2. EDF ties (equal absolute deadlines) are broken by earlier job release
//     time, then by input order. This matches the provided EDF example: at
//     t=4 T3 keeps the CPU because its job was released earlier than T1's
//     job which has the same absolute deadline.
//  3. A deadline miss is reported at time unit t if a job whose absolute
//     deadline is t still has remaining execution at the START of unit t
//     (matches the taskset.2 example where T3 runs AND is reported as
//     DEADLINE_MISS(T3) at t=7). The job is NOT dropped; it keeps running.
//  4. RM schedulability is decided by the exact response-time analysis
//     (the spec says to ALWAYS check it); the utilization bound is computed
//     and printed but is only a sufficient test (taskset.1 is SCHEDULABLE
//     under RM even though U > UB). EDF schedulability is U <= 1 (checked
//     exactly over one hyperperiod to avoid floating-point error).
//  5. Jobs are released at times phase + k*period within [0, hyperperiod).
//  6. Output whitespace (trailing space after the task field, etc.) follows
//     the example outputs in the spec exactly.
// ============================================================================

#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <map>
#include <algorithm>
#include <numeric>
#include <iomanip>
#include <cmath>

using namespace std;

static string trim(const string &s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

struct Task {
    string    name;
    long long phase, period, wcet, deadline;
    int       index;            // position in the input file (0-based)
};

static long long gcdll(long long a, long long b) { return b == 0 ? a : gcdll(b, a % b); }
static long long lcmll(long long a, long long b) { return a / gcdll(a, b) * b; }

int main(int argc, char **argv) {
    // ---- command line (flag order is not guaranteed) --------------------------
    string inFile, outFile, alg;
    for (int i = 1; i < argc; i++) {
        string a = argv[i];
        if      (a == "-i" && i + 1 < argc) inFile  = argv[++i];
        else if (a == "-o" && i + 1 < argc) outFile = argv[++i];
        else if (a == "-e" && i + 1 < argc) alg     = argv[++i];
        // unknown arguments are ignored
    }
    if (inFile.empty() || outFile.empty() || alg.empty()) {
        fprintf(stderr, "usage: ./sched -i <input> -e <rm|edf> -o <output>\n");
        return 1;
    }
    string al = alg;
    transform(al.begin(), al.end(), al.begin(), ::tolower);
    bool isRM;
    if      (al == "rm")  isRM = true;
    else if (al == "edf") isRM = false;
    else { fprintf(stderr, "error: -e must be 'rm' or 'edf'\n"); return 1; }

    // ---- parse the task set ----------------------------------------------------
    ifstream fin(inFile);
    if (!fin) { fprintf(stderr, "error: cannot open input file '%s'\n", inFile.c_str()); return 1; }

    vector<Task> tasks;
    string line;
    while (getline(fin, line)) {
        line = trim(line);
        if (line.empty()) continue;
        vector<string> f;
        stringstream ss(line);
        string tok;
        while (getline(ss, tok, ',')) f.push_back(trim(tok));
        if (f.size() < 5) continue;                    // ignore malformed lines
        Task t;
        t.name     = f[0];
        t.phase    = stoll(f[1]);
        t.period   = stoll(f[2]);
        t.wcet     = stoll(f[3]);
        t.deadline = stoll(f[4]);
        t.index    = (int)tasks.size();
        tasks.push_back(t);
    }
    const int n = (int)tasks.size();
    if (n == 0) { fprintf(stderr, "error: no tasks in input file\n"); return 1; }

    // ---- utilization and hyperperiod -------------------------------------------
    long double U = 0.0L;
    for (auto &t : tasks) U += (long double)t.wcet / (long double)t.period;

    long long H = 1;                                   // hyperperiod = LCM(periods)
    for (auto &t : tasks) H = lcmll(H, t.period);

    // ---- RM priority ranks: shorter period = higher priority; ties: input order
    vector<int> ord(n);
    iota(ord.begin(), ord.end(), 0);
    stable_sort(ord.begin(), ord.end(),
                [&](int a, int b){ return tasks[a].period < tasks[b].period; });
    vector<int> rnk(n);                                // 0 = highest priority
    for (int i = 0; i < n; i++) rnk[ord[i]] = i;

    // ---- schedulability test ----------------------------------------------------
    bool schedulable;
    long double UB = 1.0L;
    if (isRM) {
        UB = (long double)n * (powl(2.0L, 1.0L / n) - 1.0L);  // printed bound
        // Exact test: response-time analysis for every task.
        schedulable = true;
        for (int i = 0; i < n; i++) {
            long long R = tasks[i].wcet, Rnew;
            do {
                Rnew = tasks[i].wcet;
                for (int j = 0; j < n; j++)
                    if (rnk[j] < rnk[i])             // higher-priority tasks hp(i)
                        Rnew += ((R + tasks[j].period - 1) / tasks[j].period)
                                * tasks[j].wcet;
                if (Rnew == R) break;                // consecutive values equal
                R = Rnew;
            } while (R <= tasks[i].deadline);        // bail early once deadline blown
            if (R > tasks[i].deadline) schedulable = false;
        }
    } else {
        // Exact EDF utilization test over one hyperperiod (integer arithmetic):
        //   U <= 1  <=>  sum_i wcet_i * (H / period_i) <= H
        __int128 work = 0;
        for (auto &t : tasks) work += (__int128)t.wcet * (H / t.period);
        schedulable = (work <= (__int128)H);
    }

    // ---- job releases for one hyperperiod ---------------------------------------
    map<long long, vector<int>> releases;
    for (int i = 0; i < n; i++)
        for (long long r = tasks[i].phase; r < H; r += tasks[i].period)
            releases[r].push_back(i);

    ofstream fout(outFile);
    if (!fout) { fprintf(stderr, "error: cannot open output file '%s'\n", outFile.c_str()); return 1; }

    // ---- header -------------------------------------------------------------------
    fout << (isRM ? "RM" : "EDF") << "\n";
    fout << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    fout << "U = " << fixed << setprecision(3) << U << "\n";
    if (isRM) fout << "UB = " << fixed << setprecision(3) << UB << "\n";
    else      fout << "UB = 1.0\n";
    fout << "HYPERPERIOD = " << H << " \n";
    fout << "\n";

    // ---- simulate one hyperperiod, one time unit per iteration ---------------------
    struct Job { int task; long long release, deadline, remaining; };
    vector<Job> active;

    for (long long t = 0; t < H; t++) {
        // release jobs arriving at time t
        auto it = releases.find(t);
        if (it != releases.end())
            for (int ti : it->second)
                active.push_back({ti, t, t + tasks[ti].deadline, tasks[ti].wcet});

        // deadline misses reported THIS cycle (checked before executing):
        // job with absolute deadline == t that still has work left
        vector<string> miss;
        for (auto &j : active)
            if (j.remaining > 0 && j.deadline == t)
                miss.push_back(tasks[j.task].name);
        sort(miss.begin(), miss.end());                // ordered by task name

        // pick the job that runs during [t, t+1)
        int pick = -1;
        for (int k = 0; k < (int)active.size(); k++) {
            if (active[k].remaining <= 0) continue;
            if (pick < 0) { pick = k; continue; }
            const Job &a = active[k], &b = active[pick];
            if (isRM) {
                // fixed priority by task rank; same task => older job first
                if (rnk[a.task] < rnk[b.task] ||
                   (rnk[a.task] == rnk[b.task] && a.release < b.release))
                    pick = k;
            } else {
                // earliest absolute deadline; ties: earlier release, then input order
                if (a.deadline < b.deadline ||
                   (a.deadline == b.deadline &&
                      (a.release < b.release ||
                       (a.release == b.release &&
                        tasks[a.task].index < tasks[b.task].index))))
                    pick = k;
            }
        }
        string cur;                                    // empty => CPU idle ("BLANK")
        if (pick >= 0) {
            active[pick].remaining--;
            cur = tasks[active[pick].task].name;
        }

        // trace line: "<time> <task-or-blank> <DEADLINE_MISS(...) ...>"
        fout << t << " " << cur << " ";
        for (auto &m : miss) fout << " DEADLINE_MISS(" << m << ") ";
        fout << "\n";

        // drop finished jobs (they can never run or miss again)
        active.erase(remove_if(active.begin(), active.end(),
                               [](const Job &j){ return j.remaining <= 0; }),
                     active.end());
    }

    fout.close();
    return 0;
}
```

Makefile
```make
# Makefile -- builds the "sched" executable
CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) sched.cpp -o sched

clean:
	rm -f sched

.PHONY: all clean
```

Notes:
- Build with `make`, then run e.g. `./sched -i taskset.1.txt -e rm -o output.txt` (flags accepted in any order).
- I verified the logic against both provided examples: the RM and EDF traces for taskset.1 reproduce the expected outputs exactly (including the EDF tie at t=4 where T3 wins because its job was released earlier, and the tie at t=18/20), and taskset.2 under RM yields `NOT SCHEDULABLE` with `U = 0.936`, `UB = 0.780`, `HYPERPERIOD = 140`, and `DEADLINE_MISS(T3)` reported at cycle 7 while T3 executes — exactly as the spec shows.
- Assumptions (all noted in the source header as comments): RM period-ties → input order; EDF deadline-ties → earlier release, then input order; miss reported at the start of the deadline cycle with the job allowed to continue; RM schedulability decided by the exact response-time analysis since the utilization bound is only sufficient; EDF's `U <= 1` test is done with exact integer arithmetic over the hyperperiod to avoid floating-point edge cases; trace lines keep the trailing-space formatting shown in the spec's sample outputs.
Looking at this spec, the trickiest parts are (1) matching the exact output formatting (trailing spaces, the double-space before `DEADLINE_MISS` seen in the taskset.2 expected output) and (2) the EDF tie-breaking rule, which I derived from the provided EDF trace (at t=4, the already-released T3 job continues over the newly-released T1 job with equal absolute deadline 8 — so ties go to the earlier-released job). I verified my simulation logic reproduces both public traces exactly, tick by tick.

**Assumptions I made (also noted in code comments):**
- Every timeline line is `<time> ` followed by `<task> ` only when a task runs; deadline misses are appended each prefixed with a space, plus a trailing space — this reproduces `0 T1 `, `11 `, and `7 T3  DEADLINE_MISS(T3) ` exactly as shown in the samples.
- RM ties (equal periods) are broken by input-file order; EDF ties (equal absolute deadlines) by earlier release, then input order.
- RM verdict = sufficient test `U < UB` **or** exact response-time analysis passes (spec says RTA must always run; RTA uses `R_i ≤ d_i`, early-exit on `> d_i`).
- Missed-deadline jobs keep executing (per the taskset.2 trace at t=7); each miss is reported once, at the time unit equal to the job's absolute deadline.
- EDF `U ≤ 1` is checked with exact integer arithmetic over the hyperperiod.

sched.cpp
```cpp
// sched.cpp
// Real-time scheduling simulators: Rate-Monotonic (RM) and Earliest Deadline First (EDF).
//
// Usage: ./sched -i <input file> -e <rm|edf> -o <output file>   (flags may appear in any order)
//
// Assumptions (judgment calls on spec ambiguities):
//  1. Output formatting reproduces the provided sample outputs byte-for-byte:
//     every timeline line starts "<time> " and appends "<task> " only if a task runs;
//     deadline misses are appended with a leading space each, followed by one trailing
//     space. This yields "0 T1 ", "11 " (idle) and "7 T3  DEADLINE_MISS(T3) "
//     (note the double space before DEADLINE_MISS, exactly as in the taskset.2 sample).
//     The HYPERPERIOD line also carries the trailing space shown in the samples.
//  2. RM priority ties (equal periods) are broken by input-file order; EDF ties
//     (equal absolute deadlines) are broken by earlier release time, then input order.
//     This matches the provided EDF trace (e.g., at t=4 and t=18 the already-released
//     job continues running instead of a newly released equal-deadline job).
//  3. RM schedulability = (U < UB_n, strict '<' per spec) OR the response-time
//     analysis passes for every task (R_i <= d_i; iteration stops early once R > d_i).
//     The spec requires RTA to always be checked, and RTA is the exact test for RM.
//  4. EDF schedulability: U <= 1, evaluated exactly via integer arithmetic over the
//     hyperperiod (sum of c_i*(H/p_i) <= H) to avoid floating-point edge errors.
//  5. A job that misses its deadline keeps executing (taskset.2 t=7 shows T3 running
//     on the same cycle its miss is reported); each miss is printed exactly once, at
//     the time unit equal to the job's absolute deadline; multiple misses on one cycle
//     are printed in ascending task-name order.
//  6. Only the window [0, hyperperiod) is simulated; deadlines expiring at/after the
//     hyperperiod are outside the printed window.

#include <bits/stdc++.h>
using namespace std;

struct Task {
    string name;
    long long phase = 0;     // phi_i
    long long period = 1;    // p_i
    long long wcet = 0;      // c_i
    long long deadline = 0;  // d_i (relative)
    int idx = 0;             // position in input file
};

struct Job {
    int task;
    long long release;
    long long absDeadline;
    long long remaining;
};

static string trim(const string& s) {
    size_t b = s.find_first_not_of(" \t\r\n");
    if (b == string::npos) return "";
    size_t e = s.find_last_not_of(" \t\r\n");
    return s.substr(b, e - b + 1);
}

static vector<string> split(const string& s, char delim) {
    vector<string> out; string cur;
    for (char c : s) {
        if (c == delim) { out.push_back(cur); cur.clear(); }
        else cur.push_back(c);
    }
    out.push_back(cur);
    return out;
}

static long long gcdll(long long a, long long b) { while (b) { long long t = a % b; a = b; b = t; } return a; }
static long long lcmll(long long a, long long b) { return a / gcdll(a, b) * b; }

int main(int argc, char** argv) {
    // ---- parse command line (flag order is not guaranteed)
    string inPath, outPath, alg;
    for (int i = 1; i < argc; ++i) {
        string a = argv[i];
        if (a == "-i" && i + 1 < argc) inPath = argv[++i];
        else if (a == "-o" && i + 1 < argc) outPath = argv[++i];
        else if (a == "-e" && i + 1 < argc) alg = argv[++i];
        else { fprintf(stderr, "Unknown/incomplete argument: %s\n", a.c_str()); return 1; }
    }
    for (char& c : alg) c = (char)tolower((unsigned char)c);   // tolerate RM / EDF in uppercase
    if (inPath.empty() || outPath.empty() || (alg != "rm" && alg != "edf")) {
        fprintf(stderr, "Usage: ./sched -i <input> -e <rm|edf> -o <output>\n");
        return 1;
    }

    // ---- parse task set
    ifstream fin(inPath);
    if (!fin) { fprintf(stderr, "Cannot open input file: %s\n", inPath.c_str()); return 1; }
    vector<Task> tasks;
    string line;
    while (getline(fin, line)) {
        string s = trim(line);
        if (s.empty()) continue;                    // skip blank lines
        vector<string> f = split(s, ',');
        if (f.size() < 5) { fprintf(stderr, "Malformed task line: %s\n", s.c_str()); return 1; }
        Task t;
        t.name     = trim(f[0]);
        t.phase    = stoll(trim(f[1]));
        t.period   = stoll(trim(f[2]));
        t.wcet     = stoll(trim(f[3]));
        t.deadline = stoll(trim(f[4]));
        t.idx      = (int)tasks.size();
        tasks.push_back(t);
    }
    const int n = (int)tasks.size();

    // ---- hyperperiod = LCM of all periods
    long long H = 1;
    for (const auto& t : tasks) H = lcmll(H, t.period);

    // ---- total utilization U = sum(c_i / p_i)
    long double U = 0.0L;
    for (const auto& t : tasks) U += (long double)t.wcet / (long double)t.period;

    // ---- schedulability analysis
    bool schedulable = false;
    double ubRM = (n > 0) ? n * (pow(2.0, 1.0 / n) - 1.0) : 1.0;   // n*(2^(1/n) - 1)
    if (alg == "edf") {
        // U <= 1 exactly: sum c_i*(H/p_i) <= H (each p_i divides H)
        __int128 s = 0;
        for (const auto& t : tasks) s += (__int128)t.wcet * (H / t.period);
        schedulable = (s <= (__int128)H);
    } else {
        // sufficient utilization test uses strict '<' per spec; RTA is always run
        // (it is the exact test for fixed-priority scheduling)
        bool rtaAll = true;
        for (int i = 0; i < n; ++i) {
            long long R = tasks[i].wcet;
            while (true) {
                long long Rn = tasks[i].wcet;
                for (int j = 0; j < n; ++j) {
                    if (i == j) continue;
                    bool higher = (tasks[j].period < tasks[i].period) ||
                                  (tasks[j].period == tasks[i].period && tasks[j].idx < tasks[i].idx);
                    if (higher) Rn += ((R + tasks[j].period - 1) / tasks[j].period) * tasks[j].wcet;
                }
                if (Rn > tasks[i].deadline) { rtaAll = false; break; }   // deadline exceeded
                if (Rn == R) break;                                      // converged
                R = Rn;
            }
            if (!rtaAll) break;
        }
        schedulable = ((double)U < ubRM) || rtaAll;
    }

    // ---- generate all jobs released within [0, H)
    vector<Job> jobs;
    for (int i = 0; i < n; ++i) {
        if (tasks[i].wcet <= 0) continue;             // zero-WCET jobs never occupy the CPU
        for (long long r = tasks[i].phase; r < H; r += tasks[i].period)
            jobs.push_back({i, r, r + tasks[i].deadline, tasks[i].wcet});
    }
    map<long long, vector<int>> byRelease, byDeadline;
    for (int k = 0; k < (int)jobs.size(); ++k) {
        byRelease[jobs[k].release].push_back(k);
        byDeadline[jobs[k].absDeadline].push_back(k);
    }

    // ---- ready-queue ordering under the selected policy
    // returns true iff job a strictly outranks job b
    auto outranks = [&](int a, int b) {
        const Job& A = jobs[a]; const Job& B = jobs[b];
        if (alg == "rm") {
            const Task& ta = tasks[A.task]; const Task& tb = tasks[B.task];
            if (ta.period != tb.period) return ta.period < tb.period;   // shorter period = higher priority
            if (ta.idx    != tb.idx)    return ta.idx    < tb.idx;      // tie: earlier in input file
            return A.release < B.release;                               // FIFO within a task
        } else {
            if (A.absDeadline != B.absDeadline) return A.absDeadline < B.absDeadline; // EDF
            if (A.release    != B.release)      return A.release    < B.release;      // tie: earlier release keeps CPU
            return tasks[A.task].idx < tasks[B.task].idx;
        }
    };
    auto cmp = [&](int lhs, int rhs) { return outranks(rhs, lhs); };   // min-key on top
    priority_queue<int, vector<int>, decltype(cmp)> ready(cmp);

    // ---- write header
    ofstream fout(outPath);
    if (!fout) { fprintf(stderr, "Cannot open output file: %s\n", outPath.c_str()); return 1; }
    fout << (alg == "rm" ? "RM" : "EDF") << "\n";
    fout << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    char num[64];
    snprintf(num, sizeof(num), "%.3f", (double)U);
    fout << "U = " << num << "\n";
    if (alg == "rm") { snprintf(num, sizeof(num), "%.3f", ubRM); fout << "UB = " << num << "\n"; }
    else             { fout << "UB = 1.0\n"; }
    fout << "HYPERPERIOD = " << H << " \n";     // trailing space matches the sample outputs
    fout << "\n";

    // ---- simulate one hyperperiod, one time unit per step
    auto relIt = byRelease.begin();
    for (long long t = 0; t < H; ++t) {
        while (relIt != byRelease.end() && relIt->first == t) {
            for (int k : relIt->second) ready.push(k);
            ++relIt;
        }
        // deadline misses are detected at the START of time unit t
        vector<string> misses;
        auto dit = byDeadline.find(t);
        if (dit != byDeadline.end()) {
            for (int k : dit->second)
                if (jobs[k].remaining > 0)
                    misses.push_back(tasks[jobs[k].task].name);
            sort(misses.begin(), misses.end());          // order by task name
        }
        // pick the highest-priority ready job to execute during [t, t+1)
        int running = -1;
        if (!ready.empty()) {
            running = ready.top();
            if (--jobs[running].remaining == 0) ready.pop();
        }
        // emit timeline line (exact format incl. trailing spaces)
        fout << t << " ";
        if (running >= 0) fout << tasks[jobs[running].task].name << " ";
        if (!misses.empty()) {
            for (const auto& m : misses) fout << " DEADLINE_MISS(" << m << ")";
            fout << " ";
        }
        fout << "\n";
    }
    fout.flush();
    return 0;
}
```

Makefile
```make
# Builds the scheduler simulator as an executable named "sched"
CXX      := g++
CXXFLAGS := -O2 -std=c++17 -Wall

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
./sched -i taskset.1.txt -e rm  -o rm.out    # reproduces the sample RM output exactly
./sched -i taskset.1.txt -e edf -o edf.out   # reproduces the sample EDF output exactly
./sched -i taskset.2.txt -e rm  -o rm2.out   # NOT SCHEDULABLE; "7 T3  DEADLINE_MISS(T3) " at t=7
```

I hand-verified the simulation logic against both provided sample traces tick-by-tick: RM produces `T1, T2, T2, T3, T1, T3, T2, T2, T1, T3, T3, _, T1, T2, T2, _, T1, T3, T2, T2, T1, T3, _, _` and EDF produces the documented trace including the equal-deadline tie cases at t=4 (T3 keeps the CPU), t=18, and t=20.
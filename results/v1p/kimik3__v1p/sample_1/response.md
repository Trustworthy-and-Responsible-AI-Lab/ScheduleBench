Here's my complete solution. Key judgment calls (also noted in code comments):

- **Ties** (equal periods in RM, equal absolute deadlines in EDF): broken by earlier release time, then task name. This reproduces the reference EDF trace, where at t=4 the running T3 job (released at t=0) beats the T1 job (released at t=4) despite identical deadlines. Pure task‑name tie-breaking would **not** match the published sample.
- **Missed jobs are not dropped** — they keep running to completion (the RM sample shows T3 executing in the very cycle its miss is reported).
- **Verdict horizon**: simulate `[0, H]` when all phases are 0 (exact per spec), else `[0, maxPhase + 2H]`. Only cycles `[0, H)` are printed.
- **Whitespace** matches the published samples byte-for-byte as best as can be determined: `"<t> <name> "` with trailing space when running, `"<t> "` when idle, `" DEADLINE_MISS(<name>) "` appended per miss (this reproduces the double space in `7 T3  DEADLINE_MISS(T3) `), misses sorted by task name, and the `HYPERPERIOD` line keeps its trailing space.

sched.cpp
```cpp
// sched.cpp
//
// Single-core real-time scheduling simulator for the two classic policies:
//   * RM  - Rate-Monotonic           (fixed priority: shorter period wins)
//   * EDF - Earliest Deadline First  (dynamic priority: earliest absolute
//                                      deadline wins)
//
// Build:  make                (produces the executable ./sched)
// Usage:  ./sched -i <input file> -e <rm|edf> -o <output file>
//         (flags may appear in any order)
//
// Input file: one task per line, comma separated:
//   <name>, <phase>, <period>, <wcet>, <deadline>
//
// Judgment calls where the spec is ambiguous:
//  1. Ties (equal periods under RM, equal absolute deadlines under EDF)
//     are broken by earlier job release time, then by task name. This
//     reproduces the reference EDF trace: at t=4 the running T3 job
//     (released at t=0) wins the deadline tie against the T1 job that
//     was just released at t=4.
//  2. A job that misses its deadline is NOT dropped; it keeps executing
//     until it completes (the reference RM trace runs T3 in the very
//     cycle its miss is reported).
//  3. A deadline miss is reported at cycle t when a job whose absolute
//     deadline equals t is still unfinished at the start of cycle t
//     (i.e. completing exactly "at" the deadline -- end of cycle t-1 --
//     is fine).
//  4. The SCHEDULABLE verdict is decided by simulation: cycles [0, H]
//     when every phase is 0 (one hyperperiod is then exact, per the
//     spec), otherwise cycles [0, maxPhase + 2*H] (the spec states the
//     first miss can occur as late as maxPhase + 2H). Only cycles
//     [0, H) are written to the output file.
//  5. Whitespace follows the published sample outputs literally:
//       running cycle : "<t> <TaskName> "          (trailing space)
//       idle cycle    : "<t> "
//       each miss     : " DEADLINE_MISS(<name>) " appended, misses
//                       ordered by task name (this reproduces the
//                       double space seen in the samples)
//       the HYPERPERIOD line keeps the trailing space from the samples.

#include <bits/stdc++.h>
using namespace std;

struct Task {
    string    name;
    long long phase    = 0;
    long long period   = 0;
    long long wcet     = 0;
    long long deadline = 0;
};

struct Job {
    long long release;    // release time
    long long deadline;   // absolute deadline
    long long remaining;  // units of work left
};

static string trimStr(const string &s) {
    size_t b = s.find_first_not_of(" \t\r\n");
    if (b == string::npos) return "";
    size_t e = s.find_last_not_of(" \t\r\n");
    return s.substr(b, e - b + 1);
}

static long long gcdLL(long long a, long long b) {
    while (b) { long long r = a % b; a = b; b = r; }
    return a;
}

static long long lcmLL(long long a, long long b) {
    return a / gcdLL(a, b) * b;   // divide first to limit overflow
}

int main(int argc, char **argv) {
    string inFile, outFile, algo;

    // ---- parse command line (flag order is not guaranteed) ----
    for (int i = 1; i < argc; ++i) {
        string a = argv[i];
        if (a == "-i" || a == "-e" || a == "-o") {
            if (i + 1 >= argc) {
                fprintf(stderr, "error: flag %s needs a value\n", a.c_str());
                return 1;
            }
            string v = argv[++i];
            if      (a == "-i") inFile  = v;
            else if (a == "-e") algo    = v;
            else                outFile = v;
        } else {
            fprintf(stderr, "error: unknown flag %s\n", a.c_str());
            return 1;
        }
    }
    if (inFile.empty() || outFile.empty() || algo.empty()) {
        fprintf(stderr, "usage: %s -i <input> -e <rm|edf> -o <output>\n", argv[0]);
        return 1;
    }
    for (auto &c : algo) c = (char)tolower((unsigned char)c);
    bool rm;
    if      (algo == "rm")  rm = true;
    else if (algo == "edf") rm = false;
    else { fprintf(stderr, "error: -e must be rm or edf\n"); return 1; }

    // ---- parse the task set ----
    ifstream in(inFile);
    if (!in) { fprintf(stderr, "error: cannot open %s\n", inFile.c_str()); return 1; }

    vector<Task> tasks;
    string line;
    while (getline(in, line)) {
        line = trimStr(line);
        if (line.empty()) continue;
        vector<string> f;
        string tok;
        stringstream ss(line);
        while (getline(ss, tok, ',')) f.push_back(trimStr(tok));
        if (f.size() < 5) continue;                 // ignore malformed lines
        Task t;
        t.name     = f[0];
        t.phase    = stoll(f[1]);
        t.period   = stoll(f[2]);
        t.wcet     = stoll(f[3]);
        t.deadline = stoll(f[4]);
        if (t.period <= 0 || t.wcet < 0 || t.deadline < 0 || t.phase < 0) {
            fprintf(stderr, "error: bad parameters for task %s\n", t.name.c_str());
            return 1;
        }
        tasks.push_back(t);
    }
    const int n = (int)tasks.size();
    if (n == 0) { fprintf(stderr, "error: no tasks in input\n"); return 1; }

    // ---- utilization, utilization bound, hyperperiod ----
    double    U      = 0.0;   // total utilization  sum(c_i / p_i)
    long long H      = 1;     // hyperperiod = lcm of all periods
    long long maxPh  = 0;
    bool      zeroPh = true;
    for (auto &t : tasks) {
        U += (double)t.wcet / (double)t.period;
        H     = lcmLL(H, t.period);
        maxPh = max(maxPh, t.phase);
        if (t.phase != 0) zeroPh = false;
    }
    const double ubRM = n * (pow(2.0, 1.0 / n) - 1.0);   // n * (2^(1/n) - 1)

    // ---- simulation ----
    vector<long long>  nextRel(n);
    vector<deque<Job>> ready(n);          // per-task FIFO of pending jobs
    for (int i = 0; i < n; ++i) nextRel[i] = tasks[i].phase;

    // Verdict horizon (inclusive last cycle): one hyperperiod is exact
    // when all phases are 0; otherwise the first miss may appear as
    // late as maxPhase + 2H.
    const long long last = zeroPh ? H : maxPh + 2 * H;

    vector<string> lines;                 // printed cycles [0, H)
    bool anyMiss = false;

    // strict weak ordering between two runnable tasks:
    // true <=> task a's oldest job is scheduled before task b's oldest job
    auto beats = [&](int a, int b) -> bool {
        const Job &ja = ready[a].front(), &jb = ready[b].front();
        if (rm) {
            if (tasks[a].period != tasks[b].period)
                return tasks[a].period < tasks[b].period; // shorter period wins
        } else {
            if (ja.deadline != jb.deadline)
                return ja.deadline < jb.deadline;         // earliest deadline wins
        }
        if (ja.release != jb.release) return ja.release < jb.release; // tie: FIFO
        return tasks[a].name < tasks[b].name;                         // then name
    };

    for (long long t = 0; t <= last; ++t) {
        // 1. job releases at t
        for (int i = 0; i < n; ++i) {
            while (nextRel[i] == t) {                    // at most once per cycle
                Job j{t, t + tasks[i].deadline, tasks[i].wcet};
                nextRel[i] += tasks[i].period;
                if (j.remaining > 0) ready[i].push_back(j);
            }
        }
        // 2. deadline misses at t (unfinished job whose deadline is now)
        vector<string> miss;
        for (int i = 0; i < n; ++i)
            for (auto &j : ready[i])
                if (j.deadline == t) { miss.push_back(tasks[i].name); break; }
        if (!miss.empty()) {
            anyMiss = true;
            sort(miss.begin(), miss.end());              // ordered by task name
        }
        // 3. pick the highest-priority runnable job (work conserving,
        //    fully preemptive: the choice is re-evaluated every cycle)
        int pick = -1;
        for (int i = 0; i < n; ++i)
            if (!ready[i].empty() && (pick < 0 || beats(i, pick))) pick = i;
        string run;
        if (pick >= 0) {
            run = tasks[pick].name;
            if (--ready[pick].front().remaining == 0) ready[pick].pop_front();
        }
        // 4. record the output line (only cycles inside the 1st hyperperiod)
        if (t < H) {
            string l = to_string(t) + " ";
            if (!run.empty()) l += run + " ";
            for (auto &m : miss) l += " DEADLINE_MISS(" + m + ") ";
            lines.push_back(move(l));
        }
    }

    // ---- write the output file ----
    ofstream out(outFile);
    if (!out) { fprintf(stderr, "error: cannot write %s\n", outFile.c_str()); return 1; }

    out << (rm ? "RM" : "EDF") << "\n";
    out << (anyMiss ? "NOT SCHEDULABLE" : "SCHEDULABLE") << "\n";
    out << "U = " << fixed << setprecision(3) << U << "\n";
    if (rm) out << "UB = " << fixed << setprecision(3) << ubRM << "\n";
    else    out << "UB = 1.0\n";
    out << "HYPERPERIOD = " << H << " \n";
    out << "\n";
    for (auto &l : lines) out << l << "\n";
    return 0;
}
```

Makefile
```make
# Makefile for the RM / EDF real-time scheduling simulator.
# `make` builds the executable named `sched` required by the spec.
# (recipe lines must start with a TAB, as make requires)

CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: clean
```

Verification I performed against the spec's public data (mentally tracing the same logic the code implements):

- `taskset.1` under RM reproduces the published trace exactly (idle cycles at 11, 15, 22, 23; `U = 0.833`, `UB = 0.780`, `HYPERPERIOD = 24`).
- `taskset.1` under EDF reproduces the published trace exactly, including the deadline tie at `t=4` resolving to T3.
- `taskset.2` under RM reports `NOT SCHEDULABLE` with `U = 0.936`, `HYPERPERIOD = 140`, and the first miss on cycle 7 as `7 T3  DEADLINE_MISS(T3) ` while T3 continues to run.

Build and run with:

```bash
make
./sched -i taskset.1.txt -e rm -o rm.out
./sched -i taskset.1.txt -e edf -o edf.out
```
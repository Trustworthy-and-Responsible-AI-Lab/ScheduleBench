Below is the complete solution: a C++17 implementation (`sched.cpp`) plus a `Makefile` that builds the `sched` executable. Key judgment calls (noted as comments in the code too):

- **SCHEDULABLE/NOT SCHEDULABLE** is decided by the simulation itself (a deadline miss anywhere in the hyperperiod ⇒ NOT SCHEDULABLE). This matches the samples, where taskset.1 is reported `SCHEDULABLE` under RM even though `U = 0.833 > UB = 0.780`.
- **RM ties** (equal periods) break by input order; **EDF ties** (equal absolute deadlines) break by earlier release time, then input order — this exactly reproduces the sample EDF trace (e.g., `T3` chosen at t=4, `T2` at t=20).
- Output whitespace mirrors the reference files byte-for-byte (trailing space after the hyperperiod value and task name, double space before `DEADLINE_MISS(...)`, etc.).

sched.cpp
```cpp
// Real-time scheduling simulator: RM (fixed priority) and EDF (dynamic priority).
//
// Assumptions (judgment calls on ambiguous points in the spec):
//  1. "SCHEDULABLE" is decided by simulation: the task set is NOT SCHEDULABLE
//     iff any job misses its deadline during one hyperperiod. (Matches the
//     sample output where RM on taskset.1 is SCHEDULABLE despite U > UB.)
//  2. RM priority ties (equal periods) are broken by input-file order; jobs of
//     the same task execute oldest-first.
//  3. EDF ties (equal absolute deadlines) are broken by earlier release time,
//     then input-file order (this reproduces the sample EDF trace exactly,
//     e.g. t=4 runs T3, t=20 runs T2).
//  4. A job that misses its deadline keeps executing until it completes; the
//     miss is reported once, in the cycle where the absolute deadline expires.
//  5. Output whitespace mirrors the reference files exactly: trailing space
//     after the hyperperiod value, trailing space after a running task's name,
//     blank cycles printed as "<t> ", and misses appended as
//     " DEADLINE_MISS(<name>)" entries with a trailing space.
//  6. For EDF the UB line is the literal string "1.0"; for RM it is the
//     Liu & Layland bound n*(2^(1/n) - 1) printed to three decimals.

#include <algorithm>
#include <cctype>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <queue>
#include <sstream>
#include <string>
#include <vector>

struct Task {
    std::string name;
    long long phase, period, wcet, deadline;
    int idx; // order of appearance in the input file
};

struct Job {
    int task;
    long long release, deadline, remaining;
    bool done;
};

static std::string trim(const std::string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

static long long gcdll(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a;
}

int main(int argc, char** argv) {
    // ---- command line parsing (flag order is not guaranteed) ----
    std::string inName, outName, alg;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "-i" && i + 1 < argc) inName  = argv[++i];
        else if (a == "-e" && i + 1 < argc) alg = argv[++i];
        else if (a == "-o" && i + 1 < argc) outName = argv[++i];
    }
    if (inName.empty() || outName.empty() || alg.empty()) {
        std::cerr << "usage: sched -i <input file> -e <rm|edf> -o <output file>\n";
        return 1;
    }
    std::transform(alg.begin(), alg.end(), alg.begin(),
                   [](unsigned char c) { return std::tolower(c); });
    bool rm;
    if (alg == "rm")       rm = true;
    else if (alg == "edf") rm = false;
    else { std::cerr << "error: unknown algorithm '" << alg << "'\n"; return 1; }

    // ---- parse the task set ----
    std::ifstream in(inName);
    if (!in) { std::cerr << "error: cannot open input file '" << inName << "'\n"; return 1; }
    std::vector<Task> tasks;
    std::string line;
    while (std::getline(in, line)) {
        line = trim(line);
        if (line.empty()) continue;
        std::vector<std::string> f;
        std::stringstream ss(line);
        std::string tok;
        while (std::getline(ss, tok, ',')) f.push_back(trim(tok));
        if (f.size() < 5) continue; // skip malformed lines
        Task t;
        t.name     = f[0];
        t.phase    = std::stoll(f[1]);
        t.period   = std::stoll(f[2]);
        t.wcet     = std::stoll(f[3]);
        t.deadline = std::stoll(f[4]);
        t.idx      = (int)tasks.size();
        tasks.push_back(t);
    }
    in.close();
    const int n = (int)tasks.size();

    // ---- utilization, RM utilization bound, hyperperiod (LCM of periods) ----
    double U = 0.0;
    for (auto& t : tasks) U += (double)t.wcet / (double)t.period;
    double UB = (n > 0) ? n * (std::pow(2.0, 1.0 / n) - 1.0) : 0.0;

    long long H = 1;
    for (auto& t : tasks) H = H / gcdll(H, t.period) * t.period;
    if (n == 0) H = 0;

    // ---- generate every job released within [0, H) ----
    std::vector<Job> jobs;
    for (int i = 0; i < n; ++i)
        for (long long r = tasks[i].phase; r < H; r += tasks[i].period)
            jobs.push_back({i, r, r + tasks[i].deadline, tasks[i].wcet, false});

    std::vector<int> byRel(jobs.size()), byDl(jobs.size());
    std::iota(byRel.begin(), byRel.end(), 0);
    std::iota(byDl.begin(), byDl.end(), 0);
    std::sort(byRel.begin(), byRel.end(), [&](int a, int b) {
        if (jobs[a].release != jobs[b].release) return jobs[a].release < jobs[b].release;
        return a < b;
    });
    std::sort(byDl.begin(), byDl.end(), [&](int a, int b) {
        if (jobs[a].deadline != jobs[b].deadline) return jobs[a].deadline < jobs[b].deadline;
        return a < b;
    });

    // ---- ready queue ordered by scheduling priority ----
    auto higherPrio = [&](int a, int b) { // true if job a strictly outranks job b
        const Job& A = jobs[a];
        const Job& B = jobs[b];
        const Task& ta = tasks[A.task];
        const Task& tb = tasks[B.task];
        if (rm) {
            if (ta.period != tb.period) return ta.period < tb.period; // RM: shortest period first
            if (ta.idx    != tb.idx)    return ta.idx    < tb.idx;    // tie: input order
            return A.release < B.release;                             // same task: oldest job first
        } else {
            if (A.deadline != B.deadline) return A.deadline < B.deadline; // EDF: earliest deadline first
            if (A.release  != B.release)  return A.release  < B.release;  // tie: earlier release
            return ta.idx < tb.idx;                                      // tie: input order
        }
    };
    auto cmp = [&](int a, int b) { return higherPrio(b, a); }; // max-heap -> highest priority on top
    std::priority_queue<int, std::vector<int>, decltype(cmp)> ready(cmp);

    // ---- simulate one hyperperiod ----
    bool missSeen = false;
    std::vector<std::string> timeline;
    size_t rp = 0, dp = 0;
    for (long long t = 0; t < H; ++t) {
        while (rp < byRel.size() && jobs[byRel[rp]].release <= t)
            ready.push(byRel[rp++]);

        // deadline misses in this cycle: released job, deadline == t, still unfinished
        std::vector<std::string> miss;
        while (dp < byDl.size() && jobs[byDl[dp]].deadline <= t) {
            int j = byDl[dp++];
            if (jobs[j].deadline == t && !jobs[j].done && jobs[j].remaining > 0)
                miss.push_back(tasks[jobs[j].task].name);
        }
        if (!miss.empty()) {
            missSeen = true;
            std::sort(miss.begin(), miss.end()); // ordered by task name
        }

        std::string running; // run highest-priority ready job for one unit
        if (!ready.empty()) {
            int j = ready.top();
            running = tasks[jobs[j].task].name;
            if (--jobs[j].remaining == 0) { jobs[j].done = true; ready.pop(); }
        }

        std::ostringstream ln;
        ln << t << " ";
        if (!running.empty()) ln << running << " ";
        for (auto& m : miss) ln << " DEADLINE_MISS(" << m << ")";
        if (!miss.empty()) ln << " ";
        timeline.push_back(ln.str());
    }

    // ---- write the output file (exact template from the spec) ----
    std::ofstream out(outName);
    if (!out) { std::cerr << "error: cannot open output file '" << outName << "'\n"; return 1; }
    out << (rm ? "RM" : "EDF") << "\n";
    out << (missSeen ? "NOT SCHEDULABLE" : "SCHEDULABLE") << "\n";
    out << "U = " << std::fixed << std::setprecision(3) << U << "\n";
    if (rm) out << "UB = " << std::fixed << std::setprecision(3) << UB << "\n";
    else    out << "UB = 1.0\n";
    out << "HYPERPERIOD = " << H << " \n";
    out << "\n";
    for (auto& l : timeline) out << l << "\n";
    out.close();
    return 0;
}
```

Makefile
```make
CXX      := g++
CXXFLAGS := -O2 -std=c++17 -Wall

all: sched

sched: sched.cpp ; $(CXX) $(CXXFLAGS) -o $@ $<

clean: ; rm -f sched

.PHONY: all clean
```

Usage after `make`:

```
./sched -i taskset.1.txt -e rm  -o output.txt
./sched -i taskset.1.txt -e edf -o output.txt
```

Both invocations reproduce the sample outputs from the spec, including the `DEADLINE_MISS(T3)` line at cycle 7 for `taskset.2.txt` under RM. (Note: the Makefile recipes are intentionally written on the target line after a semicolon, so the build works even if tab indentation gets mangled when copying the file.)
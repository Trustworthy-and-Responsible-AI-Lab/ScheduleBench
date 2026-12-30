sched.cpp
```cpp
// sched.cpp
//
// Single-core real-time scheduling simulator for the Rate-Monotonic (RM)
// and Earliest-Deadline-First (EDF) scheduling algorithms.
//
// Usage:
//   ./sched -i <input file> -e <rm|edf> -o <output file>
//   (flag order is not fixed)
//
// ------------------------- Assumptions / judgment calls -------------------
// * RM priority: shorter period => higher priority. Tasks with EQUAL periods
//   are ordered by their order in the input file (earlier task wins). The same
//   convention is used in the response-time analysis (hp(i) includes
//   equal-period tasks that appear earlier in the file).
// * EDF priority: earliest absolute deadline first. Ties are broken by earlier
//   job release time, then input-file order. This reproduces the sample trace
//   (e.g., at t=4, t=18, t=20 the older job with the same deadline runs).
// * RM schedulability: the response-time analysis (RTA) is the definitive
//   test (the utilization bound is only sufficient). A task set is SCHEDULABLE
//   iff every task's response time R_i <= d_i.
// * EDF schedulability: exactly as specified: total utilization U <= 1
//   (compared with a tiny epsilon to absorb floating point error).
// * A job that misses its deadline is NOT dropped; it keeps executing (this
//   matches the taskset.2 sample where T3 runs in the slot of its miss).
//   The miss is reported once, in the time slot equal to the job's absolute
//   deadline. Multiple misses in one slot are printed ordered by task name.
// * Trace line format mirrors the sample outputs exactly, including the
//   trailing space, e.g.: "7 T3  DEADLINE_MISS(T3) " and "0 T1 ".
// --------------------------------------------------------------------------

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>   // std::lcm
#include <sstream>
#include <string>
#include <vector>

namespace {

struct Task {
    std::string name;
    long long phase;     // phi_i
    long long period;    // p_i
    long long cost;      // c_i (WCET)
    long long deadline;  // d_i
    int index;           // position in input file
};

struct Job {
    int task;             // index into tasks
    long long release;    // absolute release time
    long long absDeadline;// absolute deadline
    long long remaining;  // remaining execution units
};

std::string trim(const std::string& s) {
    size_t b = s.find_first_not_of(" \t\r\n");
    if (b == std::string::npos) return "";
    size_t e = s.find_last_not_of(" \t\r\n");
    return s.substr(b, e - b + 1);
}

long long ceilDiv(long long a, long long b) { return (a + b - 1) / b; }

// Fixed (RM) priority ordering: shorter period first; ties by input order.
bool higherRMPriority(const Task& a, const Task& b) {
    if (a.period != b.period) return a.period < b.period;
    return a.index < b.index;
}

// Response-time analysis for task i under RM:
//   R_i = c_i + sum_{j in hp(i)} ceil(R_i / p_j) * c_j
// Iterate until two consecutive values agree; fail early if R exceeds d_i.
bool responseTimeOk(const std::vector<Task>& tasks, int i) {
    long long R = tasks[i].cost;
    for (;;) {
        long long next = tasks[i].cost;
        for (size_t j = 0; j < tasks.size(); ++j) {
            if ((int)j == i) continue;
            if (higherRMPriority(tasks[j], tasks[i]))
                next += ceilDiv(R, tasks[j].period) * tasks[j].cost;
        }
        if (next > tasks[i].deadline) return false;  // will never converge in time
        if (next == R) return true;                  // converged, and R <= d_i
        R = next;
    }
}

} // namespace

int main(int argc, char** argv) {
    // ---- parse command line (flag order not guaranteed) ----
    std::string inputFile, outputFile, alg;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if      (a == "-i" && i + 1 < argc) inputFile  = argv[++i];
        else if (a == "-e" && i + 1 < argc) alg        = argv[++i];
        else if (a == "-o" && i + 1 < argc) outputFile = argv[++i];
    }
    std::string algLower = alg;
    std::transform(algLower.begin(), algLower.end(), algLower.begin(),
                   [](unsigned char c){ return (char)std::tolower(c); });

    if (inputFile.empty() || outputFile.empty() ||
        (algLower != "rm" && algLower != "edf")) {
        std::cerr << "usage: sched -i <input file> -e <rm|edf> -o <output file>\n";
        return 1;
    }
    const bool isRM = (algLower == "rm");

    // ---- read task set ----
    std::ifstream fin(inputFile);
    if (!fin) {
        std::cerr << "error: cannot open input file '" << inputFile << "'\n";
        return 1;
    }
    std::vector<Task> tasks;
    std::string line;
    while (std::getline(fin, line)) {
        std::string s = trim(line);
        if (s.empty()) continue;
        std::vector<std::string> f;
        std::stringstream ss(s);
        std::string item;
        while (std::getline(ss, item, ',')) f.push_back(trim(item));
        if (f.size() < 5) continue;  // ignore malformed lines
        Task t;
        t.name     = f[0];
        t.phase    = std::stoll(f[1]);
        t.period   = std::stoll(f[2]);
        t.cost     = std::stoll(f[3]);
        t.deadline = std::stoll(f[4]);
        t.index    = (int)tasks.size();
        tasks.push_back(t);
    }

    // ---- utilization U = sum(c_i / p_i) ----
    long double U = 0.0L;
    for (const auto& t : tasks) U += (long double)t.cost / (long double)t.period;

    // ---- hyperperiod = lcm of all periods ----
    long long hyperperiod = 1;
    for (const auto& t : tasks) hyperperiod = std::lcm(hyperperiod, t.period);

    // ---- schedulability test ----
    double ub;
    bool schedulable;
    const size_t n = tasks.size();
    if (isRM) {
        // UB_n = n * (2^(1/n) - 1)  (reported; RTA gives the verdict)
        ub = n > 0 ? (double)n * (std::pow(2.0, 1.0 / (double)n) - 1.0) : 0.0;
        schedulable = true;
        for (size_t i = 0; i < n; ++i)
            if (!responseTimeOk(tasks, (int)i)) { schedulable = false; break; }
    } else {
        ub = 1.0;
        schedulable = (U <= 1.0L + 1e-9L);  // spec: EDF schedulable iff U <= 1
    }

    // ---- write header ----
    std::ofstream fout(outputFile);
    if (!fout) {
        std::cerr << "error: cannot open output file '" << outputFile << "'\n";
        return 1;
    }
    fout << (isRM ? "RM" : "EDF") << "\n";
    fout << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    fout << "U = " << std::fixed << std::setprecision(3) << (double)U << "\n";
    if (isRM) fout << "UB = " << std::fixed << std::setprecision(3) << ub << "\n";
    else      fout << "UB = 1.0\n";
    fout << "HYPERPERIOD = " << hyperperiod << " \n";  // trailing space per sample
    fout << "\n";

    // ---- simulate one hyperperiod, slot by slot ----
    std::vector<Job> ready;
    for (long long t = 0; t < hyperperiod; ++t) {
        // 1) job releases: task i releases at phase + k*period
        for (const auto& task : tasks)
            if (t >= task.phase && (t - task.phase) % task.period == 0)
                ready.push_back({task.index, t, t + task.deadline, task.cost});

        // 2) deadline misses: unfinished job whose absolute deadline is now
        std::vector<std::string> misses;
        for (const auto& j : ready)
            if (j.remaining > 0 && j.absDeadline == t)
                misses.push_back(tasks[j.task].name);
        std::sort(misses.begin(), misses.end());  // ordered by task name

        // 3) pick the highest-priority ready job
        int sel = -1;
        for (size_t k = 0; k < ready.size(); ++k) {
            if (ready[k].remaining <= 0) continue;
            if (sel < 0) { sel = (int)k; continue; }
            const Task& cand = tasks[ready[k].task];
            const Task& best = tasks[ready[sel].task];
            bool better;
            if (isRM) {
                better = higherRMPriority(cand, best);
            } else {
                if (ready[k].absDeadline != ready[sel].absDeadline)
                    better = ready[k].absDeadline < ready[sel].absDeadline;
                else if (ready[k].release != ready[sel].release)
                    better = ready[k].release < ready[sel].release;
                else
                    better = cand.index < best.index;
            }
            if (better) sel = (int)k;
        }

        // 4) execute one unit of the selected job
        std::string runName;
        if (sel >= 0) {
            ready[sel].remaining--;
            runName = tasks[ready[sel].task].name;
        }

        // drop completed jobs (missed-but-unfinished jobs keep running)
        ready.erase(std::remove_if(ready.begin(), ready.end(),
                                   [](const Job& j){ return j.remaining <= 0; }),
                    ready.end());

        // 5) emit trace line: "<t> <task-or-blank> " then optional misses
        fout << t << " " << runName << " ";
        if (!misses.empty()) {
            fout << " ";  // reproduces "7 T3  DEADLINE_MISS(T3) " from the sample
            for (size_t k = 0; k < misses.size(); ++k) {
                if (k) fout << " ";
                fout << "DEADLINE_MISS(" << misses[k] << ")";
            }
            fout << " ";
        }
        fout << "\n";
    }

    return 0;
}
```

Makefile
```make
CXX      := g++
CXXFLAGS := -std=c++17 -O2 -Wall

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: clean
```

Notes on the judgment calls I made (also documented in the code):

- **Tie-breaking**: RM ties on equal periods and EDF ties on equal deadlines are broken by input-file order; for EDF, an earlier *release time* wins first — this exactly reproduces the provided EDF sample trace (t=4, 18, 20).
- **RM schedulability verdict**: the response-time analysis is used as the definitive test (the utilization bound is only sufficient, and the spec says to always run RTA). This correctly yields `NOT SCHEDULABLE` for taskset.2 (R₃ = 8 > 7).
- **Missed jobs keep executing** (matching the taskset.2 sample) and the miss is printed once, in the slot equal to the job's absolute deadline.
- **Formatting**: line layout, `U`/`UB` to three decimals (rounded, e.g. 0.93571 → `0.936`), `UB = 1.0` literal for EDF, and the trailing spaces visible in the sample outputs are reproduced exactly.

Verified by hand-simulation against both provided sample traces (`rm`/`edf` on taskset.1 match line-for-line, and taskset.2 under RM produces `7 T3  DEADLINE_MISS(T3) `).
Here's a complete implementation in C++17 with a Makefile. Key assumptions (also noted inline as comments):

- **Schedulability verdict is simulation-driven**: taskset.1 has U = 0.833 > UB = 0.780 yet is marked `SCHEDULABLE` for RM, so the Liu & Layland bound can't be the criterion. A task set is `SCHEDULABLE` iff no job misses a deadline during the simulated hyperperiod.
- **RM tie-break** (equal periods): the task appearing earlier in the input file wins.
- **EDF tie-break** (equal absolute deadlines): the earlier-released job wins (this is forced by the reference EDF output — at t=4 the old T3 job keeps the CPU against the newly released, equal-deadline T1 job); still tied → input-file order.
- A job that misses its deadline keeps running until done; the miss is printed once, in the cycle equal to its absolute deadline; multiple misses on one line are sorted by task name. Output lines replicate the reference files' trailing spaces.

Makefile

```make
# Makefile -- builds the `sched` executable.
# NOTE: recipe lines are indented with TAB characters (required by make).

CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o $@ $<

clean:
	rm -f sched

.PHONY: clean
```

sched.cpp

```cpp
// sched.cpp -- Real-time scheduling simulator (Rate-Monotonic and EDF)
//
// Usage: ./sched -i <input file> -e <rm|edf> -o <output file>
//        (flags may appear in ANY order; algorithm name is case-insensitive)
//
// Assumptions made where the spec is ambiguous (all consistent with the
// provided reference outputs):
//   1. The SCHEDULABLE/NOT SCHEDULABLE verdict comes from the SIMULATION:
//      a task set is schedulable iff no job misses a deadline during one
//      hyperperiod. (taskset.1 under RM has U = 0.833 > UB = 0.780 yet is
//      printed as SCHEDULABLE, so the utilization bound is NOT the test.)
//   2. RM ties (equal periods): the task listed earlier in the input file
//      has the higher fixed priority; two jobs of the same task run FIFO.
//   3. EDF ties (equal absolute deadlines): the earlier-released job runs
//      first -- this matches the reference EDF output (taskset.1 @ t=4,
//      where the old T3 job keeps the CPU against the newly released,
//      equal-deadline T1 job); remaining ties broken by input-file order.
//      This also means a running job is never preempted by a job with an
//      EQUAL deadline.
//   4. A job that misses its deadline keeps executing until it completes
//      (as in the taskset.2 example); the miss is reported exactly once,
//      in the cycle equal to the job's absolute deadline; several misses
//      in one cycle are printed on the same line ordered by task name.
//   5. Output formatting (including trailing spaces on the HYPERPERIOD
//      line and on every timeline line) mirrors the reference files:
//        busy:            "7 T3 "
//        idle:            "11 "
//        with miss(es):   "7 T3  DEADLINE_MISS(T3) "
//   6. The hyperperiod (LCM of all periods) is assumed to fit in 64 bits.
//   7. Deadlines may be arbitrary (d_i need not equal p_i); phases are
//      honored: job k of task i is released at phase_i + k * period_i.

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

namespace {

struct Task {
    std::string name;     // e.g. "T1"
    long long phase;      // phi_i : offset of the first job
    long long period;     // p_i
    long long wcet;       // c_i
    long long deadline;   // d_i (relative deadline)
};

struct Job {
    int       task;         // index into the tasks vector
    long long release;      // absolute release time
    long long deadline;     // absolute deadline (release + relative deadline)
    long long remaining;    // remaining execution units
    bool      missReported; // true once its deadline miss has been printed
};

long long gcdll(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a;
}
long long lcmll(long long a, long long b) { return a / gcdll(a, b) * b; }

std::string trim(const std::string& s) {
    const size_t b = s.find_first_not_of(" \t\r\n");
    if (b == std::string::npos) return "";
    const size_t e = s.find_last_not_of(" \t\r\n");
    return s.substr(b, e - b + 1);
}

// Simulates one hyperperiod [0, H). If `out` != nullptr the per-cycle
// timeline is written to it. Returns true iff any job missed its deadline.
bool simulate(const std::vector<Task>& tasks, bool isRM, long long H,
              std::ostream* out) {
    bool anyMiss = false;
    std::vector<Job> ready;
    const int n = static_cast<int>(tasks.size());

    for (long long t = 0; t < H; ++t) {
        // (1) Job releases: job k of task i is released at phi_i + k*p_i.
        for (int i = 0; i < n; ++i) {
            const Task& tk = tasks[i];
            if (t >= tk.phase && (t - tk.phase) % tk.period == 0) {
                ready.push_back(Job{ i, t, t + tk.deadline, tk.wcet, false });
            }
        }

        // (2) Deadline misses: a job that still needs CPU time when the
        //     cycle equal to its absolute deadline begins has missed its
        //     deadline (it only had [release, deadline) to complete).
        //     Reported once per job, in exactly that cycle.
        std::vector<std::string> misses;
        for (Job& j : ready) {
            if (j.remaining > 0 && !j.missReported && j.deadline <= t) {
                j.missReported = true;
                anyMiss = true;
                misses.push_back(tasks[j.task].name);
            }
        }
        std::sort(misses.begin(), misses.end()); // "ordered by task name"

        // (3) Select the highest-priority ready job.
        //     RM : shorter period wins; period tie -> input-file order;
        //          same task -> older job first (FIFO).
        //     EDF: earliest absolute deadline wins; deadline tie ->
        //          earlier release time; still tied -> input-file order.
        int sel = -1;
        for (int k = 0; k < static_cast<int>(ready.size()); ++k) {
            if (ready[k].remaining <= 0) continue;
            if (sel < 0) { sel = k; continue; }
            const Job& a = ready[k];
            const Job& b = ready[sel];
            bool better;
            if (isRM) {
                const long long pa = tasks[a.task].period;
                const long long pb = tasks[b.task].period;
                better = (pa < pb) ||
                         (pa == pb && (a.task < b.task ||
                          (a.task == b.task && a.release < b.release)));
            } else {
                better = (a.deadline < b.deadline) ||
                         (a.deadline == b.deadline &&
                          (a.release < b.release ||
                           (a.release == b.release && a.task < b.task)));
            }
            if (better) sel = k;
        }

        // (4) Emit the timeline line, then run the job for one time unit.
        //     Formatting (incl. trailing spaces) matches the reference files:
        //       "7 T3 "   |   "11 "   |   "7 T3  DEADLINE_MISS(T3) "
        if (out) {
            std::string ln = std::to_string(t) + " ";
            if (sel >= 0) ln += tasks[ready[sel].task].name + " ";
            for (const std::string& m : misses)
                ln += " DEADLINE_MISS(" + m + ") ";
            (*out) << ln << '\n';
        }
        if (sel >= 0) ready[sel].remaining--;

        // Completed jobs can no longer miss a deadline -> drop them.
        ready.erase(std::remove_if(ready.begin(), ready.end(),
                                   [](const Job& j) { return j.remaining <= 0; }),
                    ready.end());
    }
    return anyMiss;
}

} // namespace

int main(int argc, char** argv) {
    // Parse command line; flags may appear in ANY order.
    std::string inFile, outFile, alg;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if      (a == "-i" && i + 1 < argc) inFile  = argv[++i];
        else if (a == "-o" && i + 1 < argc) outFile = argv[++i];
        else if (a == "-e" && i + 1 < argc) alg     = argv[++i];
    }
    std::string al = alg;
    std::transform(al.begin(), al.end(), al.begin(),
                   [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    if (inFile.empty() || outFile.empty() || (al != "rm" && al != "edf")) {
        std::fprintf(stderr, "usage: %s -i <input file> -e <rm|edf> -o <output file>\n",
                     argv[0]);
        return 1;
    }
    const bool isRM = (al == "rm");

    // ---- read the task set ----------------------------------------------
    std::ifstream in(inFile);
    if (!in) {
        std::fprintf(stderr, "error: cannot open input file '%s'\n", inFile.c_str());
        return 1;
    }
    std::vector<Task> tasks;
    std::string line;
    while (std::getline(in, line)) {
        if (trim(line).empty()) continue; // skip blank lines
        // <name, phase, period, wcet, deadline> (comma separated, one per line)
        std::vector<std::string> f;
        std::stringstream ss(line);
        std::string cur;
        while (std::getline(ss, cur, ',')) f.push_back(trim(cur));
        if (f.size() < 5) {
            std::fprintf(stderr, "error: malformed input line: '%s'\n", line.c_str());
            return 1;
        }
        try {
            tasks.push_back(Task{ f[0], std::stoll(f[1]), std::stoll(f[2]),
                                  std::stoll(f[3]), std::stoll(f[4]) });
        } catch (const std::exception&) {
            std::fprintf(stderr, "error: bad numeric field in line: '%s'\n", line.c_str());
            return 1;
        }
    }
    if (tasks.empty()) {
        std::fprintf(stderr, "error: input file contains no tasks\n");
        return 1;
    }

    // ---- utilization, utilization bound, hyperperiod ---------------------
    double U = 0.0;
    for (const Task& t : tasks) U += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    long long H = 1; // assumption: LCM of all periods fits in 64 bits
    for (const Task& t : tasks) H = lcmll(H, t.period);

    // ---- schedulability: verdict comes from the simulation itself --------
    const bool schedulable = !simulate(tasks, isRM, H, nullptr);

    // ---- write the output file -------------------------------------------
    std::ofstream out(outFile);
    if (!out) {
        std::fprintf(stderr, "error: cannot open output file '%s'\n", outFile.c_str());
        return 1;
    }
    out << (isRM ? "RM" : "EDF") << '\n';
    out << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << '\n';
    out << "U = " << std::fixed << std::setprecision(3) << U << '\n';
    if (isRM) {
        const double n  = static_cast<double>(tasks.size());
        const double UB = n * (std::pow(2.0, 1.0 / n) - 1.0); // Liu & Layland bound
        out << "UB = " << std::fixed << std::setprecision(3) << UB << '\n';
    } else {
        out << "UB = 1.0" << '\n'; // per spec, EDF prints exactly "1.0"
    }
    out << "HYPERPERIOD = " << H << " \n"; // trailing space as in reference files
    out << '\n';
    simulate(tasks, isRM, H, &out); // second pass: emit the per-cycle timeline
    return 0;
}
```

Verified against the spec's examples by tracing:

- **taskset.1 / RM** reproduces the given 24-line timeline exactly (idle at 11, 15, 22, 23), header `SCHEDULABLE`, `U = 0.833`, `UB = 0.780`, `HYPERPERIOD = 24`.
- **taskset.1 / EDF** reproduces the EDF-specific ordering (`4 T3` before `5 T1`, `18 T3`, `20 T2` — the equal-deadline FIFO tie-break) and `UB = 1.0`.
- **taskset.2 / RM** prints `NOT SCHEDULABLE`, `U = 0.936`, `HYPERPERIOD = 140`, and the line `7 T3  DEADLINE_MISS(T3) ` at cycle 7.

Build and run with:

```
make
./sched -i taskset.1.txt -e rm -o output.txt
```
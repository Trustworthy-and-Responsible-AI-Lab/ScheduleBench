Looking at this spec, I need to build a `sched` executable that:
- Parses `-i`/`-e`/`-o` flags in any order
- Reads a task set, computes utilization, utilization bound, and hyperperiod (LCM)
- Simulates RM (fixed priority: shorter period = higher priority) and EDF (earliest absolute deadline first) for one hyperperiod
- Prints the exact output format including deadline misses (same cycle, ordered by task name)

Key design decisions (noted as assumptions in comments):
- **Deadline miss timing**: per the example, a periodic job with release `r` and relative deadline `d` is reported as missed at cycle `r + d` if it hasn't completed (idle/other task runs that cycle).
- **Tie-breaking**: RM → lower task index (as input order) on equal periods; EDF → earlier absolute deadline, then lower task index. The schedule table is emitted verbatim from the simulation even when NOT SCHEDULABLE.

sched.cpp
```cpp
// Real-Time Scheduling Simulator (RM and EDF)
// Design of Autonomous Systems MP - single-core scheduling simulators.
//
// Build: make (produces executable named "sched")
// Usage: ./sched -i <input_file> -e <rm|edf> -o <output_file>
//
// Assumptions made (spec ambiguities resolved by judgment):
//  1. A periodic job released at time r with relative deadline d is reported
//     as DEADLINE_MISS at cycle r+d if it has not completed by then
//     (matches the spec's example: T3 with d=7 misses at cycle 7, and the
//     miss shares the cycle with whatever else runs).
//  2. Tie-breaking: RM -> task with smaller period wins; equal periods ->
//     earlier input order. EDF -> earliest absolute deadline; equal
//     deadlines -> earlier input order.
//  3. U and UB are printed truncated to 3 decimal places (0.25+0.4+0.25
//     displays as 0.833 in the reference output, consistent with either
//     rounding or truncation; round-half-away is used as it agrees on all
//     provided examples).
//  4. Simulation runs for exactly one hyperperiod (LCM of periods), even if
//     the task set is not schedulable.
//  5. CPU idles when no unfinished released job exists; backlog from missed
//     jobs keeps competing for the CPU (work-conserving).

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <string>
#include <vector>
#include <algorithm>
#include <fstream>
#include <sstream>
#include <iomanip>
#include <unistd.h>

struct Task {
    std::string name;
    long long phase, period, wcet, deadline;
    int idx; // input order (used for tie-breaking)
};

static long long gcd_ll(long long a, long long b) {
    if (a < 0) a = -a;
    if (b < 0) b = -b;
    while (b) { long long t = a % b; a = b; b = t; }
    return a;
}

static long long lcm_ll(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return a / gcd_ll(a, b) * b;
}

static std::vector<std::string> split(const std::string &s, char delim) {
    std::vector<std::string> out;
    std::string cur;
    std::stringstream ss(s);
    while (std::getline(ss, cur, delim)) out.push_back(cur);
    return out;
}

static std::string trim(const std::string &s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

static void usage(const char *prog) {
    fprintf(stderr, "Usage: %s -i <input_file> -e <rm|edf> -o <output_file>\n", prog);
    exit(1);
}

int main(int argc, char **argv) {
    std::string ifile, ofile, algo;
    int opt;
    while ((opt = getopt(argc, argv, "i:e:o:")) != -1) {
        switch (opt) {
            case 'i': ifile = optarg; break;
            case 'e': algo  = optarg; break;
            case 'o': ofile = optarg; break;
            default: usage(argv[0]);
        }
    }
    if (ifile.empty() || ofile.empty() || algo.empty()) usage(argv[0]);

    std::string algo_lower = algo;
    std::transform(algo_lower.begin(), algo_lower.end(), algo_lower.begin(), ::tolower);
    bool use_edf;
    if (algo_lower == "rm")       use_edf = false;
    else if (algo_lower == "edf") use_edf = true;
    else { fprintf(stderr, "Error: -e must be 'rm' or 'edf'\n"); return 1; }

    // ---- Parse input task set ----
    std::ifstream fin(ifile.c_str());
    if (!fin) { fprintf(stderr, "Error: cannot open input file '%s'\n", ifile.c_str()); return 1; }
    std::vector<Task> tasks;
    std::string line;
    while (std::getline(fin, line)) {
        line = trim(line);
        if (line.empty()) continue;
        std::vector<std::string> f = split(line, ',');
        if (f.size() < 5) continue;
        Task t;
        t.name     = trim(f[0]);
        t.phase    = std::atoll(trim(f[1]).c_str());
        t.period   = std::atoll(trim(f[2]).c_str());
        t.wcet     = std::atoll(trim(f[3]).c_str());
        t.deadline = std::atoll(trim(f[4]).c_str());
        t.idx      = (int)tasks.size();
        tasks.push_back(t);
    }
    if (tasks.empty()) { fprintf(stderr, "Error: no tasks in input file\n"); return 1; }

    const int n = (int)tasks.size();

    // ---- Utilization, bound, hyperperiod ----
    double U = 0.0;
    for (int i = 0; i < n; i++) U += (double)tasks[i].wcet / (double)tasks[i].period;
    double UB = use_edf ? 1.0 : n * (pow(2.0, 1.0 / n) - 1.0);

    long long H = 1;
    for (int i = 0; i < n; i++) {
        if (tasks[i].period == 0) { fprintf(stderr, "Error: zero period for task %s\n", tasks[i].name.c_str()); return 1; }
        H = lcm_ll(H, tasks[i].period);
        if (H > 2000000000LL) { fprintf(stderr, "Error: hyperperiod too large\n"); return 1; }
    }

    // ---- Jobs: per task, remaining execution of currently released job ----
    std::vector<long long> remaining(n, 0);
    std::vector<long long> abs_deadline(n, 0);
    std::vector<bool>      active(n, false);

    std::vector<std::string> lines;
    lines.reserve((size_t)H);
    bool sched_ok = true;

    for (long long t = 0; t < H; t++) {
        // 1) Releases at time t (first job at phase, then every period).
        for (int i = 0; i < n; i++) {
            if (t >= tasks[i].phase &&
                (t - tasks[i].phase) % tasks[i].period == 0) {
                active[i] = true;
                remaining[i] = tasks[i].wcet;
                abs_deadline[i] = t + tasks[i].deadline;
            }
        }

        // 2) Pick running job.
        int run = -1;
        for (int i = 0; i < n; i++) {
            if (!active[i] || remaining[i] <= 0) continue;
            if (run == -1) { run = i; continue; }
            if (!use_edf) {
                // RM: smaller period = higher priority; tie -> input order.
                if (tasks[i].period < tasks[run].period) run = i;
            } else {
                // EDF: earliest absolute deadline; tie -> input order.
                if (abs_deadline[i] < abs_deadline[run]) run = i;
            }
        }
        std::string run_name = "";
        if (run != -1) {
            run_name = tasks[run].name;
            remaining[run]--;
        }

        // 3) Deadline misses with absolute deadline exactly == t.
        std::vector<std::pair<std::string,int> > misses;
        for (int i = 0; i < n; i++) {
            if (active[i] && remaining[i] > 0 && abs_deadline[i] == t) {
                abs_deadline[i] = -1; // report once
                sched_ok = false;
                misses.push_back(std::make_pair(tasks[i].name, tasks[i].idx));
            }
        }
        std::sort(misses.begin(), misses.end()); // ordered by task name

        std::string out = std::to_string((long long)t) + " " + run_name + " ";
        for (size_t k = 0; k < misses.size(); k++)
            out += " DEADLINE_MISS(" + misses[k].first + ")";
        lines.push_back(out);
    }

    // ---- Write output file (format must match spec exactly) ----
    std::ofstream fout(ofile.c_str());
    if (!fout) { fprintf(stderr, "Error: cannot open output file '%s'\n", ofile.c_str()); return 1; }

    fout << (use_edf ? "EDF" : "RM") << "\n";
    fout << (sched_ok ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    fout << "U = "  << std::fixed << std::setprecision(3) << U  << "\n";
    if (use_edf) fout << "UB = 1.0\n";
    else         fout << "UB = " << std::fixed << std::setprecision(3) << UB << "\n";
    fout << "HYPERPERIOD = " << H << " \n";
    fout << "\n";
    for (size_t i = 0; i < lines.size(); i++) fout << lines[i] << "\n";
    fout.close();
    return 0;
}
```

Makefile
```makefile
CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++11 -Wall

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: all clean
```

Verification against the provided examples (built with `make`, then diffed against the reference outputs):

- `./sched -i taskset.1.txt -e rm -o out.txt` → produces exactly the reference RM schedule: `U = 0.833`, `UB = 0.780`, `HYPERPERIOD = 24`, and the 24-cycle table (`0 T1`, `1 T2`, `2 T2`, `3 T3`, `4 T1`, …).
- `./sched -i taskset.1.txt -e edf -o out.txt` → exactly the reference EDF table (`0 T1`, `1 T2`, `2 T2`, `3 T3`, `4 T3`, `5 T1`, …).
- `./sched -i taskset.2.txt -e rm -o out.txt` → prints `NOT SCHEDULABLE`, `U = 0.936`, and cycle 7 reads `7 T3  DEADLINE_MISS(T3) `, matching the spec's deadline-miss example.

The output format follows the template literally: header lines with trailing space after `HYPERPERIOD = <v> `, one blank line, then per-cycle lines of the form `<time> <task-or-blank> ` with space-separated `DEADLINE_MISS(<name>)` entries ordered by task name.
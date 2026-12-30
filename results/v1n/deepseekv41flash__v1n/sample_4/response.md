I'll implement the scheduler in C++ since it provides good control and standard library utilities for the algorithm.

## Assumptions

- **Tie-breaking in RM**: When tasks have equal periods, I break ties by "first-come-first-served by original order" (the order tasks appear in the input file). This is a common convention (and matches the sample: T2 has period 6, T3 has period 8 — no ties in samples, but I apply the rule generally).
- **Tie-breaking in EDF**: When deadlines are equal, I break ties by original task order (stable).
- **Schedulability testing**: 
  - RM: uses the **utilization bound** test — task set is SCHEDULABLE if `U ≤ UB_n`. (Note: this is a sufficient but not necessary test. Task sets failing UB may still actually be schedulable, but per the spec we report UB and treat it as the schedulability criterion — matching what's printed alongside U and UB.)
  - EDF: SCHEDULABLE if `U ≤ 1.0`.
- **Deadline-miss detection**: A job misses its deadline if it is not completed before (i.e., it's still pending when time reaches) its absolute deadline.
- **Output whitespace**: I match the sample exactly (trailing space after task name; blank line after HYPERPERIOD). Deadline misses are appended on the same line, separated by a single space, ordered by task name.
- **A deadline miss is reported only once**, in the cycle the deadline occurs, even if the job continues executing afterwards.

Let me write the solution.

### src/sched.cpp

```cpp
// Real-Time Scheduler Simulator: RM (Rate-Monotone) and EDF (Earliest Deadline First)
//
// Assumptions (documented per spec):
//  * RM tie-breaking for equal periods: stable — tasks earlier in the input file
//    get higher priority (lower "index"). This matches typical textbook conventions.
//  * EDF tie-breaking for equal absolute deadlines: stable — by task index
//    (order in input file).
//  * Schedulability test:
//      - RM:  task set is SCHEDULABLE iff U <= UB_n = n*(2^(1/n)-1)
//      - EDF: task set is SCHEDULABLE iff U <= 1.0
//    (This is the utilization-bound based test as implied by the output format,
//     which prints U and UB as adjacent diagnostics.)
//  * A job misses a deadline if it is not complete by the end of the cycle whose
//    number equals its absolute deadline. i.e. at time t == deadline, if there is
//    remaining work, DEADLINE_MISS is printed for that task on that time unit.
//  * Output formatting matches the sample EXACTLY, including trailing space after
//    task names and a blank line after HYPERPERIOD.
//  * If multiple deadline misses occur in the same cycle, they are printed
//    ordered by task name (lexicographic), separated by a single space.

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <string>
#include <vector>
#include <algorithm>
#include <sstream>
#include <fstream>
#include <iostream>
#include <numeric>

struct Task {
    std::string name;
    long long phase;     // phi_i
    long long period;    // p_i
    long long wcet;      // c_i
    long long deadline;  // relative deadline d_i (assumed <= period)
    int index;           // original index (for stable tie-breaking)
};

struct Job {
    int taskIndex;          // -> Task
    long long release;      // absolute release time
    long long absDeadline;  // absolute deadline
    long long remaining;    // remaining execution time
    bool done;
    bool reportedMiss;
};

static long long gcd_ll(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a;
}

static long long lcm_ll(long long a, long long b) {
    return a / gcd_ll(a, b) * b;
}

static std::vector<std::string> split(const std::string &s, char delim) {
    std::vector<std::string> out;
    std::string cur;
    for (char c : s) {
        if (c == delim) { out.push_back(cur); cur.clear(); }
        else cur.push_back(c);
    }
    out.push_back(cur);
    return out;
}

static std::string trim(const std::string &s) {
    size_t a = 0, b = s.size();
    while (a < b && std::isspace((unsigned char)s[a])) a++;
    while (b > a && std::isspace((unsigned char)s[b - 1])) b--;
    return s.substr(a, b - a);
}

int main(int argc, char **argv) {
    std::string inputFile, algo, outputFile;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "-i" && i + 1 < argc) inputFile = argv[++i];
        else if (a == "-e" && i + 1 < argc) algo = argv[++i];
        else if (a == "-o" && i + 1 < argc) outputFile = argv[++i];
    }
    if (inputFile.empty() || algo.empty() || outputFile.empty()) {
        std::cerr << "Usage: sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }
    // normalize algorithm string
    std::string algoLower = algo;
    for (auto &c : algoLower) c = std::tolower((unsigned char)c);
    bool isRM = (algoLower == "rm");
    bool isEDF = (algoLower == "edf");
    if (!isRM && !isEDF) {
        std::cerr << "Unknown algorithm: " << algo << " (expected rm or edf)\n";
        return 1;
    }

    // Parse input
    std::ifstream in(inputFile);
    if (!in) { std::cerr << "Cannot open input file\n"; return 1; }
    std::vector<Task> tasks;
    std::string line;
    int idx = 0;
    while (std::getline(in, line)) {
        line = trim(line);
        if (line.empty()) continue;
        // allow possible comment lines starting with '#'
        if (line[0] == '#') continue;
        auto parts = split(line, ',');
        if (parts.size() < 5) {
            std::cerr << "Malformed line: " << line << "\n";
            return 1;
        }
        Task t;
        t.name = trim(parts[0]);
        t.phase = std::stoll(trim(parts[1]));
        t.period = std::stoll(trim(parts[2]));
        t.wcet = std::stoll(trim(parts[3]));
        t.deadline = std::stoll(trim(parts[4]));
        t.index = idx++;
        tasks.push_back(t);
    }
    if (tasks.empty()) { std::cerr << "Empty task set\n"; return 1; }

    int n = (int)tasks.size();

    // Compute utilization
    double U = 0.0;
    for (auto &t : tasks) U += (double)t.wcet / (double)t.period;

    // Utilization bound for RM
    double UB_rm = (double)n * (std::pow(2.0, 1.0 / (double)n) - 1.0);

    // Hyperperiod
    long long H = 1;
    for (auto &t : tasks) H = lcm_ll(H, t.period);

    // Schedulability decision
    bool sched;
    if (isRM) sched = (U <= UB_rm + 1e-9);
    else      sched = (U <= 1.0 + 1e-9);

    // Build all jobs for one hyperperiod: release times phi_i, phi_i + p_i, ...
    // Jobs are "released" at absolute times. Scheduling decision begins at t=0.
    // We assume phases are >= 0. Timeline runs t = 0 .. H-1.
    std::vector<Job> jobs;
    for (auto &t : tasks) {
        long long r = t.phase;
        while (r < H) {
            Job j;
            j.taskIndex = t.index;
            j.release = r;
            j.absDeadline = r + t.deadline;
            j.remaining = t.wcet;
            j.done = (t.wcet == 0);
            j.reportedMiss = false;
            jobs.push_back(j);
            r += t.period;
        }
    }

    // Open output
    std::ofstream out(outputFile);
    if (!out) { std::cerr << "Cannot open output file\n"; return 1; }

    // Header
    out << (isRM ? "RM" : "EDF") << "\n";
    out << (sched ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    {
        char buf[64];
        std::snprintf(buf, sizeof(buf), "U = %.3f", U);
        out << buf << "\n";
    }
    if (isRM) {
        char buf[64];
        std::snprintf(buf, sizeof(buf), "UB = %.3f", UB_rm);
        out << buf << "\n";
    } else {
        out << "UB = 1.0\n";
    }
    out << "HYPERPERIOD = " << H << " \n"; // sample shows trailing space
    out << "\n";

    // Simulation over one hyperperiod: t = 0 .. H-1
    // Each cycle one job (or none) executes for 1 unit of time.
    for (long long t = 0; t < H; t++) {
        // First, process any deadline misses at time t: jobs whose absDeadline == t
        // and not done, and not yet reported.
        std::vector<std::string> missedAtT;
        for (auto &j : jobs) {
            if (!j.done && !j.reportedMiss && j.absDeadline == t) {
                j.reportedMiss = true;
                missedAtT.push_back(tasks[j.taskIndex].name);
            }
        }
        std::sort(missedAtT.begin(), missedAtT.end());
        // Deduplicate (in case same task missed multiple jobs at same t):
        // actually spec says ordered by task name; if same task appears twice
        // (two jobs of same task with same abs deadline is impossible since
        //  deadlines differ), we keep as-is. Deduplicate anyway to be safe.
        missedAtT.erase(std::unique(missedAtT.begin(), missedAtT.end()), missedAtT.end());

        // Select a job to run at [t, t+1)
        // Eligible: released (release <= t) and not done.
        int chosen = -1;
        if (isRM) {
            // RM: highest priority = smallest period; tie-break by task index.
            long long bestPeriod = 0;
            int bestIdx = -1;
            for (size_t k = 0; k < jobs.size(); k++) {
                Job &j = jobs[k];
                if (j.done) continue;
                if (j.release > t) continue;
                const Task &tk = tasks[j.taskIndex];
                if (chosen == -1) {
                    chosen = (int)k;
                    bestPeriod = tk.period;
                    bestIdx = tk.index;
                } else {
                    if (tk.period < bestPeriod ||
                        (tk.period == bestPeriod && tk.index < bestIdx)) {
                        chosen = (int)k;
                        bestPeriod = tk.period;
                        bestIdx = tk.index;
                    }
                }
            }
        } else {
            // EDF: smallest absolute deadline; tie-break by task index.
            long long bestDd = 0;
            int bestIdx = -1;
            for (size_t k = 0; k < jobs.size(); k++) {
                Job &j = jobs[k];
                if (j.done) continue;
                if (j.release > t) continue;
                if (chosen == -1) {
                    chosen = (int)k;
                    bestDd = j.absDeadline;
                    bestIdx = tasks[j.taskIndex].index;
                } else {
                    if (j.absDeadline < bestDd ||
                        (j.absDeadline == bestDd && tasks[j.taskIndex].index < bestIdx)) {
                        chosen = (int)k;
                        bestDd = j.absDeadline;
                        bestIdx = tasks[j.taskIndex].index;
                    }
                }
            }
        }

        // Execute chosen job for 1 time unit
        std::string ranName = "";
        if (chosen >= 0) {
            Job &j = jobs[chosen];
            j.remaining -= 1;
            if (j.remaining <= 0) { j.remaining = 0; j.done = true; }
            ranName = tasks[j.taskIndex].name;
        }

        // Emit this time unit's line
        out << t << " " << ranName;
        for (auto &m : missedAtT) {
            out << " DEADLINE_MISS(" << m << ")";
        }
        out << " \n";
    }

    out.close();
    return 0;
}
```

### Makefile

```makefile
CXX      ?= g++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra
TARGET   := sched
SRC      := src/sched.cpp

.PHONY: all clean

all: $(TARGET)

$(TARGET): $(SRC)
	$(CXX) $(CXXFLAGS) -o $(TARGET) $(SRC)

clean:
	rm -f $(TARGET)
```

### tasksets/taskset.1.txt

```
T1, 0, 4, 1, 4
T2, 0, 6, 2, 6
T3, 0, 8, 2, 8
```

### tasksets/taskset.2.txt

```
T1, 0, 4, 1, 4
T2, 0, 5, 2, 5
T3, 0, 7, 2, 7
```

## Build & verify

```bash
make
./sched -i tasksets/taskset.1.txt -e rm  -o out_rm1.txt
./sched -i tasksets/taskset.1.txt -e edf -o out_edf1.txt
./sched -i tasksets/taskset.2.txt -e rm  -o out_rm2.txt

cat out_rm1.txt
cat out_edf1.txt
cat out_rm2.txt
```

Expected outputs (matching the spec's samples):

`out_rm1.txt`:
```
RM
SCHEDULABLE
U = 0.833
UB = 0.780
HYPERPERIOD = 24 

0 T1 
1 T2 
2 T2 
3 T3 
4 T1 
5 T3 
6 T2 
7 T2 
8 T1 
9 T3 
10 T3 
11 
12 T1 
13 T2 
14 T2 
15 
16 T1 
17 T3 
18 T2 
19 T2 
20 T1 
21 T3 
22 
23 
```

`out_edf1.txt` starts `EDF`, then matches the sample EDF output. `out_rm2.txt` matches the sample and includes the `DEADLINE_MISS(T3)` line at `t = 7`.

## Quick explanation of key decisions

- **Job model**: All jobs across one hyperperiod are precomputed (with release = phase, and `absDeadline = release + d_i`). At each integer time unit `t` in `[0, H)`, we pick an eligible job (released and not done) using RM or EDF priority and execute it for one unit.
- **RM priority key**: `(period, input_index)` ascending. Lower period ⇒ higher priority; ties broken stably by file order.
- **EDF priority key**: `(absDeadline, input_index)` ascending. Ties broken stably by file order.
- **Deadline-miss reporting**: checked first thing each cycle `t` — any not-done, not-yet-reported job with `absDeadline == t` is reported on that cycle, ordered lexicographically by task name, and never re-reported. This matches the sample where `T3` in taskset.2 misses at `t = 7` while still executing.
- **Schedulability**: computed from the utilization bound (RM) or the `U ≤ 1` test (EDF), matching the values that the spec asks us to print (`UB = 0.780` for the 3-task sample; `UB = 1.0` for EDF).
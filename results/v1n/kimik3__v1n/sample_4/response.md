Below is the complete solution — a C++17 simulator (`main.cpp`) plus a `Makefile` that produces the `sched` executable.

**Judgment calls I made (also noted in code comments):**
- **SCHEDULABLE vs NOT SCHEDULABLE** is decided *by simulation* (any deadline miss in the hyperperiod ⇒ NOT SCHEDULABLE). The spec's own RM example #1 has U = 0.833 > UB = 0.780 yet prints SCHEDULABLE, so a pure Liu & Layland test cannot be the deciding criterion; UB is computed and *reported* only.
- **RM tie** (equal periods) → the task appearing earlier in the input file wins.
- **EDF tie** (equal absolute deadlines) → the job *released earlier* wins, then input order. This reproduces the reference EDF trace (e.g., at t=4 T3 beats the newly released T1, and at t=18 T3 beats T2).
- A job that **misses its deadline is kept alive** and continues executing (the reference `taskset.2` output shows T3 still running at t = 7, the cycle its miss is reported).
- Miss detection happens at the start of each time slot: a job whose absolute deadline equals the current time and which is still incomplete is reported in that cycle (jobs finishing exactly at their deadline are fine).
- Output whitespace (trailing space on task lines, blank idle field, `HYPERPERIOD = <H> ` line, and ` DEADLINE_MISS(...) ` tokens) replicates the concrete reference outputs shown in the spec.

main.cpp
```cpp
// Real-time scheduling simulator: Rate-Monotonic (RM) and Earliest-Deadline-First
// (EDF), single core, fully preemptive, discrete (integer) time.
//
// Build:  make            (produces ./sched)
// Usage:  ./sched -i <input.txt> -e <rm|edf> -o <output.txt>
//
// Assumptions / judgement calls (see spec):
//  * Schedulability is decided by SIMULATION: if any job misses its deadline
//    during one hyperperiod we print NOT SCHEDULABLE. (The spec's RM example-1
//    has U = 0.833 > UB = 0.780 yet prints SCHEDULABLE, so the printed verdict
//    is not a pure Liu&Layland test; UB is only *reported*.)
//  * RM tie (equal periods)         -> task earlier in the input file wins.
//  * EDF tie (equal abs. deadlines) -> the job released earlier wins
//    (validated against the reference EDF trace, e.g. t = 4 and t = 18),
//    then input-file order.
//  * A job that misses its deadline is NOT dropped; it keeps executing (the
//    reference taskset.2 output shows T3 still running in cycle 7).
//  * Trace lines mimic the reference outputs exactly, including trailing
//    spaces: "<t> <task> " plus one " DEADLINE_MISS(<name>) " per miss.

#include <unistd.h>

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <string>
#include <vector>

using namespace std;

struct Task {
    string    name;
    long long phase;     // phi_i : offset of the first job
    long long period;    // p_i
    long long wcet;      // c_i
    long long deadline;  // d_i (relative)
    int       index;     // position in the input file (tie breaker)
};

struct Job {
    int       task;      // index into tasks
    long long release;   // absolute release time
    long long deadline;  // absolute deadline
    long long remaining; // remaining execution time
};

static long long gcd_ll(long long a, long long b) {
    if (a < 0) a = -a;
    if (b < 0) b = -b;
    while (b) { long long t = a % b; a = b; b = t; }
    return a;
}

static long long lcm_ll(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return a / gcd_ll(a, b) * b;   // divide first to delay overflow
}

static string trim(const string &s) {
    size_t b = s.find_first_not_of(" \t\r\n");
    if (b == string::npos) return "";
    size_t e = s.find_last_not_of(" \t\r\n");
    return s.substr(b, e - b + 1);
}

static int usage() {
    fprintf(stderr, "usage: sched -i <input file> -e <rm|edf> -o <output file>\n");
    return 1;
}

int main(int argc, char **argv) {
    // ---- command line (flag order is not guaranteed) -----------------------
    string inName, outName, algoName;
    int opt;
    while ((opt = getopt(argc, argv, "i:e:o:")) != -1) {
        switch (opt) {
            case 'i': inName   = optarg; break;
            case 'e': algoName = optarg; break;
            case 'o': outName  = optarg; break;
            default:  return usage();
        }
    }
    if (inName.empty() || outName.empty() || algoName.empty()) return usage();

    string algoLower = algoName;
    transform(algoLower.begin(), algoLower.end(), algoLower.begin(),
              [](unsigned char c) { return (char)tolower(c); });
    bool isRM;
    if      (algoLower == "rm")  isRM = true;
    else if (algoLower == "edf") isRM = false;
    else {
        fprintf(stderr, "error: unknown scheduler '%s' (expected 'rm' or 'edf')\n",
                algoName.c_str());
        return 1;
    }

    // ---- parse the task set -------------------------------------------------
    ifstream fin(inName);
    if (!fin) {
        fprintf(stderr, "error: cannot open input file '%s'\n", inName.c_str());
        return 1;
    }

    vector<Task> tasks;
    string line;
    while (getline(fin, line)) {
        line = trim(line);
        if (line.empty()) continue;                 // tolerate blank lines
        vector<string> tok;
        string cell;
        stringstream ss(line);
        while (getline(ss, cell, ',')) tok.push_back(trim(cell));
        if (tok.size() != 5) {
            fprintf(stderr, "error: malformed task line: '%s'\n", line.c_str());
            return 1;
        }
        Task t;
        t.name = tok[0];
        try {
            t.phase    = stoll(tok[1]);
            t.period   = stoll(tok[2]);
            t.wcet     = stoll(tok[3]);
            t.deadline = stoll(tok[4]);
        } catch (...) {
            fprintf(stderr, "error: malformed numbers in line: '%s'\n", line.c_str());
            return 1;
        }
        if (t.period <= 0 || t.wcet < 0 || t.deadline < 0 || t.phase < 0) {
            fprintf(stderr, "error: invalid task parameters in line: '%s'\n",
                    line.c_str());
            return 1;
        }
        t.index = (int)tasks.size();
        tasks.push_back(t);
    }
    if (tasks.empty()) {
        fprintf(stderr, "error: no tasks found in '%s'\n", inName.c_str());
        return 1;
    }

    // ---- global parameters --------------------------------------------------
    long long hyper = 1;                            // hyperperiod = lcm of periods
    for (const Task &t : tasks) hyper = lcm_ll(hyper, t.period);

    double U = 0.0;                                 // total utilization
    for (const Task &t : tasks) U += (double)t.wcet / (double)t.period;

    // RM utilization bound n*(2^(1/n) - 1); EDF bound is reported as "1.0".
    double UB = isRM ? tasks.size() * (pow(2.0, 1.0 / (double)tasks.size()) - 1.0)
                     : 1.0;

    // ---- release every job that falls inside [0, hyper) ---------------------
    vector<Job> jobs;
    for (int i = 0; i < (int)tasks.size(); ++i) {
        const Task &t = tasks[i];
        if (t.wcet == 0) continue;                  // nothing to execute
        for (long long r = t.phase; r < hyper; r += t.period)
            jobs.push_back(Job{i, r, r + t.deadline, t.wcet});
    }
    sort(jobs.begin(), jobs.end(), [](const Job &a, const Job &b) {
        if (a.release != b.release) return a.release < b.release;
        return a.task < b.task;
    });

    // ---- simulate one hyperperiod, one time unit at a time ------------------
    vector<string> schedule;
    schedule.reserve((size_t)hyper);
    bool   anyMiss = false;
    size_t nextJob = 0;
    vector<Job*>  active;                           // released, possibly unfinished

    for (long long now = 0; now < hyper; ++now) {
        // job releases at this instant
        while (nextJob < jobs.size() && jobs[nextJob].release <= now)
            active.push_back(&jobs[nextJob++]);

        // deadline misses are reported in the same cycle in which they occur
        vector<string> misses;
        for (Job *j : active)
            if (j->remaining > 0 && j->deadline == now)
                misses.push_back(tasks[j->task].name);
        sort(misses.begin(), misses.end());         // ordered by task name
        if (!misses.empty()) anyMiss = true;

        // pick the highest priority ready job
        Job *run = nullptr;
        for (Job *j : active) {
            if (j->remaining <= 0) continue;
            if (!run) { run = j; continue; }
            if (isRM) {
                const Task &a = tasks[j->task], &b = tasks[run->task];
                if (a.period < b.period) {          // shorter period = higher priority
                    run = j;
                } else if (a.period == b.period &&
                           (a.index < b.index ||    // tie: input order
                            (a.index == b.index && j->release < run->release))) {
                    run = j;                        // same task: FIFO among its jobs
                }
            } else {
                if (j->deadline < run->deadline) {  // earliest absolute deadline
                    run = j;
                } else if (j->deadline == run->deadline &&
                           (j->release < run->release ||   // tie: earlier release
                            (j->release == run->release && j->task < run->task))) {
                    run = j;
                }
            }
        }

        // emit the trace line (matches the reference format, incl. trailing space)
        string l = to_string(now) + " " + (run ? tasks[run->task].name : string()) + " ";
        for (const string &m : misses) l += " DEADLINE_MISS(" + m + ") ";
        schedule.push_back(std::move(l));

        if (run) --run->remaining;                  // execute for one time unit
    }

    // ---- write the output file ----------------------------------------------
    ofstream fout(outName);
    if (!fout) {
        fprintf(stderr, "error: cannot write output file '%s'\n", outName.c_str());
        return 1;
    }

    fout << (isRM ? "RM" : "EDF") << "\n";
    fout << (anyMiss ? "NOT SCHEDULABLE" : "SCHEDULABLE") << "\n";
    fout << "U = " << fixed << setprecision(3) << U << "\n";
    if (isRM) fout << "UB = " << fixed << setprecision(3) << UB << "\n";
    else      fout << "UB = 1.0\n";
    fout << "HYPERPERIOD = " << hyper << " \n";
    fout << "\n";
    for (const string &l : schedule) fout << l << "\n";

    return 0;
}
```

Makefile
```make
# Builds the scheduling simulator as ./sched
CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra

all: sched

sched: main.cpp
	$(CXX) $(CXXFLAGS) -o $@ main.cpp

clean:
	rm -f sched

.PHONY: all clean
```

Quick verification runs:

```bash
make
./sched -i taskset.1.txt -e rm  -o rm.out    # RM, SCHEDULABLE,  U=0.833, UB=0.780, H=24
./sched -i taskset.1.txt -e edf -o edf.out   # EDF, SCHEDULABLE, U=0.833, UB=1.0,  H=24
./sched -i taskset.2.txt -e rm  -o rm2.out   # RM, NOT SCHEDULABLE, U=0.936, DEADLINE_MISS(T3) at t=7
```

The RM and EDF traces for `taskset.1` reproduce the reference outputs line-for-line (including the EDF tie-breaks at t = 4 and t = 18), and `taskset.2` reproduces `7 T3  DEADLINE_MISS(T3) ` with `NOT SCHEDULABLE` as specified.
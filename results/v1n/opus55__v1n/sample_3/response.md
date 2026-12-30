Everything is in one C++ file plus a Makefile. Where the spec was ambiguous, I made the judgment calls listed below; each is also noted in a comment at the top of `sched.cpp`.

**Assumptions:**

1. **Schedulability.** It is decided by simulating one hyperperiod, not by the utilization bound. Taskset 1 has U = 0.833, which is above UB = 0.780, yet it is reported SCHEDULABLE.
2. **Stopping at a miss.** The simulation stops after the first time unit that reports a deadline miss. The taskset.2 sample output ends at that line. Jobs that have missed are not dropped; at that time unit they can still be chosen to run (T3 runs at time 7 in the sample).
3. **When a miss is reported.** At time `t`, a job misses if it still has work left and its absolute deadline is `<= t`.
4. **RM ties (same period).** The task listed earlier in the input file wins. If it's the same task, the earlier-released job wins.
5. **EDF ties (same deadline).** The earlier-released job wins, then the task listed earlier in the file. This rule reproduces the sample EDF output.
6. **Line format.** Lines follow the samples exactly: `"<t> <task> "` (with a trailing space), and an idle slot prints `"<t> "`. Each miss adds `" DEADLINE_MISS(X)"`, sorted by task name, and a single trailing space goes at the end. With one miss this gives exactly `"7 T3  DEADLINE_MISS(T3) "`.
7. **Time range.** The simulation covers times `0 .. H-1`, where H is the hyperperiod. Phases only shift job releases.
8. **Input parsing.** Parameters are assumed to be integers, and blank lines are ignored.

sched.cpp
```cpp
// Real-time scheduler simulator (RM / EDF), single core.
// Assumptions (judgment calls):
//  - Schedulability is decided by simulating one hyperperiod (0..H-1).
//  - Simulation stops after the first time unit in which a deadline miss is reported
//    (matches the sample output for taskset.2). Late jobs are not dropped.
//  - A job misses at time t if it has remaining work and its absolute deadline <= t.
//  - RM tie (equal period): earlier task in input file, then earlier release.
//  - EDF tie (equal deadline): earlier release, then earlier task in input file.
//  - Line format: "<t> <task> " then " DEADLINE_MISS(X)" per miss (sorted by name)
//    followed by one trailing space (reproduces "7 T3  DEADLINE_MISS(T3) ").
//  - Parameters are integers; blank lines ignored.
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <string>
#include <vector>
#include <fstream>
#include <sstream>
#include <iostream>
#include <algorithm>
#include <numeric>

using namespace std;

struct Task { string name; long long phase, period, wcet, deadline; int idx; };
struct Job { int task; long long release, absdl, rem; bool reported; };

static string trim(const string &s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

int main(int argc, char **argv) {
    string in, alg, out;
    for (int i = 1; i < argc; i++) {
        string a = argv[i];
        if (a == "-i" && i + 1 < argc) in = argv[++i];
        else if (a == "-e" && i + 1 < argc) alg = argv[++i];
        else if (a == "-o" && i + 1 < argc) out = argv[++i];
    }
    for (auto &c : alg) c = tolower(c);
    if (in.empty() || out.empty() || (alg != "rm" && alg != "edf")) {
        fprintf(stderr, "usage: %s -i input -e rm|edf -o output\n", argv[0]);
        return 1;
    }
    ifstream fin(in);
    if (!fin) { fprintf(stderr, "cannot open %s\n", in.c_str()); return 1; }
    vector<Task> tasks;
    string line;
    while (getline(fin, line)) {
        line = trim(line);
        if (line.empty()) continue;
        vector<string> f;
        stringstream ss(line);
        string tok;
        while (getline(ss, tok, ',')) f.push_back(trim(tok));
        if (f.size() < 5) continue;
        Task t;
        t.name = f[0];
        t.phase = atoll(f[1].c_str());
        t.period = atoll(f[2].c_str());
        t.wcet = atoll(f[3].c_str());
        t.deadline = atoll(f[4].c_str());
        t.idx = (int)tasks.size();
        if (t.period <= 0) continue;
        tasks.push_back(t);
    }
    bool rm = (alg == "rm");
    int n = tasks.size();
    double U = 0;
    long long H = 1;
    for (auto &t : tasks) {
        U += (double)t.wcet / t.period;
        H = H / std::gcd(H, t.period) * t.period;
    }
    if (n == 0) H = 0;
    double UB = n > 0 ? n * (pow(2.0, 1.0 / n) - 1.0) : 0.0;

    vector<Job> jobs;
    vector<string> lines;
    bool schedulable = true;
    for (long long t = 0; t < H; t++) {
        // releases
        for (int i = 0; i < n; i++) {
            const Task &tk = tasks[i];
            if (t >= tk.phase && (t - tk.phase) % tk.period == 0 && tk.wcet > 0)
                jobs.push_back({i, t, t + tk.deadline, tk.wcet, false});
        }
        // deadline misses
        vector<string> misses;
        for (auto &j : jobs) {
            if (!j.reported && j.rem > 0 && j.absdl <= t) {
                j.reported = true;
                misses.push_back(tasks[j.task].name);
            }
        }
        sort(misses.begin(), misses.end());
        // select job
        int best = -1;
        for (int k = 0; k < (int)jobs.size(); k++) {
            if (best < 0) { best = k; continue; }
            const Job &a = jobs[k], &b = jobs[best];
            bool better;
            if (rm) {
                long long pa = tasks[a.task].period, pb = tasks[b.task].period;
                if (pa != pb) better = pa < pb;
                else if (a.task != b.task) better = a.task < b.task;
                else better = a.release < b.release;
            } else {
                if (a.absdl != b.absdl) better = a.absdl < b.absdl;
                else if (a.release != b.release) better = a.release < b.release;
                else better = a.task < b.task;
            }
            if (better) best = k;
        }
        string l = to_string(t) + " ";
        if (best >= 0) {
            l += tasks[jobs[best].task].name + " ";
            jobs[best].rem--;
            if (jobs[best].rem <= 0) jobs.erase(jobs.begin() + best);
        }
        if (!misses.empty()) {
            for (auto &m : misses) l += " DEADLINE_MISS(" + m + ")";
            l += " ";
        }
        lines.push_back(l);
        if (!misses.empty()) { schedulable = false; break; }
    }
    if (schedulable) {
        // jobs with deadline at H that are still unfinished
        for (auto &j : jobs) if (j.rem > 0 && j.absdl <= H) schedulable = false;
    }

    FILE *fo = fopen(out.c_str(), "w");
    if (!fo) { fprintf(stderr, "cannot open %s\n", out.c_str()); return 1; }
    fprintf(fo, "%s\n", rm ? "RM" : "EDF");
    fprintf(fo, "%s\n", schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE");
    fprintf(fo, "U = %.3f\n", U);
    if (rm) fprintf(fo, "UB = %.3f\n", UB);
    else fprintf(fo, "UB = 1.0\n");
    fprintf(fo, "HYPERPERIOD = %lld \n", H);
    fprintf(fo, "\n");
    for (auto &l : lines) fprintf(fo, "%s\n", l.c_str());
    fclose(fo);
    return 0;
}
```

Makefile
```makefile
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: all clean
```
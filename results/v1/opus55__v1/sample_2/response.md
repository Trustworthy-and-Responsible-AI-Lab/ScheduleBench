The program is a single C++ source file (`sched.cpp`) plus a Makefile. Assumptions I made where the spec is ambiguous are listed in the comment at the top of the source file.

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

sched.cpp
```cpp
// Real-time scheduler simulator (RM / EDF), single core.
//
// Assumptions / judgment calls (where the spec is ambiguous):
//  * All task parameters are integers (parsed as doubles and rounded).
//  * RM priority: shorter period = higher priority; ties broken by order of
//    appearance in the input file; among jobs of the same task, older job first.
//  * EDF priority: earlier absolute deadline first; ties broken by earlier
//    release time (consistent with the given EDF example), then by input order.
//  * RM schedulability: exact response-time analysis (R_i <= d_i), U <= 1.
//    EDF schedulability: U <= 1. In addition, if the simulation observes a
//    deadline miss the set is reported as NOT SCHEDULABLE.
//  * A deadline miss is detected at time t when a job with absolute deadline
//    <= t still has remaining work. That job stays in the ready queue (it is
//    not dropped).
//  * The simulation STOPS after printing the first time unit that contains a
//    deadline miss (matching the provided taskset.2 RM example). Otherwise it
//    runs for one hyperperiod (LCM of the periods), starting at time 0.
//  * Line format: "<t> <task or empty> " followed, if there are misses, by
//    " DEADLINE_MISS(X) DEADLINE_MISS(Y) " (misses sorted by task name).
//    This reproduces the example "7 T3  DEADLINE_MISS(T3) " exactly.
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

static long long toLL(const string &s) {
    return (long long)llround(atof(trim(s).c_str()));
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
        if (line.empty() || line[0] == '#') continue;
        // strip optional angle brackets
        if (!line.empty() && line.front() == '<') line = line.substr(1);
        if (!line.empty() && line.back() == '>') line.pop_back();
        vector<string> f;
        stringstream ss(line);
        string tok;
        while (getline(ss, tok, ',')) f.push_back(trim(tok));
        if (f.size() < 4) continue;
        Task t;
        t.name = f[0];
        t.phase = toLL(f[1]);
        t.period = toLL(f[2]);
        t.wcet = toLL(f[3]);
        t.deadline = f.size() >= 5 ? toLL(f[4]) : t.period;
        if (t.period <= 0) continue;
        t.idx = (int)tasks.size();
        tasks.push_back(t);
    }
    int n = tasks.size();
    bool rm = (alg == "rm");

    double U = 0;
    long long H = 1;
    for (auto &t : tasks) {
        U += (double)t.wcet / t.period;
        H = H / std::gcd(H, t.period) * t.period;
    }
    if (n == 0) H = 0;

    bool sched = true;
    double UB = 1.0;
    if (rm) {
        UB = n > 0 ? n * (pow(2.0, 1.0 / n) - 1.0) : 1.0;
        if (U > 1.0 + 1e-12) sched = false;
        // priority order
        vector<int> ord(n);
        for (int i = 0; i < n; i++) ord[i] = i;
        stable_sort(ord.begin(), ord.end(), [&](int a, int b) {
            return tasks[a].period < tasks[b].period;
        });
        for (int k = 0; k < n && sched; k++) {
            const Task &ti = tasks[ord[k]];
            long long R = ti.wcet, prev = -1;
            while (R != prev) {
                prev = R;
                long long r = ti.wcet;
                for (int j = 0; j < k; j++) {
                    const Task &tj = tasks[ord[j]];
                    r += ((prev + tj.period - 1) / tj.period) * tj.wcet;
                }
                R = r;
                if (R > ti.deadline) break;
            }
            if (R > ti.deadline) sched = false;
        }
    } else {
        if (U > 1.0 + 1e-12) sched = false;
    }

    // Simulation
    vector<string> outLines;
    vector<Job> jobs;
    bool missed = false;
    for (long long t = 0; t < H; t++) {
        for (auto &tk : tasks) {
            if (t >= tk.phase && (t - tk.phase) % tk.period == 0) {
                jobs.push_back({tk.idx, t, t + tk.deadline, tk.wcet, false});
            }
        }
        // remove zero-wcet jobs
        jobs.erase(remove_if(jobs.begin(), jobs.end(),
                             [](const Job &j) { return j.rem <= 0; }), jobs.end());
        vector<string> misses;
        for (auto &j : jobs) {
            if (!j.reported && j.absdl <= t && j.rem > 0) {
                j.reported = true;
                misses.push_back(tasks[j.task].name);
            }
        }
        sort(misses.begin(), misses.end());
        int best = -1;
        for (int i = 0; i < (int)jobs.size(); i++) {
            if (best < 0) { best = i; continue; }
            const Job &a = jobs[i], &b = jobs[best];
            bool better;
            if (rm) {
                const Task &ta = tasks[a.task], &tb = tasks[b.task];
                if (ta.period != tb.period) better = ta.period < tb.period;
                else if (ta.idx != tb.idx) better = ta.idx < tb.idx;
                else better = a.release < b.release;
            } else {
                if (a.absdl != b.absdl) better = a.absdl < b.absdl;
                else if (a.release != b.release) better = a.release < b.release;
                else better = tasks[a.task].idx < tasks[b.task].idx;
            }
            if (better) best = i;
        }
        string l = to_string(t) + " ";
        if (best >= 0) {
            l += tasks[jobs[best].task].name + " ";
            jobs[best].rem--;
            if (jobs[best].rem <= 0) jobs.erase(jobs.begin() + best);
        }
        if (!misses.empty()) {
            l += " ";
            for (size_t m = 0; m < misses.size(); m++) {
                if (m) l += " ";
                l += "DEADLINE_MISS(" + misses[m] + ")";
            }
            l += " ";
        }
        outLines.push_back(l);
        if (!misses.empty()) { missed = true; break; }
    }
    if (missed) sched = false;

    FILE *fo = fopen(out.c_str(), "w");
    if (!fo) { fprintf(stderr, "cannot open %s\n", out.c_str()); return 1; }
    fprintf(fo, "%s\n", rm ? "RM" : "EDF");
    fprintf(fo, "%s\n", sched ? "SCHEDULABLE" : "NOT SCHEDULABLE");
    fprintf(fo, "U = %.3f\n", U);
    if (rm) fprintf(fo, "UB = %.3f\n", UB);
    else fprintf(fo, "UB = 1.0\n");
    fprintf(fo, "HYPERPERIOD = %lld \n", H);
    fprintf(fo, "\n");
    for (auto &l : outLines) fprintf(fo, "%s\n", l.c_str());
    fclose(fo);
    return 0;
}
```
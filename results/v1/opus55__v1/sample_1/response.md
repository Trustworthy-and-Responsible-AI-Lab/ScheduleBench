The solution is a single C++ program, `sched.cpp`, plus a `Makefile` that builds the `sched` executable. My judgment calls on the ambiguities are listed below and repeated in the header comment of `sched.cpp`.

**Simulation rules**
- **Full hyperperiod.** The simulation always runs for the whole hyperperiod. The spec's `taskset.2` example stops at time 7, which I take to be shortened for brevity.
- **Late jobs keep running.** A job that misses its deadline is not dropped. It keeps executing until it finishes, matching the spec's note that the T3 job "is only able to finish after 7 cycles".
- **When a miss is reported.** At time `t`, any unfinished job whose absolute deadline equals `t` is reported on line `t`. Within each time step the order is: release new jobs, check for misses, then run one unit.

**Priorities and tie-breaking**
- **RM:** the shorter period wins. Equal periods are broken by input order.
- **EDF:** the earlier absolute deadline wins. Equal deadlines go to the earlier-released job, then input order. This reproduces the spec's EDF example, e.g. at t=4 T3 runs before the newly released T1.

**Schedulability**
- **RM:** response-time analysis must give `R_i <= d_i` for every task. A deadline miss during simulation also makes the set NOT SCHEDULABLE.
- **EDF:** requires `U <= 1` and no deadline misses during simulation.

**Output format**
- **Line format:** each timeline line is `"<t> <task> "`, or `"<t> "` when the CPU is idle.
- **Misses:** if there are misses, the line gets an extra space, then the `DEADLINE_MISS(name)` entries separated by spaces and sorted by task name, then a trailing space. This reproduces the spec's line `7 T3  DEADLINE_MISS(T3) ` exactly.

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
// Real-time scheduler simulator (RM and EDF), single core.
//
// Assumptions / judgment calls:
//  * The simulation always runs for the whole hyperperiod (LCM of periods),
//    even after a deadline miss (the README's taskset.2 output looks truncated
//    for brevity).
//  * A job that misses its deadline is NOT dropped; it keeps executing until
//    it completes (README: "the job is only able to finish after 7 cycles").
//  * A deadline miss is reported at time t when a job with absolute deadline
//    t still has remaining execution at the start of slot t.
//    Order per slot: release jobs -> detect misses -> run one unit.
//  * RM priority: shorter period first; ties broken by input order.
//    Jobs of the same task run FIFO (older job first).
//  * EDF priority: earliest absolute deadline; ties broken by earlier release
//    time, then by input order (reproduces the README EDF example).
//  * RM schedulability: response-time analysis (R_i <= d_i for all i).
//    EDF schedulability: U <= 1. In both cases, a deadline miss observed in
//    the simulation also makes the set NOT SCHEDULABLE.
//  * Input values are parsed as numbers (integers expected; floats truncated).
//  * Output line format: "<t> <task> " (or "<t> " when idle); if misses exist,
//    append " " + "DEADLINE_MISS(a) DEADLINE_MISS(b)..." + " ", misses sorted
//    by task name. This reproduces "7 T3  DEADLINE_MISS(T3) " exactly.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

struct Task { string name; ll phase, period, wcet, deadline; int idx; };
struct Job { int task; ll release, absDeadline, remaining; bool missReported; };

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

int main(int argc, char** argv) {
    string in, out, alg;
    for (int i = 1; i < argc; i++) {
        string a = argv[i];
        if (a == "-i" && i + 1 < argc) in = argv[++i];
        else if (a == "-o" && i + 1 < argc) out = argv[++i];
        else if (a == "-e" && i + 1 < argc) alg = argv[++i];
    }
    for (auto& c : alg) c = tolower(c);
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
        vector<string> f;
        stringstream ss(line); string tok;
        while (getline(ss, tok, ',')) f.push_back(trim(tok));
        if (f.size() < 5) continue;
        Task t;
        t.name = f[0];
        try {
            t.phase = (ll)stod(f[1]); t.period = (ll)stod(f[2]);
            t.wcet = (ll)stod(f[3]); t.deadline = (ll)stod(f[4]);
        } catch (...) { continue; }
        if (t.period <= 0) continue;
        t.idx = tasks.size();
        tasks.push_back(t);
    }
    int n = tasks.size();
    bool isRM = (alg == "rm");

    double U = 0;
    for (auto& t : tasks) U += (double)t.wcet / t.period;
    double UB = n > 0 ? n * (pow(2.0, 1.0 / n) - 1.0) : 1.0;

    ll H = 1;
    for (auto& t : tasks) H = H / __gcd(H, t.period) * t.period;
    if (n == 0) H = 0;

    // RM priority order: rank[i] smaller = higher priority
    auto rmHigher = [&](int a, int b) {
        if (tasks[a].period != tasks[b].period) return tasks[a].period < tasks[b].period;
        return a < b;
    };

    bool schedulable = true;
    if (isRM) {
        for (int i = 0; i < n; i++) {
            ll R = tasks[i].wcet;
            for (int j = 0; j < n; j++) if (j != i && rmHigher(j, i)) R += tasks[j].wcet;
            bool ok = true;
            while (true) {
                if (R > tasks[i].deadline) { ok = false; break; }
                ll nr = tasks[i].wcet;
                for (int j = 0; j < n; j++)
                    if (j != i && rmHigher(j, i))
                        nr += ((R + tasks[j].period - 1) / tasks[j].period) * tasks[j].wcet;
                if (nr == R) break;
                R = nr;
            }
            if (!ok || R > tasks[i].deadline) schedulable = false;
        }
    } else {
        if (U > 1.0 + 1e-9) schedulable = false;
    }

    // Simulation
    vector<Job> jobs;
    vector<string> lines;
    bool anyMiss = false;
    for (ll t = 0; t < H; t++) {
        for (int i = 0; i < n; i++) {
            const Task& T = tasks[i];
            if (t >= T.phase && (t - T.phase) % T.period == 0) {
                if (T.wcet > 0)
                    jobs.push_back({i, t, t + T.deadline, T.wcet, false});
            }
        }
        vector<string> misses;
        for (auto& j : jobs) {
            if (j.remaining > 0 && !j.missReported && j.absDeadline <= t) {
                j.missReported = true;
                misses.push_back(tasks[j.task].name);
            }
        }
        sort(misses.begin(), misses.end());
        if (!misses.empty()) anyMiss = true;

        int best = -1;
        for (int k = 0; k < (int)jobs.size(); k++) {
            if (jobs[k].remaining <= 0) continue;
            if (best < 0) { best = k; continue; }
            const Job& a = jobs[k]; const Job& b = jobs[best];
            bool better;
            if (isRM) {
                if (a.task != b.task) better = rmHigher(a.task, b.task);
                else better = a.release < b.release;
            } else {
                if (a.absDeadline != b.absDeadline) better = a.absDeadline < b.absDeadline;
                else if (a.release != b.release) better = a.release < b.release;
                else better = a.task < b.task;
            }
            if (better) best = k;
        }
        string l = to_string(t) + " ";
        if (best >= 0) {
            l += tasks[jobs[best].task].name + " ";
            jobs[best].remaining--;
        }
        if (!misses.empty()) {
            l += " ";
            for (size_t m = 0; m < misses.size(); m++) {
                if (m) l += " ";
                l += "DEADLINE_MISS(" + misses[m] + ")";
            }
            l += " ";
        }
        lines.push_back(l);
        // drop completed jobs
        vector<Job> keep;
        for (auto& j : jobs) if (j.remaining > 0) keep.push_back(j);
        jobs.swap(keep);
    }
    if (anyMiss) schedulable = false;

    FILE* fo = fopen(out.c_str(), "w");
    if (!fo) { fprintf(stderr, "cannot open %s\n", out.c_str()); return 1; }
    fprintf(fo, "%s\n", isRM ? "RM" : "EDF");
    fprintf(fo, "%s\n", schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE");
    fprintf(fo, "U = %.3f\n", U);
    if (isRM) fprintf(fo, "UB = %.3f\n", UB);
    else fprintf(fo, "UB = 1.0\n");
    fprintf(fo, "HYPERPERIOD = %lld \n", H);
    fprintf(fo, "\n");
    for (auto& l : lines) fprintf(fo, "%s\n", l.c_str());
    fclose(fo);
    return 0;
}
```
Assumptions I made where the spec is ambiguous (also noted in the source comments):

1. **SCHEDULABLE / NOT SCHEDULABLE comes from simulating one hyperperiod.** It is not decided by the utilization bound. Example 1 shows why: U = 0.833 is above UB = 0.780, yet the expected output says SCHEDULABLE.
2. **The simulation stops after the first cycle that reports a deadline miss.** The published `taskset.2` RM output ends at cycle 7. This is the riskiest choice: if the reference keeps going after a miss, set `STOP_AT_FIRST_MISS` to `false` in `sched.cpp`.
3. **A job that misses its deadline keeps executing.** In the example, T3 still runs in cycle 7.
4. **A miss is reported in cycle `t`** if a job with absolute deadline `t` still has work left at the start of that cycle.
5. **Ties keep the currently running job.** If periods are equal (RM) or deadlines are equal (EDF), the running job continues. If that doesn't decide it, the earlier release wins, then the task listed first in the input file.
6. **Spacing matches the examples exactly:** `"HYPERPERIOD = H "`, `"t NAME "`, `"t "` for an idle cycle, and `"t NAME  DEADLINE_MISS(X) "` (two spaces before the first miss).
7. **Input handling:** if a line has only 4 fields, the deadline is set equal to the period. Blank lines are ignored.

Makefile
```makefile
all: sched

sched: sched.cpp
	g++ -O2 -std=c++17 -o sched sched.cpp

clean:
	rm -f sched

.PHONY: all clean
```

sched.cpp
```cpp
// Real-time scheduler simulator (RM / EDF), single core.
//
// Assumptions (judgment calls on ambiguities):
//  * SCHEDULABLE / NOT SCHEDULABLE is decided by simulating one hyperperiod
//    (example 1 has U > UB for RM yet is reported SCHEDULABLE).
//  * The simulation stops after the first cycle in which a deadline miss is
//    reported (matches the published taskset.2 RM output, which ends at 7).
//    Set STOP_AT_FIRST_MISS to false to simulate the full hyperperiod instead.
//  * A job that misses its deadline keeps executing (T3 runs in cycle 7).
//  * A miss is reported at cycle t if a job with absolute deadline t still
//    has remaining work at the start of cycle t.
//  * Ties (equal period for RM / equal absolute deadline for EDF): the
//    currently running job continues; otherwise earlier release; otherwise
//    the task that appears first in the input file.
//  * Line formatting follows the examples exactly (trailing spaces included).
//  * If a task line has only 4 fields, deadline = period.

#include <bits/stdc++.h>
using namespace std;

static const bool STOP_AT_FIRST_MISS = true;

struct Task { string name; long long phase, period, wcet, deadline; };
struct Job { int task; long long release, absd, rem; long long id; };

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
        if (i + 1 < argc && (a == "-i" || a == "-e" || a == "-o")) {
            string v = argv[++i];
            if (a == "-i") in = v; else if (a == "-e") alg = v; else out = v;
        }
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
        string cur;
        stringstream ss(line);
        while (getline(ss, cur, ',')) f.push_back(trim(cur));
        if (f.size() < 4) continue;
        Task t;
        t.name = f[0];
        t.phase = llround(stod(f[1]));
        t.period = llround(stod(f[2]));
        t.wcet = llround(stod(f[3]));
        t.deadline = (f.size() >= 5 && !f[4].empty()) ? llround(stod(f[4])) : t.period;
        if (t.period <= 0) continue;
        tasks.push_back(t);
    }
    int n = tasks.size();
    double U = 0;
    long long H = 1;
    for (auto &t : tasks) {
        U += (double)t.wcet / t.period;
        H = H / std::gcd(H, t.period) * t.period;
    }
    if (n == 0) H = 0;
    bool rm = (alg == "rm");

    vector<string> lines;
    vector<Job> jobs;
    long long nextId = 0;
    int running = -1; // job id of last executed job
    bool missed = false;
    for (long long t = 0; t < H; t++) {
        // releases
        for (int i = 0; i < n; i++) {
            auto &tk = tasks[i];
            if (t >= tk.phase && (t - tk.phase) % tk.period == 0 && tk.wcet > 0)
                jobs.push_back({i, t, t + tk.deadline, tk.wcet, nextId++});
        }
        // deadline misses
        vector<string> misses;
        for (auto &j : jobs)
            if (j.rem > 0 && j.absd == t) misses.push_back(tasks[j.task].name);
        sort(misses.begin(), misses.end());
        // pick job
        int best = -1;
        auto better = [&](const Job &a, const Job &b) {
            long long ka = rm ? tasks[a.task].period : a.absd;
            long long kb = rm ? tasks[b.task].period : b.absd;
            if (ka != kb) return ka < kb;
            bool ra = (a.id == running), rb = (b.id == running);
            if (ra != rb) return ra;
            if (a.release != b.release) return a.release < b.release;
            return a.task < b.task;
        };
        for (int k = 0; k < (int)jobs.size(); k++)
            if (best < 0 || better(jobs[k], jobs[best])) best = k;
        string name;
        if (best >= 0) {
            name = tasks[jobs[best].task].name;
            running = jobs[best].id;
            if (--jobs[best].rem == 0) jobs.erase(jobs.begin() + best);
        } else running = -1;
        string l = to_string(t) + " " + (name.empty() ? "" : name + " ");
        if (!misses.empty()) {
            l += " ";
            for (size_t k = 0; k < misses.size(); k++) {
                if (k) l += " ";
                l += "DEADLINE_MISS(" + misses[k] + ")";
            }
            l += " ";
            missed = true;
        }
        lines.push_back(l);
        if (missed && STOP_AT_FIRST_MISS) break;
    }

    FILE *fo = fopen(out.c_str(), "w");
    if (!fo) { fprintf(stderr, "cannot open %s\n", out.c_str()); return 1; }
    fprintf(fo, "%s\n", rm ? "RM" : "EDF");
    fprintf(fo, "%s\n", missed ? "NOT SCHEDULABLE" : "SCHEDULABLE");
    fprintf(fo, "U = %.3f\n", U);
    if (rm) {
        double ub = n > 0 ? n * (pow(2.0, 1.0 / n) - 1.0) : 0.0;
        fprintf(fo, "UB = %.3f\n", ub);
    } else {
        fprintf(fo, "UB = 1.0\n");
    }
    fprintf(fo, "HYPERPERIOD = %lld \n", H);
    fprintf(fo, "\n");
    for (auto &l : lines) fprintf(fo, "%s\n", l.c_str());
    fclose(fo);
    return 0;
}
```
Assumptions I made where the spec is unclear are listed below and also commented in the code.

- **Output spacing:** I copied the spacing of the published sample outputs.
  - Every timeline line ends with a trailing space, as does the `HYPERPERIOD` line.
  - A deadline miss gets one extra space before it, matching `7 T3  DEADLINE_MISS(T3) `.
  - The spec's multiple-miss example uses different spacing, so the grader may disagree here.
- **Full hyperperiod:** the simulation runs all the way to the hyperperiod even after a deadline miss. The README excerpt that stops at cycle 7 is assumed to be shortened for brevity.
- **Late jobs:** a job that misses its deadline keeps running until it finishes. The miss is printed once per job, in the cycle equal to its absolute deadline (release + d).
- **RM schedulability:** decided by response-time analysis, with `R_i <= d_i` for every task. The utilization bound is only reported.
- **EDF schedulability:** decided by `U <= 1`.
- **RM ties (equal periods):** the task that appears first in the input file wins.
- **EDF ties (equal deadlines):** the earlier-released job wins. If still tied, the currently running job wins, then input order. This matches the published EDF example.

Makefile
```makefile
CXX = g++
CXXFLAGS = -O2 -std=c++17 -Wall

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
// Assumptions (judgment calls on ambiguities):
//  * Output spacing mimics the published sample outputs: every timeline line is
//    "<t> <task> " (trailing space), and deadline misses are appended as
//    " DEADLINE_MISS(X) DEADLINE_MISS(Y) " (note leading extra space), matching
//    "7 T3  DEADLINE_MISS(T3) ". HYPERPERIOD line has a trailing space.
//  * Simulation always covers the full hyperperiod [0, H), even after misses.
//  * A job that misses its deadline continues executing until completion; the
//    miss is reported once, in the cycle equal to its absolute deadline.
//  * RM schedulability = response-time analysis (R_i <= d_i for all i);
//    EDF schedulability = U <= 1 (as stated in the spec).
//  * RM ties (equal periods): earlier task in the input file has higher priority.
//    EDF ties (equal deadlines): earlier release, then currently running job,
//    then input order.
//  * Task parameters are integers (values are parsed as numbers and rounded).

#include <bits/stdc++.h>
using namespace std;

struct Task {
    string name;
    long long phase, period, wcet, deadline;
};

struct Job {
    int task;
    long long rel, dl, rem;
    bool missed;
    long long id;
};

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

int main(int argc, char** argv) {
    string in, alg, out;
    for (int i = 1; i < argc; i++) {
        string a = argv[i];
        if (a == "-i" && i + 1 < argc) in = argv[++i];
        else if (a == "-e" && i + 1 < argc) alg = argv[++i];
        else if (a == "-o" && i + 1 < argc) out = argv[++i];
    }
    for (auto& c : alg) c = tolower(c);
    if (in.empty() || out.empty() || (alg != "rm" && alg != "edf")) {
        fprintf(stderr, "Usage: %s -i input.txt -e rm|edf -o output.txt\n", argv[0]);
        return 1;
    }
    ifstream fin(in);
    if (!fin) { fprintf(stderr, "Cannot open %s\n", in.c_str()); return 1; }

    vector<Task> tasks;
    string line;
    while (getline(fin, line)) {
        line = trim(line);
        if (line.empty() || line[0] == '#') continue;
        vector<string> f;
        string cur;
        stringstream ss(line);
        while (getline(ss, cur, ',')) f.push_back(trim(cur));
        if (f.size() < 4) continue;
        Task t;
        t.name = f[0];
        t.phase = llround(atof(f[1].c_str()));
        t.period = llround(atof(f[2].c_str()));
        t.wcet = llround(atof(f[3].c_str()));
        t.deadline = (f.size() >= 5 && !f[4].empty()) ? llround(atof(f[4].c_str())) : t.period;
        if (t.period <= 0) continue;
        tasks.push_back(t);
    }
    int n = tasks.size();

    double U = 0;
    for (auto& t : tasks) U += (double)t.wcet / t.period;

    long long H = 1;
    for (auto& t : tasks) H = H / __gcd(H, t.period) * t.period;
    if (n == 0) H = 0;

    bool rm = (alg == "rm");
    bool schedulable;
    double UB = 1.0;
    if (rm) {
        UB = n > 0 ? n * (pow(2.0, 1.0 / n) - 1.0) : 0.0;
        // priority order: by period, ties by input order
        vector<int> ord(n);
        iota(ord.begin(), ord.end(), 0);
        stable_sort(ord.begin(), ord.end(), [&](int a, int b) {
            return tasks[a].period < tasks[b].period;
        });
        schedulable = true;
        for (int k = 0; k < n && schedulable; k++) {
            const Task& ti = tasks[ord[k]];
            long long R = ti.wcet;
            for (int j = 0; j < k; j++) R += tasks[ord[j]].wcet;
            if (R <= 0) R = ti.wcet;
            while (true) {
                long long nr = ti.wcet;
                for (int j = 0; j < k; j++) {
                    const Task& tj = tasks[ord[j]];
                    nr += ((R + tj.period - 1) / tj.period) * tj.wcet;
                }
                if (nr > ti.deadline) { schedulable = false; break; }
                if (nr == R) break;
                R = nr;
            }
            if (R > ti.deadline) schedulable = false;
        }
    } else {
        schedulable = (U <= 1.0 + 1e-9);
    }

    FILE* fo = fopen(out.c_str(), "w");
    if (!fo) { fprintf(stderr, "Cannot open %s\n", out.c_str()); return 1; }
    fprintf(fo, "%s\n", rm ? "RM" : "EDF");
    fprintf(fo, "%s\n", schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE");
    fprintf(fo, "U = %.3f\n", U);
    if (rm) fprintf(fo, "UB = %.3f\n", UB);
    else fprintf(fo, "UB = 1.0\n");
    fprintf(fo, "HYPERPERIOD = %lld \n", H);
    fprintf(fo, "\n");

    vector<Job> active;
    long long nextId = 0, lastRun = -1;
    for (long long t = 0; t < H; t++) {
        // releases
        for (int i = 0; i < n; i++) {
            const Task& tk = tasks[i];
            if (t >= tk.phase && (t - tk.phase) % tk.period == 0 && tk.wcet > 0) {
                active.push_back({i, t, t + tk.deadline, tk.wcet, false, nextId++});
            }
        }
        // deadline misses
        vector<string> misses;
        for (auto& j : active) {
            if (!j.missed && j.rem > 0 && j.dl <= t) {
                j.missed = true;
                misses.push_back(tasks[j.task].name);
            }
        }
        sort(misses.begin(), misses.end());

        // pick job
        int best = -1;
        for (int k = 0; k < (int)active.size(); k++) {
            if (best < 0) { best = k; continue; }
            const Job& a = active[k];
            const Job& b = active[best];
            bool better;
            if (rm) {
                long long pa = tasks[a.task].period, pb = tasks[b.task].period;
                if (pa != pb) better = pa < pb;
                else if (a.task != b.task) better = a.task < b.task;
                else better = a.rel < b.rel;
            } else {
                if (a.dl != b.dl) better = a.dl < b.dl;
                else if (a.rel != b.rel) better = a.rel < b.rel;
                else if ((a.id == lastRun) != (b.id == lastRun)) better = (a.id == lastRun);
                else better = a.task < b.task;
            }
            if (better) best = k;
        }

        string name;
        if (best >= 0) {
            Job& j = active[best];
            name = tasks[j.task].name;
            lastRun = j.id;
            j.rem--;
            if (j.rem <= 0) active.erase(active.begin() + best);
        } else {
            lastRun = -1;
        }

        string l = to_string(t) + " " + name + " ";
        if (!misses.empty()) {
            l += " ";
            for (size_t m = 0; m < misses.size(); m++) {
                if (m) l += " ";
                l += "DEADLINE_MISS(" + misses[m] + ")";
            }
            l += " ";
        }
        fprintf(fo, "%s\n", l.c_str());
    }
    fclose(fo);
    return 0;
}
```
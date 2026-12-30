The solution is a single C++ program (`sched.cpp`) plus a Makefile. The assumptions I made on ambiguous points are listed below and also noted in comments at the top of `sched.cpp`.

**Verdict**
- The program simulates from `t = 0` up to `max(phase) + 2*H`.
  - The run stops at the first deadline miss.
  - Until that first miss, the schedule is identical to the real one, so this verdict is exact for both RM and EDF, with or without phases.
- If that horizon is impractically large, it falls back to analysis:
  - RM uses response-time analysis.
  - EDF uses `U <= 1` and, if any `d < p`, the processor demand test.

**Deadline misses**
- A job misses its deadline at time `t` if `t >= its absolute deadline` and it still has work left.
- The miss is reported on line `t`. Misses are checked after releases and before scheduling.
- The late job keeps executing. This matches the example, where line `7` shows `T3` running and `DEADLINE_MISS(T3)`.
- The output stops after the line that contains the first miss, as in the `taskset.2` example.
- If the first miss falls exactly at `t = H`, one extra line `H` is printed so the miss is visible.

**Tie-breaking**
- RM: shorter period wins. Ties go to the task listed earlier in the input file, then the earlier release.
- EDF: earlier absolute deadline wins. Ties go to the earlier release (this reproduces the EDF example), then file order.

**Output format**
- Timeline lines look like `"<t> <task> DEADLINE_MISS(X) "`. Idle slots are `"<t> "`.
- `HYPERPERIOD` has a trailing space, as in the spec examples.
- `UB` is always printed for RM, even when deadlines are constrained.

**Input**
- Blank lines and lines starting with `#` are ignored.
- Times are integers; non-integer values are rounded.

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
// Real-time scheduler simulator: RM and EDF (single core).
//
// Assumptions / judgment calls:
//  * Verdict: we simulate from t=0 up to max(phase)+2H (stopping at the first
//    deadline miss). Until the first miss the simulated schedule is exact, so
//    this verdict is exact for RM and EDF with arbitrary phases (and agrees with
//    RTA / processor-demand analysis for synchronous task sets). If the horizon
//    is impractically large we fall back to analytic tests (RTA for RM,
//    U<=1 + processor demand for EDF).
//  * A deadline miss of a job with absolute deadline D is reported at time D
//    (if the job has remaining work at the start of slot D). The late job keeps
//    executing (matches the example where T3 runs at t=7 while missing).
//  * Output timeline stops after the line containing the first deadline miss
//    (matches the taskset.2 example). If the first miss occurs exactly at t=H,
//    an extra line "H ..." is printed so the miss is visible.
//  * Tie-breaking: RM -> shorter period, then input order, then earlier release.
//    EDF -> earlier absolute deadline, then earlier release, then input order
//    (this reproduces the provided EDF example).
//  * Line format: "<t> <task> DEADLINE_MISS(X) ..." with a trailing space;
//    idle slot: "<t> ".
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

struct Task { string name; ll phase, period, wcet, deadline; int idx; };
struct Job { int task; ll release, absdl, rem; };

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

static ll toInt(const string& s) { return llround(stod(trim(s))); }

static ll gcdll(ll a, ll b) { while (b) { ll t = a % b; a = b; b = t; } return a; }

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
        fprintf(stderr, "usage: %s -i input.txt -e rm|edf -o output.txt\n", argv[0]);
        return 1;
    }
    bool isRM = (alg == "rm");

    ifstream fin(in);
    if (!fin) { fprintf(stderr, "cannot open %s\n", in.c_str()); return 1; }
    vector<Task> tasks;
    string line;
    while (getline(fin, line)) {
        line = trim(line);
        if (line.empty() || line[0] == '#') continue;
        vector<string> f;
        string cur;
        stringstream ss(line);
        while (getline(ss, cur, ',')) f.push_back(trim(cur));
        if (f.size() < 5) continue;
        try {
            Task t;
            t.name = f[0];
            t.phase = toInt(f[1]); t.period = toInt(f[2]);
            t.wcet = toInt(f[3]); t.deadline = toInt(f[4]);
            t.idx = (int)tasks.size();
            if (t.period <= 0) continue;
            tasks.push_back(t);
        } catch (...) { continue; }
    }
    int n = tasks.size();

    double U = 0;
    for (auto& t : tasks) U += (double)t.wcet / t.period;
    double UB = n > 0 ? n * (pow(2.0, 1.0 / n) - 1.0) : 1.0;
    ll H = 1;
    for (auto& t : tasks) {
        H = H / gcdll(H, t.period) * t.period;
        if (H > (ll)4e18 / 1000) break;
    }
    if (n == 0) H = 0;
    ll maxPhase = 0;
    for (auto& t : tasks) maxPhase = max(maxPhase, t.phase);

    // priority comparison: true if a has higher priority than b
    auto better = [&](const Job& a, const Job& b) {
        const Task& ta = tasks[a.task]; const Task& tb = tasks[b.task];
        if (isRM) {
            if (ta.period != tb.period) return ta.period < tb.period;
            if (ta.idx != tb.idx) return ta.idx < tb.idx;
            return a.release < b.release;
        } else {
            if (a.absdl != b.absdl) return a.absdl < b.absdl;
            if (a.release != b.release) return a.release < b.release;
            return ta.idx < tb.idx;
        }
    };

    const ll SIM_LIMIT = 200000000LL;
    ll horizon = maxPhase + 2 * H;
    bool fullSim = horizon <= SIM_LIMIT;
    ll simEnd = fullSim ? horizon : min(H, SIM_LIMIT);

    vector<string> timeline;
    bool missFound = false;
    vector<Job> jobs;
    for (ll t = 0; t <= simEnd && n > 0; t++) {
        for (int i = 0; i < n; i++) {
            const Task& tk = tasks[i];
            if (t >= tk.phase && (t - tk.phase) % tk.period == 0)
                jobs.push_back({i, t, t + tk.deadline, tk.wcet});
        }
        vector<string> misses;
        for (auto& j : jobs)
            if (j.rem > 0 && j.absdl <= t) misses.push_back(tasks[j.task].name);
        sort(misses.begin(), misses.end());
        int best = -1;
        for (int k = 0; k < (int)jobs.size(); k++)
            if (best < 0 || better(jobs[k], jobs[best])) best = k;
        string runName;
        if (best >= 0) {
            runName = tasks[jobs[best].task].name;
            jobs[best].rem--;
            if (jobs[best].rem <= 0) jobs.erase(jobs.begin() + best);
        }
        if (t < H || (t == H && !misses.empty())) {
            string s = to_string(t) + " ";
            if (!runName.empty()) s += runName + " ";
            for (auto& m : misses) s += "DEADLINE_MISS(" + m + ") ";
            timeline.push_back(s);
        }
        if (!misses.empty()) { missFound = true; break; }
    }

    bool schedulable;
    if (fullSim) {
        schedulable = !missFound;
    } else if (missFound) {
        schedulable = false;
    } else {
        // Analytic fallback
        if (U > 1.0 + 1e-12) schedulable = false;
        else if (isRM) {
            schedulable = true;
            vector<int> ord(n);
            iota(ord.begin(), ord.end(), 0);
            for (int i = 0; i < n && schedulable; i++) {
                const Task& ti = tasks[i];
                ll R = ti.wcet, prev = -1;
                while (R != prev && R <= ti.deadline) {
                    prev = R;
                    ll s = ti.wcet;
                    for (int j = 0; j < n; j++) {
                        if (j == i) continue;
                        const Task& tj = tasks[j];
                        bool hp = tj.period < ti.period || (tj.period == ti.period && tj.idx < ti.idx);
                        if (hp) s += ((R + tj.period - 1) / tj.period) * tj.wcet;
                    }
                    R = s;
                }
                if (R > ti.deadline) schedulable = false;
            }
        } else {
            bool constrained = false;
            for (auto& t : tasks) if (t.deadline < t.period) constrained = true;
            schedulable = true;
            if (constrained) {
                // synchronous busy period
                ll L = 0; for (auto& t : tasks) L += t.wcet;
                for (int it = 0; it < 1000000; it++) {
                    ll s = 0;
                    for (auto& t : tasks) s += ((L + t.period - 1) / t.period) * t.wcet;
                    if (s == L) break;
                    L = s;
                }
                set<ll> pts;
                for (auto& t : tasks)
                    for (ll d = t.deadline; d <= L && pts.size() < 5000000; d += t.period) pts.insert(d);
                for (ll tt : pts) {
                    ll dem = 0;
                    for (auto& t : tasks)
                        if (tt >= t.deadline) dem += ((tt - t.deadline) / t.period + 1) * t.wcet;
                    if (dem > tt) { schedulable = false; break; }
                }
            }
        }
    }

    FILE* fo = fopen(out.c_str(), "w");
    if (!fo) { fprintf(stderr, "cannot open %s\n", out.c_str()); return 1; }
    fprintf(fo, "%s\n", isRM ? "RM" : "EDF");
    fprintf(fo, "%s\n", schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE");
    fprintf(fo, "U = %.3f\n", U);
    if (isRM) fprintf(fo, "UB = %.3f\n", UB);
    else fprintf(fo, "UB = 1.0\n");
    fprintf(fo, "HYPERPERIOD = %lld \n", H);
    fprintf(fo, "\n");
    for (auto& s : timeline) fprintf(fo, "%s\n", s.c_str());
    fclose(fo);
    return 0;
}
```
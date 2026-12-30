The solution is a single C++ file plus a Makefile. Building it produces the `sched` executable. My judgment calls on the ambiguous points are listed below and repeated as comments in the code.

**Assumptions**
1. **Stopping at the first deadline miss.** The spec's sample output for taskset.2 under RM ends at cycle 7, the cycle with the miss, and has no "..." after it. I read this as: the printed timeline stops after the first cycle that contains a deadline miss. The line for that cycle is printed in full, listing every job that missed at that time, sorted by task name. If no job misses, the full hyperperiod `0 .. H-1` is printed.
2. **Deciding SCHEDULABLE.** The RM example for taskset.1 has U = 0.833, above UB = 0.780, yet it is SCHEDULABLE. So the bound alone cannot be the test. The decision works as follows:
   - If U > 1, the set is NOT SCHEDULABLE.
   - Otherwise, an exact simulation is run over `[0, max_phase + 2*H)` with no early stop.
   - If any job misses its deadline in that window, the set is NOT SCHEDULABLE; otherwise it is SCHEDULABLE.
3. **Tie-breaking.**
   - RM: shorter period runs first; equal periods go to the earlier job release, then to the task listed first in the input.
   - EDF: earlier absolute deadline runs first; equal deadlines go to the earlier release, then input order. This rule reproduces the EDF sample output exactly.
4. **Late jobs.** A job that misses its deadline is reported in the cycle equal to its deadline. It is not dropped; it keeps executing until done, which matches "the job is only able to finish after 7 cycles".
5. **Line format.** Each timeline line is `"<t> <task> "` followed by `" DEADLINE_MISS(X)"` for each miss, plus a trailing space when there are misses. This reproduces `"7 T3  DEADLINE_MISS(T3) "` exactly.
6. **Input parsing.** Blank lines are ignored. A line with only 4 fields (no deadline) gets deadline = period.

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
// Real-time scheduler simulator: RM and EDF (single core, preemptive, unit time steps).
//
// Assumptions (judgment calls on ambiguities in the spec):
//  1. The printed timeline stops right after the first cycle in which a deadline
//     miss is reported (the spec's sample output for taskset.2 ends at that cycle).
//     All misses happening at that same time are printed on that line, sorted by name.
//     If no miss occurs, the full hyperperiod 0..H-1 is printed.
//  2. SCHEDULABLE is decided exactly: U > 1 => NOT SCHEDULABLE; otherwise an exact
//     simulation over [0, max_phase + 2H) (no early stop) is run; any miss => NOT
//     SCHEDULABLE. (The UB test alone is only sufficient, cf. taskset.1 under RM.)
//  3. Tie-breaking: RM -> (period, job release time, input order);
//                   EDF -> (absolute deadline, job release time, input order).
//  4. A job that misses its deadline is reported at time == its absolute deadline and
//     keeps executing (it is not dropped).
//  5. Line format: "<t> <task> " then " DEADLINE_MISS(X)" per miss, then a trailing
//     space if there were misses (reproduces "7 T3  DEADLINE_MISS(T3) ").
//  6. Lines with only 4 fields use deadline = period; blank lines are ignored.

#include <bits/stdc++.h>
using namespace std;

struct Task { string name; long long phase, period, wcet, deadline; int idx; };
struct Job  { int task; long long rel, dl, rem; };

static vector<Task> tasks;
static bool isRM = true;

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

static long long toLL(const string& s) {
    return (long long)llround(stod(s));
}

// Simulate [0, len). If lines != nullptr, produce output lines, stopping after
// the first cycle with a miss when stopAtMiss. Returns true if any miss occurred.
static bool simulate(long long len, vector<string>* lines, bool stopAtMiss) {
    vector<Job> active;
    bool anyMiss = false;
    int n = tasks.size();
    for (long long t = 0; t < len; ++t) {
        // 1. releases
        for (int i = 0; i < n; ++i) {
            const Task& tk = tasks[i];
            if (t >= tk.phase && (t - tk.phase) % tk.period == 0) {
                active.push_back({i, t, t + tk.deadline, tk.wcet});
            }
        }
        // 2. deadline misses at time t
        vector<string> misses;
        for (auto& j : active) {
            if (j.dl == t && j.rem > 0) misses.push_back(tasks[j.task].name);
        }
        if (!misses.empty()) anyMiss = true;
        sort(misses.begin(), misses.end());
        // 3. pick highest-priority job
        int best = -1;
        for (int k = 0; k < (int)active.size(); ++k) {
            if (active[k].rem <= 0) continue;
            if (best < 0) { best = k; continue; }
            const Job& a = active[k];
            const Job& b = active[best];
            long long ka = isRM ? tasks[a.task].period : a.dl;
            long long kb = isRM ? tasks[b.task].period : b.dl;
            if (make_tuple(ka, a.rel, tasks[a.task].idx) <
                make_tuple(kb, b.rel, tasks[b.task].idx))
                best = k;
        }
        string running;
        if (best >= 0) {
            running = tasks[active[best].task].name;
            active[best].rem--;
        }
        // remove finished jobs
        active.erase(remove_if(active.begin(), active.end(),
                               [](const Job& j) { return j.rem <= 0; }),
                     active.end());
        if (lines) {
            string line = to_string(t) + " " + running + " ";
            for (auto& m : misses) line += " DEADLINE_MISS(" + m + ")";
            if (!misses.empty()) line += " ";
            lines->push_back(line);
            if (stopAtMiss && !misses.empty()) break;
        }
    }
    return anyMiss;
}

int main(int argc, char** argv) {
    string inFile, outFile, alg;
    for (int i = 1; i < argc; ++i) {
        string a = argv[i];
        if (i + 1 < argc && a == "-i") inFile = argv[++i];
        else if (i + 1 < argc && a == "-o") outFile = argv[++i];
        else if (i + 1 < argc && a == "-e") alg = argv[++i];
    }
    if (inFile.empty() || outFile.empty() || alg.empty()) {
        fprintf(stderr, "Usage: %s -i input.txt -e rm|edf -o output.txt\n", argv[0]);
        return 1;
    }
    for (auto& c : alg) c = tolower(c);
    if (alg == "rm") isRM = true;
    else if (alg == "edf") isRM = false;
    else { fprintf(stderr, "Unknown algorithm: %s\n", alg.c_str()); return 1; }

    ifstream in(inFile);
    if (!in) { fprintf(stderr, "Cannot open %s\n", inFile.c_str()); return 1; }
    string line;
    while (getline(in, line)) {
        line = trim(line);
        if (line.empty()) continue;
        // tolerate optional surrounding angle brackets
        if (line.front() == '<') line = line.substr(1);
        if (!line.empty() && line.back() == '>') line.pop_back();
        vector<string> f;
        string cur;
        stringstream ss(line);
        while (getline(ss, cur, ',')) f.push_back(trim(cur));
        if (f.size() < 4) continue;
        Task t;
        try {
            t.name = f[0];
            t.phase = toLL(f[1]);
            t.period = toLL(f[2]);
            t.wcet = toLL(f[3]);
            t.deadline = f.size() >= 5 && !f[4].empty() ? toLL(f[4]) : t.period;
        } catch (...) { continue; }
        if (t.period <= 0) continue;
        t.idx = tasks.size();
        tasks.push_back(t);
    }

    double U = 0;
    long long H = 1, maxPhase = 0;
    for (auto& t : tasks) {
        U += (double)t.wcet / (double)t.period;
        H = H / std::gcd(H, t.period) * t.period;
        maxPhase = max(maxPhase, t.phase);
    }
    int n = tasks.size();
    double UB = n > 0 ? n * (pow(2.0, 1.0 / n) - 1.0) : 1.0;

    bool schedulable;
    if (n == 0) schedulable = true;
    else if (U > 1.0 + 1e-12) schedulable = false;
    else schedulable = !simulate(maxPhase + 2 * H, nullptr, false);

    vector<string> lines;
    if (n > 0) simulate(H, &lines, true);

    FILE* out = fopen(outFile.c_str(), "w");
    if (!out) { fprintf(stderr, "Cannot open %s\n", outFile.c_str()); return 1; }
    fprintf(out, "%s\n", isRM ? "RM" : "EDF");
    fprintf(out, "%s\n", schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE");
    fprintf(out, "U = %.3f\n", U);
    if (isRM) fprintf(out, "UB = %.3f\n", UB);
    else fprintf(out, "UB = 1.0\n");
    fprintf(out, "HYPERPERIOD = %lld \n", n > 0 ? H : 0LL);
    fprintf(out, "\n");
    for (auto& l : lines) fprintf(out, "%s\n", l.c_str());
    fclose(out);
    return 0;
}
```
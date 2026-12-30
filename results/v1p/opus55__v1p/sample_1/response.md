The solution is a single C++ program, `sched.cpp`, plus a `Makefile` that builds the `sched` executable.

The schedulability verdict comes from running the simulation, not from the RM or EDF formula tests. The simulation runs to `max(phase) + 2*HYPERPERIOD`, a range in which the spec says any deadline miss will appear. Only the first hyperperiod is written to the output file. `U` and `UB` are still printed as the spec requires.

Assumptions (also noted in the code comments):

- **Output stops at the first deadline miss.** The file ends with the line containing that miss, as in the `taskset.2` example.
- **A missed job is dropped.** It is reported at time `t` when its absolute deadline equals `t` and work remains.
- **Spacing follows the `taskset.2` example.** Each line is `t name ` and each miss is appended as ` DEADLINE_MISS(X)`, with a trailing space. This reproduces `7 T3  DEADLINE_MISS(T3) ` exactly.
- **Order of events at time `t`:** check for misses first, then release new jobs, then pick the job to run in slot `t`.
- **Tie-breaking:**
  - RM: shorter period first; if equal, keep the running job; then earlier release; then input order.
  - EDF: earlier deadline first; if equal, keep the running job; then earlier release; then input order.
  - The EDF rule reproduces the given EDF example (time 4 runs T3, time 5 runs T1).
- **Several misses at the same time are listed by task name**, using a natural sort so that T2 comes before T10.

Makefile
```make
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17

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
// Assumptions / design decisions (made where the spec is ambiguous):
//  * Verdict (SCHEDULABLE / NOT SCHEDULABLE) is decided by simulation from t=0
//    up to max(phase) + 2*H (inclusive), which is an exact feasibility interval
//    for constrained-deadline periodic tasks. With all phases 0 this is exact too.
//  * Output shows one hyperperiod (t = 0 .. H-1). As in the taskset.2 example,
//    the printed schedule stops at the first time unit where a deadline miss
//    is reported (that line is included).
//  * A job misses its deadline at time t if t == its absolute deadline and it
//    still has remaining work; the miss is reported on line t and the job is
//    dropped. At each time t: check misses, then release jobs, then pick a job.
//  * Tie-breaking: RM -> shorter period, then currently running job, then
//    earlier release, then input order. EDF -> earlier absolute deadline, then
//    currently running job (no needless preemption), then earlier release, then
//    input order. (This reproduces the given EDF example.)
//  * Multiple misses on the same line are ordered by task name (natural order,
//    so T2 < T10).
//  * Line formatting mimics the examples: "t name " followed by
//    " DEADLINE_MISS(X)" for each miss and a trailing space.
#include <bits/stdc++.h>
using namespace std;

struct Task {
    string name;
    long long phase, period, c, d;
    int idx;
    bool active = false;
    long long rem = 0, absd = 0, rel = 0, nextRel = 0;
};

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n<>");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n<>");
    return s.substr(a, b - a + 1);
}

static long long toLL(const string& s) {
    string t = trim(s);
    if (t.empty()) return 0;
    double v = stod(t);
    return llround(v);
}

static bool naturalLess(const string& a, const string& b) {
    size_t i = 0, j = 0;
    while (i < a.size() && j < b.size()) {
        if (isdigit((unsigned char)a[i]) && isdigit((unsigned char)b[j])) {
            size_t i2 = i, j2 = j;
            while (i2 < a.size() && isdigit((unsigned char)a[i2])) i2++;
            while (j2 < b.size() && isdigit((unsigned char)b[j2])) j2++;
            string na = a.substr(i, i2 - i), nb = b.substr(j, j2 - j);
            // strip leading zeros
            size_t za = na.find_first_not_of('0'); na = (za == string::npos) ? "0" : na.substr(za);
            size_t zb = nb.find_first_not_of('0'); nb = (zb == string::npos) ? "0" : nb.substr(zb);
            if (na.size() != nb.size()) return na.size() < nb.size();
            if (na != nb) return na < nb;
            i = i2; j = j2;
        } else {
            if (a[i] != b[j]) return a[i] < b[j];
            i++; j++;
        }
    }
    if ((a.size() - i) != (b.size() - j)) return (a.size() - i) < (b.size() - j);
    return a < b;
}

int main(int argc, char** argv) {
    string in, out, alg;
    for (int i = 1; i < argc; i++) {
        string a = argv[i];
        if (i + 1 < argc) {
            if (a == "-i") { in = argv[++i]; continue; }
            if (a == "-o") { out = argv[++i]; continue; }
            if (a == "-e") { alg = argv[++i]; continue; }
        }
    }
    for (auto& ch : alg) ch = tolower((unsigned char)ch);
    if (in.empty() || out.empty() || (alg != "rm" && alg != "edf")) {
        fprintf(stderr, "Usage: %s -i input.txt -e rm|edf -o output.txt\n", argv[0]);
        return 1;
    }
    bool isRM = (alg == "rm");

    ifstream fin(in);
    if (!fin) { fprintf(stderr, "Cannot open input file %s\n", in.c_str()); return 1; }
    vector<Task> tasks;
    string line;
    while (getline(fin, line)) {
        string tl = trim(line);
        if (tl.empty() || tl[0] == '#') continue;
        vector<string> parts;
        string cur;
        stringstream ss(tl);
        while (getline(ss, cur, ',')) parts.push_back(cur);
        if (parts.size() < 5) continue;
        Task t;
        t.name = trim(parts[0]);
        try {
            t.phase = toLL(parts[1]);
            t.period = toLL(parts[2]);
            t.c = toLL(parts[3]);
            t.d = toLL(parts[4]);
        } catch (...) { continue; }
        if (t.period <= 0) continue;
        t.idx = (int)tasks.size();
        t.nextRel = t.phase;
        tasks.push_back(t);
    }
    int n = (int)tasks.size();

    double U = 0;
    for (auto& t : tasks) U += (double)t.c / (double)t.period;
    double UB = n > 0 ? n * (pow(2.0, 1.0 / n) - 1.0) : 0.0;

    long long H = 1;
    for (auto& t : tasks) {
        long long g = __gcd(H, t.period);
        __int128 l = (__int128)(H / g) * t.period;
        if (l > (__int128)4e18) l = (__int128)4e18;
        H = (long long)l;
    }
    if (n == 0) H = 0;

    long long phiMax = 0;
    for (auto& t : tasks) phiMax = max(phiMax, t.phase);
    long long limit = phiMax + 2 * H;

    vector<string> lines;
    bool anyMiss = false;
    int lastRun = -1;

    for (long long t = 0; n > 0 && t <= limit; t++) {
        // 1. deadline misses
        vector<string> misses;
        for (auto& tk : tasks) {
            if (tk.active && tk.absd == t && tk.rem > 0) {
                misses.push_back(tk.name);
                tk.active = false;
                if (lastRun == tk.idx) lastRun = -1;
            }
        }
        // 2. releases
        for (auto& tk : tasks) {
            if (t == tk.nextRel) {
                if (tk.c > 0) {
                    tk.active = true;
                    tk.rem = tk.c;
                    tk.absd = t + tk.d;
                    tk.rel = t;
                    if (lastRun == tk.idx) lastRun = -1; // a fresh job is not "running"
                }
                tk.nextRel += tk.period;
            }
        }
        // 3. pick job
        int best = -1;
        for (int i = 0; i < n; i++) {
            Task& a = tasks[i];
            if (!a.active) continue;
            if (best < 0) { best = i; continue; }
            Task& b = tasks[best];
            long long ka = isRM ? a.period : a.absd;
            long long kb = isRM ? b.period : b.absd;
            bool better = false;
            if (ka != kb) better = ka < kb;
            else {
                bool ra = (lastRun == i), rb = (lastRun == best);
                if (ra != rb) better = ra;
                else if (a.rel != b.rel) better = a.rel < b.rel;
                else better = a.idx < b.idx;
            }
            if (better) best = i;
        }
        string runName;
        if (best >= 0) {
            runName = tasks[best].name;
            tasks[best].rem--;
            if (tasks[best].rem <= 0) { tasks[best].active = false; lastRun = -1; }
            else lastRun = best;
        } else {
            lastRun = -1;
        }

        if (!misses.empty()) {
            sort(misses.begin(), misses.end(), naturalLess);
        }
        if (t < H) {
            string l = to_string(t) + " " + runName + " ";
            for (auto& m : misses) l += " DEADLINE_MISS(" + m + ")";
            if (!misses.empty()) l += " ";
            lines.push_back(l);
        }
        if (!misses.empty()) { anyMiss = true; break; }
    }

    bool schedulable = !anyMiss && U <= 1.0 + 1e-12;

    FILE* fo = fopen(out.c_str(), "w");
    if (!fo) { fprintf(stderr, "Cannot open output file %s\n", out.c_str()); return 1; }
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
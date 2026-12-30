Assumptions and judgment calls are noted as comments in the source.

The main ones:

- **Late jobs keep running.** When a job misses its deadline, the miss is reported once, at the cycle equal to its absolute deadline. The job then continues executing.
- **Tie-breaking is fixed.** Equal period (RM) or equal deadline (EDF) is resolved in this order: the currently running job first, then the earlier release, then input order. This reproduces both sample outputs.
- **The verdict comes from simulation.** The task set is simulated over `[0, max φ + 2H)`, which is exact. If that horizon is too large to simulate, it falls back to response-time analysis (RM) or utilization plus processor-demand analysis (EDF).
- **Output is always one full hyperperiod.** The full schedule is printed even when there are misses; the 8-line sample in the spec is assumed to be truncated for brevity.

Makefile
```makefile
CXX = g++
CXXFLAGS = -O2 -std=c++17 -Wall

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched
```

sched.cpp
```cpp
// Real-time scheduler simulator (RM / EDF), single core.
//
// Assumptions / judgment calls:
//  * Task parameters are integers. Lines that are empty or start with '#' are ignored.
//  * A deadline miss is detected at the start of time slot t == absolute deadline
//    of a job that still has remaining work. It is printed on line t, alongside
//    whatever runs in that slot.
//  * A job that missed its deadline is NOT dropped; it continues to execute
//    ("the job is only able to finish after 7 cycles"). Its miss is reported once.
//  * Tie-breaking (equal period under RM / equal absolute deadline under EDF):
//    1) the currently running job (avoid needless preemption), 2) earlier release,
//    3) order of appearance in the input file. This reproduces the sample outputs.
//  * The SCHEDULABLE verdict is decided by simulating [0, max(phi) + 2H), which is
//    exact for both algorithms with c <= d <= p. If that horizon is too large,
//    analysis is used as a fallback: RTA for RM, U<=1 plus processor demand for EDF.
//  * The output always lists one full hyperperiod (lines 0 .. H-1), even if
//    deadline misses occur.
//  * Output line format: "<t> [task] [DEADLINE_MISS(X) ...] " (tokens separated by
//    single spaces, one trailing space, as in the samples).
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

struct Task { string name; ll ph, p, c, d; int idx; };
struct Job { int task; ll release, absd, rem; ll id; };

static vector<Task> tasks;
static bool isRM = true;

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

// Simulate [0, horizon). If lines != nullptr, record output lines.
// If stopAtMiss, return as soon as a miss is found. Returns true if any miss occurred.
static bool simulate(ll horizon, vector<string>* lines, bool stopAtMiss) {
    vector<Job> active;
    ll nextId = 0, curId = -1;
    bool anyMiss = false;
    for (ll t = 0; t < horizon; ++t) {
        // releases
        for (auto& tk : tasks) {
            if (t >= tk.ph && (t - tk.ph) % tk.p == 0) {
                active.push_back({tk.idx, t, t + tk.d, tk.c, nextId++});
            }
        }
        // deadline misses
        vector<string> misses;
        for (auto& j : active) {
            if (j.absd == t && j.rem > 0) misses.push_back(tasks[j.task].name);
        }
        if (!misses.empty()) {
            anyMiss = true;
            if (stopAtMiss) return true;
            sort(misses.begin(), misses.end());
        }
        // select job
        int best = -1;
        auto key = [&](const Job& j) {
            ll prim = isRM ? tasks[j.task].p : j.absd;
            return make_tuple(prim, j.id == curId ? 0 : 1, j.release, (ll)j.task);
        };
        for (int k = 0; k < (int)active.size(); ++k) {
            if (best < 0 || key(active[k]) < key(active[best])) best = k;
        }
        string runName;
        if (best >= 0) {
            Job& j = active[best];
            runName = tasks[j.task].name;
            j.rem--;
            curId = j.id;
            if (j.rem == 0) {
                active.erase(active.begin() + best);
                curId = -1;
            }
        } else {
            curId = -1;
        }
        if (lines) {
            string line = to_string(t);
            if (!runName.empty()) line += " " + runName;
            for (auto& m : misses) line += " DEADLINE_MISS(" + m + ")";
            line += " ";
            lines->push_back(line);
        }
    }
    return anyMiss;
}

static ll gcdll(ll a, ll b) { while (b) { ll t = a % b; a = b; b = t; } return a; }

// Fallback analyses (used only if the exact simulation horizon is too large).
static bool rmAnalysis() {
    int n = tasks.size();
    for (int i = 0; i < n; ++i) {
        ll R = tasks[i].c, prev = -1;
        while (R != prev) {
            prev = R;
            ll s = tasks[i].c;
            for (int j = 0; j < n; ++j) {
                if (j == i) continue;
                bool hp = tasks[j].p < tasks[i].p || (tasks[j].p == tasks[i].p && j < i);
                if (hp) s += ((prev + tasks[j].p - 1) / tasks[j].p) * tasks[j].c;
            }
            R = s;
            if (R > tasks[i].d) return false;
        }
    }
    return true;
}

static bool edfAnalysis(double U) {
    if (U > 1.0 + 1e-12) return false;
    bool implicitD = true;
    for (auto& t : tasks) if (t.d != t.p) implicitD = false;
    if (implicitD) return true;
    // synchronous busy period
    ll L = 0;
    for (auto& t : tasks) L += t.c;
    const ll CAP = 200000000LL;
    for (int it = 0; it < 1000000; ++it) {
        ll s = 0;
        for (auto& t : tasks) s += ((L + t.p - 1) / t.p) * t.c;
        if (s == L || s > CAP) { L = min(s, CAP); break; }
        L = s;
    }
    set<ll> pts;
    for (auto& t : tasks)
        for (ll x = t.d; x <= L; x += t.p) pts.insert(x);
    for (ll x : pts) {
        ll dem = 0;
        for (auto& t : tasks)
            if (x >= t.d) dem += ((x - t.d) / t.p + 1) * t.c;
        if (dem > x) return false;
    }
    return true;
}

int main(int argc, char** argv) {
    string inFile, outFile, alg;
    for (int i = 1; i < argc; ++i) {
        string a = argv[i];
        if (a == "-i" && i + 1 < argc) inFile = argv[++i];
        else if (a == "-o" && i + 1 < argc) outFile = argv[++i];
        else if (a == "-e" && i + 1 < argc) alg = argv[++i];
    }
    for (auto& ch : alg) ch = tolower(ch);
    if (inFile.empty() || outFile.empty() || (alg != "rm" && alg != "edf")) {
        fprintf(stderr, "usage: %s -i input -e rm|edf -o output\n", argv[0]);
        return 1;
    }
    isRM = (alg == "rm");

    ifstream in(inFile);
    if (!in) { fprintf(stderr, "cannot open %s\n", inFile.c_str()); return 1; }
    string line;
    while (getline(in, line)) {
        line = trim(line);
        if (line.empty() || line[0] == '#') continue;
        vector<string> f;
        stringstream ss(line);
        string tok;
        while (getline(ss, tok, ',')) f.push_back(trim(tok));
        if (f.size() < 5) continue;
        Task t;
        t.name = f[0];
        t.ph = llround(stod(f[1]));
        t.p = llround(stod(f[2]));
        t.c = llround(stod(f[3]));
        t.d = llround(stod(f[4]));
        t.idx = tasks.size();
        if (t.p <= 0) continue;
        tasks.push_back(t);
    }
    if (tasks.empty()) { fprintf(stderr, "no tasks\n"); return 1; }

    int n = tasks.size();
    double U = 0;
    for (auto& t : tasks) U += (double)t.c / t.p;
    double UB = isRM ? n * (pow(2.0, 1.0 / n) - 1.0) : 1.0;

    ll H = 1;
    bool hOverflow = false;
    for (auto& t : tasks) {
        ll g = gcdll(H, t.p);
        __int128 v = (__int128)(H / g) * t.p;
        if (v > (__int128)4e18) { hOverflow = true; H = (ll)4e18; break; }
        H = (ll)v;
    }
    ll phMax = 0;
    for (auto& t : tasks) phMax = max(phMax, t.ph);

    bool schedulable;
    const ll SIM_LIMIT = 300000000LL;
    if (U > 1.0 + 1e-12) {
        schedulable = false;
    } else if (!hOverflow && H <= (SIM_LIMIT - phMax) / 2) {
        schedulable = !simulate(phMax + 2 * H, nullptr, true);
    } else {
        schedulable = isRM ? rmAnalysis() : edfAnalysis(U);
    }

    vector<string> outLines;
    if (!hOverflow && H <= SIM_LIMIT) simulate(H, &outLines, false);

    FILE* fo = fopen(outFile.c_str(), "w");
    if (!fo) { fprintf(stderr, "cannot open %s\n", outFile.c_str()); return 1; }
    fprintf(fo, "%s\n", isRM ? "RM" : "EDF");
    fprintf(fo, "%s\n", schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE");
    fprintf(fo, "U = %.3f\n", U);
    if (isRM) fprintf(fo, "UB = %.3f\n", UB);
    else fprintf(fo, "UB = 1.0\n");
    fprintf(fo, "HYPERPERIOD = %lld \n", H);
    fprintf(fo, "\n");
    for (auto& l : outLines) fprintf(fo, "%s\n", l.c_str());
    fclose(fo);
    return 0;
}
```
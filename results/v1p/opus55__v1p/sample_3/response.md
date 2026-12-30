Assumptions are noted at the top of `sched.cpp`. The main ones:

1. **Output stops at the first deadline miss.** The README's taskset.2 example ends at the miss line, so the timeline stops at the first cycle where any miss occurs. All misses in that cycle are printed.
2. **How the verdict is decided.** The simulation runs from t = 0 to max(φ) + 2H, which is exact for periodic tasks under either scheduler, even with non-zero phases. The task set is SCHEDULABLE only if no deadline is missed in that window and U ≤ 1. The timeline printed is still only one hyperperiod.
3. **When a miss is reported.** A job misses its deadline if it still has work left at the start of the slot equal to its absolute deadline. That miss is printed on that slot's line, and the late job may still run in that slot.
4. **Tie-breaking.**
   - RM: shorter period first, then input order.
   - EDF: earlier absolute deadline, then earlier release, then input order. This reproduces the README's EDF example (slots 4, 18 and 21).
5. **Exact spacing.** Lines are written as `"<t> <task> "` followed by `" DEADLINE_MISS(X) "` per miss. This reproduces `7 T3  DEADLINE_MISS(T3) ` byte-for-byte. Misses on one line are sorted by plain string comparison of task names.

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
// Assumptions / judgment calls:
//  * Simulation runs from t=0 to max(phase)+2H (exact feasibility interval for
//    periodic tasks under both RM and EDF, also with non-zero phases). The
//    verdict is SCHEDULABLE iff no deadline miss occurs in that window and
//    U <= 1.
//  * The printed timeline covers one hyperperiod (slots 0..H-1). Following the
//    README example for taskset.2, the timeline stops at the first cycle in
//    which a deadline miss occurs (all misses in that cycle are printed). If a
//    miss happens exactly at time H, line H is printed as well so the miss is
//    visible.
//  * A job "misses" at slot t if t == its absolute deadline and it still has
//    remaining work at the start of slot t (the late job may still execute in
//    that slot, as in the README example).
//  * RM ties (equal periods): input order. EDF ties (equal absolute deadlines):
//    earlier release first, then input order (reproduces the README example).
//  * Multiple misses in one cycle are ordered by plain string compare of names.
//  * Line format: "<t> <task> " then " DEADLINE_MISS(X) " per miss, which
//    reproduces the README sample "7 T3  DEADLINE_MISS(T3) " exactly.
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

struct Task { string name; ll phi, p, c, d; int idx; };
struct Job { int ti; ll rel, dl, rem; bool reported; };

static string trim(const string& s) {
    size_t a = 0, b = s.size();
    while (a < b && (isspace((unsigned char)s[a]) || s[a] == '<' || s[a] == '>')) a++;
    while (b > a && (isspace((unsigned char)s[b-1]) || s[b-1] == '<' || s[b-1] == '>')) b--;
    return s.substr(a, b - a);
}

static ll toLL(const string& s) {
    return (ll)llround(stod(s));
}

static ll gcdll(ll a, ll b) { while (b) { ll t = a % b; a = b; b = t; } return a; }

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
        fprintf(stderr, "usage: %s -i input -e rm|edf -o output\n", argv[0]);
        return 1;
    }
    bool edf = (alg == "edf");

    ifstream fin(in);
    if (!fin) { fprintf(stderr, "cannot open %s\n", in.c_str()); return 1; }
    vector<Task> tasks;
    string line;
    while (getline(fin, line)) {
        string t = trim(line);
        if (t.empty() || t[0] == '#') continue;
        vector<string> f;
        stringstream ss(t);
        string tok;
        while (getline(ss, tok, ',')) f.push_back(trim(tok));
        if (f.size() < 5) continue;
        Task tk;
        tk.name = f[0];
        try {
            tk.phi = toLL(f[1]); tk.p = toLL(f[2]); tk.c = toLL(f[3]); tk.d = toLL(f[4]);
        } catch (...) { continue; }
        if (tk.p <= 0) continue;
        tk.idx = (int)tasks.size();
        tasks.push_back(tk);
    }
    int n = (int)tasks.size();

    double U = 0;
    ll H = 1, maxphi = 0;
    for (auto& t : tasks) {
        U += (double)t.c / (double)t.p;
        H = H / gcdll(H, t.p) * t.p;
        maxphi = max(maxphi, t.phi);
    }
    if (n == 0) H = 0;
    double UB = n > 0 ? n * (pow(2.0, 1.0 / n) - 1.0) : 0.0;

    // Simulation
    ll horizon = maxphi + 2 * H;
    vector<string> lines;
    ll missT = -1;
    vector<Job> active;
    for (ll t = 0; t <= horizon && n > 0; t++) {
        for (auto& tk : tasks)
            if (t >= tk.phi && (t - tk.phi) % tk.p == 0 && tk.c > 0)
                active.push_back({tk.idx, t, t + tk.d, tk.c, false});
        vector<string> misses;
        for (auto& j : active)
            if (!j.reported && j.rem > 0 && j.dl <= t) {
                j.reported = true;
                misses.push_back(tasks[j.ti].name);
            }
        sort(misses.begin(), misses.end());
        int best = -1;
        for (int k = 0; k < (int)active.size(); k++) {
            if (best < 0) { best = k; continue; }
            const Job& a = active[k]; const Job& b = active[best];
            bool better;
            if (edf) {
                better = make_tuple(a.dl, a.rel, a.ti) < make_tuple(b.dl, b.rel, b.ti);
            } else {
                better = make_tuple(tasks[a.ti].p, a.ti, a.rel) < make_tuple(tasks[b.ti].p, b.ti, b.rel);
            }
            if (better) best = k;
        }
        string run;
        if (best >= 0) {
            run = tasks[active[best].ti].name;
            if (--active[best].rem == 0) active.erase(active.begin() + best);
        }
        if (t < H || (t == H && !misses.empty())) {
            string l = to_string(t) + " " + run + " ";
            for (auto& m : misses) l += " DEADLINE_MISS(" + m + ") ";
            lines.push_back(l);
        }
        if (!misses.empty()) { missT = t; break; }
    }
    bool sched = (missT < 0) && (U <= 1.0 + 1e-12);

    FILE* fo = fopen(out.c_str(), "w");
    if (!fo) { fprintf(stderr, "cannot open %s\n", out.c_str()); return 1; }
    fprintf(fo, "%s\n", edf ? "EDF" : "RM");
    fprintf(fo, "%s\n", sched ? "SCHEDULABLE" : "NOT SCHEDULABLE");
    fprintf(fo, "U = %.3f\n", U);
    if (edf) fprintf(fo, "UB = 1.0\n");
    else fprintf(fo, "UB = %.3f\n", UB);
    fprintf(fo, "HYPERPERIOD = %lld \n", H);
    fprintf(fo, "\n");
    for (auto& l : lines) fprintf(fo, "%s\n", l.c_str());
    fclose(fo);
    return 0;
}
```
Notes on the judgment calls (also commented in the code):

- **Verdict.** The SCHEDULABLE / NOT SCHEDULABLE verdict comes from simulating the actual task set. This is exact for periodic tasks with `c ≤ d ≤ p`.
  - If all phases are 0, it simulates one hyperperiod `H`.
  - Otherwise, it simulates up to `max φ + 2H`.
- **Output stops at the first miss.** The printed schedule ends at the first line that reports a deadline miss, as in the `taskset.2` example.
- **Late jobs keep running.** A job that misses its deadline stays in the ready queue with its original priority.
- **Miss detection.** A miss is reported at time `t` when a job with absolute deadline `t` still has work left. Misses on the same line are sorted by task name.
- **Miss exactly at `H`.** If a deadline exactly at `H` is missed, an extra line `H  DEADLINE_MISS(X) ` is printed with a blank task field.
- **Tie-breaking:**
  - RM uses (period, release time, input order).
  - EDF uses (absolute deadline, release time, input order).
  - This reproduces the EDF example, where T3 keeps the CPU at t=4 over T1.
- **Whitespace.** It matches the examples: a trailing space after the task name, and each miss written as `" DEADLINE_MISS(X)"` followed by a final space.
- **Parameters** are assumed to be integers.

Makefile
```makefile
all: sched

sched: sched.cpp
	g++ -O2 -std=c++17 -o sched sched.cpp

clean:
	rm -f sched
```

sched.cpp
```cpp
// Real-time scheduler simulator (RM / EDF), single core.
// Assumptions (judgment calls):
//  * All task parameters are integers; c <= d <= p.
//  * The verdict is decided by simulating the task set, which is exact here:
//    horizon H if all phases are 0, else max(phi) + 2H. Misses are checked
//    at every t up to and including the horizon.
//  * Output shows times 0..H-1 and stops right after the first line that
//    contains a deadline miss (as in the taskset.2 example). If the first
//    miss happens exactly at t = H, a line "H  DEADLINE_MISS(X) " is appended.
//  * A job that missed its deadline keeps executing (keeps its priority).
//  * RM tie-break: (period, release time, input order).
//    EDF tie-break: (absolute deadline, release time, input order).
#include <bits/stdc++.h>
using namespace std;
typedef long long ll;

struct Task { string name; ll phi, p, c, d; };
struct Job { int task; ll rel, dl, rem; bool missed; };

static string trim(const string &s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

vector<Task> tasks;
bool isRM = true;

// Returns true if job a has higher priority than job b
static bool better(const Job &a, const Job &b) {
    ll ka = isRM ? tasks[a.task].p : a.dl;
    ll kb = isRM ? tasks[b.task].p : b.dl;
    if (ka != kb) return ka < kb;
    if (a.rel != b.rel) return a.rel < b.rel;
    return a.task < b.task;
}

int main(int argc, char **argv) {
    string in, out, alg;
    for (int i = 1; i < argc; i++) {
        string a = argv[i];
        if (a == "-i" && i + 1 < argc) in = argv[++i];
        else if (a == "-o" && i + 1 < argc) out = argv[++i];
        else if (a == "-e" && i + 1 < argc) alg = argv[++i];
    }
    if (in.empty() || out.empty() || alg.empty()) {
        fprintf(stderr, "usage: %s -i input -e rm|edf -o output\n", argv[0]);
        return 1;
    }
    for (auto &ch : alg) ch = tolower(ch);
    if (alg == "rm") isRM = true;
    else if (alg == "edf") isRM = false;
    else { fprintf(stderr, "unknown algorithm\n"); return 1; }

    ifstream fin(in);
    if (!fin) { fprintf(stderr, "cannot open input\n"); return 1; }
    string line;
    while (getline(fin, line)) {
        line = trim(line);
        if (line.empty()) continue;
        vector<string> parts;
        stringstream ss(line);
        string tok;
        while (getline(ss, tok, ',')) parts.push_back(trim(tok));
        if (parts.size() < 4) continue;
        Task t;
        t.name = parts[0];
        t.phi = llround(stod(parts[1]));
        t.p = llround(stod(parts[2]));
        t.c = llround(stod(parts[3]));
        t.d = parts.size() >= 5 && !parts[4].empty() ? llround(stod(parts[4])) : t.p;
        if (t.p <= 0) continue;
        tasks.push_back(t);
    }
    int n = tasks.size();

    double U = 0;
    ll H = 1, maxPhi = 0;
    for (auto &t : tasks) {
        U += (double)t.c / t.p;
        H = H / __gcd(H, t.p) * t.p;
        maxPhi = max(maxPhi, t.phi);
    }
    if (n == 0) H = 0;
    double UB = n > 0 ? n * (pow(2.0, 1.0 / n) - 1.0) : 0.0;

    ll horizon = (maxPhi == 0) ? H : maxPhi + 2 * H;

    vector<string> outLines;
    bool recording = true;
    bool anyMiss = false;
    vector<Job> jobs;

    for (ll t = 0; t <= horizon; t++) {
        // release
        for (int i = 0; i < n; i++) {
            const Task &tk = tasks[i];
            if (t >= tk.phi && (t - tk.phi) % tk.p == 0)
                jobs.push_back({i, t, t + tk.d, tk.c, false});
        }
        // misses
        vector<string> misses;
        for (auto &j : jobs) {
            if (!j.missed && j.dl == t && j.rem > 0) {
                j.missed = true;
                misses.push_back(tasks[j.task].name);
            }
        }
        sort(misses.begin(), misses.end());
        if (!misses.empty()) anyMiss = true;

        // choose job
        string runName;
        if (t < horizon) {
            int best = -1;
            for (int k = 0; k < (int)jobs.size(); k++)
                if (best < 0 || better(jobs[k], jobs[best])) best = k;
            if (best >= 0) {
                runName = tasks[jobs[best].task].name;
                if (--jobs[best].rem == 0) jobs.erase(jobs.begin() + best);
            }
        }

        if (recording) {
            if (t < H) {
                string l = to_string(t) + " " + runName + " ";
                for (auto &m : misses) l += " DEADLINE_MISS(" + m + ")";
                if (!misses.empty()) l += " ";
                outLines.push_back(l);
                if (!misses.empty()) recording = false;
            } else {
                if (t == H && !misses.empty()) {
                    string l = to_string(t) + " ";
                    for (auto &m : misses) l += " DEADLINE_MISS(" + m + ")";
                    l += " ";
                    outLines.push_back(l);
                }
                recording = false;
            }
        }
        if (anyMiss && !recording) break;
    }

    FILE *fo = fopen(out.c_str(), "w");
    if (!fo) { fprintf(stderr, "cannot open output\n"); return 1; }
    fprintf(fo, "%s\n", isRM ? "RM" : "EDF");
    fprintf(fo, "%s\n", anyMiss ? "NOT SCHEDULABLE" : "SCHEDULABLE");
    fprintf(fo, "U = %.3f\n", U);
    if (isRM) fprintf(fo, "UB = %.3f\n", UB);
    else fprintf(fo, "UB = 1.0\n");
    fprintf(fo, "HYPERPERIOD = %lld \n", H);
    fprintf(fo, "\n");
    for (auto &l : outLines) fprintf(fo, "%s\n", l.c_str());
    fclose(fo);
    return 0;
}
```
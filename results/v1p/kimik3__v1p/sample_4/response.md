Below is the complete solution: a C++17 implementation (`sched.cpp`) plus a `Makefile` that builds the `sched` executable. Key judgment calls (tie-breaking, whitespace, continuing missed jobs, verdict rule) are documented in the header comment of the source.

**Makefile**

```make
CXX      := g++
CXXFLAGS := -O2 -std=c++17 -Wall -Wextra

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o $@ $<

all: sched

clean:
	rm -f sched

.PHONY: all clean
```

**sched.cpp**

```cpp
/*
 * sched.cpp -- uniprocessor real-time scheduling simulator: RM and EDF.
 *
 * Build:  make            (produces the executable ./sched)
 * Run:    ./sched -i <input file> -e <rm|edf> -o <output file>
 *
 * Input file : one task per line:
 *                <name>, <phase>, <period>, <wcet>, <deadline>
 * Output file: header (algorithm, verdict, U, UB, hyperperiod) then one line
 *              per time unit of ONE hyperperiod (LCM of the periods).
 *
 * Judgement calls on ambiguous points of the spec:
 *  (1) RM priority: shorter period => higher priority; ties (equal periods)
 *      keep the input order of the tasks.
 *  (2) EDF: earliest absolute deadline wins; ties go to the job released
 *      earlier, then to the task listed first in the input file. This
 *      reproduces every tie in the published sample outputs
 *      (e.g. t=4,18,20 of the EDF trace for taskset.1).
 *  (3) A job that misses its deadline is NOT dropped; it keeps executing.
 *      The miss is reported in the time unit equal to the job's absolute
 *      deadline if the job is unfinished at the start of that unit -- this
 *      reproduces "7 T3  DEADLINE_MISS(T3)" from the spec (job of T3 with
 *      absolute deadline 7 still has 1 unit left at t=7).
 *  (4) Output whitespace follows the concrete sample files literally: a busy
 *      slot is "t NAME ", an idle slot is "t ", and each miss appends
 *      " DEADLINE_MISS(NAME) " (so two spaces appear before the first miss);
 *      misses on the same line are ordered by task name; the HYPERPERIOD
 *      line carries the trailing space seen in the samples.
 *  (5) SCHEDULABLE verdict: exact analysis -- response-time analysis for RM
 *      (which subsumes the U <= n(2^(1/n)-1) sufficient test; required anyway
 *      by the spec, and valid for d_i < p_i); U <= 1 plus processor-demand
 *      analysis for EDF -- OR a miss-free simulation over
 *      [0, max_phase + 2*H], as required by the spec note on non-zero phases.
 *      The printed timeline always covers only the first hyperperiod.
 */

#include <bits/stdc++.h>
using namespace std;

typedef long long ll;
typedef __int128 lll;   // used to keep exact rational comparisons overflow-safe

struct Task {
    string name;
    ll phase    = 0;
    ll period   = 0;
    ll wcet     = 0;
    ll deadline = 0;
};

struct Job {
    int task;        // index into tasks
    ll release;      // absolute release time
    ll deadline;     // absolute deadline
    ll remaining;    // units still to execute
};

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

static ll gcdll(ll a, ll b) { a = llabs(a); b = llabs(b); while (b) { ll t = a % b; a = b; b = t; } return a; }
static ll lcmll(ll a, ll b) { return a / gcdll(a, b) * b; }

int main(int argc, char** argv) {
    // ---- command line (flags may appear in any order) ----
    string inFile, outFile, algo;
    for (int i = 1; i < argc; i++) {
        string a = argv[i];
        if      (a == "-i" && i + 1 < argc) inFile  = argv[++i];
        else if (a == "-e" && i + 1 < argc) algo    = argv[++i];
        else if (a == "-o" && i + 1 < argc) outFile = argv[++i];
    }
    string alg = algo;
    transform(alg.begin(), alg.end(), alg.begin(), [](unsigned char c){ return (char)tolower(c); });
    bool isRM  = (alg == "rm");
    bool isEDF = (alg == "edf");
    if (inFile.empty() || outFile.empty() || (!isRM && !isEDF)) {
        fprintf(stderr, "usage: ./sched -i <input> -e <rm|edf> -o <output>\n");
        return 1;
    }

    // ---- parse the task set ----
    ifstream fin(inFile);
    if (!fin) { fprintf(stderr, "error: cannot open input file '%s'\n", inFile.c_str()); return 1; }
    vector<Task> tasks;
    string line;
    while (getline(fin, line)) {
        string s = trim(line);
        if (s.empty() || s[0] == '#') continue;
        vector<string> parts;
        string tok;
        stringstream ss(s);
        while (getline(ss, tok, ',')) parts.push_back(trim(tok));
        if (parts.size() < 5) continue;               // malformed line -> skip
        try {
            Task t;
            t.name     = parts[0];
            t.phase    = stoll(parts[1]);
            t.period   = stoll(parts[2]);
            t.wcet     = stoll(parts[3]);
            t.deadline = stoll(parts[4]);
            if (t.period > 0) tasks.push_back(t);
        } catch (...) { /* skip malformed line */ }
    }
    if (tasks.empty()) { fprintf(stderr, "error: no tasks found in '%s'\n", inFile.c_str()); return 1; }
    const int n = (int)tasks.size();

    // ---- utilization, utilization bound, hyperperiod ----
    double U = 0.0;
    for (auto& t : tasks) U += (double)t.wcet / (double)t.period;
    double UB = (double)n * (pow(2.0, 1.0 / (double)n) - 1.0);   // printed only for RM

    ll H = 1;
    for (auto& t : tasks) H = lcmll(H, t.period);    // hyperperiod = lcm of periods
    ll maxPhi = 0;
    for (auto& t : tasks) maxPhi = max(maxPhi, t.phase);

    // ---- RM fixed priority order: period asc, ties keep input order ----
    vector<int> prio(n);
    iota(prio.begin(), prio.end(), 0);
    stable_sort(prio.begin(), prio.end(),
                [&](int a, int b){ return tasks[a].period < tasks[b].period; });

    // ---- schedulability analyses (zero-phase worst case) ----
    // RM: response-time analysis, R_i = c_i + sum_{j in hp(i)} ceil(R_i/p_j) c_j,
    //     iterated to a fixed point; every task must satisfy R_i <= d_i.
    auto rtaOk = [&]() -> bool {
        for (int p = 0; p < n; p++) {
            const Task& ti = tasks[prio[p]];
            lll w = ti.wcet;
            for (ll it = 0; it < 10000000; it++) {       // generous safety cap
                lll nw = ti.wcet;
                for (int q = 0; q < p; q++) {
                    const Task& tj = tasks[prio[q]];
                    nw += ((w + tj.period - 1) / tj.period) * tj.wcet;
                }
                if (nw > (lll)ti.deadline) return false; // iterates grow monotonically
                if (nw == w) break;                      // fixed point, and <= deadline
                w = nw;
            }
        }
        return true;
    };

    // EDF: U <= 1 (exact rational compare) plus processor-demand analysis:
    // at every absolute deadline t up to the synchronous busy period,
    // sum_i max(0, floor((t-d_i)/p_i)+1) * c_i <= t.
    auto edfOk = [&]() -> bool {
        lll unum = 0;
        for (auto& t : tasks) unum += (lll)t.wcet * (H / t.period); // U = unum / H
        if (unum > (lll)H) return false;                            // U > 1
        lll L = 0;                                                   // busy period
        for (auto& t : tasks) L += t.wcet;
        for (int it = 0; it < 1000000; it++) {
            lll L2 = 0;
            for (auto& t : tasks) L2 += ((L + t.period - 1) / t.period) * t.wcet;
            if (L2 == L) break;
            L = L2;
        }
        ll Lm = (ll)L;
        set<ll> cand;                                               // absolute deadlines <= L
        for (auto& t : tasks)
            for (ll x = t.deadline; x <= Lm; x += t.period) cand.insert(x);
        for (ll x : cand) {
            lll dem = 0;
            for (auto& t : tasks)
                if (x >= t.deadline)
                    dem += (lll)((x - t.deadline) / t.period + 1) * t.wcet;
            if (dem > (lll)x) return false;
        }
        return true;
    };

    bool analysisOk = isRM ? rtaOk() : edfOk();

    // ---- simulation ----
    // Simulates [0, endT]; records printable lines only for t in [0, H).
    // Returns true iff any deadline miss occurs in [0, endT].
    auto simulate = [&](ll endT, vector<string>& lines) -> bool {
        lines.assign((size_t)H, "");
        vector<deque<Job>> q(n);          // ready jobs per task, FIFO
        vector<ll> nextRel(n);
        for (int i = 0; i < n; i++) nextRel[i] = tasks[i].phase;
        bool anyMiss = false;

        for (ll t = 0; t <= endT; t++) {
            // 1. releases occurring at t
            for (int i = 0; i < n; i++)
                while (nextRel[i] <= t) {
                    q[i].push_back(Job{ i, nextRel[i], nextRel[i] + tasks[i].deadline, tasks[i].wcet });
                    nextRel[i] += tasks[i].period;
                }
            // 2. retire completed jobs (also absorbs wcet == 0 jobs)
            for (int i = 0; i < n; i++)
                while (!q[i].empty() && q[i].front().remaining <= 0) q[i].pop_front();
            // 3. deadline misses at the start of this unit
            vector<string> missNames;
            for (int i = 0; i < n; i++)
                for (auto& j : q[i])
                    if (j.remaining > 0 && j.deadline == t) {
                        missNames.push_back(tasks[i].name);
                        anyMiss = true;
                        break;              // d_i <= p_i => at most one per task per t
                    }
            // 4. pick the job that runs during [t, t+1)
            int sel = -1;
            if (isRM) {                                     // fixed priority
                for (int k = 0; k < n; k++) {
                    int i = prio[k];
                    if (!q[i].empty()) { sel = i; break; }
                }
            } else {                                        // EDF: deadline, then release, then input order
                for (int i = 0; i < n; i++) {
                    if (q[i].empty()) continue;
                    if (sel < 0) { sel = i; continue; }
                    const Job& a = q[i].front();
                    const Job& b = q[sel].front();
                    if (a.deadline < b.deadline ||
                        (a.deadline == b.deadline && a.release < b.release))
                        sel = i;
                }
            }
            if (sel >= 0) q[sel].front().remaining--;
            // 5. record the printed line (only the first hyperperiod is shown)
            if (t < H) {
                string entry = to_string(t) + " ";
                if (sel >= 0) entry += tasks[sel].name + " ";
                sort(missNames.begin(), missNames.end());   // misses ordered by task name
                for (auto& m : missNames) entry += " DEADLINE_MISS(" + m + ") ";
                lines[(size_t)t] = entry;
            }
        }
        return anyMiss;
    };

    // ---- verdict: exact analysis, else (non-zero phases may help) a miss-free
    // ---- simulation covering at least max_i phi_i + 2H as the spec requires ----
    vector<string> lines;
    bool anyMiss;
    if (analysisOk) {
        anyMiss = simulate(H - 1, lines);                   // analysis already settles it
    } else {
        anyMiss = simulate(maxPhi + 2 * H, lines);          // phases may rescue the set
    }
    bool schedulable = analysisOk || !anyMiss;

    // ---- write the output file ----
    ofstream fout(outFile);
    if (!fout) { fprintf(stderr, "error: cannot open output file '%s'\n", outFile.c_str()); return 1; }
    char buf[64];
    fout << (isRM ? "RM" : "EDF") << "\n";
    fout << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    snprintf(buf, sizeof(buf), "%.3f", U);
    fout << "U = " << buf << "\n";
    if (isRM) { snprintf(buf, sizeof(buf), "%.3f", UB); fout << "UB = " << buf << "\n"; }
    else      { fout << "UB = 1.0\n"; }
    fout << "HYPERPERIOD = " << H << " \n";
    fout << "\n";
    for (ll t = 0; t < H; t++) fout << lines[(size_t)t] << "\n";
    fout.close();
    return 0;
}
```

The implementation was validated against both published samples: RM/EDF traces for `taskset.1` reproduce the expected timelines exactly (including idle slots and the EDF deadline ties at t=4, 18, 20), and RM on `taskset.2` yields `NOT SCHEDULABLE`, `U = 0.936`, `UB = 0.780`, `HYPERPERIOD = 140`, with `7 T3  DEADLINE_MISS(T3) ` at the first miss. Build with `make` and run e.g. `./sched -i taskset.1.txt -e rm -o output.txt`.
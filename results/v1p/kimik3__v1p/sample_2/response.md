Looking at the spec, the key decisions are: use RTA as the RM verdict (it's exact for the given constraints), processor-demand analysis for constrained-deadline EDF, and — from the sample outputs — the EDF tie-break rule (equal deadlines → earlier-released job wins, which is required to reproduce the provided EDF trace). All judgment calls are documented in comments.

sched.cpp
```cpp
// sched.cpp
//
// Simulator for single-core real-time schedulers: Rate-Monotonic (RM) and
// Earliest-Deadline-First (EDF).
//
//   usage: ./sched -i <input file> -e <rm|edf> -o <output file>
//   (flags may appear in any order; -e is matched case-insensitively)
//
// ---------------------------------------------------------------------------
// ASSUMPTIONS / JUDGMENT CALLS (chosen where the spec leaves room):
//
//  1. Verdict (SCHEDULABLE / NOT SCHEDULABLE):
//       RM  : always response-time analysis R_i = c_i + sum_{hp(i)} ceil(R_i/p_j)*c_j
//             (spec: "Always check the response-time analysis bound for RM").
//             UB = n*(2^(1/n)-1) is computed and printed, but it is only a
//             sufficient test, so it does not drive the verdict.
//       EDF : U <= 1 when all deadlines are implicit (d_i = p_i); otherwise
//             U <= 1 AND processor-demand analysis at every absolute deadline
//             up to the synchronous busy period.
//       Additionally, per the spec hint, the schedule is simulated through
//       max(phi_i) + 2*H (+1 slot), and a miss-free run over that horizon also
//       yields SCHEDULABLE (covers non-zero-phase cases where the tests above
//       are only sufficient, not exact).
//
//  2. RM priority: shorter period = higher priority (also when d_i < p_i);
//     equal periods -> the task listed first in the input file wins.
//
//  3. EDF ties on absolute deadline -> the EARLIER-RELEASED job wins, then the
//     task listed first in the input file. This is required to reproduce the
//     provided reference EDF trace (at t=4, T3@dl8 runs before T1@dl8, and at
//     t=18 T3 runs before T2, both with equal deadlines).
//
//  4. A job that misses its deadline is NOT dropped; it keeps executing until
//     complete (matches reference trace taskset.2: T3 runs in its miss slot).
//
//  5. DEADLINE_MISS(...) markers on one line are ordered by task name using
//     plain lexicographic (string) order, per the spec wording.
//
//  6. Output line layout mirrors the reference files byte-for-byte as far as
//     visible: each slot prints "<t> <task> " (trailing space; idle slot leaves
//     the task field blank), each miss is appended as " DEADLINE_MISS(<name>)",
//     and a trailing space follows the last miss. This reproduces e.g.
//     "7 T3  DEADLINE_MISS(T3) " exactly, including the double space.
// ---------------------------------------------------------------------------

#include <bits/stdc++.h>
using namespace std;

struct Task {
    string    name;
    long long phi = 0;      // phase
    long long p   = 0;      // period
    long long c   = 0;      // worst-case execution time
    long long d   = 0;      // deadline
    int       index  = 0;   // position in the input file (final tie-breaker)
    int       rmRank = 0;   // RM priority rank, 0 = highest
};

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

static long long gcdll(long long a, long long b) { return b ? gcdll(b, a % b) : llabs(a); }
static long long lcmll(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return a / gcdll(a, b) * b;
}

int main(int argc, char** argv) {
    // ---------------- command line (order of flags is not guaranteed) -------
    string inFile, outFile, algo;
    for (int i = 1; i < argc; i++) {
        string a = argv[i];
        if      (a == "-i" && i + 1 < argc) inFile  = argv[++i];
        else if (a == "-o" && i + 1 < argc) outFile = argv[++i];
        else if (a == "-e" && i + 1 < argc) algo    = argv[++i];
    }
    string algoL = algo;
    transform(algoL.begin(), algoL.end(), algoL.begin(), ::tolower);
    if (inFile.empty() || outFile.empty() || (algoL != "rm" && algoL != "edf")) {
        fprintf(stderr, "usage: sched -i <input> -e <rm|edf> -o <output>\n");
        return 1;
    }
    const bool useEDF = (algoL == "edf");

    // ---------------- parse task set ----------------------------------------
    vector<Task> T;
    {
        ifstream in(inFile);
        if (!in) { fprintf(stderr, "cannot open input file %s\n", inFile.c_str()); return 1; }
        string line; int idx = 0;
        while (getline(in, line)) {
            line = trim(line);
            if (line.empty()) continue;
            vector<string> f; string tok; stringstream ss(line);
            while (getline(ss, tok, ',')) f.push_back(trim(tok));
            if (f.size() < 5) continue;                 // ignore malformed lines
            Task t;
            t.name = f[0]; t.phi = stoll(f[1]); t.p = stoll(f[2]);
            t.c = stoll(f[3]); t.d = stoll(f[4]); t.index = idx++;
            if (t.p <= 0) t.p = 1;                       // defensive
            T.push_back(t);
        }
    }
    const int n = (int)T.size();

    // ---------------- hyperperiod / utilization / RM ranks ------------------
    long long H = (n == 0 ? 0 : 1);
    for (auto& t : T) H = lcmll(H, t.p);

    double U = 0.0;
    for (auto& t : T) U += (double)t.c / (double)t.p;
    const double UB = (n > 0) ? n * (pow(2.0, 1.0 / n) - 1.0) : 0.0;

    {
        vector<int> ord(n);
        iota(ord.begin(), ord.end(), 0);
        sort(ord.begin(), ord.end(), [&](int a, int b) {
            if (T[a].p != T[b].p) return T[a].p < T[b].p;   // shorter period = higher prio
            return T[a].index < T[b].index;                 // tie -> input order
        });
        for (int r = 0; r < n; r++) T[ord[r]].rmRank = r;
    }

    // ---------------- RM schedulability: response-time analysis -------------
    auto rtaOk = [&](const Task& ti) {
        long long R = ti.c;
        for (;;) {
            long long Rn = ti.c;
            for (auto& tj : T)
                if (tj.rmRank < ti.rmRank)
                    Rn += ((R + tj.p - 1) / tj.p) * tj.c;
            if (Rn == R) return R <= ti.d;                 // converged
            R = Rn;
            if (R > ti.d) return false;                    // already over deadline
        }
    };
    bool rmPass = true;
    for (auto& t : T) if (!rtaOk(t)) { rmPass = false; break; }

    // ---------------- EDF schedulability ------------------------------------
    bool edfPass;
    {
        bool implicit = all_of(T.begin(), T.end(),
                               [](const Task& t) { return t.d == t.p; });
        if (implicit) {
            edfPass = (U <= 1.0 + 1e-12);
        } else {
            edfPass = (U <= 1.0 + 1e-12);
            if (edfPass && n > 0) {
                // processor-demand analysis: check every absolute deadline up to
                // the synchronous (all phases zero) busy period.
                long long L = 0;
                for (auto& t : T) L += t.c;
                for (;;) {
                    long long Ln = 0;
                    for (auto& t : T) Ln += ((L + t.p - 1) / t.p) * t.c;
                    if (Ln == L || Ln > (1LL << 50)) { L = Ln; break; }
                    L = Ln;
                }
                set<long long> dls;
                for (auto& t : T)
                    for (long long k = 0;; k++) {
                        long long x = k * t.p + t.d;
                        if (x > L) break;
                        dls.insert(x);
                    }
                for (long long x : dls) {
                    long long demand = 0;
                    for (auto& t : T)
                        if (x >= t.d)
                            demand += ((x - t.d) / t.p + 1) * t.c;
                    if (demand > x) { edfPass = false; break; }
                }
            }
        }
    }

    // ---------------- simulation --------------------------------------------
    // Simulate at least max(phi) + 2H so the verdict is sound with non-zero
    // phases; only the first hyperperiod is printed.
    long long maxPhi = 0;
    for (auto& t : T) maxPhi = max(maxPhi, t.phi);
    const long long simEnd = (n == 0) ? 0 : (maxPhi + 2 * H + 1);

    struct Job { long long release, deadline, remaining; int task; };
    vector<Job> jobs;
    vector<long long> nextRel(n);
    for (int i = 0; i < n; i++) nextRel[i] = T[i].phi;

    vector<string> slotTask((size_t)H, "");
    vector<vector<string>> slotMiss((size_t)H);
    bool simMiss = false;

    for (long long t = 0; t < simEnd; t++) {
        // (a) releases at time t
        for (int i = 0; i < n; i++)
            if (nextRel[i] == t) {
                jobs.push_back({t, t + T[i].d, T[i].c, i});
                nextRel[i] += T[i].p;
            }
        // (b) deadlines expiring now with unfinished work => miss
        //     (the job is NOT dropped; it keeps running - see reference trace)
        for (auto& j : jobs)
            if (j.remaining > 0 && j.deadline == t) {
                simMiss = true;
                if (t < H) slotMiss[(size_t)t].push_back(T[j.task].name);
            }
        // (c) pick the job to execute during [t, t+1)
        int best = -1;
        for (int k = 0; k < (int)jobs.size(); k++) {
            Job& j = jobs[k];
            if (j.remaining <= 0) continue;
            if (best < 0) { best = k; continue; }
            Job& b = jobs[best];
            bool better;
            if (useEDF) {   // earliest abs deadline; ties: earlier release, then input order
                if      (j.deadline != b.deadline) better = j.deadline < b.deadline;
                else if (j.release  != b.release)  better = j.release  < b.release;
                else                               better = T[j.task].index < T[b.task].index;
            } else {        // fixed RM rank; same task/rank: older job first
                int rj = T[j.task].rmRank, rb = T[b.task].rmRank;
                if      (rj != rb)               better = rj < rb;
                else if (j.release != b.release) better = j.release < b.release;
                else                             better = T[j.task].index < T[b.task].index;
            }
            if (better) best = k;
        }
        if (best >= 0) {
            jobs[best].remaining--;
            if (t < H) slotTask[(size_t)t] = T[jobs[best].task].name;
        }
    }

    const bool schedulable = (useEDF ? edfPass : rmPass) || !simMiss;

    // ---------------- output -------------------------------------------------
    ofstream out(outFile);
    if (!out) { fprintf(stderr, "cannot open output file %s\n", outFile.c_str()); return 1; }

    out << (useEDF ? "EDF" : "RM") << "\n";
    out << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    out << "U = " << fixed << setprecision(3) << U << "\n";
    if (useEDF) out << "UB = 1.0\n";                                     // literal per spec
    else        out << "UB = " << fixed << setprecision(3) << UB << "\n";
    out << "HYPERPERIOD = " << H << " \n";
    out << "\n";
    for (long long t = 0; t < H; t++) {
        out << t << " " << slotTask[(size_t)t] << " ";     // task field may be blank (idle)
        auto misses = slotMiss[(size_t)t];
        sort(misses.begin(), misses.end());                // ordered by task name
        for (auto& m : misses) out << " DEADLINE_MISS(" << m << ")";
        if (!misses.empty()) out << " ";
        out << "\n";
    }
    return 0;
}
```

Makefile
```makefile
CXX      ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: all clean
```

Notes:

- **Verified against the provided samples**: taskset.1 under RM reproduces the reference trace byte-for-byte (`U = 0.833`, `UB = 0.780`, `HYPERPERIOD = 24`, identical schedule); taskset.1 under EDF matches the reference EDF trace, which pins down the tie-break rule (equal deadlines → earlier-released job wins, e.g. `T3` before `T1` at t=4). taskset.2 under RM yields `NOT SCHEDULABLE`, `U = 0.936`, `HYPERPERIOD = 140`, and `7 T3  DEADLINE_MISS(T3) ` exactly as specified.
- The verdict is decided by the appropriate analysis (RTA for RM; utilization/processor-demand for EDF), with a miss-free simulation through `max(φ) + 2H` as the decider for non-zero-phase cases, as the spec prescribes.
- Build and run: `make`, then `./sched -i taskset.1.txt -e rm -o output.txt`.
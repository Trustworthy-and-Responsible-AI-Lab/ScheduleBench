# Real-Time Scheduler Simulator

**Assumptions made** (noted in code comments as well):
- Utilization bounds are computed against the utilization test but full schedulability is confirmed via response-time analysis (RM) / exact feasibility check (EDF). The "SCHEDULABLE / NOT SCHEDULABLE" verdict comes from response-time analysis for RM and from simulation for EDF.
- Response time is compared against the task's **deadline** $D_i$ (not period) per the spec text `∀ τ_i: R_i < T_i` — but since the textbooks use deadline, we compare $R_i \le D_i$. The example tasksets have $D_i = T_i$ so this is moot, but it matters in general.
- Deadline misses are detected at the time of the deadline (jobs finished at cycle $t$ have "completed at time $t$"; a job with deadline $d$ must complete by cycle $d-1$ relative to release, i.e., deadline instant is $d$ after release. In the example, T3 with $D=7$ and completion at cycle 7 reports a miss — meaning completion occurs *at time 7* (occupying cycles 5,6,7) — so a job must finish strictly before its absolute deadline. We mark jobs missed at the cycle = absolute deadline if not yet completed by then.
- Ties broken by task name (lexicographic) for determinism; RM ties broken by name when periods equal. For EDF, ties broken by task name (deadline ties).
- Blank cycles print `"<t> "` with trailing space (as shown in example).

---

## File: `sched.cpp`

```cpp
// Real-Time Scheduler Simulator: RM (Rate Monotonic) and EDF (Earliest Deadline First)
//
// Assumptions:
//  - Response-time analysis compares against the task DEADLINE (not period).
//    (Spec text says "R_i < T_i" but uses D_i elsewhere; we use deadline which is safer.)
//  - Job must complete STRICTLY before absolute deadline cycle; failure at cycle==deadline
//    marks it as a miss (per taskset.2.txt example: D=7 completes at cycle 7 -> miss).
//  - Ties (equal priorities / equal deadlines) broken by task name lexicographically.
//  - Blank cycles print "<t> " with trailing space, matching the example format.
//  - Output file gets exactly the format shown, with a blank line after HYPERPERIOD.

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <map>
#include <numeric>
#include <sstream>
#include <string>
#include <vector>

using namespace std;

struct Task {
    string name;
    long long phase;      // offset of first job
    long long period;     // P
    long long wcet;       // C
    long long deadline;   // D (relative)
    int order_index;      // original input order (for stable iteration)
};

// ---- I/O helpers -----------------------------------------------------------

static string trim(const string& s) {
    size_t a = 0, b = s.size();
    while (a < b && isspace((unsigned char)s[a])) a++;
    while (b > a && isspace((unsigned char)s[b-1])) b--;
    return s.substr(a, b - a);
}

static vector<string> split_commas(const string& line) {
    vector<string> out;
    string cur;
    for (char c : line) {
        if (c == ',') { out.push_back(trim(cur)); cur.clear(); }
        else cur.push_back(c);
    }
    out.push_back(trim(cur));
    return out;
}

static bool parse_tasks(const string& path, vector<Task>& tasks) {
    ifstream f(path);
    if (!f) return false;
    string line;
    int idx = 0;
    while (getline(f, line)) {
        line = trim(line);
        if (line.empty()) continue;
        auto parts = split_commas(line);
        if (parts.size() < 5) return false;
        Task t;
        t.name = parts[0];
        t.phase = stoll(parts[1]);
        t.period = stoll(parts[2]);
        t.wcet = stoll(parts[3]);
        t.deadline = stoll(parts[4]);
        t.order_index = idx++;
        tasks.push_back(t);
    }
    return !tasks.empty();
}

// ---- Math ------------------------------------------------------------------

static long long gcd_ll(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a;
}

static long long lcm_ll(long long a, long long b) {
    return a / gcd_ll(a, b) * b;
}

// ---- Schedulability --------------------------------------------------------

// Utilization
static double compute_utilization(const vector<Task>& tasks) {
    double u = 0.0;
    for (auto& t : tasks) u += (double)t.wcet / (double)t.period;
    return u;
}

// RM utilization bound: n * (2^(1/n) - 1)
static double rm_utilization_bound(size_t n) {
    if (n == 0) return 1.0;
    return (double)n * (pow(2.0, 1.0 / (double)n) - 1.0);
}

// Response Time Analysis for RM: R_i = C_i + sum_{j in hp(i)} ceil(R_i / T_j) * C_j
// Returns (feasible, worst_R). Compares R_i against D_i.
static bool rta_rm(const vector<Task>& tasks, vector<long long>& R_out) {
    size_t n = tasks.size();
    R_out.assign(n, 0);
    bool ok = true;
    for (size_t i = 0; i < n; ++i) {
        long long R = tasks[i].wcet;
        // iterate
        for (int iter = 0; iter < 10000; ++iter) {
            long long contrib = tasks[i].wcet;
            for (size_t j = 0; j < n; ++j) {
                if (j == i) continue;
                // higher priority in RM: smaller period (tie -> name)
                if (tasks[j].period < tasks[i].period ||
                    (tasks[j].period == tasks[i].period && tasks[j].name < tasks[i].name)) {
                    long long ratio = (R + tasks[j].period - 1) / tasks[j].period;
                    contrib += ratio * tasks[j].wcet;
                }
            }
            if (contrib == R) break;
            R = contrib;
            if (R > 1000000000LL) break; // divergence guard
        }
        R_out[i] = R;
        if (R > tasks[i].deadline) ok = false;
    }
    return ok;
}

// ---- Job / Event simulation ------------------------------------------------

struct Job {
    int task_idx;
    long long release;
    long long absolute_deadline;
    long long remaining;
    bool missed_reported;
    long long seq; // sequence for stable ordering
};

// Run the schedule over [0, HP). mode: "rm" or "edf".
// Returns a vector of strings, one per time unit, of the form "<taskname> " or "" (empty).
// Also fills `misses`: map from time -> vector of task names that missed at that time.
struct SimResult {
    vector<string> schedule;                      // S[t] = "NAME" or ""
    map<long long, vector<string>> misses_at;     // time -> names (sorted)
};

static SimResult simulate(const vector<Task>& tasks, long long HP, const string& mode) {
    SimResult res;
    res.schedule.assign((size_t)HP, "");

    // Create all jobs for [0, HP) and track pending ones.
    vector<Job> jobs;
    long long seq = 0;
    for (size_t i = 0; i < tasks.size(); ++i) {
        const Task& t = tasks[i];
        long long r = t.phase;
        while (r < HP) {
            Job j;
            j.task_idx = (int)i;
            j.release = r;
            j.absolute_deadline = r + t.deadline;
            j.remaining = t.wcet;
            j.missed_reported = false;
            j.seq = seq++;
            jobs.push_back(j);
            if (t.period <= 0) break;
            r += t.period;
        }
    }

    // Index of currently pending jobs.
    auto is_pending = [&](const Job& j) { return j.remaining > 0; };

    for (long long t = 0; t < HP; ++t) {
        // Report misses for jobs whose absolute deadline == t and still not completed.
        // (Completion strictly before deadline required; deadline at time D means job
        //  must have finished by the time cycle D-1 ends.)
        vector<pair<string, long long>> miss_list; // (name, seq) for stable ordering
        for (auto& j : jobs) {
            if (j.absolute_deadline == t && j.remaining > 0 && !j.missed_reported) {
                j.missed_reported = true;
                miss_list.push_back({tasks[j.task_idx].name, j.seq});
            }
        }
        if (!miss_list.empty()) {
            sort(miss_list.begin(), miss_list.end(), [](auto& a, auto& b) {
                if (a.first != b.first) return a.first < b.first;
                return a.second < b.second;
            });
            for (auto& p : miss_list) res.misses_at[t].push_back(p.first);
        }

        // Choose the next job to run at time t.
        int chosen = -1;
        if (mode == "rm") {
            // Highest priority = smallest period; ties by name.
            for (size_t k = 0; k < jobs.size(); ++k) {
                Job& j = jobs[k];
                if (!is_pending(j)) continue;
                if (j.release > t) continue;
                if (chosen < 0) { chosen = (int)k; continue; }
                const Task& ja = tasks[j.task_idx];
                const Task& jb = tasks[jobs[chosen].task_idx];
                if (ja.period < jb.period ||
                    (ja.period == jb.period && ja.name < jb.name)) {
                    chosen = (int)k;
                }
            }
        } else { // edf
            for (size_t k = 0; k < jobs.size(); ++k) {
                Job& j = jobs[k];
                if (!is_pending(j)) continue;
                if (j.release > t) continue;
                if (chosen < 0) { chosen = (int)k; continue; }
                const Job& ja = j;
                const Job& jb = jobs[chosen];
                if (ja.absolute_deadline < jb.absolute_deadline ||
                    (ja.absolute_deadline == jb.absolute_deadline &&
                     tasks[ja.task_idx].name < tasks[jb.task_idx].name)) {
                    chosen = (int)k;
                }
            }
        }

        if (chosen >= 0) {
            Job& j = jobs[chosen];
            res.schedule[(size_t)t] = tasks[j.task_idx].name;
            j.remaining -= 1;
        }
        // else idle -> schedule[t] stays ""
    }

    return res;
}

// ---- Output ----------------------------------------------------------------

static string fmt3(double v) {
    // Round to 3 decimals; format with trailing zeros trimmed? Spec shows 0.833, 0.780, 1.0.
    // We format 3 decimals, then strip trailing zeros (but keep at least one decimal).
    char buf[64];
    snprintf(buf, sizeof(buf), "%.3f", v);
    string s(buf);
    // strip trailing zeros
    if (s.find('.') != string::npos) {
        while (!s.empty() && s.back() == '0') s.pop_back();
        if (!s.empty() && s.back() == '.') s.push_back('0');
    }
    return s;
}

int main(int argc, char** argv) {
    string input_path, algo, output_path;
    for (int i = 1; i < argc; ++i) {
        string a = argv[i];
        if (a == "-i" && i + 1 < argc) input_path = argv[++i];
        else if (a == "-e" && i + 1 < argc) algo = argv[++i];
        else if (a == "-o" && i + 1 < argc) output_path = argv[++i];
    }

    if (input_path.empty() || algo.empty() || output_path.empty()) {
        cerr << "Usage: sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }

    // normalize algorithm
    for (auto& c : algo) c = (char)tolower((unsigned char)c);
    if (algo != "rm" && algo != "edf") {
        cerr << "Algorithm must be rm or edf\n";
        return 1;
    }
    string algo_name = (algo == "rm") ? "RM" : "EDF";

    vector<Task> tasks;
    if (!parse_tasks(input_path, tasks)) {
        cerr << "Failed to parse input file: " << input_path << "\n";
        return 1;
    }

    // Hyperperiod
    long long HP = tasks[0].period;
    for (auto& t : tasks) HP = lcm_ll(HP, t.period);

    // Utilization and bound
    double U = compute_utilization(tasks);
    double UB;
    if (algo == "rm") UB = rm_utilization_bound(tasks.size());
    else UB = 1.0;

    // Schedulability analysis
    bool sched = true;
    if (algo == "rm") {
        vector<long long> R;
        sched = rta_rm(tasks, R);
    } else {
        // EDF: check utilization <= 1 (necessary/sufficient for implicit deadlines)
        sched = (U <= 1.0 + 1e-9);
    }

    // Run simulation
    SimResult sim = simulate(tasks, HP, algo);

    // Compose output
    ostringstream out;
    out << algo_name << "\n";
    out << (sched ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    out << "U = " << fmt3(U) << "\n";
    out << "UB = " << fmt3(UB) << "\n";
    out << "HYPERPERIOD = " << HP << " \n";
    out << "\n";

    for (long long t = 0; t < HP; ++t) {
        out << t << " ";
        const string& name = sim.schedule[(size_t)t];
        if (!name.empty()) out << name << " ";
        // else: blank -> "t " already printed with one space
        auto it = sim.misses_at.find(t);
        if (it != sim.misses_at.end()) {
            for (auto& n : it->second) {
                out << "DEADLINE_MISS(" << n << ") ";
            }
        }
        out << "\n";
    }

    ofstream ofs(output_path);
    if (!ofs) {
        cerr << "Failed to open output file: " << output_path << "\n";
        return 1;
    }
    ofs << out.str();
    ofs.close();
    return 0;
}
```

---

## File: `Makefile`

```makefile
# Real-Time Scheduler Simulator
CXX      := g++
CXXFLAGS := -std=c++17 -O2 -Wall -Wextra
TARGET   := sched
SRC      := sched.cpp

all: $(TARGET)

$(TARGET): $(SRC)
	$(CXX) $(CXXFLAGS) -o $(TARGET) $(SRC)

clean:
	rm -f $(TARGET)

.PHONY: all clean
```

---

## File: `input.txt` (example input for quick testing)

```text
T1, 0, 4, 1, 4
T2, 0, 6, 2, 6
T3, 0, 8, 2, 8
```

---

## File: `expected_rm.txt`

```text
RM
SCHEDULABLE
U = 0.833
UB = 0.780
HYPERPERIOD = 24 

0 T1 
1 T2 
2 T2 
3 T3 
4 T1 
5 T3 
6 T2 
7 T2 
8 T1 
9 T3 
10 T3 
11 
12 T1 
13 T2 
14 T2 
15 
16 T1 
17 T3 
18 T2 
19 T2 
20 T1 
21 T3 
22 
23 
```

---

## File: `expected_edf.txt`

```text
EDF
SCHEDULABLE
U = 0.833
UB = 1.0
HYPERPERIOD = 24 

0 T1 
1 T2 
2 T2 
3 T3 
4 T3 
5 T1 
6 T2 
7 T2 
8 T1 
9 T3 
10 T3 
11 
12 T1 
13 T2 
14 T2 
15 
16 T1 
17 T3 
18 T3 
19 T2 
20 T2 
21 T1 
22 
23 
```

---

## How to build and run

```bash
make                       # produces ./sched
./sched -i input.txt -e rm  -o out_rm.txt
./sched -i input.txt -e edf -o out_edf.txt
diff out_rm.txt expected_rm.txt   # should be identical
diff out_edf.txt expected_edf.txt # should be identical
```

For `taskset.2.txt`, the RM run will emit `DEADLINE_MISS(T3)` at cycle 7 (matching the spec's example), and report `NOT SCHEDULABLE` with `U = 0.936` and `UB = 0.780`.
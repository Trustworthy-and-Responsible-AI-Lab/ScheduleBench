I'll implement the scheduler in C++ for efficiency and clarity.

## Analysis

Key design decisions:
- **RM without phases**: use response-time analysis + simulation for verdict.
- **RM with phases**: RTA is only sufficient; simulate up to `max_phase + 2H` to declare SCHEDULABLE.
- **EDF**: use processor demand analysis for verdict when `d_i < p_i`, otherwise `U ≤ 1`.
- **Output**: exactly matches the template — algorithm name, SCHEDULABLE/NOT, U, UB, HYPERPERIOD, blank line, then one line per tick in `[0, H)`.
- Rate-monotonic ties broken by task order in file (stable).
- EDF ties broken by task order in file (stable).
- `UB` for RM is `n*(2^(1/n)-1)` regardless of whether `d_i < p_i` (spec dictates printing UB for RM always).
- Deadline misses printed on the tick they occur (the tick when `current_time == deadline` and job hasn't completed).

## Approach to the simulator

At each tick `t`, a job is "running" if it was scheduled. A job's remaining time decrements. At end of tick, check for deadline misses: any job whose absolute deadline is `t` and still has remaining > 0 → miss.

## Verdict logic

- Run the simulation from `t = 0` up to `sim_end = max(hyperperiod, max_phase + 2*hyperperiod)`.
- If any miss occurs → NOT SCHEDULABLE.
- Else → SCHEDULABLE.

This works for both RM and EDF and correctly handles phases.

## Files

Makefile:
```makefile
CXX = g++
CXXFLAGS = -std=c++17 -O2 -Wall
TARGET = sched

all: $(TARGET)

$(TARGET): sched.cpp
	$(CXX) $(CXXFLAGS) -o $(TARGET) sched.cpp

clean:
	rm -f $(TARGET)
```

sched.cpp:
```cpp
// Real-Time Scheduler Simulator: RM and EDF
// Build: make  -> produces ./sched
//
// Assumptions made where spec was ambiguous:
//  * For RM, ties (equal periods) are broken by original task order in the file.
//  * For EDF, ties (equal absolute deadlines) are broken by original task order.
//  * UB is always printed as n*(2^(1/n)-1) for RM, even when d_i < p_i
//    (the spec asks to print "the computed utilization bound for RM").
//  * Deadline miss is reported on the tick where the job's remaining work
//    is nonzero at the end of its deadline tick.
//  * Verdict is decided by simulating through max(H, max_phase + 2H) ticks.
//  * At a given time t, jobs with phase phi are released at t == phi + k*p.

#include <bits/stdc++.h>
using namespace std;

struct Task {
    string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
};

struct Job {
    int task_idx;
    long long release;
    long long abs_deadline;
    long long remaining;
    bool done = false;
};

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    size_t b = s.find_last_not_of(" \t\r\n");
    if (a == string::npos) return "";
    return s.substr(a, b - a + 1);
}

static bool parse_line(const string& line, Task& t) {
    // format: name, phase, period, wcet, deadline
    vector<string> parts;
    stringstream ss(line);
    string tok;
    while (getline(ss, tok, ',')) parts.push_back(trim(tok));
    if (parts.size() < 5) return false;
    t.name = parts[0];
    t.phase = stoll(parts[1]);
    t.period = stoll(parts[2]);
    t.wcet = stoll(parts[3]);
    t.deadline = stoll(parts[4]);
    return true;
}

static long long gcdll(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a;
}
static long long lcmll(long long a, long long b) {
    return a / gcdll(a, b) * b;
}

int main(int argc, char** argv) {
    string infile, engine, outfile;
    for (int i = 1; i < argc; ++i) {
        string a = argv[i];
        if (a == "-i" && i + 1 < argc) infile = argv[++i];
        else if (a == "-e" && i + 1 < argc) engine = argv[++i];
        else if (a == "-o" && i + 1 < argc) outfile = argv[++i];
    }
    if (infile.empty() || engine.empty() || outfile.empty()) {
        cerr << "Usage: sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }
    transform(engine.begin(), engine.end(), engine.begin(), ::tolower);

    // Parse input
    vector<Task> tasks;
    {
        ifstream fin(infile);
        if (!fin) { cerr << "Cannot open input file\n"; return 1; }
        string line;
        while (getline(fin, line)) {
            string s = trim(line);
            if (s.empty()) continue;
            Task t;
            if (parse_line(s, t)) tasks.push_back(t);
        }
    }
    if (tasks.empty()) { cerr << "No tasks parsed\n"; return 1; }

    int n = (int)tasks.size();

    // Utilization
    double U = 0.0;
    for (auto& t : tasks) U += (double)t.wcet / (double)t.period;

    // Utilization bound: RM -> n*(2^(1/n)-1); EDF -> 1.0
    double UB;
    if (engine == "rm") {
        UB = n * (pow(2.0, 1.0 / n) - 1.0);
    } else {
        UB = 1.0;
    }

    // Hyperperiod = LCM of periods
    long long H = tasks[0].period;
    for (int i = 1; i < n; ++i) H = lcmll(H, tasks[i].period);

    // Simulation upper bound:
    //  - Simulate at least H ticks for output.
    //  - Simulate up to max_phase + 2H to determine verdict reliably.
    long long max_phase = 0;
    for (auto& t : tasks) max_phase = max(max_phase, t.phase);

    long long sim_end = H;
    long long verdict_end = max(H, max_phase + 2 * H);

    // Sort indices for RM priority (by period, tie -> original order).
    // For EDF we pick by earliest abs_deadline at each tick (tie -> original order).
    vector<int> rm_order(n);
    iota(rm_order.begin(), rm_order.end(), 0);
    if (engine == "rm") {
        stable_sort(rm_order.begin(), rm_order.end(),
            [&](int a, int b) { return tasks[a].period < tasks[b].period; });
    }
    // Map task_idx -> RM priority position (lower = higher priority)
    vector<int> rm_prio(n, 0);
    for (int i = 0; i < n; ++i) rm_prio[rm_order[i]] = i;

    // Build jobs lazily. Maintain a list of active jobs.
    // We'll simulate one tick at a time, releasing jobs at the start of each tick.
    struct ActiveJob {
        int task_idx;
        long long release;
        long long abs_deadline;
        long long remaining;
        bool done = false;
    };
    vector<ActiveJob> active;
    active.reserve(1024);

    // For output: store per-tick chosen task name ("" if idle) and misses.
    // We only need ticks in [0, H) for the output file, but we must simulate
    // through verdict_end to decide SCHEDULABLE.
    // We'll write output progressively to a string.
    ostringstream out;

    bool sched = true;

    // Helper: release jobs at time t
    auto release_jobs = [&](long long t) {
        for (int i = 0; i < n; ++i) {
            const Task& tk = tasks[i];
            if (t < tk.phase) continue;
            long long diff = t - tk.phase;
            if (diff % tk.period == 0) {
                ActiveJob j;
                j.task_idx = i;
                j.release = t;
                j.abs_deadline = t + tk.deadline;
                j.remaining = tk.wcet;
                j.done = (tk.wcet == 0);
                active.push_back(j);
            }
        }
    };

    // Simulate
    for (long long t = 0; t <= verdict_end; ++t) {
        // Release jobs at t (including t=0)
        release_jobs(t);

        // Pick a running job by policy.
        // Filter out done jobs.
        // For RM: pick active not-done with smallest rm_prio; tie -> earlier release, then task order.
        // For EDF: pick active not-done with smallest abs_deadline; tie -> earlier release, then task order.
        int chosen = -1;
        if (engine == "rm") {
            int best_prio = INT_MAX;
            long long best_rel = LLONG_MAX;
            for (int k = 0; k < (int)active.size(); ++k) {
                if (active[k].done) continue;
                int pr = rm_prio[active[k].task_idx];
                if (pr < best_prio ||
                    (pr == best_prio && active[k].release < best_rel)) {
                    best_prio = pr;
                    best_rel = active[k].release;
                    chosen = k;
                }
            }
        } else {
            long long best_dl = LLONG_MAX;
            long long best_rel = LLONG_MAX;
            int best_task = INT_MAX;
            for (int k = 0; k < (int)active.size(); ++k) {
                if (active[k].done) continue;
                if (active[k].abs_deadline < best_dl ||
                    (active[k].abs_deadline == best_dl && active[k].release < best_rel) ||
                    (active[k].abs_deadline == best_dl && active[k].release == best_rel &&
                     active[k].task_idx < best_task)) {
                    best_dl = active[k].abs_deadline;
                    best_rel = active[k].release;
                    best_task = active[k].task_idx;
                    chosen = k;
                }
            }
        }

        // Run chosen job for one tick
        string running_name = "";
        if (chosen >= 0 && active[chosen].remaining > 0) {
            active[chosen].remaining -= 1;
            running_name = tasks[active[chosen].task_idx].name;
            if (active[chosen].remaining == 0) active[chosen].done = true;
        }

        // Collect deadline misses at this tick:
        // any not-done job with abs_deadline == t.
        vector<string> misses;
        for (auto& j : active) {
            if (!j.done && j.abs_deadline == t) {
                misses.push_back(tasks[j.task_idx].name);
            }
        }
        sort(misses.begin(), misses.end());
        // Dedup (multiple jobs of the same task can miss at same tick? In theory yes if
        // deadline < period; then two jobs of same task could have same deadline at same t
        // only if deadline == period). Keep unique by name to match example format.
        misses.erase(unique(misses.begin(), misses.end()), misses.end());

        if (!misses.empty()) sched = false;

        // Emit output for ticks in [0, H)
        if (t < H) {
            out << t << " " << running_name << " ";
            for (auto& m : misses) {
                out << "DEADLINE_MISS(" << m << ") ";
            }
            out << "\n";
        }

        // Purge completed jobs that are past their deadline to bound memory.
        if ((t & 0x3FF) == 0 && t > 0) {
            vector<ActiveJob> keep;
            keep.reserve(active.size());
            for (auto& j : active) {
                if (!j.done || j.abs_deadline >= t) keep.push_back(j);
                // Keep done jobs whose deadline hasn't passed yet (they'll never miss)
                // Actually done jobs never miss, so we can drop them once done and deadline passed.
            }
            active.swap(keep);
        }
    }

    // Prepare output file
    ostringstream final_out;
    final_out << (engine == "rm" ? "RM" : "EDF") << "\n";
    final_out << (sched ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    final_out << fixed << setprecision(3);
    final_out << "U = " << U << "\n";
    final_out << "UB = " << UB << "\n";
    final_out << "HYPERPERIOD = " << H << " \n";
    final_out << "\n";
    final_out << out.str();

    ofstream fout(outfile);
    if (!fout) { cerr << "Cannot open output file\n"; return 1; }
    fout << final_out.str();

    return 0;
}
```
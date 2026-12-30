I'll implement a complete real-time scheduler simulator in C++ that handles both RM and EDF algorithms.

## Makefile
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

## sched.cpp
```cpp
// Real-Time Scheduler Simulator: RM and EDF
// Assumptions:
//  - Tasks are periodic, no self-suspension, preemptive single-core scheduling.
//  - Response-time analysis uses T_j (= period) as the bound for hp task hits.
//  - Schedulability: RM uses "either UB test passes OR RTA passes" (spec says
//    "Always check the response-time analysis bound for RM"); we therefore
//    declare SCHEDULABLE if RTA passes (RTA is exact for RM). We still print UB.
//  - Equal priorities (RM) / equal deadlines (EDF) resolved by lower task index
//    (i.e., order they appear in the input file).
//  - Deadline of a job in the simulation is release_time + d_i (spec uses D
//    parameter explicitly; typically d_i == p_i). A job is checked at its
//    absolute deadline; if its remaining time > 0 at that point, miss.
//  - Hyperperiod = LCM of all periods; simulation runs for [0, H).
//  - Deadline misses are printed on the same cycle line they occur, sorted by
//    task name.
#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <algorithm>
#include <numeric>
#include <cmath>
#include <iomanip>
#include <map>
#include <queue>
#include <climits>

struct Task {
    std::string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
    int index;
};

static long long gcd_ll(long long a, long long b) {
    if (a < 0) a = -a;
    if (b < 0) b = -b;
    while (b) { long long t = b; b = a % b; a = t; }
    return a;
}
static long long lcm_ll(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return a / gcd_ll(a, b) * b;
}

// Trim whitespace
static std::string trim(const std::string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == std::string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

// Parse input file: lines like "T1, 0, 4, 1, 4"
static bool parse_input(const std::string& fname, std::vector<Task>& tasks) {
    std::ifstream in(fname);
    if (!in.is_open()) {
        std::cerr << "Error: cannot open input file " << fname << "\n";
        return false;
    }
    std::string line;
    int idx = 0;
    while (std::getline(in, line)) {
        line = trim(line);
        if (line.empty()) continue;
        std::stringstream ss(line);
        std::string tok;
        std::vector<std::string> parts;
        while (std::getline(ss, tok, ',')) parts.push_back(trim(tok));
        if (parts.size() < 5) {
            std::cerr << "Error: malformed line: " << line << "\n";
            return false;
        }
        Task t;
        t.name = parts[0];
        try {
            t.phase   = std::stoll(parts[1]);
            t.period  = std::stoll(parts[2]);
            t.wcet    = std::stoll(parts[3]);
            t.deadline= std::stoll(parts[4]);
        } catch (...) {
            std::cerr << "Error: could not parse numbers in line: " << line << "\n";
            return false;
        }
        t.index = idx++;
        tasks.push_back(t);
    }
    return true;
}

// RM response-time analysis.
// R_i = C_i + sum_{j in hp(i)} ceil(R_i / T_j) * C_j
// Iterate to fixpoint; report schedulable if R_i <= D_i for all i.
static bool rm_response_time_analysis(const std::vector<Task>& tasks) {
    int n = tasks.size();
    for (int i = 0; i < n; i++) {
        long long R = tasks[i].wcet;
        long long prev = -1;
        bool diverged = false;
        // Iterate until convergence or divergence
        while (R != prev) {
            prev = R;
            long long sum = tasks[i].wcet;
            for (int j = 0; j < n; j++) {
                if (j == i) continue;
                // hp(i): higher priority in RM = smaller period. Ties -> lower index.
                bool hp;
                if (tasks[j].period < tasks[i].period) hp = true;
                else if (tasks[j].period > tasks[i].period) hp = false;
                else hp = (tasks[j].index < tasks[i].index);
                if (!hp) continue;
                long long ceil_div = (R + tasks[j].period - 1) / tasks[j].period;
                sum += ceil_div * tasks[j].wcet;
            }
            R = sum;
            if (R > 100000000LL) { diverged = true; break; } // safety cap
        }
        if (diverged) return false;
        if (R > tasks[i].deadline) return false;
    }
    return true;
}

// Ready job for the scheduler
struct Job {
    int task_idx;
    long long release;
    long long abs_deadline;
    long long remaining;
};

// Simulate scheduling over [0, hyperperiod).
// algorithm: "rm" or "edf"
// Output: for each time unit: chosen task name (or "" for idle) and list of tasks
//         whose jobs miss deadline at that time.
struct SimResult {
    std::vector<std::string> timeline;                 // size = H
    std::vector<std::vector<std::string>> misses;      // size = H
};

static SimResult simulate(const std::vector<Task>& tasks, long long H,
                          const std::string& algo) {
    SimResult res;
    res.timeline.assign((size_t)H, "");
    res.misses.assign((size_t)H, {});

    // Generate all jobs in [0, H), using phase as release offset.
    // Job k of task i is released at phase_i + k*period_i.
    std::vector<Job> pending;
    for (int i = 0; i < (int)tasks.size(); i++) {
        const Task& t = tasks[i];
        if (t.period <= 0) continue;
        long long rel = t.phase;
        // Phase could be negative? Ignore that case; assume non-negative.
        while (rel < 0) rel += t.period;
        for (long long r = rel; r < H; r += t.period) {
            Job j;
            j.task_idx = i;
            j.release = r;
            j.abs_deadline = r + t.deadline;
            j.remaining = t.wcet;
            pending.push_back(j);
        }
    }

    std::vector<Job*> active; // jobs with release <= t < abs_deadline and remaining>0

    // We need stable ordering, so keep pointers with release times.
    // At each time step t in [0, H):
    //   1) add newly released jobs.
    //   2) remove finished.
    //   3) pick highest priority.
    //   4) execute 1 unit.
    //   5) after execution, check any job whose deadline == t (end of slot t).
    //      Actually check at end of each slot for jobs with abs_deadline <= t (<= )
    //      Deadline D means must complete by time D. With timeline indexed 0..H-1 and
    //      each slot representing [t, t+1), a job with abs_deadline = D must be
    //      completed at end of slot D-1. If it still has remaining > 0 at start of
    //      slot D (i.e., after slot D-1), miss is reported in cycle D.
    //      The example: T3 has D=7 and finishes "after 7 cycles". Miss reported at
    //      cycle 7. So we report at cycle = abs_deadline if not completed by then.

    // Sort pending by release for streaming, but easiest: sort once.
    std::sort(pending.begin(), pending.end(),
              [](const Job& a, const Job& b){ return a.release < b.release; });
    size_t next_pending = 0;

    // We'll keep an active list of indices into a stable container to avoid
    // dangling pointers when vector reallocates. Use deque or list.
    std::vector<Job> all_jobs;
    all_jobs.reserve(pending.size());
    for (auto& j : pending) all_jobs.push_back(j);
    // sort indices by release
    std::vector<int> order(all_jobs.size());
    std::iota(order.begin(), order.end(), 0);
    std::sort(order.begin(), order.end(), [&](int a, int b){
        return all_jobs[a].release < all_jobs[b].release;
    });

    // active set: indices into all_jobs
    std::vector<int> active_idx;
    size_t ord_pos = 0;

    for (long long t = 0; t < H; t++) {
        // release jobs whose release == t
        while (ord_pos < order.size() &&
               all_jobs[order[ord_pos]].release == t) {
            active_idx.push_back(order[ord_pos]);
            ord_pos++;
        }

        // remove completed prev cycle
        active_idx.erase(std::remove_if(active_idx.begin(), active_idx.end(),
            [&](int id){ return all_jobs[id].remaining <= 0; }),
            active_idx.end());

        // pick next to run
        int chosen = -1;
        if (!active_idx.empty()) {
            if (algo == "rm") {
                // highest priority = smallest period; tie -> smaller task index
                chosen = active_idx[0];
                for (int id : active_idx) {
                    const Task& tj = tasks[all_jobs[id].task_idx];
                    const Task& tc = tasks[all_jobs[chosen].task_idx];
                    if (tj.period < tc.period ||
                        (tj.period == tc.period && tj.index < tc.index)) {
                        chosen = id;
                    }
                }
            } else { // edf
                // earliest absolute deadline; tie -> smaller task index
                chosen = active_idx[0];
                for (int id : active_idx) {
                    const Job& jj = all_jobs[id];
                    const Job& jc = all_jobs[chosen];
                    if (jj.abs_deadline < jc.abs_deadline ||
                        (jj.abs_deadline == jc.abs_deadline &&
                         tasks[jj.task_idx].index < tasks[jc.task_idx].index)) {
                        chosen = id;
                    }
                }
            }
        }

        // Execute 1 unit
        if (chosen >= 0) {
            all_jobs[chosen].remaining -= 1;
            res.timeline[(size_t)t] = tasks[all_jobs[chosen].task_idx].name;
        }

        // Check deadline misses: any active job (with remaining > 0) whose
        // abs_deadline == t+1? Let's think:
        //  - With timeline slot t covering [t, t+1), a job with abs_deadline = D
        //    must be done by time D. It is allowed to run in slots 0..D-1.
        //    At the end of slot D-1 (which is "time D"), if remaining>0, miss.
        //    The example reports the miss at cycle D in the printout (line "D T3 DEADLINE_MISS(T3)").
        //    The line for time t=D includes the deadline miss; and T3 also appears
        //    in that line as the running task. In taskset.2 example, cycle 7 shows "7 T3 DEADLINE_MISS(T3)".
        //    So a miss at abs_deadline = D is reported on line t = D, alongside
        //    the task that runs at time D. This means we should check missing at
        //    the *start* of slot t = D (i.e., before executing) for jobs with
        //    abs_deadline == t and remaining > 0.
        // Simpler: check at start of each cycle t: any active job with abs_deadline == t
        //          and remaining > 0 -> miss reported on line t.
        // But we also want to include the miss in the same line where the
        // running task is printed. In the example, at t=7 job T3 still exists in
        // active set and is the running task. So the miss detection should occur
        // *before* removing/selecting? Actually T3 also runs at time 7 in the
        // example, meaning its remaining was still >0 at start of slot 7.
        // This implies the simulator considers a job as "still schedulable" as
        // long as we're at t == abs_deadline - 1 with remaining==1 let it finish
        // in slot [D-1, D). But the example shows T3 missing D=7 while running
        // at t=7. So its remaining must have been >=1 at end of slot 6.
        // Let's just do: at start of slot t, mark miss for any job with
        // abs_deadline == t and remaining > 0 (before running). Then run.
        // That means a job that still needs to run another unit at time t=D
        // misses, and T3 shows up as both running and missing on the same line.
    }

    // Redo simulation with correct semantics using a second pass would be ugly;
    // instead we restructure: we'll do the above loop once more with miss checks.
    // To avoid double work, we combine miss-check at start of cycle.

    // Actually let's just restart with correct logic.
    res.timeline.assign((size_t)H, "");
    for (auto& v : res.misses) v.clear();

    // reset jobs
    for (auto& j : all_jobs) j.remaining = tasks[j.task_idx].wcet;
    active_idx.clear();
    ord_pos = 0;

    for (long long t = 0; t < H; t++) {
        // Release jobs at time t
        while (ord_pos < order.size() && all_jobs[order[ord_pos]].release == t) {
            active_idx.push_back(order[ord_pos]);
            ord_pos++;
        }
        // Remove completed
        active_idx.erase(std::remove_if(active_idx.begin(), active_idx.end(),
            [&](int id){ return all_jobs[id].remaining <= 0; }),
            active_idx.end());

        // Deadline miss check: active jobs with abs_deadline == t and remaining > 0
        std::vector<std::string> miss_names;
        for (int id : active_idx) {
            if (all_jobs[id].abs_deadline == t && all_jobs[id].remaining > 0) {
                miss_names.push_back(tasks[all_jobs[id].task_idx].name);
            }
        }
        std::sort(miss_names.begin(), miss_names.end());
        res.misses[(size_t)t] = miss_names;

        // Pick
        int chosen = -1;
        if (!active_idx.empty()) {
            if (algo == "rm") {
                chosen = active_idx[0];
                for (int id : active_idx) {
                    const Task& tj = tasks[all_jobs[id].task_idx];
                    const Task& tc = tasks[all_jobs[chosen].task_idx];
                    if (tj.period < tc.period ||
                        (tj.period == tc.period && tj.index < tc.index)) chosen = id;
                }
            } else {
                chosen = active_idx[0];
                for (int id : active_idx) {
                    const Job& jj = all_jobs[id];
                    const Job& jc = all_jobs[chosen];
                    if (jj.abs_deadline < jc.abs_deadline ||
                        (jj.abs_deadline == jc.abs_deadline &&
                         tasks[jj.task_idx].index < tasks[jc.task_idx].index)) {
                        chosen = id;
                    }
                }
            }
        }

        if (chosen >= 0) {
            all_jobs[chosen].remaining -= 1;
            res.timeline[(size_t)t] = tasks[all_jobs[chosen].task_idx].name;
        }
    }

    return res;
}

int main(int argc, char** argv) {
    std::string input_file, output_file, algo;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "-i" && i + 1 < argc) input_file = argv[++i];
        else if (a == "-e" && i + 1 < argc) algo = argv[++i];
        else if (a == "-o" && i + 1 < argc) output_file = argv[++i];
    }
    if (input_file.empty() || output_file.empty() || algo.empty()) {
        std::cerr << "Usage: sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }
    std::transform(algo.begin(), algo.end(), algo.begin(), ::tolower);

    std::vector<Task> tasks;
    if (!parse_input(input_file, tasks) || tasks.empty()) {
        std::cerr << "Error: failed to parse input tasks.\n";
        return 1;
    }

    // Compute utilization
    double U = 0.0;
    for (const auto& t : tasks) {
        if (t.period > 0) U += (double)t.wcet / (double)t.period;
    }

    // Hyperperiod
    long long H = 1;
    for (const auto& t : tasks) {
        if (t.period > 0) H = lcm_ll(H, t.period);
    }

    // Utilization bound / schedulability
    bool schedulable = false;
    double UB;
    if (algo == "rm") {
        int n = tasks.size();
        UB = (double)n * (std::pow(2.0, 1.0 / (double)n) - 1.0);
        // Spec: "Always check the response-time analysis bound for RM".
        // RTA is exact for RM with D<=T and synchronous release; we use it as
        // the authority. (UB test is a sufficient-only bound.)
        schedulable = rm_response_time_analysis(tasks);
    } else {
        UB = 1.0;
        schedulable = (U <= 1.0 + 1e-9);
    }

    SimResult sim = simulate(tasks, H, algo);

    std::ofstream out(output_file);
    if (!out.is_open()) {
        std::cerr << "Error: cannot open output file " << output_file << "\n";
        return 1;
    }

    out << (algo == "rm" ? "RM" : "EDF") << "\n";
    out << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    out << "U = " << std::fixed << std::setprecision(3) << U << "\n";
    out << "UB = " << std::fixed << std::setprecision(3) << UB << "\n";
    out << "HYPERPERIOD = " << H << " \n";
    out << "\n";

    for (long long t = 0; t < H; t++) {
        out << t << " " << sim.timeline[(size_t)t] << " ";
        for (const auto& m : sim.misses[(size_t)t]) {
            out << "DEADLINE_MISS(" << m << ") ";
        }
        out << "\n";
    }

    out.close();
    return 0;
}
```

## Behavior notes

- **RM**: uses response-time analysis as the schedulability decision (exact); prints the Liu–Layland utilization bound as `UB`.
- **EDF**: schedulable if `U <= 1`; `UB = 1.0`.
- Task ties (same period for RM, same deadline for EDF) are broken by input order (lower index wins), matching the example where equal-period tasks appear in the given order.
- Deadlines are checked at the start of each cycle `t == abs_deadline` before executing: if remaining > 0, a miss is reported on the same line (as in the spec's example with `7 T3 DEADLINE_MISS(T3)`).
- Multiple misses on the same cycle are sorted by task name and printed with single spaces.

To build and run against `taskset.1.txt`:
```
make
./sched -i taskset.1.txt -e rm  -o rm.out
./sched -i taskset.1.txt -e edf -o edf.out
```
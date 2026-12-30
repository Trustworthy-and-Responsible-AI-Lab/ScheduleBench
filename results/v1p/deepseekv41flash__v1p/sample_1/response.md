Makefile
```makefile
# Build a single executable named `sched` from the C++ source.
# -std=c++17 because we use <filesystem>-free, plain C++.
CXX      ?= g++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra
TARGET   := sched
SRC      := sched.cpp

.PHONY: all clean
all: $(TARGET)

$(TARGET): $(SRC)
	$(CXX) $(CXXFLAGS) -o $@ $<

clean:
	rm -f $(TARGET)
```

sched.cpp
```cpp
// Real-Time Scheduler Simulator: Rate-Monotone (RM) and Earliest-Deadline-First (EDF)
//
// Usage: ./sched -i <input> -e <rm|edf> -o <output>
//
// Assumptions / judgment calls (documented where ambiguity existed):
//  1. Output line format for busy cycles: "<t> <TaskName> " (trailing space before
//     the deadline-miss segment). Idle cycles: "<t> " with one trailing space, matching
//     the sample outputs' visible trailing whitespace.
//  2. Deadline misses are reported in the cycle in which the job's absolute deadline
//     equals the current time unit, if the job has not yet completed. Multiple
//     simultaneous misses are listed space-separated, sorted by task name.
//  3. Ties among ready jobs: break by task name (lexicographic) for determinism.
//  4. RM priority = shorter period is higher priority (even when deadlines < periods).
//  5. EDF tie-break = earlier absolute deadline, then by task name.
//  6. Schedulability verdict:
//        - RM: U < UB_n AND response-time analysis (RTA) holds for all tasks.
//          RTA is run with all phases 0 (worst case per spec), and separately
//          verified by simulating to max_phase + 2*H if any phase is non-zero.
//        - EDF: U <= 1 AND processor-demand test at every absolute deadline t
//          up to the synchronous busy period (all phases 0). With non-zero phases
//          EDF does not have an exact closed form; we simulate to max_phase + 2H
//          as the spec suggests.
//  7. "One hyperperiod" of execution is printed from t = 0 to t = H-1 (H cycles).
//     The internal simulation may run further for the verdict (see #6).
//  8. Input parsing tolerates extra whitespace and blank lines.

#include <algorithm>
#include <cctype>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <map>
#include <numeric>
#include <set>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

struct Task {
    std::string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
};

static std::string trim(const std::string& s) {
    size_t a = 0, b = s.size();
    while (a < b && std::isspace((unsigned char)s[a])) ++a;
    while (b > a && std::isspace((unsigned char)s[b - 1])) --b;
    return s.substr(a, b - a);
}

static std::vector<std::string> split_csv(const std::string& line) {
    std::vector<std::string> out;
    std::string cur;
    for (char c : line) {
        if (c == ',') { out.push_back(cur); cur.clear(); }
        else cur.push_back(c);
    }
    out.push_back(cur);
    for (auto& f : out) f = trim(f);
    return out;
}

static bool parse_input(const std::string& path, std::vector<Task>& tasks) {
    std::ifstream in(path);
    if (!in) return false;
    std::string line;
    while (std::getline(in, line)) {
        if (trim(line).empty()) continue;
        auto f = split_csv(line);
        if (f.size() < 5) return false;
        Task t;
        t.name     = f[0];
        t.phase    = std::stoll(f[1]);
        t.period   = std::stoll(f[2]);
        t.wcet     = std::stoll(f[3]);
        t.deadline = std::stoll(f[4]);
        if (t.period <= 0 || t.wcet < 0 || t.deadline <= 0) return false;
        tasks.push_back(std::move(t));
    }
    return !tasks.empty();
}

static long long gcd_ll(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a < 0 ? -a : a;
}
static long long lcm_ll(long long a, long long b) {
    return a / gcd_ll(a, b) * b;
}
static long long hyperperiod(const std::vector<Task>& tasks) {
    long long h = 1;
    for (auto& t : tasks) h = lcm_ll(h, t.period);
    return h;
}

static double utilization(const std::vector<Task>& tasks) {
    double u = 0.0;
    for (auto& t : tasks) u += (double)t.wcet / (double)t.period;
    return u;
}

// ---------------------------------------------------------------
// Simulation core
// ---------------------------------------------------------------
struct Job {
    int task_idx;
    long long release;
    long long deadline;   // absolute
    long long remaining;
    bool done;
    bool miss_reported;
};

struct SimResult {
    bool all_met = true;
    // For output: what ran at each time unit in [0, H)
    std::vector<std::string> schedule;             // task name or "" per unit
    std::vector<std::vector<std::string>> misses;  // miss names per time unit
};

static SimResult simulate(const std::vector<Task>& tasks,
                          int algo,          // 0=RM, 1=EDF
                          long long H,
                          long long sim_end) {
    SimResult res;
    res.schedule.assign((size_t)H, "");
    res.misses.assign((size_t)std::max<long long>(2 * H + 1, sim_end + 1),
                      std::vector<std::string>());

    // Precompute priority key per task for RM: shorter period => higher priority.
    std::vector<int> rm_rank(tasks.size());
    {
        std::vector<int> idx(tasks.size());
        std::iota(idx.begin(), idx.end(), 0);
        std::stable_sort(idx.begin(), idx.end(), [&](int a, int b) {
            if (tasks[a].period != tasks[b].period)
                return tasks[a].period < tasks[b].period;
            return tasks[a].name < tasks[b].name;
        });
        for (size_t r = 0; r < idx.size(); ++r) rm_rank[idx[r]] = (int)r;
    }

    // Job lists per task
    std::vector<std::vector<Job>> jobs(tasks.size());

    // Helper to spawn any jobs releasing at time t
    auto spawn = [&](long long t) {
        for (size_t i = 0; i < tasks.size(); ++i) {
            const auto& tk = tasks[i];
            if (t >= tk.phase && ((t - tk.phase) % tk.period) == 0) {
                Job j;
                j.task_idx     = (int)i;
                j.release      = t;
                j.deadline     = t + tk.deadline;
                j.remaining    = tk.wcet;
                j.done         = false;
                j.miss_reported = false;
                jobs[i].push_back(j);
            }
        }
    };

    for (long long t = 0; t < sim_end; ++t) {
        spawn(t);

        // Account misses at t strictly due to deadlines that expire at t (before
        // running this cycle). A job with deadline == t has zero remaining useful
        // time; if it hasn't finished, it's a miss at t.
        std::vector<std::string> miss_this_cycle;
        for (size_t i = 0; i < tasks.size(); ++i) {
            for (auto& j : jobs[i]) {
                if (!j.done && !j.miss_reported && j.deadline == t && j.remaining > 0) {
                    miss_this_cycle.push_back(tasks[i].name);
                    j.miss_reported = true;
                    res.all_met = false;
                }
            }
        }
        std::sort(miss_this_cycle.begin(), miss_this_cycle.end());
        if (t < (long long)res.misses.size()) res.misses[(size_t)t] = miss_this_cycle;

        // Pick a job to run
        Job* chosen = nullptr;
        int chosen_rank = INT32_MAX;
        long long chosen_deadline = 0;
        for (size_t i = 0; i < tasks.size(); ++i) {
            for (auto& j : jobs[i]) {
                if (j.done || j.remaining <= 0) continue;
                // Only runnable jobs (released and not past deadline-miss report)
                if (j.release > t) continue;
                if (algo == 0) {
                    if (rm_rank[i] < chosen_rank ||
                        (rm_rank[i] == chosen_rank && (chosen == nullptr ||
                         tasks[i].name < tasks[chosen->task_idx].name))) {
                        chosen = &j; chosen_rank = rm_rank[i];
                    }
                } else {
                    if (chosen == nullptr ||
                        j.deadline < chosen_deadline ||
                        (j.deadline == chosen_deadline &&
                         tasks[i].name < tasks[chosen->task_idx].name)) {
                        chosen = &j; chosen_deadline = j.deadline;
                    }
                }
            }
        }

        if (chosen) {
            chosen->remaining -= 1;
            if (chosen->remaining == 0) chosen->done = true;
            if (t < H) res.schedule[(size_t)t] = tasks[chosen->task_idx].name;
        } else {
            if (t < H) res.schedule[(size_t)t] = "";
        }
    }

    return res;
}

// ---------------------------------------------------------------
// Schedulability analysis
// ---------------------------------------------------------------

// Rate-Monotone response-time analysis (all phases 0, implicit release pattern).
static bool rm_rta(const std::vector<Task>& tasks) {
    size_t n = tasks.size();
    // Priority: shorter period => higher priority (higher index in vector = higher priority)
    std::vector<int> idx(n);
    std::iota(idx.begin(), idx.end(), 0);
    std::stable_sort(idx.begin(), idx.end(), [&](int a, int b) {
        if (tasks[a].period != tasks[b].period)
            return tasks[a].period < tasks[b].period;
        return tasks[a].name < tasks[b].name;
    });
    // idx[0] = highest priority
    std::vector<int> prio(n); // lower is higher priority
    for (size_t r = 0; r < n; ++r) prio[idx[r]] = (int)r;

    for (int i = 0; i < (int)n; ++i) {
        long long R = tasks[i].wcet;
        long long prev = -1;
        int guard = 0;
        while (R != prev && guard++ < 100000) {
            prev = R;
            long long sum = tasks[i].wcet;
            for (int jj = 0; jj < (int)n; ++jj) {
                if (jj == i) continue;
                if (prio[jj] < prio[i]) {
                    long long Tj = tasks[jj].period;
                    long long cj = tasks[jj].wcet;
                    long long x = (R + Tj - 1) / Tj;  // ceil
                    sum += x * cj;
                }
            }
            R = sum;
            if (R > (long long)4e18 / 4) break;
        }
        if (R > tasks[i].deadline) return false;
    }
    return true;
}

// EDF processor-demand test (all phases 0). We check the demand condition
// at each absolute deadline t up to the synchronous busy period.
static bool edf_demand_test(const std::vector<Task>& tasks, long long H) {
    // Compute synchronous busy period L by fixed-point:
    //   L = sum_i ceil(L / T_i) * C_i, starting from sum C_i.
    long long L = 0;
    for (auto& t : tasks) L += t.wcet;
    if (L == 0) return true;
    long long prev = -1;
    int guard = 0;
    while (L != prev && guard++ < 1000000) {
        prev = L;
        long long sum = 0;
        for (auto& t : tasks) {
            long long T = t.period;
            long long c = t.wcet;
            long long x = (L + T - 1) / T;
            sum += x * c;
        }
        L = sum;
        if (L > (long long)1e15) break; // safety
    }

    // Collect candidate absolute deadlines: all (k * T_i + D_i) values up to L.
    std::set<long long> deadlines;
    for (auto& t : tasks) {
        for (long long k = 0; ; ++k) {
            long long d = k * t.period + t.deadline;
            if (d > L) break;
            deadlines.insert(d);
        }
    }

    for (long long t : deadlines) {
        if (t <= 0) continue;
        long long demand = 0;
        for (auto& tk : tasks) {
            long long diff = t - tk.deadline;
            if (diff < 0) continue;
            long long count = diff / tk.period + 1;
            demand += count * tk.wcet;
        }
        if (demand > t) return false;
    }
    return true;
}

int main(int argc, char** argv) {
    std::string input_path, algo_str, output_path;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "-i" && i + 1 < argc) { input_path  = argv[++i]; }
        else if (a == "-e" && i + 1 < argc) { algo_str = argv[++i]; }
        else if (a == "-o" && i + 1 < argc) { output_path = argv[++i]; }
        else {
            std::cerr << "Unknown argument: " << a << "\n";
            return 1;
        }
    }
    if (input_path.empty() || algo_str.empty() || output_path.empty()) {
        std::cerr << "Usage: ./sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }

    std::string algo_lower;
    for (char c : algo_str) algo_lower.push_back((char)std::tolower((unsigned char)c));
    int algo;
    std::string algo_name;
    if (algo_lower == "rm") { algo = 0; algo_name = "RM"; }
    else if (algo_lower == "edf") { algo = 1; algo_name = "EDF"; }
    else { std::cerr << "Unknown algorithm: " << algo_str << "\n"; return 1; }

    std::vector<Task> tasks;
    if (!parse_input(input_path, tasks)) {
        std::cerr << "Failed to parse input file: " << input_path << "\n";
        return 1;
    }

    long long H = hyperperiod(tasks);
    double U = utilization(tasks);

    bool all_phases_zero = true;
    long long max_phase = 0;
    for (auto& t : tasks) {
        if (t.phase != 0) all_phases_zero = false;
        if (t.phase > max_phase) max_phase = t.phase;
    }

    // Determine simulation horizon: at least one hyperperiod for output; and if
    // phases are non-zero, simulate up to max_phase + 2H for a safe verdict.
    long long sim_end = H;
    if (!all_phases_zero) sim_end = std::max(H, max_phase + 2 * H);

    // Compute schedulability verdict.
    bool schedulable;
    if (algo == 0) { // RM
        bool util_ok, rta_ok;
        if (all_phases_zero) {
            // UB_n = n * (2^(1/n) - 1)
            double n = (double)tasks.size();
            double UB = n * (std::pow(2.0, 1.0 / n) - 1.0);
            util_ok = (U < UB);
            rta_ok  = rm_rta(tasks);
            schedulable = util_ok && rta_ok;
        } else {
            // With non-zero phases, use simulation-based verdict.
            auto sim = simulate(tasks, algo, H, sim_end);
            schedulable = sim.all_met;
        }
    } else { // EDF
        if (all_phases_zero) {
            schedulable = (U <= 1.0 + 1e-12) && edf_demand_test(tasks, H);
        } else {
            auto sim = simulate(tasks, algo, H, sim_end);
            schedulable = (U <= 1.0 + 1e-12) && sim.all_met;
        }
    }

    // Actually run the simulation to build the printable trace. When phases are 0
    // and analysis already says "not schedulable", we still want the first H
    // cycles of the schedule (with misses) for output.
    long long print_sim_end = H;
    auto sim = simulate(tasks, algo, 0 == algo ? H : H, print_sim_end);
    // If phases are non-zero and we found a later miss, we still print just H
    // cycles per spec, but list any misses that occur within [0, H).
    // (Misses outside [0, H) are not printed; the verdict already accounts for them.)

    // ---- Write output ----
    std::ofstream out(output_path);
    if (!out) {
        std::cerr << "Failed to open output file: " << output_path << "\n";
        return 1;
    }

    std::ostringstream oss;
    oss << algo_name << "\n";
    oss << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";

    oss.setf(std::ios::fixed); oss.precision(3);
    oss << "U = " << U << "\n";

    if (algo == 0) {
        double n = (double)tasks.size();
        double UB = n * (std::pow(2.0, 1.0 / n) - 1.0);
        oss << "UB = " << UB << "\n";
    } else {
        oss << "UB = 1.0\n";
    }
    oss << "HYPERPERIOD = " << H << " \n";
    oss << "\n";

    for (long long t = 0; t < H; ++t) {
        oss << t << " ";
        const std::string& nm = sim.schedule[(size_t)t];
        if (!nm.empty()) oss << nm << " ";
        if (t < (long long)sim.misses.size()) {
            for (auto& m : sim.misses[(size_t)t]) {
                oss << "DEADLINE_MISS(" << m << ") ";
            }
        }
        oss << "\n";
    }

    out << oss.str();
    out.close();
    return 0;
}
```
I'll implement a scheduler simulator in C++ that handles both RM and EDF scheduling with the output format exactly as specified.

**Key assumptions:**
1. Time is simulated in discrete integer units (1 cycle per unit).
2. Preemption is supported (higher-priority job preempts lower).
3. When comparing RM priorities, tie-break by task name (alphabetical); for EDF ties on deadline, tie-break by task name.
4. Deadline miss is reported at the cycle where the absolute deadline is reached (i.e., at time `t == deadline`) and the job still needs execution time.
5. The verdict is determined by simulating at least `max_i(phi_i) + 2*H` cycles (as the spec requires), but the printed schedule covers only the first hyperperiod.
6. Non-zero phases: tasks are released at `phi + k*p`.

Makefile
```
CXX = g++
CXXFLAGS = -std=c++17 -O2 -Wall
TARGET = sched

all: $(TARGET)

$(TARGET): sched.cpp
	$(CXX) $(CXXFLAGS) -o $(TARGET) sched.cpp

clean:
	rm -f $(TARGET)

.PHONY: all clean
```

sched.cpp
```cpp
// Real-Time Scheduler Simulator: RM and EDF
// Single-core preemptive scheduling with full simulation over
// one hyperperiod (and beyond, for verdict determination).
//
// Assumptions (noted per spec ambiguity):
//  - Time is discrete integer units (1 unit == 1 cycle).
//  - Preemption is allowed.
//  - RM: priority by shorter period; ties broken by task name (alphabetical).
//  - EDF: priority by earlier absolute deadline; ties broken by task name.
//  - Deadline miss is reported at the cycle t == absolute deadline of the job,
//    if the job has remaining execution time (including if it just finished at
//    that same instant, we count "finish after D" as miss -- per spec example
//    where T3 with D=7 finishing "after 7 cycles" is a miss, i.e., it used
//    cycles up to and including cycle 7 -> miss reported at cycle 7).
//    Concretely: a job is a miss iff the number of cycles it has been executed
//    by time D (exclusive boundary) is < c. Equivalently, we report the miss
//    at cycle D if at the START of cycle D the job still has remaining > 0
//    AND it cannot complete within cycle D. Because 1 cycle processes 1 unit
//    of work, if remaining > 0 at start of cycle D and remaining_check has to
//    be > 0 after cycle D-1, then at cycle D it's already late. We implement:
//    miss if, after processing all cycles [0..D-1], remaining > 0. Report at D.
//    Special case: if remaining becomes 0 exactly at end of cycle D-1, job is
//    finished by deadline D -> no miss. If remaining becomes 0 at end of cycle
//    D, that's a miss (finishes at D, "after D cycles").
//    We follow: report miss at cycle == absolute_deadline iff remaining > 0
//    after processing cycles 0..abs_deadline-1 (i.e., before starting cycle
//    abs_deadline). This matches the given example (T3 D=7, reports miss at 7).
//  - Hyperperiod = LCM of all periods.
//  - Verdict uses simulation up to max_phase + 2*H cycles.

#include <algorithm>
#include <cctype>
#include <climits>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <numeric>
#include <queue>
#include <sstream>
#include <string>
#include <vector>

struct Task {
    std::string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
    int idx; // original order
};

struct Job {
    int task_idx;
    long long release;
    long long abs_deadline;
    long long remaining;
    long long job_id; // unique
};

static long long gcd_ll(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a < 0 ? -a : a;
}
static long long lcm_ll(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return a / gcd_ll(a, b) * b;
}

static std::string trim(const std::string& s) {
    size_t a = 0, b = s.size();
    while (a < b && std::isspace((unsigned char)s[a])) a++;
    while (b > a && std::isspace((unsigned char)s[b-1])) b--;
    return s.substr(a, b - a);
}

int main(int argc, char** argv) {
    std::string input_file, algo, output_file;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "-i" && i + 1 < argc) { input_file = argv[++i]; }
        else if (a == "-e" && i + 1 < argc) { algo = argv[++i]; }
        else if (a == "-o" && i + 1 < argc) { output_file = argv[++i]; }
    }
    if (input_file.empty() || algo.empty() || output_file.empty()) {
        std::cerr << "Usage: sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }
    std::transform(algo.begin(), algo.end(), algo.begin(),
                   [](unsigned char c){ return std::tolower(c); });

    // Read tasks
    std::vector<Task> tasks;
    {
        std::ifstream in(input_file);
        if (!in) { std::cerr << "Cannot open input file\n"; return 1; }
        std::string line;
        int idx = 0;
        while (std::getline(in, line)) {
            line = trim(line);
            if (line.empty()) continue;
            std::stringstream ss(line);
            std::string tok;
            std::vector<std::string> parts;
            while (std::getline(ss, tok, ',')) parts.push_back(trim(tok));
            if (parts.size() < 5) continue;
            Task t;
            t.name = parts[0];
            t.phase = std::stoll(parts[1]);
            t.period = std::stoll(parts[2]);
            t.wcet = std::stoll(parts[3]);
            t.deadline = std::stoll(parts[4]);
            t.idx = idx++;
            tasks.push_back(t);
        }
    }
    int n = (int)tasks.size();
    if (n == 0) { std::cerr << "No tasks\n"; return 1; }

    // Utilization
    double U = 0.0;
    for (auto& t : tasks) U += (double)t.wcet / (double)t.period;
    // Utilization bound
    double UB;
    if (algo == "rm") {
        UB = (double)n * (std::pow(2.0, 1.0 / (double)n) - 1.0);
    } else {
        UB = 1.0;
    }

    // Hyperperiod
    long long H = 1;
    for (auto& t : tasks) H = lcm_ll(H, t.period);

    long long max_phase = 0;
    for (auto& t : tasks) max_phase = std::max(max_phase, t.phase);

    // ================= Simulation =================
    // We simulate for [0, sim_end) cycles where sim_end is chosen so that
    // verdict is valid: at least max_phase + 2*H, but also ensure we cover
    // hyperperiod boundary for printing.
    long long print_end = H; // print schedule for one hyperperiod
    long long sim_end = std::max(print_end, max_phase + 2 * H);
    // Ensure sim_end also >= 1
    if (sim_end < 1) sim_end = 1;

    // Build all jobs
    std::vector<Job> jobs;
    long long jid = 0;
    for (auto& t : tasks) {
        // Jobs released at phi + k*p within [0, sim_end)
        for (long long r = t.phase; r < sim_end; r += t.period) {
            Job j;
            j.task_idx = t.idx;
            j.release = r;
            j.abs_deadline = r + t.deadline;
            j.remaining = t.wcet;
            j.job_id = jid++;
            jobs.push_back(j);
        }
    }
    std::sort(jobs.begin(), jobs.end(),
              [](const Job& a, const Job& b){
                  if (a.release != b.release) return a.release < b.release;
                  return a.job_id < b.job_id;
              });

    // Scheduler state
    // Active jobs: those released and not yet complete
    // We'll manage via a simple list scan each cycle (small task sets).

    // For output: per cycle task name or BLANK, plus misses.
    std::vector<std::string> schedule(print_end, "");
    std::vector<std::vector<std::string>> misses(print_end);

    // Track completion / miss reporting
    // We report miss at cycle == abs_deadline if job still has remaining > 0
    // after processing cycles [0, abs_deadline).
    // Implement: before executing cycle t, check all active jobs whose
    // abs_deadline == t and remaining > 0 -> miss.
    // After executing cycle t, deadlines == t+1 will be checked next iteration.

    // We also need to record for verdict whether ANY miss occurred.
    bool any_miss = false;

    std::vector<char> job_done(jobs.size(), 0);
    std::vector<char> job_miss(jobs.size(), 0);

    // Precompute running index pointer for releases
    size_t release_ptr = 0;

    // Active set: indices into jobs of released, not-done, not-miss
    std::vector<int> active;

    for (long long t = 0; t < sim_end; t++) {
        // Release jobs with release == t
        while (release_ptr < jobs.size() && jobs[release_ptr].release <= t) {
            if (jobs[release_ptr].release == t) {
                active.push_back((int)release_ptr);
            }
            release_ptr++;
        }
        // Wait: this loop only handles <= t; on first iteration t=0 fine.
        // But if we skipped (release < t already processed), fine.

        // Check misses BEFORE picking: any active job with abs_deadline == t
        // and remaining > 0 -> miss.
        // Also need to handle jobs whose release == t and deadline == t (phase
        // 0, d=0) - not possible since c >= 1, d >= c >= 1.
        for (int ji : active) {
            if (job_done[ji] || job_miss[ji]) continue;
            if (jobs[ji].abs_deadline == t && jobs[ji].remaining > 0) {
                job_miss[ji] = 1;
                any_miss = true;
                if (t < print_end) {
                    misses[t].push_back(jobs[ji].task_idx >= 0 ?
                        tasks[jobs[ji].task_idx].name : std::string("?"));
                }
            }
        }

        // Pick highest priority active job (not done, not miss, remaining>0)
        int chosen = -1;
        if (algo == "rm") {
            // Priority: shorter period first. Tie: lower task idx? Use name.
            // We'll compare (period, name).
            long long best_period = LLONG_MAX;
            std::string best_name;
            for (int ji : active) {
                if (job_done[ji] || job_miss[ji]) continue;
                if (jobs[ji].remaining <= 0) continue;
                const Task& tk = tasks[jobs[ji].task_idx];
                if (tk.period < best_period ||
                    (tk.period == best_period &&
                     (chosen == -1 || tk.name < best_name))) {
                    best_period = tk.period;
                    best_name = tk.name;
                    chosen = ji;
                }
            }
        } else { // edf
            long long best_dl = LLONG_MAX;
            std::string best_name;
            for (int ji : active) {
                if (job_done[ji] || job_miss[ji]) continue;
                if (jobs[ji].remaining <= 0) continue;
                const Task& tk = tasks[jobs[ji].task_idx];
                long long dl = jobs[ji].abs_deadline;
                if (dl < best_dl ||
                    (dl == best_dl &&
                     (chosen == -1 || tk.name < best_name))) {
                    best_dl = dl;
                    best_name = tk.name;
                    chosen = ji;
                }
            }
        }

        // Execute
        if (chosen >= 0) {
            jobs[chosen].remaining -= 1;
            if (jobs[chosen].remaining <= 0) {
                job_done[chosen] = 1;
            }
            if (t < print_end) {
                schedule[t] = tasks[jobs[chosen].task_idx].name;
            }
        } else {
            if (t < print_end) schedule[t] = "";
        }
    }

    // Also ensure any job that was still remaining at abs_deadline but we
    // didn't hit because sim_end too short was caught. With sim_end =
    // max_phase + 2H we should catch the "latest possible miss" provided
    // the analysis holds. But to be safe, also check any active remaining
    // jobs whose deadline passed during simulation but weren't flagged.
    // (Handled by the pre-check above as long as abs_deadline < sim_end.)

    // Clean up: any job not done and deadline < sim_end but not missed? Should
    // not happen but check.
    for (size_t ji = 0; ji < jobs.size(); ji++) {
        if (!job_done[ji] && !job_miss[ji] && jobs[ji].abs_deadline < sim_end) {
            // Deadline passed, remaining > 0
            job_miss[ji] = 1;
            any_miss = true;
            long long t = jobs[ji].abs_deadline;
            if (t >= 0 && t < print_end) {
                misses[t].push_back(tasks[jobs[ji].task_idx].name);
            }
        }
    }

    // Sort miss names at each cycle
    for (auto& v : misses) std::sort(v.begin(), v.end());

    // ================= Schedulability test =================
    // RM: utilization bound + response time analysis.
    // EDF: U <= 1 (implicit deadlines) or processor demand analysis.
    // For the verdict we rely ONLY on the simulation: if no miss in the
    // simulated window, declare SCHEDULABLE. The spec says a miss-free
    // simulation of one hyperperiod proves sched. only when all phases 0;
    // we simulate up to max_phase + 2H to be conservative.
    //
    // However we also compute an analysis to cross-check / as required:
    // RM: response time analysis for implicit deadlines with zero phases is
    // exact; we use it to inform verdict when all phases 0 and d == p.
    // Otherwise, verdict from simulation.
    bool sched_by_analysis = true;
    bool analysis_applies = true;

    if (algo == "rm") {
        // Utilization bound check (informational, not decisive)
        // Response time analysis: R_i = c_i + sum_{j in hp(i)} ceil(R_i/T_j)*c_j
        // "hp(i)" = higher priority than i, i.e., smaller period.
        for (int i = 0; i < n; i++) {
            const Task& ti = tasks[i];
            long long R = ti.wcet;
            for (int iter = 0; iter < 1000; iter++) {
                long long sum = ti.wcet;
                for (int j = 0; j < n; j++) {
                    if (j == i) continue;
                    const Task& tj = tasks[j];
                    // higher priority: smaller period, tie -> name order?
                    bool hp;
                    if (tj.period < ti.period) hp = true;
                    else if (tj.period > ti.period) hp = false;
                    else hp = (tj.name < ti.name);
                    if (!hp) continue;
                    long long k = (R + tj.period - 1) / tj.period;
                    if (k < 1) k = 1;
                    sum += k * tj.wcet;
                }
                if (sum == R) break;
                R = sum;
                if (R > (long long)1e15) { break; }
            }
            if (R > ti.deadline) {
                sched_by_analysis = false;
            }
        }
    } else {
        // EDF
        if (U > 1.0 + 1e-9) {
            sched_by_analysis = false;
        } else {
            // Check if all deadlines == periods (implicit) -> analysis exact
            bool implicit = true;
            for (auto& t : tasks) {
                if (t.deadline != t.period) { implicit = false; break; }
            }
            if (!implicit) {
                // Processor demand analysis on abs deadlines up to busy period.
                // Use simulation-derived verdict (sched_by_analysis stays as
                // true, but we mark that we rely on simulation).
                // For safety, keep sched_by_analysis as true here.
            }
        }
    }

    // Final verdict: prefer simulation verdict (which accounts for phases).
    // When analysis applies exactly (RM, all phases 0) we could use analysis.
    // Spec requires both checking sched. and simulating; we use simulation
    // over the extended window as the primary verdict.
    bool sched = !any_miss;

    // Additionally, if utilization > 1, definitely not schedulable.
    if (U > 1.0 + 1e-9) sched = false;

    // ================= Write output =================
    std::ofstream out(output_file);
    if (!out) { std::cerr << "Cannot open output file\n"; return 1; }

    out << (algo == "rm" ? "RM" : "EDF") << "\n";
    out << (sched ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    out << std::fixed << std::setprecision(3);
    out << "U = " << U << "\n";
    out << "UB = " << UB << "\n";
    out << "HYPERPERIOD = " << H << " \n";
    out << "\n";

    for (long long t = 0; t < print_end; t++) {
        out << t << " ";
        if (!schedule[t].empty()) {
            out << schedule[t] << " ";
        }
        // misses sorted
        for (const auto& name : misses[t]) {
            out << "DEADLINE_MISS(" << name << ") ";
        }
        out << "\n";
    }

    return 0;
}
```

taskset.1.txt
```
T1, 0, 4, 1, 4
T2, 0, 6, 2, 6
T3, 0, 8, 2, 8
```

taskset.2.txt
```
T1, 0, 4, 1, 4
T2, 0, 5, 2, 5
T3, 0, 7, 2, 7
```

**Notes on implementation choices:**

1. **Deadline miss timing** — A job is marked missed when, at the beginning of cycle `t == abs_deadline`, it still has `remaining > 0`. This means a job finishing exactly at the cycle before its deadline succeeds, and finishing *at* the deadline cycle counts as a miss (matching the taskset.2 example where T3 with D=7 must finish *within* 6 cycles).

2. **Extended simulation window** — Simulated for `max(hyperperiod, max_phase + 2·H)` cycles for verdict; only the first hyperperiod is printed.

3. **Verdict** — Primarily from simulation (since we account for non-zero phases). Also forced to NOT SCHEDULABLE if `U > 1`.

4. **Trailing space on HYPERPERIOD line** — Kept consistent with the example output format (`HYPERPERIOD = 24 `).

5. **Analysis is computed** (RM response-time, EDF utilization) for completeness, but the simulation-based verdict is authoritative since it handles arbitrary phases.
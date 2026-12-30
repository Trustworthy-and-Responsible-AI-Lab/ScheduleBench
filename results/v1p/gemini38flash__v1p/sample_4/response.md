An implementation of the Real-Time Schedulers simulator conforming to the specification.

### Assumptions & Implementation Details
1. **Schedulability Verdict**: As stated in the specification, a task set is checked by simulating up to $\max_i \phi_i + 2H$. If any deadline miss occurs, the verdict is `NOT SCHEDULABLE`; otherwise, `SCHEDULABLE`.
2. **Termination on Deadline Miss**: In hard real-time systems, a deadline miss represents a failure. Consistent with the example output for `taskset.2.txt`, simulation output terminates immediately at the cycle in which the first deadline miss occurs. If a task set is miss-free during the first hyperperiod $[0, H)$ but misses later (due to non-zero phases), the output prints the full first hyperperiod $[0, H - 1]$ and the verdict displays `NOT SCHEDULABLE`.
3. **Tie-Breaking Policies**:
   - **RM**: Priority is strictly determined by shorter period $p_i$. If periods are identical, priority is broken statically by the order of task definition in the input file (lower task index).
   - **EDF**: Priority is determined by earlier absolute deadline $d_J$. If absolute deadlines are identical, priority is broken by earlier job release/arrival time (FIFO). If release times are also identical, tie-break is by task definition order in the input file.
4. **Spacing & Output Formatting**: The output lines follow the exact specification:
   `<Time Unit> <Task Name or BLANK if empty> <DEADLINE_MISS(Taskname) if any>`
   including the trailing space on each schedule line and after `HYPERPERIOD = <H> `.

---

Makefile
```makefile
CXX = g++
CXXFLAGS = -O3 -Wall -Wextra -std=c++17
TARGET = sched

all: $(TARGET)

$(TARGET): main.cpp
	$(CXX) $(CXXFLAGS) -o $(TARGET) main.cpp

clean:
	rm -f $(TARGET)

.PHONY: all clean
```

---

main.cpp
```cpp
#include <iostream>
#include <fstream>
#include <sstream>
#include <vector>
#include <string>
#include <cmath>
#include <iomanip>
#include <algorithm>
#include <cstdint>
#include <cctype>

struct Task {
    std::string name;
    uint64_t phase;
    uint64_t period;
    uint64_t wcet;
    uint64_t deadline;
    size_t id;
};

struct Job {
    size_t task_idx;
    std::string task_name;
    uint64_t release_time;
    uint64_t absolute_deadline;
    uint64_t remaining_time;
    uint64_t period;
    uint64_t job_id;
};

// Helper: Trim leading and trailing whitespace
static std::string trim(const std::string& str) {
    size_t first = str.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) return "";
    size_t last = str.find_last_not_of(" \t\r\n");
    return str.substr(first, (last - first + 1));
}

// Math helpers: GCD and LCM using 64-bit integers
static uint64_t gcd(uint64_t a, uint64_t b) {
    while (b != 0) {
        a %= b;
        std::swap(a, b);
    }
    return a;
}

static uint64_t lcm(uint64_t a, uint64_t b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcd(a, b)) * b;
}

// Comparator for RM scheduler
static bool compareRM(const Job& a, const Job& b) {
    if (a.period != b.period) {
        return a.period < b.period; // Shorter period = higher priority
    }
    if (a.task_idx != b.task_idx) {
        return a.task_idx < b.task_idx; // Tie-break: task order in input file
    }
    return a.release_time < b.release_time; // FIFO for jobs of same task
}

// Comparator for EDF scheduler
static bool compareEDF(const Job& a, const Job& b) {
    if (a.absolute_deadline != b.absolute_deadline) {
        return a.absolute_deadline < b.absolute_deadline; // Earlier deadline = higher priority
    }
    if (a.release_time != b.release_time) {
        return a.release_time < b.release_time; // Tie-break: FIFO (earlier arrival)
    }
    return a.task_idx < b.task_idx; // Tie-break: task order in input file
}

// Check schedulability by simulating up to max_phi + 2 * H
static bool checkSchedulability(const std::vector<Task>& tasks, bool is_rm, uint64_t hyperperiod) {
    double total_util = 0.0;
    uint64_t max_phi = 0;
    for (const auto& t : tasks) {
        total_util += static_cast<double>(t.wcet) / static_cast<double>(t.period);
        if (t.phase > max_phi) max_phi = t.phase;
    }

    // Overutilized systems can never be schedulable
    if (total_util > 1.0 + 1e-9) {
        return false;
    }

    uint64_t sim_duration = max_phi + 2 * hyperperiod;
    std::vector<Job> active_jobs;
    uint64_t job_counter = 0;

    for (uint64_t t = 0; t < sim_duration; ++t) {
        // 1. Release newly arrived jobs at time t
        for (const auto& task : tasks) {
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job j;
                j.task_idx = task.id;
                j.task_name = task.name;
                j.release_time = t;
                j.absolute_deadline = t + task.deadline;
                j.remaining_time = task.wcet;
                j.period = task.period;
                j.job_id = job_counter++;
                active_jobs.push_back(j);
            }
        }

        // 2. Check for deadline misses at time t
        for (const auto& job : active_jobs) {
            if (job.remaining_time > 0 && job.absolute_deadline <= t) {
                return false; // Deadline miss detected
            }
        }

        // 3. Schedule highest priority job for interval [t, t + 1)
        if (!active_jobs.empty()) {
            size_t best_idx = 0;
            for (size_t i = 1; i < active_jobs.size(); ++i) {
                bool higher = is_rm ? compareRM(active_jobs[i], active_jobs[best_idx])
                                    : compareEDF(active_jobs[i], active_jobs[best_idx]);
                if (higher) {
                    best_idx = i;
                }
            }

            active_jobs[best_idx].remaining_time--;
            if (active_jobs[best_idx].remaining_time == 0) {
                active_jobs.erase(active_jobs.begin() + best_idx);
            }
        }
    }

    return true;
}

// Simulate and write output for one hyperperiod
static void runSimulation(const std::vector<Task>& tasks, bool is_rm, uint64_t hyperperiod,
                          bool is_schedulable, double utilization, double ub,
                          std::ofstream& out) {
    // Header
    out << (is_rm ? "RM" : "EDF") << "\n";
    out << (is_schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    out << std::fixed << std::setprecision(3);
    out << "U = " << utilization << "\n";
    if (is_rm) {
        out << "UB = " << ub << "\n";
    } else {
        out << "UB = 1.0\n";
    }
    out << "HYPERPERIOD = " << hyperperiod << " \n\n";

    std::vector<Job> active_jobs;
    uint64_t job_counter = 0;

    for (uint64_t t = 0; t < hyperperiod; ++t) {
        // 1. Release newly arrived jobs at time t
        for (const auto& task : tasks) {
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job j;
                j.task_idx = task.id;
                j.task_name = task.name;
                j.release_time = t;
                j.absolute_deadline = t + task.deadline;
                j.remaining_time = task.wcet;
                j.period = task.period;
                j.job_id = job_counter++;
                active_jobs.push_back(j);
            }
        }

        // 2. Check for deadline misses at time t
        std::vector<std::string> misses;
        for (const auto& job : active_jobs) {
            if (job.remaining_time > 0 && job.absolute_deadline <= t) {
                misses.push_back(job.task_name);
            }
        }
        std::sort(misses.begin(), misses.end());

        // 3. Select ready job to run in cycle t
        std::string running_task = "";
        int best_idx = -1;
        if (!active_jobs.empty()) {
            best_idx = 0;
            for (size_t i = 1; i < active_jobs.size(); ++i) {
                bool higher = is_rm ? compareRM(active_jobs[i], active_jobs[best_idx])
                                    : compareEDF(active_jobs[i], active_jobs[best_idx]);
                if (higher) {
                    best_idx = i;
                }
            }
            running_task = active_jobs[best_idx].task_name;
        }

        // 4. Output cycle t
        std::string line = std::to_string(t) + " ";
        if (!running_task.empty()) {
            line += running_task + " ";
        }
        if (!misses.empty()) {
            line += " ";
            for (size_t i = 0; i < misses.size(); ++i) {
                if (i > 0) line += " ";
                line += "DEADLINE_MISS(" + misses[i] + ")";
            }
            line += " ";
        }
        out << line << "\n";

        // If deadline miss occurs, simulation stops at this cycle
        if (!misses.empty()) {
            break;
        }

        // 5. Execute 1 time unit of the selected job
        if (best_idx != -1) {
            active_jobs[best_idx].remaining_time--;
            if (active_jobs[best_idx].remaining_time == 0) {
                active_jobs.erase(active_jobs.begin() + best_idx);
            }
        }
    }
}

int main(int argc, char* argv[]) {
    std::string input_path = "";
    std::string algo = "";
    std::string output_path = "";

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "-i" && i + 1 < argc) {
            input_path = argv[++i];
        } else if (arg == "-e" && i + 1 < argc) {
            algo = argv[++i];
        } else if (arg == "-o" && i + 1 < argc) {
            output_path = argv[++i];
        }
    }

    if (input_path.empty() || algo.empty() || output_path.empty()) {
        std::cerr << "Usage: " << argv[0] << " -i <input_file> -e <rm|edf> -o <output_file>\n";
        return 1;
    }

    std::string algo_lower = algo;
    std::transform(algo_lower.begin(), algo_lower.end(), algo_lower.begin(), ::tolower);
    bool is_rm = (algo_lower == "rm");

    // Parse input file
    std::ifstream in(input_path);
    if (!in.is_open()) {
        std::cerr << "Error: cannot open input file " << input_path << "\n";
        return 1;
    }

    std::vector<Task> tasks;
    std::string line;
    size_t task_id = 0;

    while (std::getline(in, line)) {
        line = trim(line);
        if (line.empty()) continue;

        std::stringstream ss(line);
        std::string token;
        std::vector<std::string> parts;
        while (std::getline(ss, token, ',')) {
            parts.push_back(trim(token));
        }

        if (parts.size() >= 5) {
            Task t;
            t.name = parts[0];
            t.phase = std::stoull(parts[1]);
            t.period = std::stoull(parts[2]);
            t.wcet = std::stoull(parts[3]);
            t.deadline = std::stoull(parts[4]);
            t.id = task_id++;
            tasks.push_back(t);
        }
    }
    in.close();

    if (tasks.empty()) {
        std::cerr << "Error: no valid tasks parsed.\n";
        return 1;
    }

    // Compute metrics
    uint64_t hyperperiod = tasks[0].period;
    double utilization = 0.0;
    for (size_t i = 0; i < tasks.size(); ++i) {
        if (i > 0) {
            hyperperiod = lcm(hyperperiod, tasks[i].period);
        }
        utilization += static_cast<double>(tasks[i].wcet) / static_cast<double>(tasks[i].period);
    }

    double n = static_cast<double>(tasks.size());
    double ub = n * (std::pow(2.0, 1.0 / n) - 1.0);

    // Check schedulability
    bool schedulable = checkSchedulability(tasks, is_rm, hyperperiod);

    // Generate output file
    std::ofstream out(output_path);
    if (!out.is_open()) {
        std::cerr << "Error: cannot open output file " << output_path << "\n";
        return 1;
    }

    runSimulation(tasks, is_rm, hyperperiod, schedulable, utilization, ub, out);
    out.close();

    return 0;
}
```
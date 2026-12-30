An implementation of the Rate-Monotone (RM) and Earliest Deadline First (EDF) real-time scheduling simulators is provided below.

### Assumptions
1. **Tie-breaking policies**:
   - **RM**: When tasks have identical periods, ties are broken statically by task declaration order (input file order). For multiple ready jobs of the same task, FIFO (earliest release time) is used.
   - **EDF**: When ready jobs have identical absolute deadlines, ties are broken by earlier release time (FCFS). This naturally preserves the currently running task, minimizing context switches. If release times are also identical, ties are broken by task declaration order.
2. **Deadline Miss Handling**:
   - When one or more jobs miss their deadlines at time $t$, the deadline misses are reported on cycle $t$. Per hard real-time scheduling conventions and the provided taskset 2 reference output, the task set is deemed `NOT SCHEDULABLE` and simulation terminates immediately after printing cycle $t$.
   - Missed task names are sorted alphabetically and deduplicated on the deadline miss reporting line.
3. **Schedulability Output**:
   - Schedulability is determined by hyperperiod simulation: if any deadline miss occurs, the system outputs `NOT SCHEDULABLE`; otherwise, `SCHEDULABLE`.

Makefile
```makefile
CXX = g++
CXXFLAGS = -Wall -Wextra -O2 -std=c++17

TARGET = sched
SRCS = main.cpp

all: $(TARGET)

$(TARGET): $(SRCS)
	$(CXX) $(CXXFLAGS) -o $(TARGET) $(SRCS)

clean:
	rm -f $(TARGET)

.PHONY: all clean
```

main.cpp
```cpp
#include <iostream>
#include <fstream>
#include <sstream>
#include <vector>
#include <string>
#include <cmath>
#include <numeric>
#include <algorithm>
#include <iomanip>
#include <set>

// Real-Time Task Representation: (phi, p, c, d)
struct Task {
    std::string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
    int index;
};

// Instantiated Job Representation
struct Job {
    int task_index;
    std::string task_name;
    long long release_time;
    long long absolute_deadline;
    long long period;
    long long remaining_time;
    long long job_id;
};

// Helper: Trim whitespace from a string
static std::string trim(const std::string& str) {
    size_t first = str.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) return "";
    size_t last = str.find_last_not_of(" \t\r\n");
    return str.substr(first, (last - first + 1));
}

// Compute greatest common divisor
static long long gcd(long long a, long long b) {
    while (b != 0) {
        long long t = b;
        b = a % b;
        a = t;
    }
    return a;
}

// Compute least common multiple
static long long lcm(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcd(a, b)) * b;
}

int main(int argc, char* argv[]) {
    std::string input_file = "";
    std::string algo = "";
    std::string output_file = "";

    // Parse command line arguments in any order
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "-i" && i + 1 < argc) {
            input_file = argv[++i];
        } else if (arg == "-e" && i + 1 < argc) {
            algo = argv[++i];
        } else if (arg == "-o" && i + 1 < argc) {
            output_file = argv[++i];
        }
    }

    if (input_file.empty() || algo.empty() || output_file.empty()) {
        std::cerr << "Usage: " << argv[0] << " -i <input_file> -e <rm|edf> -o <output_file>\n";
        return 1;
    }

    // Normalize algorithm string to lowercase
    std::string algo_lower = algo;
    std::transform(algo_lower.begin(), algo_lower.end(), algo_lower.begin(), ::tolower);
    bool is_rm = (algo_lower == "rm");
    bool is_edf = (algo_lower == "edf");

    if (!is_rm && !is_edf) {
        std::cerr << "Error: Algorithm must be either 'rm' or 'edf'\n";
        return 1;
    }

    // Read tasks from input file
    std::ifstream infile(input_file);
    if (!infile.is_open()) {
        std::cerr << "Error: Unable to open input file: " << input_file << "\n";
        return 1;
    }

    std::vector<Task> tasks;
    std::string line;
    int task_counter = 0;

    while (std::getline(infile, line)) {
        line = trim(line);
        if (line.empty()) continue;

        std::stringstream ss(line);
        std::string token;
        std::vector<std::string> tokens;

        while (std::getline(ss, token, ',')) {
            tokens.push_back(trim(token));
        }

        if (tokens.size() >= 5) {
            Task t;
            t.name = tokens[0];
            t.phase = std::stoll(tokens[1]);
            t.period = std::stoll(tokens[2]);
            t.wcet = std::stoll(tokens[3]);
            t.deadline = std::stoll(tokens[4]);
            t.index = task_counter++;
            tasks.push_back(t);
        }
    }
    infile.close();

    if (tasks.empty()) {
        std::cerr << "Error: No tasks found in input file\n";
        return 1;
    }

    // Compute total system utilization
    double U = 0.0;
    for (const auto& t : tasks) {
        U += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // Compute Hyperperiod = LCM of all periods
    long long H = tasks[0].period;
    for (size_t i = 1; i < tasks.size(); ++i) {
        H = lcm(H, tasks[i].period);
    }

    // Compute Utilization Bound
    double UB_val = 0.0;
    if (is_rm) {
        double n = static_cast<double>(tasks.size());
        UB_val = n * (std::pow(2.0, 1.0 / n) - 1.0);
    }

    // Prepare simulation
    std::vector<Job> active_jobs;
    std::vector<long long> next_job_id(tasks.size(), 0);
    std::vector<std::string> schedule_lines;
    bool schedulable = true;

    // Simulate cycle by cycle for one hyperperiod [0, H)
    for (long long t = 0; t < H; ++t) {
        // 1. Detect deadline misses for jobs with active remaining execution
        // A job misses its deadline if its absolute deadline <= t while remaining_time > 0
        std::set<std::string> missed_set;
        for (const auto& job : active_jobs) {
            if (job.remaining_time > 0 && job.absolute_deadline <= t) {
                missed_set.insert(job.task_name);
            }
        }

        std::vector<std::string> missed_tasks(missed_set.begin(), missed_set.end());
        std::sort(missed_tasks.begin(), missed_tasks.end());

        if (!missed_tasks.empty()) {
            schedulable = false;
        }

        // 2. Release new jobs arriving at time t
        for (const auto& task : tasks) {
            if (t >= task.phase && ((t - task.phase) % task.period == 0)) {
                Job new_job;
                new_job.task_index = task.index;
                new_job.task_name = task.name;
                new_job.release_time = t;
                new_job.absolute_deadline = t + task.deadline;
                new_job.period = task.period;
                new_job.remaining_time = task.wcet;
                new_job.job_id = next_job_id[task.index]++;
                active_jobs.push_back(new_job);
            }
        }

        // 3. Select the highest priority ready job (remaining_time > 0)
        int best_job_idx = -1;

        for (size_t i = 0; i < active_jobs.size(); ++i) {
            if (active_jobs[i].remaining_time <= 0) continue;

            if (best_job_idx == -1) {
                best_job_idx = static_cast<int>(i);
                continue;
            }

            const auto& candidate = active_jobs[i];
            const auto& current = active_jobs[best_job_idx];

            if (is_rm) {
                // Rate-Monotone Priority Comparison:
                // Primary: Shorter period
                // Secondary tie-breaker: Lower task index (declaration order)
                // Tertiary tie-breaker: FIFO (earlier release time)
                if (candidate.period < current.period) {
                    best_job_idx = static_cast<int>(i);
                } else if (candidate.period == current.period) {
                    if (candidate.task_index < current.task_index) {
                        best_job_idx = static_cast<int>(i);
                    } else if (candidate.task_index == current.task_index) {
                        if (candidate.release_time < current.release_time) {
                            best_job_idx = static_cast<int>(i);
                        }
                    }
                }
            } else {
                // Earliest Deadline First Priority Comparison:
                // Primary: Earlier absolute deadline
                // Secondary tie-breaker: FCFS (earlier release time)
                // Tertiary tie-breaker: Lower task index
                if (candidate.absolute_deadline < current.absolute_deadline) {
                    best_job_idx = static_cast<int>(i);
                } else if (candidate.absolute_deadline == current.absolute_deadline) {
                    if (candidate.release_time < current.release_time) {
                        best_job_idx = static_cast<int>(i);
                    } else if (candidate.release_time == current.release_time) {
                        if (candidate.task_index < current.task_index) {
                            best_job_idx = static_cast<int>(i);
                        }
                    }
                }
            }
        }

        // 4. Execute the chosen job for 1 time unit
        std::string scheduled_task_name = "";
        if (best_job_idx != -1) {
            scheduled_task_name = active_jobs[best_job_idx].task_name;
            active_jobs[best_job_idx].remaining_time -= 1;
        }

        // 5. Format cycle output line according to template
        // <Time Unit> <Task Name or BLANK if empty> <DEADLINE_MISS(Taskname) if any>
        std::string cycle_line = std::to_string(t) + " ";
        if (!scheduled_task_name.empty()) {
            cycle_line += scheduled_task_name + " ";
        }

        if (!missed_tasks.empty()) {
            for (const auto& m : missed_tasks) {
                cycle_line += " DEADLINE_MISS(" + m + ")";
            }
            cycle_line += " ";
        }

        schedule_lines.push_back(cycle_line);

        // Remove fully completed jobs
        std::vector<Job> updated_jobs;
        for (const auto& job : active_jobs) {
            if (job.remaining_time > 0) {
                updated_jobs.push_back(job);
            }
        }
        active_jobs = std::move(updated_jobs);

        // If a deadline miss occurred, terminate the simulation immediately
        if (!missed_tasks.empty()) {
            break;
        }
    }

    // Write results to output file
    std::ofstream outfile(output_file);
    if (!outfile.is_open()) {
        std::cerr << "Error: Unable to open output file: " << output_file << "\n";
        return 1;
    }

    // Header formatting
    outfile << (is_rm ? "RM" : "EDF") << "\n";
    outfile << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    outfile << std::fixed << std::setprecision(3);
    outfile << "U = " << U << "\n";
    if (is_rm) {
        outfile << "UB = " << UB_val << "\n";
    } else {
        outfile << "UB = 1.0\n";
    }
    outfile << "HYPERPERIOD = " << H << " \n\n";

    // Schedule lines
    for (const auto& sline : schedule_lines) {
        outfile << sline << "\n";
    }

    outfile.close();
    return 0;
}
```
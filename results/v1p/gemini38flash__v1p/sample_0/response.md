An implementation of the Rate-Monotone (RM) and Earliest Deadline First (EDF) real-time scheduling simulators is provided below according to the specification.

### Assumptions and Judgment Calls
1. **Schedulability Decision**: In accordance with the prompt's instructions, schedulability is determined by simulating execution up to $\max_i \phi_i + 2H$ (which is exact for arbitrary phases and $c_i \le d_i \le p_i$). If any job misses its deadline within this horizon, the verdict is `NOT SCHEDULABLE`; otherwise, `SCHEDULABLE`.
2. **Simulation Termination on Deadline Miss**: In hard real-time systems, a deadline miss represents a timing failure. As illustrated in the prompt's `taskset.2.txt` example, the simulation output terminates at the end of the time unit where the first deadline miss occurs.
3. **EDF Tie-Breaking**: When two active jobs have identical absolute deadlines ($D$), ties are broken in favor of the job released earlier (FCFS), matching the execution trace at cycles 4 and 18 of the sample EDF output. If release times are also identical, ties are broken alphabetically by task name.
4. **RM Tie-Breaking**: When two tasks have the same period, ties are broken alphabetically by task name.
5. **Output Spacing**: The exact trailing space conventions shown in the specification's reference outputs (e.g., `HYPERPERIOD = 24 `, `0 T1 `, `11 `, and `7 T3  DEADLINE_MISS(T3) `) are reproduced.

Makefile
```makefile
CXX = g++
CXXFLAGS = -std=c++17 -Wall -Wextra -O3

TARGET = sched
SRCS = main.cpp
OBJS = $(SRCS:.cpp=.o)

all: $(TARGET)

$(TARGET): $(OBJS)
	$(CXX) $(CXXFLAGS) -o $(TARGET) $(OBJS)

%.o: %.cpp
	$(CXX) $(CXXFLAGS) -c $< -o $@

clean:
	rm -f $(OBJS) $(TARGET)

.PHONY: all clean
```

main.cpp
```cpp
#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <algorithm>
#include <iomanip>
#include <cmath>
#include <set>
#include <cctype>

struct Task {
    std::string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
    int original_index;
};

struct Job {
    int task_index;
    std::string task_name;
    long long release_time;
    long long deadline; // absolute deadline
    long long period;
    long long remaining_time;
};

static std::string trim(const std::string& str) {
    size_t first = str.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) return "";
    size_t last = str.find_last_not_of(" \t\r\n");
    return str.substr(first, (last - first + 1));
}

static long long gcd(long long a, long long b) {
    while (b != 0) {
        long long temp = b;
        b = a % b;
        a = temp;
    }
    return a;
}

static long long lcm(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcd(a, b)) * b;
}

enum Algorithm { RM, EDF };

// Schedulability simulator: runs up to max_t to check if any deadline is missed.
static bool checkSchedulability(const std::vector<Task>& tasks, Algorithm algo, long long max_t) {
    std::vector<Job> active_jobs;

    for (long long t = 0; t < max_t; ++t) {
        // 1. Release jobs at time t
        for (size_t i = 0; i < tasks.size(); ++i) {
            const Task& task = tasks[i];
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job job;
                job.task_index = static_cast<int>(i);
                job.task_name = task.name;
                job.release_time = t;
                job.deadline = t + task.deadline;
                job.period = task.period;
                job.remaining_time = task.wcet;
                active_jobs.push_back(job);
            }
        }

        // 2. Check for deadline misses occurring at time t
        for (const auto& job : active_jobs) {
            if (job.remaining_time > 0 && job.deadline <= t) {
                return false; // Deadline miss detected
            }
        }

        // 3. Select job to execute in interval [t, t + 1)
        int best_index = -1;
        if (algo == RM) {
            for (size_t i = 0; i < active_jobs.size(); ++i) {
                if (active_jobs[i].remaining_time <= 0) continue;
                if (best_index == -1) {
                    best_index = static_cast<int>(i);
                } else {
                    const Job& cur = active_jobs[i];
                    const Job& best = active_jobs[best_index];
                    // RM: shorter period = higher priority; tie-break: task name, then FIFO
                    if (cur.period < best.period) {
                        best_index = static_cast<int>(i);
                    } else if (cur.period == best.period) {
                        if (cur.task_name < best.task_name) {
                            best_index = static_cast<int>(i);
                        } else if (cur.task_name == best.task_name && cur.release_time < best.release_time) {
                            best_index = static_cast<int>(i);
                        }
                    }
                }
            }
        } else { // EDF
            for (size_t i = 0; i < active_jobs.size(); ++i) {
                if (active_jobs[i].remaining_time <= 0) continue;
                if (best_index == -1) {
                    best_index = static_cast<int>(i);
                } else {
                    const Job& cur = active_jobs[i];
                    const Job& best = active_jobs[best_index];
                    // EDF: earlier absolute deadline = higher priority;
                    // tie-break: earlier release time (FCFS), then task name
                    if (cur.deadline < best.deadline) {
                        best_index = static_cast<int>(i);
                    } else if (cur.deadline == best.deadline) {
                        if (cur.release_time < best.release_time) {
                            best_index = static_cast<int>(i);
                        } else if (cur.release_time == best.release_time && cur.task_name < best.task_name) {
                            best_index = static_cast<int>(i);
                        }
                    }
                }
            }
        }

        // 4. Execute the chosen job
        if (best_index != -1) {
            active_jobs[best_index].remaining_time--;
        }

        // Clean up completed jobs
        active_jobs.erase(
            std::remove_if(active_jobs.begin(), active_jobs.end(),
                           [](const Job& j) { return j.remaining_time <= 0; }),
            active_jobs.end());
    }

    // Final check at max_t
    for (const auto& job : active_jobs) {
        if (job.remaining_time > 0 && job.deadline <= max_t) {
            return false;
        }
    }

    return true;
}

int main(int argc, char* argv[]) {
    std::string input_file;
    std::string output_file;
    std::string algo_str;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "-i" && i + 1 < argc) {
            input_file = argv[++i];
        } else if (arg == "-o" && i + 1 < argc) {
            output_file = argv[++i];
        } else if (arg == "-e" && i + 1 < argc) {
            algo_str = argv[++i];
        }
    }

    if (input_file.empty() || output_file.empty() || algo_str.empty()) {
        std::cerr << "Usage: " << argv[0] << " -i <input_file> -e <rm|edf> -o <output_file>\n";
        return 1;
    }

    std::transform(algo_str.begin(), algo_str.end(), algo_str.begin(), ::tolower);
    Algorithm algo;
    if (algo_str == "rm") {
        algo = RM;
    } else if (algo_str == "edf") {
        algo = EDF;
    } else {
        std::cerr << "Error: Unknown algorithm '" << algo_str << "'. Must be 'rm' or 'edf'.\n";
        return 1;
    }

    std::ifstream in(input_file);
    if (!in.is_open()) {
        std::cerr << "Error: Cannot open input file: " << input_file << "\n";
        return 1;
    }

    std::vector<Task> tasks;
    std::string line;
    int task_idx = 0;
    while (std::getline(in, line)) {
        std::string trimmed = trim(line);
        if (trimmed.empty()) continue;

        std::stringstream ss(trimmed);
        std::string token;
        std::vector<std::string> parts;
        while (std::getline(ss, token, ',')) {
            parts.push_back(trim(token));
        }

        if (parts.size() >= 5) {
            Task t;
            t.name = parts[0];
            t.phase = std::stoll(parts[1]);
            t.period = std::stoll(parts[2]);
            t.wcet = std::stoll(parts[3]);
            t.deadline = std::stoll(parts[4]);
            t.original_index = task_idx++;
            tasks.push_back(t);
        }
    }
    in.close();

    if (tasks.empty()) {
        std::cerr << "Error: No tasks found in input file.\n";
        return 1;
    }

    // Calculate system utilization U
    double U = 0.0;
    for (const auto& t : tasks) {
        U += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // Calculate utilization bound UB
    double UB_val = 0.0;
    if (algo == RM) {
        double n = static_cast<double>(tasks.size());
        UB_val = n * (std::pow(2.0, 1.0 / n) - 1.0);
    }

    // Calculate Hyperperiod H (LCM of task periods)
    long long H = 1;
    long long max_phase = 0;
    for (const auto& t : tasks) {
        H = lcm(H, t.period);
        if (t.phase > max_phase) {
            max_phase = t.phase;
        }
    }

    // Schedulability check: simulate up to max_phase + 2 * H
    long long check_horizon = max_phase + 2 * H;
    bool is_schedulable = checkSchedulability(tasks, algo, check_horizon);

    // Prepare output file
    std::ofstream out(output_file);
    if (!out.is_open()) {
        std::cerr << "Error: Cannot open output file: " << output_file << "\n";
        return 1;
    }

    // Header lines
    out << (algo == RM ? "RM" : "EDF") << "\n";
    out << (is_schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    out << std::fixed << std::setprecision(3) << "U = " << U << "\n";
    if (algo == RM) {
        out << std::fixed << std::setprecision(3) << "UB = " << UB_val << "\n";
    } else {
        out << "UB = 1.0\n";
    }
    out << "HYPERPERIOD = " << H << " \n\n";

    // Simulate for one hyperperiod [0, H)
    std::vector<Job> active_jobs;
    for (long long t = 0; t < H; ++t) {
        // 1. Release jobs at time t
        for (size_t i = 0; i < tasks.size(); ++i) {
            const Task& task = tasks[i];
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job job;
                job.task_index = static_cast<int>(i);
                job.task_name = task.name;
                job.release_time = t;
                job.deadline = t + task.deadline;
                job.period = task.period;
                job.remaining_time = task.wcet;
                active_jobs.push_back(job);
            }
        }

        // 2. Detect deadline misses occurring at time t
        std::set<std::string> missed_tasks;
        for (const auto& job : active_jobs) {
            if (job.remaining_time > 0 && job.deadline <= t) {
                missed_tasks.insert(job.task_name);
            }
        }

        // 3. Select job to execute in interval [t, t + 1)
        int best_index = -1;
        if (algo == RM) {
            for (size_t i = 0; i < active_jobs.size(); ++i) {
                if (active_jobs[i].remaining_time <= 0) continue;
                if (best_index == -1) {
                    best_index = static_cast<int>(i);
                } else {
                    const Job& cur = active_jobs[i];
                    const Job& best = active_jobs[best_index];
                    if (cur.period < best.period) {
                        best_index = static_cast<int>(i);
                    } else if (cur.period == best.period) {
                        if (cur.task_name < best.task_name) {
                            best_index = static_cast<int>(i);
                        } else if (cur.task_name == best.task_name && cur.release_time < best.release_time) {
                            best_index = static_cast<int>(i);
                        }
                    }
                }
            }
        } else { // EDF
            for (size_t i = 0; i < active_jobs.size(); ++i) {
                if (active_jobs[i].remaining_time <= 0) continue;
                if (best_index == -1) {
                    best_index = static_cast<int>(i);
                } else {
                    const Job& cur = active_jobs[i];
                    const Job& best = active_jobs[best_index];
                    if (cur.deadline < best.deadline) {
                        best_index = static_cast<int>(i);
                    } else if (cur.deadline == best.deadline) {
                        if (cur.release_time < best.release_time) {
                            best_index = static_cast<int>(i);
                        } else if (cur.release_time == best.release_time && cur.task_name < best.task_name) {
                            best_index = static_cast<int>(i);
                        }
                    }
                }
            }
        }

        std::string running_task_name = "";
        if (best_index != -1) {
            running_task_name = active_jobs[best_index].task_name;
            active_jobs[best_index].remaining_time--;
        }

        // 4. Construct cycle output line
        std::string cycle_line = std::to_string(t) + " ";
        if (!running_task_name.empty()) {
            cycle_line += running_task_name + " ";
        }
        if (!missed_tasks.empty()) {
            cycle_line += " ";
            for (const auto& m : missed_tasks) {
                cycle_line += "DEADLINE_MISS(" + m + ") ";
            }
        }
        out << cycle_line << "\n";

        // Stop simulation on the cycle where a deadline miss occurs
        if (!missed_tasks.empty()) {
            break;
        }

        // Clean up completed jobs
        active_jobs.erase(
            std::remove_if(active_jobs.begin(), active_jobs.end(),
                           [](const Job& j) { return j.remaining_time <= 0; }),
            active_jobs.end());
    }

    out.close();
    return 0;
}
```
Makefile
```makefile
CXX = g++
CXXFLAGS = -Wall -Wextra -O2 -std=c++17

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
/*
 * Design of Autonomous Systems | Real-Time Schedulers (RM & EDF)
 *
 * Assumptions & Design Decisions:
 * 1. Simulation stops at the cycle where one or more deadline misses occur,
 *    matching the specification's taskset.2.txt example output.
 * 2. In RM, when tasks have identical periods, tie-breaking prioritizes the
 *    task that appears earlier in the input file (fixed-priority rule).
 * 3. In EDF, when jobs have identical absolute deadlines, tie-breaking
 *    prioritizes the job with the earlier arrival time (FIFO). If arrival times
 *    are also identical, the task appearing earlier in the input file takes precedence.
 * 4. Output lines include trailing spaces as shown in the problem description's
 *    example outputs (e.g., "0 T1 ", "11 ", "HYPERPERIOD = 24 ").
 */

#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <algorithm>
#include <cmath>
#include <numeric>
#include <iomanip>
#include <unistd.h>

struct Task {
    int id;
    std::string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
};

struct Job {
    int task_id;
    std::string task_name;
    long long arrival_time;
    long long deadline;       // Absolute deadline
    long long remaining_time;
    long long job_index;
};

// Helper: Trim leading and trailing whitespace
static std::string trim(const std::string& s) {
    auto start = s.find_first_not_of(" \t\r\n");
    if (start == std::string::npos) return "";
    auto end = s.find_last_not_of(" \t\r\n");
    return s.substr(start, end - start + 1);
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
    std::string input_file;
    std::string output_file;
    std::string algo;

    int opt;
    while ((opt = getopt(argc, argv, "i:e:o:")) != -1) {
        switch (opt) {
            case 'i':
                input_file = optarg;
                break;
            case 'e':
                algo = optarg;
                break;
            case 'o':
                output_file = optarg;
                break;
            default:
                std::cerr << "Usage: " << argv[0] << " -i <input> -e <rm|edf> -o <output>\n";
                return 1;
        }
    }

    if (input_file.empty() || algo.empty() || output_file.empty()) {
        std::cerr << "Error: Missing required arguments.\n";
        return 1;
    }

    // Normalize algorithm string to uppercase
    std::transform(algo.begin(), algo.end(), algo.begin(), ::toupper);
    if (algo != "RM" && algo != "EDF") {
        std::cerr << "Error: Unknown algorithm '" << algo << "'. Must be 'rm' or 'edf'.\n";
        return 1;
    }

    // Read and parse input file
    std::ifstream fin(input_file);
    if (!fin.is_open()) {
        std::cerr << "Error: Could not open input file: " << input_file << "\n";
        return 1;
    }

    std::vector<Task> tasks;
    std::string line;
    int task_counter = 0;

    while (std::getline(fin, line)) {
        std::string trimmed = trim(line);
        if (trimmed.empty()) continue;

        std::stringstream ss(trimmed);
        std::string token;
        std::vector<std::string> tokens;

        while (std::getline(ss, token, ',')) {
            tokens.push_back(trim(token));
        }

        if (tokens.size() < 5) {
            std::cerr << "Warning: Skipping invalid line: " << line << "\n";
            continue;
        }

        Task t;
        t.id = task_counter++;
        t.name = tokens[0];
        t.phase = std::stoll(tokens[1]);
        t.period = std::stoll(tokens[2]);
        t.wcet = std::stoll(tokens[3]);
        t.deadline = std::stoll(tokens[4]);
        tasks.push_back(t);
    }
    fin.close();

    if (tasks.empty()) {
        std::cerr << "Error: No tasks found in input file.\n";
        return 1;
    }

    int n = static_cast<int>(tasks.size());

    // Calculate total utilization U
    double U = 0.0;
    for (const auto& t : tasks) {
        U += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // Calculate utilization bound UB
    double UB_rm = static_cast<double>(n) * (std::pow(2.0, 1.0 / n) - 1.0);

    // Calculate Hyperperiod (LCM of all task periods)
    long long hyperperiod = tasks[0].period;
    for (size_t i = 1; i < tasks.size(); ++i) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // Simulation
    std::vector<Job> active_jobs;
    std::vector<std::string> schedule_lines;
    bool is_schedulable = true;

    for (long long t = 0; t < hyperperiod; ++t) {
        // 1. Release new jobs at time t
        for (const auto& task : tasks) {
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job j;
                j.task_id = task.id;
                j.task_name = task.name;
                j.arrival_time = t;
                j.deadline = t + task.deadline;
                j.remaining_time = task.wcet;
                j.job_index = (t - task.phase) / task.period;
                active_jobs.push_back(j);
            }
        }

        // 2. Check for deadline misses among active jobs with remaining work
        std::vector<std::string> missed_tasks;
        for (const auto& j : active_jobs) {
            if (j.deadline <= t && j.remaining_time > 0) {
                missed_tasks.push_back(j.task_name);
            }
        }

        if (!missed_tasks.empty()) {
            std::sort(missed_tasks.begin(), missed_tasks.end());
            missed_tasks.erase(std::unique(missed_tasks.begin(), missed_tasks.end()), missed_tasks.end());
        }

        // 3. Select job to execute in cycle t
        int selected_idx = -1;
        for (size_t i = 0; i < active_jobs.size(); ++i) {
            if (active_jobs[i].remaining_time <= 0) continue;

            if (selected_idx == -1) {
                selected_idx = static_cast<int>(i);
                continue;
            }

            const auto& cand = active_jobs[i];
            const auto& curr = active_jobs[selected_idx];

            if (algo == "RM") {
                long long cand_p = tasks[cand.task_id].period;
                long long curr_p = tasks[curr.task_id].period;
                if (cand_p < curr_p) {
                    selected_idx = static_cast<int>(i);
                } else if (cand_p == curr_p) {
                    // Tie-breaker: earlier task appearance in input, then FIFO
                    if (cand.task_id < curr.task_id) {
                        selected_idx = static_cast<int>(i);
                    } else if (cand.task_id == curr.task_id) {
                        if (cand.arrival_time < curr.arrival_time) {
                            selected_idx = static_cast<int>(i);
                        }
                    }
                }
            } else { // EDF
                if (cand.deadline < curr.deadline) {
                    selected_idx = static_cast<int>(i);
                } else if (cand.deadline == curr.deadline) {
                    // Tie-breaker: earlier arrival time (FIFO), then task input order
                    if (cand.arrival_time < curr.arrival_time) {
                        selected_idx = static_cast<int>(i);
                    } else if (cand.arrival_time == curr.arrival_time) {
                        if (cand.task_id < curr.task_id) {
                            selected_idx = static_cast<int>(i);
                        }
                    }
                }
            }
        }

        // 4. Execute the selected job
        std::string executed_task_name = "";
        if (selected_idx != -1) {
            executed_task_name = active_jobs[selected_idx].task_name;
            active_jobs[selected_idx].remaining_time -= 1;
        }

        // 5. Build output line for this cycle
        std::string cycle_line = std::to_string(t) + " ";
        if (!executed_task_name.empty()) {
            cycle_line += executed_task_name + " ";
        }
        if (!missed_tasks.empty()) {
            std::string misses_str;
            for (size_t k = 0; k < missed_tasks.size(); ++k) {
                if (k > 0) misses_str += " ";
                misses_str += "DEADLINE_MISS(" + missed_tasks[k] + ")";
            }
            cycle_line += " " + misses_str + " ";
        }
        schedule_lines.push_back(cycle_line);

        // Remove completed jobs that have not missed a deadline
        active_jobs.erase(
            std::remove_if(active_jobs.begin(), active_jobs.end(), [](const Job& j) {
                return j.remaining_time <= 0;
            }),
            active_jobs.end()
        );

        // 6. Stop simulation if a deadline miss occurred in this cycle
        if (!missed_tasks.empty()) {
            is_schedulable = false;
            break;
        }
    }

    // Write results to output file
    std::ofstream fout(output_file);
    if (!fout.is_open()) {
        std::cerr << "Error: Could not open output file: " << output_file << "\n";
        return 1;
    }

    fout << algo << "\n";
    fout << (is_schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    fout << std::fixed << std::setprecision(3) << "U = " << U << "\n";
    if (algo == "RM") {
        fout << std::fixed << std::setprecision(3) << "UB = " << UB_rm << "\n";
    } else {
        fout << "UB = 1.0\n";
    }
    fout << "HYPERPERIOD = " << hyperperiod << " \n\n";

    for (const auto& l : schedule_lines) {
        fout << l << "\n";
    }

    fout.close();
    return 0;
}
```
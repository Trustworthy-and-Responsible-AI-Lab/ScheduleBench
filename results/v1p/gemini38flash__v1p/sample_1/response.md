An implementation of the real-time scheduling simulator supporting Rate-Monotone (RM) and Earliest Deadline First (EDF) algorithms is provided below.

### Assumptions and Design Choices
1. **Simulation Termination on Deadline Miss**: In accordance with the prompt's `taskset.2.txt` sample output (which terminates immediately after printing cycle 7 where `T3` misses its deadline), the simulator halts simulation at the end of the cycle in which one or more deadline misses occur.
2. **Output Spacing**: The specification's sample outputs contain trailing spaces on output lines (e.g., `HYPERPERIOD = 24 `, `0 T1 `, `11 `, `7 T3  DEADLINE_MISS(T3) `). The output generator formats tokens with delimiter spaces matching the reference outputs.
3. **Tie-Breaking Rules**:
   - **RM**: Shorter period first; if tied, earlier arrival time (FIFO); if still tied, alphabetical by task name.
   - **EDF**: Earlier absolute deadline first; if tied, earlier arrival time (FIFO, confirmed by cycle 4 of the EDF sample output where `T3` beats `T1`); if still tied, alphabetical by task name.
4. **Schedulability Verdict**: As specified, schedulability is verified by testing for deadline misses over the interval $[0, \max(\max_i \phi_i + 2H, H)]$ so that systems with non-zero phases are accurately evaluated even when the output is bounded to one hyperperiod.

Makefile
```makefile
CXX = g++
CXXFLAGS = -O3 -std=c++17 -Wall -Wextra

all: sched

sched: main.cpp
	$(CXX) $(CXXFLAGS) -o sched main.cpp

clean:
	rm -f sched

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
#include <algorithm>
#include <iomanip>
#include <cctype>
#include <unistd.h>

/**
 * Real-Time Scheduler Simulator (RM and EDF)
 *
 * Assumptions noted based on the specification:
 * 1. Timeline is discrete integer cycles starting at t = 0. Cycle t covers [t, t+1).
 * 2. When a deadline miss occurs in cycle t, the cycle is executed, printed along with
 *    DEADLINE_MISS(Taskname), and the output simulation halts at that cycle (matching
 *    the taskset.2.txt example which terminates at cycle 7).
 * 3. Tie-breaking for RM:
 *    - Smaller period (higher priority)
 *    - Earlier job arrival time (FIFO)
 *    - Alphabetical task name
 * 4. Tie-breaking for EDF:
 *    - Smaller absolute deadline
 *    - Earlier job arrival time (FIFO, validated by sample EDF output at t = 4)
 *    - Alphabetical task name
 * 5. Schedulability verdict evaluates up to max(max_phi + 2*H, H) cycles to handle
 *    arbitrary phases correctly according to the Leung & Merrill theorem.
 * 6. Line formatting accurately matches the spacing in the sample files:
 *    - Header: HYPERPERIOD = <H> (with trailing space)
 *    - Cycle lines: <time> <task_name> (with trailing space), idle cycles: <time> 
 *    - Miss lines: <time> <task_name>  DEADLINE_MISS(<task>) (with two spaces before miss)
 */

struct Task {
    std::string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
};

struct Job {
    std::string task_name;
    long long period;
    long long arrival_time;
    long long absolute_deadline;
    long long remaining_time;
    int job_id;
};

// Helper to trim whitespace from both ends of a string
static inline std::string trim(const std::string &s) {
    size_t start = s.find_first_not_of(" \t\r\n");
    if (start == std::string::npos) return "";
    size_t end = s.find_last_not_of(" \t\r\n");
    return s.substr(start, end - start + 1);
}

// Compute Greatest Common Divisor
static long long gcd(long long a, long long b) {
    while (b != 0) {
        long long temp = b;
        b = a % b;
        a = temp;
    }
    return a;
}

// Compute Least Common Multiple
static long long lcm(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcd(a, b)) * b;
}

// Check schedulability by simulating up to test_limit
static bool testSchedulability(const std::vector<Task> &tasks, const std::string &algo, long long test_limit) {
    // If utilization exceeds 1.0, system is definitively unschedulable
    double total_u = 0.0;
    for (const auto &t : tasks) {
        total_u += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }
    if (total_u > 1.0000000001) {
        return false;
    }

    std::vector<Job> active_jobs;
    int job_counter = 0;

    for (long long t = 0; t <= test_limit; ++t) {
        // 1. Release new jobs at time t
        for (const auto &task : tasks) {
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job j;
                j.task_name = task.name;
                j.period = task.period;
                j.arrival_time = t;
                j.absolute_deadline = t + task.deadline;
                j.remaining_time = task.wcet;
                j.job_id = job_counter++;
                active_jobs.push_back(j);
            }
        }

        // 2. Check for deadline misses occurring at time t
        for (const auto &job : active_jobs) {
            if (job.absolute_deadline == t && job.remaining_time > 0) {
                return false; // Deadline miss found
            }
        }

        if (t == test_limit) break;

        // 3. Select job to execute
        int selected_idx = -1;
        for (size_t i = 0; i < active_jobs.size(); ++i) {
            if (active_jobs[i].remaining_time <= 0) continue;

            if (selected_idx == -1) {
                selected_idx = static_cast<int>(i);
            } else {
                const auto &best = active_jobs[selected_idx];
                const auto &curr = active_jobs[i];

                if (algo == "rm") {
                    if (curr.period < best.period) {
                        selected_idx = static_cast<int>(i);
                    } else if (curr.period == best.period) {
                        if (curr.arrival_time < best.arrival_time) {
                            selected_idx = static_cast<int>(i);
                        } else if (curr.arrival_time == best.arrival_time) {
                            if (curr.task_name < best.task_name) {
                                selected_idx = static_cast<int>(i);
                            }
                        }
                    }
                } else { // edf
                    if (curr.absolute_deadline < best.absolute_deadline) {
                        selected_idx = static_cast<int>(i);
                    } else if (curr.absolute_deadline == best.absolute_deadline) {
                        if (curr.arrival_time < best.arrival_time) {
                            selected_idx = static_cast<int>(i);
                        } else if (curr.arrival_time == best.arrival_time) {
                            if (curr.task_name < best.task_name) {
                                selected_idx = static_cast<int>(i);
                            }
                        }
                    }
                }
            }
        }

        // 4. Execute selected job
        if (selected_idx != -1) {
            active_jobs[selected_idx].remaining_time--;
        }

        // Clean up completed jobs
        active_jobs.erase(
            std::remove_if(active_jobs.begin(), active_jobs.end(),
                           [](const Job &j) { return j.remaining_time <= 0; }),
            active_jobs.end()
        );
    }

    return true;
}

int main(int argc, char *argv[]) {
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
                std::cerr << "Usage: " << argv[0] << " -i <input_file> -e <rm|edf> -o <output_file>\n";
                return 1;
        }
    }

    if (input_file.empty() || output_file.empty() || algo.empty()) {
        std::cerr << "Missing required arguments.\n";
        return 1;
    }

    // Transform algorithm name to lowercase
    std::transform(algo.begin(), algo.end(), algo.begin(), [](unsigned char c) {
        return std::tolower(c);
    });

    if (algo != "rm" && algo != "edf") {
        std::cerr << "Algorithm must be 'rm' or 'edf'\n";
        return 1;
    }

    // Parse input file
    std::ifstream infile(input_file);
    if (!infile.is_open()) {
        std::cerr << "Error opening input file: " << input_file << "\n";
        return 1;
    }

    std::vector<Task> tasks;
    std::string line;
    while (std::getline(infile, line)) {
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
            tasks.push_back(t);
        }
    }
    infile.close();

    if (tasks.empty()) {
        std::cerr << "No tasks found in input file.\n";
        return 1;
    }

    // Compute hyperperiod
    long long hyperperiod = tasks[0].period;
    for (size_t i = 1; i < tasks.size(); ++i) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // Compute total utilization
    double total_utilization = 0.0;
    for (const auto &t : tasks) {
        total_utilization += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // Compute utilization bound
    int n = static_cast<int>(tasks.size());
    double ub = 0.0;
    if (algo == "rm") {
        ub = n * (std::pow(2.0, 1.0 / n) - 1.0);
    }

    // Determine schedulability verdict
    long long max_phase = 0;
    for (const auto &t : tasks) {
        if (t.phase > max_phase) max_phase = t.phase;
    }
    long long check_limit = std::max(max_phase + 2 * hyperperiod, hyperperiod);
    bool schedulable = testSchedulability(tasks, algo, check_limit);

    // Open output file
    std::ofstream outfile(output_file);
    if (!outfile.is_open()) {
        std::cerr << "Error opening output file: " << output_file << "\n";
        return 1;
    }

    // Print headers matching exact specification template
    outfile << (algo == "rm" ? "RM" : "EDF") << "\n";
    outfile << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    outfile << std::fixed << std::setprecision(3);
    outfile << "U = " << total_utilization << "\n";
    if (algo == "rm") {
        outfile << "UB = " << ub << "\n";
    } else {
        outfile << "UB = 1.0\n";
    }
    // Trailing space on HYPERPERIOD line as seen in the sample outputs
    outfile << "HYPERPERIOD = " << hyperperiod << " \n\n";

    // Simulate for one hyperperiod (or until a deadline miss)
    std::vector<Job> active_jobs;
    int job_counter = 0;

    for (long long t = 0; t < hyperperiod; ++t) {
        // 1. Release new jobs at time t
        for (const auto &task : tasks) {
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job j;
                j.task_name = task.name;
                j.period = task.period;
                j.arrival_time = t;
                j.absolute_deadline = t + task.deadline;
                j.remaining_time = task.wcet;
                j.job_id = job_counter++;
                active_jobs.push_back(j);
            }
        }

        // 2. Detect deadline misses occurring at time t
        std::vector<std::string> misses_at_t;
        for (const auto &job : active_jobs) {
            if (job.absolute_deadline == t && job.remaining_time > 0) {
                misses_at_t.push_back(job.task_name);
            }
        }
        std::sort(misses_at_t.begin(), misses_at_t.end());
        misses_at_t.erase(std::unique(misses_at_t.begin(), misses_at_t.end()), misses_at_t.end());

        // 3. Select ready job to execute during [t, t+1)
        int selected_idx = -1;
        for (size_t i = 0; i < active_jobs.size(); ++i) {
            if (active_jobs[i].remaining_time <= 0) continue;

            if (selected_idx == -1) {
                selected_idx = static_cast<int>(i);
            } else {
                const auto &best = active_jobs[selected_idx];
                const auto &curr = active_jobs[i];

                if (algo == "rm") {
                    if (curr.period < best.period) {
                        selected_idx = static_cast<int>(i);
                    } else if (curr.period == best.period) {
                        if (curr.arrival_time < best.arrival_time) {
                            selected_idx = static_cast<int>(i);
                        } else if (curr.arrival_time == best.arrival_time) {
                            if (curr.task_name < best.task_name) {
                                selected_idx = static_cast<int>(i);
                            }
                        }
                    }
                } else { // edf
                    if (curr.absolute_deadline < best.absolute_deadline) {
                        selected_idx = static_cast<int>(i);
                    } else if (curr.absolute_deadline == best.absolute_deadline) {
                        if (curr.arrival_time < best.arrival_time) {
                            selected_idx = static_cast<int>(i);
                        } else if (curr.arrival_time == best.arrival_time) {
                            if (curr.task_name < best.task_name) {
                                selected_idx = static_cast<int>(i);
                            }
                        }
                    }
                }
            }
        }

        std::string task_running = "";
        if (selected_idx != -1) {
            task_running = active_jobs[selected_idx].task_name;
            active_jobs[selected_idx].remaining_time--;
        }

        // 4. Print timeline cycle
        outfile << t << " ";
        if (!task_running.empty()) {
            outfile << task_running << " ";
        }
        if (!misses_at_t.empty()) {
            outfile << " "; // Second space preceding deadline misses
            for (size_t i = 0; i < misses_at_t.size(); ++i) {
                if (i > 0) outfile << " ";
                outfile << "DEADLINE_MISS(" << misses_at_t[i] << ")";
            }
            outfile << " ";
        }
        outfile << "\n";

        // Remove jobs that completed in this cycle
        active_jobs.erase(
            std::remove_if(active_jobs.begin(), active_jobs.end(),
                           [](const Job &j) { return j.remaining_time <= 0; }),
            active_jobs.end()
        );

        // Terminate simulation upon deadline miss as shown in sample taskset.2.txt
        if (!misses_at_t.empty()) {
            break;
        }
    }

    outfile.close();
    return 0;
}
```
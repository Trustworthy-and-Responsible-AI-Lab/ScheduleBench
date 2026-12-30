An assumption is made regarding simulation termination: when simulating for output, if any job misses its deadline at cycle $t$, that deadline miss is reported on cycle $t$ alongside whichever task was dispatched, and the simulation terminates immediately after cycle $t$, matching the exact reference output provided for `taskset.2.txt`. Schedulability is decided by verifying schedulability up to $\max_i \phi_i + 2H$.

Here are the files for the solution.

Makefile
```makefile
CXX = g++
CXXFLAGS = -std=c++17 -Wall -Wextra -O3

TARGET = sched
SRCS = sched.cpp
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

sched.cpp
```cpp
#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <numeric>
#include <cstdint>

/**
 * Real-Time Scheduler Simulator: Rate-Monotone (RM) & Earliest Deadline First (EDF)
 *
 * Assumptions:
 * 1. Timeline is discrete, starting at cycle t = 0. Cycle t covers [t, t + 1).
 * 2. When a job's deadline d equals the current time t and its remaining execution time > 0,
 *    it is reported as DEADLINE_MISS at cycle t.
 * 3. The simulation for output terminates immediately after printing the cycle in which the
 *    first deadline miss(es) occur, matching the exact reference output of taskset.2.txt.
 * 4. To determine whether the task set is SCHEDULABLE or NOT SCHEDULABLE (especially when
 *    phases are non-zero), we simulate up to max(phi_i) + 2 * Hyperperiod (Leung & Merrill 1980).
 * 5. Tie-breaking policies:
 *    - RM: Shorter period first. Ties broken by earlier job release time (FIFO).
 *          Remaining ties broken alphabetically by task name.
 *    - EDF: Earlier absolute deadline first. Ties broken by earlier job release time (FIFO).
 *          Remaining ties broken alphabetically by task name.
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
    long long release_time;
    long long deadline;
    long long remaining_time;
};

// Helper: Trim leading and trailing whitespace
static std::string trim(const std::string& str) {
    size_t first = str.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) return "";
    size_t last = str.find_last_not_of(" \t\r\n");
    return str.substr(first, (last - first + 1));
}

// Compute GCD and LCM using 64-bit integers
static long long gcd(long long a, long long b) {
    while (b) {
        a %= b;
        std::swap(a, b);
    }
    return a;
}

static long long lcm(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcd(a, b)) * b;
}

// Parse comma-separated task set file
static std::vector<Task> parse_input(const std::string& filename) {
    std::ifstream infile(filename);
    if (!infile.is_open()) {
        std::cerr << "Error: Cannot open input file " << filename << std::endl;
        exit(1);
    }

    std::vector<Task> tasks;
    std::string line;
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
            tasks.push_back(t);
        }
    }
    return tasks;
}

// Check schedulability by simulating up to max_phi + 2 * hyperperiod
static bool check_schedulability(const std::vector<Task>& tasks, const std::string& algo, long long hyperperiod) {
    double total_util = 0.0;
    long long max_phi = 0;
    for (const auto& t : tasks) {
        total_util += static_cast<double>(t.wcet) / static_cast<double>(t.period);
        max_phi = std::max(max_phi, t.phase);
    }

    // Necessary condition for feasibility
    if (total_util > 1.0 + 1e-9) {
        return false;
    }

    long long sim_limit = max_phi + 2 * hyperperiod;
    std::vector<Job> active_jobs;

    for (long long t = 0; t < sim_limit; ++t) {
        // 1. Release newly arrived jobs at time t
        for (const auto& task : tasks) {
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job j;
                j.task_name = task.name;
                j.period = task.period;
                j.release_time = t;
                j.deadline = t + task.deadline;
                j.remaining_time = task.wcet;
                active_jobs.push_back(j);
            }
        }

        // 2. Check for deadline misses at start of cycle t
        for (const auto& j : active_jobs) {
            if (j.deadline == t && j.remaining_time > 0) {
                return false; // Deadline miss detected
            }
        }

        // 3. Select job to run
        int selected_idx = -1;
        for (size_t i = 0; i < active_jobs.size(); ++i) {
            if (active_jobs[i].remaining_time <= 0) continue;

            if (selected_idx == -1) {
                selected_idx = static_cast<int>(i);
                continue;
            }

            const Job& curr = active_jobs[i];
            const Job& best = active_jobs[selected_idx];

            if (algo == "rm") {
                if (curr.period != best.period) {
                    if (curr.period < best.period) selected_idx = static_cast<int>(i);
                } else if (curr.release_time != best.release_time) {
                    if (curr.release_time < best.release_time) selected_idx = static_cast<int>(i);
                } else {
                    if (curr.task_name < best.task_name) selected_idx = static_cast<int>(i);
                }
            } else { // edf
                if (curr.deadline != best.deadline) {
                    if (curr.deadline < best.deadline) selected_idx = static_cast<int>(i);
                } else if (curr.release_time != best.release_time) {
                    if (curr.release_time < best.release_time) selected_idx = static_cast<int>(i);
                } else {
                    if (curr.task_name < best.task_name) selected_idx = static_cast<int>(i);
                }
            }
        }

        if (selected_idx != -1) {
            active_jobs[selected_idx].remaining_time -= 1;
        }
    }

    return true;
}

int main(int argc, char* argv[]) {
    std::string input_file;
    std::string output_file;
    std::string algo;

    for (int i = 1; i < argc; ++i) {
        std::string flag = argv[i];
        if (flag == "-i" && i + 1 < argc) {
            input_file = argv[++i];
        } else if (flag == "-e" && i + 1 < argc) {
            algo = argv[++i];
        } else if (flag == "-o" && i + 1 < argc) {
            output_file = argv[++i];
        }
    }

    if (input_file.empty() || output_file.empty() || algo.empty()) {
        std::cerr << "Usage: " << argv[0] << " -i <input_file> -e <rm|edf> -o <output_file>" << std::endl;
        return 1;
    }

    // Convert algorithm to lowercase
    std::transform(algo.begin(), algo.end(), algo.begin(), ::tolower);
    if (algo != "rm" && algo != "edf") {
        std::cerr << "Error: Algorithm must be 'rm' or 'edf'" << std::endl;
        return 1;
    }

    std::vector<Task> tasks = parse_input(input_file);
    if (tasks.empty()) {
        std::cerr << "Error: No tasks found in input file" << std::endl;
        return 1;
    }

    // Compute Hyperperiod = LCM of all periods
    long long hyperperiod = tasks[0].period;
    for (size_t i = 1; i < tasks.size(); ++i) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // Compute Utilization U
    double total_util = 0.0;
    for (const auto& t : tasks) {
        total_util += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // Compute Utilization Bound UB
    double ub = 0.0;
    size_t n = tasks.size();
    if (algo == "rm") {
        ub = static_cast<double>(n) * (std::pow(2.0, 1.0 / static_cast<double>(n)) - 1.0);
    }

    // Determine Schedulability
    bool schedulable = check_schedulability(tasks, algo, hyperperiod);

    // Open output file
    std::ofstream outfile(output_file);
    if (!outfile.is_open()) {
        std::cerr << "Error: Cannot open output file " << output_file << std::endl;
        return 1;
    }

    // Header formatting
    outfile << (algo == "rm" ? "RM" : "EDF") << "\n";
    outfile << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    outfile << std::fixed << std::setprecision(3);
    outfile << "U = " << total_util << "\n";
    if (algo == "rm") {
        outfile << "UB = " << ub << "\n";
    } else {
        outfile << "UB = 1.0\n";
    }
    outfile << "HYPERPERIOD = " << hyperperiod << " \n\n";

    // Simulate for one hyperperiod [0, hyperperiod)
    std::vector<Job> active_jobs;

    for (long long t = 0; t < hyperperiod; ++t) {
        // 1. Release newly arrived jobs at time t
        for (const auto& task : tasks) {
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job j;
                j.task_name = task.name;
                j.period = task.period;
                j.release_time = t;
                j.deadline = t + task.deadline;
                j.remaining_time = task.wcet;
                active_jobs.push_back(j);
            }
        }

        // 2. Check for deadline misses at start of cycle t
        std::vector<std::string> misses;
        for (const auto& j : active_jobs) {
            if (j.deadline == t && j.remaining_time > 0) {
                misses.push_back(j.task_name);
            }
        }
        std::sort(misses.begin(), misses.end());

        // 3. Select job to execute in cycle t
        int selected_idx = -1;
        for (size_t i = 0; i < active_jobs.size(); ++i) {
            if (active_jobs[i].remaining_time <= 0) continue;

            if (selected_idx == -1) {
                selected_idx = static_cast<int>(i);
                continue;
            }

            const Job& curr = active_jobs[i];
            const Job& best = active_jobs[selected_idx];

            if (algo == "rm") {
                if (curr.period != best.period) {
                    if (curr.period < best.period) selected_idx = static_cast<int>(i);
                } else if (curr.release_time != best.release_time) {
                    if (curr.release_time < best.release_time) selected_idx = static_cast<int>(i);
                } else {
                    if (curr.task_name < best.task_name) selected_idx = static_cast<int>(i);
                }
            } else { // edf
                if (curr.deadline != best.deadline) {
                    if (curr.deadline < best.deadline) selected_idx = static_cast<int>(i);
                } else if (curr.release_time != best.release_time) {
                    if (curr.release_time < best.release_time) selected_idx = static_cast<int>(i);
                } else {
                    if (curr.task_name < best.task_name) selected_idx = static_cast<int>(i);
                }
            }
        }

        std::string running_task = "";
        if (selected_idx != -1) {
            running_task = active_jobs[selected_idx].task_name;
            active_jobs[selected_idx].remaining_time -= 1;
        }

        // 4. Print cycle line matching the exact spacing specification
        std::string line = std::to_string(t) + " ";
        if (!running_task.empty()) {
            line += running_task + " ";
        }
        if (!misses.empty()) {
            line += " ";
            for (size_t m = 0; m < misses.size(); ++m) {
                if (m > 0) line += " ";
                line += "DEADLINE_MISS(" + misses[m] + ")";
            }
            line += " ";
        }
        outfile << line << "\n";

        // Stop simulation immediately if a deadline miss occurs
        if (!misses.empty()) {
            break;
        }
    }

    outfile.close();
    return 0;
}
```
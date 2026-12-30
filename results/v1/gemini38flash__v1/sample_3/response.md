An assumption made in this implementation:
- If two jobs have the same priority under RM (identical periods) or EDF (identical absolute deadlines), ties are resolved using First-Come-First-Served (FCFS) based on arrival time, followed by task order from the input file as a secondary tie-breaker. This matches the behavior of standard real-time schedulers and the reference trace provided in the specification.

Here are the complete source files and Makefile.

Makefile
```makefile
CXX = g++
CXXFLAGS = -std=c++17 -Wall -Wextra -O3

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
#include <algorithm>
#include <numeric>
#include <cmath>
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
    long long release_time;
    long long remaining_time;
    long long deadline; // absolute deadline: release_time + task.deadline
    long long period;
    long long arrival_seq;
};

// Helper to trim leading/trailing whitespace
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

// Check Response-Time Analysis for RM
static bool check_rm_rta(const std::vector<Task>& tasks) {
    // RM assigns fixed priority by period (shorter period = higher priority)
    // Ties are broken statically by input order
    std::vector<Task> sorted_tasks = tasks;
    std::sort(sorted_tasks.begin(), sorted_tasks.end(), [](const Task& a, const Task& b) {
        if (a.period != b.period) return a.period < b.period;
        return a.id < b.id;
    });

    for (size_t i = 0; i < sorted_tasks.size(); ++i) {
        long long R = sorted_tasks[i].wcet;
        while (true) {
            long long R_next = sorted_tasks[i].wcet;
            for (size_t j = 0; j < i; ++j) {
                long long num_arrivals = (R + sorted_tasks[j].period - 1) / sorted_tasks[j].period;
                R_next += num_arrivals * sorted_tasks[j].wcet;
            }

            if (R_next > sorted_tasks[i].deadline) {
                return false; // Deadline miss predicted by RTA
            }

            if (R_next == R) {
                // Converged and meets deadline
                break;
            }
            R = R_next;
        }
    }
    return true;
}

int main(int argc, char* argv[]) {
    std::string input_file;
    std::string algo;
    std::string output_file;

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
        std::cerr << "Missing required command line arguments.\n";
        return 1;
    }

    // Convert algorithm name to lowercase for checking
    std::string algo_lower = algo;
    std::transform(algo_lower.begin(), algo_lower.end(), algo_lower.begin(), ::tolower);
    bool is_rm = (algo_lower == "rm");
    bool is_edf = (algo_lower == "edf");

    if (!is_rm && !is_edf) {
        std::cerr << "Invalid algorithm. Must be 'rm' or 'edf'.\n";
        return 1;
    }

    // Parse input file
    std::ifstream in(input_file);
    if (!in.is_open()) {
        std::cerr << "Cannot open input file: " << input_file << "\n";
        return 1;
    }

    std::vector<Task> tasks;
    std::string line;
    int task_counter = 0;

    while (std::getline(in, line)) {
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
            t.id = task_counter++;
            t.name = tokens[0];
            t.phase = std::stoll(tokens[1]);
            t.period = std::stoll(tokens[2]);
            t.wcet = std::stoll(tokens[3]);
            t.deadline = std::stoll(tokens[4]);
            tasks.push_back(t);
        }
    }
    in.close();

    if (tasks.empty()) {
        std::cerr << "No tasks found in input file.\n";
        return 1;
    }

    // Calculate total utilization
    double U = 0.0;
    for (const auto& t : tasks) {
        U += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // Calculate hyperperiod (LCM of all periods)
    long long hyperperiod = tasks[0].period;
    for (size_t i = 1; i < tasks.size(); ++i) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // Schedulability analysis
    bool schedulable = false;
    double UB_rm = 0.0;

    if (is_rm) {
        double n = static_cast<double>(tasks.size());
        UB_rm = n * (std::pow(2.0, 1.0 / n) - 1.0);
        if (U <= 1.0 + 1e-9) {
            schedulable = check_rm_rta(tasks);
        } else {
            schedulable = false;
        }
    } else {
        // EDF schedulability test: U <= 1.0
        schedulable = (U <= 1.0 + 1e-9);
    }

    // Prepare output file
    std::ofstream out(output_file);
    if (!out.is_open()) {
        std::cerr << "Cannot open output file: " << output_file << "\n";
        return 1;
    }

    // Write header according to specification template
    out << (is_rm ? "RM" : "EDF") << "\n";
    out << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    out << std::fixed << std::setprecision(3);
    out << "U = " << U << "\n";
    if (is_rm) {
        out << "UB = " << UB_rm << "\n";
    } else {
        out << "UB = 1.0\n";
    }
    out << "HYPERPERIOD = " << hyperperiod << " \n\n";

    // Simulate for one hyperperiod: t = 0 .. hyperperiod - 1
    std::vector<Job> ready_jobs;
    long long arrival_seq_counter = 0;

    for (long long t = 0; t < hyperperiod; ++t) {
        // 1. Release jobs arriving at time t
        for (const auto& task : tasks) {
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job j;
                j.task_id = task.id;
                j.task_name = task.name;
                j.release_time = t;
                j.remaining_time = task.wcet;
                j.deadline = t + task.deadline;
                j.period = task.period;
                j.arrival_seq = arrival_seq_counter++;
                ready_jobs.push_back(j);
            }
        }

        // 2. Check for deadline misses occurring at time t
        std::vector<std::string> deadline_misses;
        for (const auto& j : ready_jobs) {
            if (j.deadline == t && j.remaining_time > 0) {
                deadline_misses.push_back(j.task_name);
            }
        }
        std::sort(deadline_misses.begin(), deadline_misses.end());
        deadline_misses.erase(std::unique(deadline_misses.begin(), deadline_misses.end()), deadline_misses.end());

        // 3. Select job with highest priority
        int best_idx = -1;
        for (size_t i = 0; i < ready_jobs.size(); ++i) {
            if (ready_jobs[i].remaining_time <= 0) continue;

            if (best_idx == -1) {
                best_idx = static_cast<int>(i);
                continue;
            }

            const auto& cand = ready_jobs[i];
            const auto& curr = ready_jobs[best_idx];

            if (is_rm) {
                // Rate-Monotonic Priority:
                // 1. Shorter period = higher priority
                // 2. Same period: lower task_id (input order)
                // 3. Same task: earlier release / arrival sequence
                if (cand.period != curr.period) {
                    if (cand.period < curr.period) best_idx = static_cast<int>(i);
                } else if (cand.task_id != curr.task_id) {
                    if (cand.task_id < curr.task_id) best_idx = static_cast<int>(i);
                } else {
                    if (cand.arrival_seq < curr.arrival_seq) best_idx = static_cast<int>(i);
                }
            } else {
                // Earliest Deadline First Priority:
                // 1. Earlier absolute deadline = higher priority
                // 2. Same deadline: FCFS (earlier release_time / arrival sequence)
                // 3. Same release: lower task_id
                if (cand.deadline != curr.deadline) {
                    if (cand.deadline < curr.deadline) best_idx = static_cast<int>(i);
                } else if (cand.release_time != curr.release_time) {
                    if (cand.release_time < curr.release_time) best_idx = static_cast<int>(i);
                } else if (cand.task_id != curr.task_id) {
                    if (cand.task_id < curr.task_id) best_idx = static_cast<int>(i);
                } else {
                    if (cand.arrival_seq < curr.arrival_seq) best_idx = static_cast<int>(i);
                }
            }
        }

        // 4. Execute the selected job for 1 time unit
        std::string running_task = "";
        if (best_idx != -1) {
            running_task = ready_jobs[best_idx].task_name;
            ready_jobs[best_idx].remaining_time -= 1;
        }

        // 5. Format and print the timeline entry for time t
        std::string out_line = std::to_string(t) + " ";
        if (!running_task.empty()) {
            out_line += running_task + " ";
        }
        if (!deadline_misses.empty()) {
            out_line += " ";
            for (const auto& miss_name : deadline_misses) {
                out_line += "DEADLINE_MISS(" + miss_name + ") ";
            }
        }
        out_line += "\n";
        out << out_line;

        // 6. Clean up completed jobs
        std::vector<Job> active_jobs;
        for (const auto& j : ready_jobs) {
            if (j.remaining_time > 0) {
                active_jobs.push_back(j);
            }
        }
        ready_jobs = std::move(active_jobs);
    }

    out.close();
    return 0;
}
```
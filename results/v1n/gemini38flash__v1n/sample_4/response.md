An assumption is made regarding simulation termination:
- **Assumption:** Simulation executes for one hyperperiod ($t = 0$ to $\text{HYPERPERIOD} - 1$) unless a deadline miss occurs. When a deadline miss occurs, the cycle where the miss occurred is simulated and printed (including `DEADLINE_MISS(Taskname)` for any active jobs whose absolute deadline was missed), and then the simulation terminates immediately, exactly matching the specification's `taskset.2.txt` example.

Makefile
```makefile
CXX = g++
CXXFLAGS = -O3 -Wall -Wextra -std=c++17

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
#include <string>
#include <vector>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <numeric>

// Data structure representing a task definition from the input file
struct Task {
    int id;
    std::string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
};

// Data structure representing an active job released by a task
struct Job {
    int task_id;
    std::string task_name;
    long long release_time;
    long long abs_deadline;
    long long remaining_time;
    long long period;
};

// Data structure representing one simulated time unit (cycle)
struct TimelineEntry {
    long long time;
    std::string task_name;
    std::vector<std::string> misses;
};

// Helper: Trim leading and trailing whitespace
static std::string trim(const std::string& str) {
    size_t first = str.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) return "";
    size_t last = str.find_last_not_of(" \t\r\n");
    return str.substr(first, (last - first + 1));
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

// Rate-Monotone priority comparison:
// 1. Shorter period has higher priority
// 2. Tie-break: FCFS (earlier release time)
// 3. Tie-break: Task ID (order in input file)
static bool rm_higher_priority(const Job& a, const Job& b) {
    if (a.period != b.period) {
        return a.period < b.period;
    }
    if (a.release_time != b.release_time) {
        return a.release_time < b.release_time;
    }
    return a.task_id < b.task_id;
}

// Earliest Deadline First priority comparison:
// 1. Earlier absolute deadline has higher priority
// 2. Tie-break: FCFS (earlier release time)
// 3. Tie-break: Task ID (order in input file)
static bool edf_higher_priority(const Job& a, const Job& b) {
    if (a.abs_deadline != b.abs_deadline) {
        return a.abs_deadline < b.abs_deadline;
    }
    if (a.release_time != b.release_time) {
        return a.release_time < b.release_time;
    }
    return a.task_id < b.task_id;
}

int main(int argc, char* argv[]) {
    std::string input_path;
    std::string algo_mode;
    std::string output_path;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "-i" && i + 1 < argc) {
            input_path = argv[++i];
        } else if (arg == "-e" && i + 1 < argc) {
            algo_mode = argv[++i];
        } else if (arg == "-o" && i + 1 < argc) {
            output_path = argv[++i];
        }
    }

    if (input_path.empty() || algo_mode.empty() || output_path.empty()) {
        std::cerr << "Usage: " << argv[0] << " -i <input_file> -e <rm|edf> -o <output_file>\n";
        return 1;
    }

    // Normalize algorithm string to lowercase
    std::transform(algo_mode.begin(), algo_mode.end(), algo_mode.begin(), ::tolower);
    bool is_rm = false;
    if (algo_mode == "rm") {
        is_rm = true;
    } else if (algo_mode == "edf") {
        is_rm = false;
    } else {
        std::cerr << "Unknown algorithm: " << algo_mode << ". Must be 'rm' or 'edf'.\n";
        return 1;
    }

    // Parse input file
    std::ifstream infile(input_path);
    if (!infile.is_open()) {
        std::cerr << "Failed to open input file: " << input_path << "\n";
        return 1;
    }

    std::vector<Task> tasks;
    std::string line;
    int task_counter = 0;

    while (std::getline(infile, line)) {
        std::string trimmed = trim(line);
        if (trimmed.empty()) continue;

        std::stringstream ss(trimmed);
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
    infile.close();

    if (tasks.empty()) {
        std::cerr << "No tasks found in input file.\n";
        return 1;
    }

    // Compute Hyperperiod = LCM of all task periods
    long long hyperperiod = tasks[0].period;
    for (size_t i = 1; i < tasks.size(); ++i) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // Compute total system utilization U
    double U = 0.0;
    for (const auto& t : tasks) {
        U += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // Compute Utilization Bound (UB)
    double UB = 0.0;
    size_t n = tasks.size();
    if (is_rm) {
        UB = static_cast<double>(n) * (std::pow(2.0, 1.0 / static_cast<double>(n)) - 1.0);
    } else {
        UB = 1.0;
    }

    // Simulation
    std::vector<Job> active_jobs;
    std::vector<TimelineEntry> timeline;
    bool schedulable = true;

    for (long long t = 0; t < hyperperiod; ++t) {
        // Step 1: Release any jobs arriving at current time t
        for (const auto& task : tasks) {
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job j;
                j.task_id = task.id;
                j.task_name = task.name;
                j.release_time = t;
                j.abs_deadline = t + task.deadline;
                j.remaining_time = task.wcet;
                j.period = task.period;
                active_jobs.push_back(j);
            }
        }

        // Step 2: Check for deadline misses at time t
        // Any job that hasn't completed and whose absolute deadline <= t has missed its deadline
        std::vector<std::string> misses;
        for (const auto& job : active_jobs) {
            if (job.remaining_time > 0 && job.abs_deadline <= t) {
                misses.push_back(job.task_name);
            }
        }

        // Sort deadline misses alphabetically by task name, removing duplicates
        std::sort(misses.begin(), misses.end());
        misses.erase(std::unique(misses.begin(), misses.end()), misses.end());

        // Step 3: Select the highest-priority job to execute during [t, t + 1)
        int selected_idx = -1;
        for (size_t i = 0; i < active_jobs.size(); ++i) {
            if (active_jobs[i].remaining_time > 0) {
                if (selected_idx == -1) {
                    selected_idx = static_cast<int>(i);
                } else {
                    bool higher = is_rm ? rm_higher_priority(active_jobs[i], active_jobs[selected_idx])
                                        : edf_higher_priority(active_jobs[i], active_jobs[selected_idx]);
                    if (higher) {
                        selected_idx = static_cast<int>(i);
                    }
                }
            }
        }

        // Step 4: Execute the selected job
        std::string scheduled_task = "";
        if (selected_idx != -1) {
            scheduled_task = active_jobs[selected_idx].task_name;
            active_jobs[selected_idx].remaining_time--;
        }

        // Step 5: Record timeline entry
        TimelineEntry entry;
        entry.time = t;
        entry.task_name = scheduled_task;
        entry.misses = misses;
        timeline.push_back(entry);

        // Step 6: If deadline miss occurred, mark not schedulable and terminate simulation
        if (!misses.empty()) {
            schedulable = false;
            break;
        }

        // Clean up completed jobs
        active_jobs.erase(
            std::remove_if(active_jobs.begin(), active_jobs.end(),
                           [](const Job& j) { return j.remaining_time <= 0; }),
            active_jobs.end());
    }

    // Check if any job misses deadline at t = hyperperiod
    if (schedulable) {
        for (const auto& job : active_jobs) {
            if (job.remaining_time > 0 && job.abs_deadline <= hyperperiod) {
                schedulable = false;
                break;
            }
        }
    }

    // Write output file according to the template
    std::ofstream outfile(output_path);
    if (!outfile.is_open()) {
        std::cerr << "Failed to open output file: " << output_path << "\n";
        return 1;
    }

    outfile << (is_rm ? "RM" : "EDF") << "\n";
    outfile << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";

    char buf[128];
    snprintf(buf, sizeof(buf), "U = %.3f", U);
    outfile << buf << "\n";

    if (is_rm) {
        snprintf(buf, sizeof(buf), "UB = %.3f", UB);
        outfile << buf << "\n";
    } else {
        outfile << "UB = 1.0\n";
    }

    outfile << "HYPERPERIOD = " << hyperperiod << " \n";
    outfile << "\n";

    for (const auto& entry : timeline) {
        std::string line_out;
        if (entry.task_name.empty()) {
            line_out = std::to_string(entry.time) + " ";
        } else {
            line_out = std::to_string(entry.time) + " " + entry.task_name + " ";
        }

        if (!entry.misses.empty()) {
            for (const auto& m : entry.misses) {
                line_out += " DEADLINE_MISS(" + m + ")";
            }
            line_out += " ";
        }

        outfile << line_out << "\n";
    }

    outfile.close();
    return 0;
}
```
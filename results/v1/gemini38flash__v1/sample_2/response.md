Makefile
```makefile
CXX = g++
CXXFLAGS = -std=c++17 -Wall -Wextra -O2

all: sched

sched: main.cpp
	$(CXX) $(CXXFLAGS) -o sched main.cpp

clean:
	rm -f sched
```

main.cpp
```cpp
#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <cmath>
#include <iomanip>
#include <algorithm>
#include <cctype>

struct Task {
    std::string name;
    long long phase = 0;
    long long period = 0;
    long long wcet = 0;
    long long deadline = 0; // relative deadline
    int id = 0;
};

struct Job {
    int id = 0;
    int task_id = 0;
    std::string task_name;
    long long period = 0;
    long long release_time = 0;
    long long absolute_deadline = 0;
    long long remaining_time = 0;
    bool miss_reported = false;
};

// Trim whitespace from start and end of a string
static std::string trim(const std::string& str) {
    size_t first = str.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) return "";
    size_t last = str.find_last_not_of(" \t\r\n");
    return str.substr(first, (last - first + 1));
}

// Convert string to lowercase
static std::string to_lower(std::string s) {
    for (char& c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return s;
}

// Greatest common divisor and Least common multiple
static long long gcd(long long a, long long b) {
    while (b != 0) {
        long long t = b;
        b = a % b;
        a = t;
    }
    return a;
}

static long long lcm(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcd(a, b)) * b;
}

// Response-Time Analysis (RTA) for Rate-Monotone Scheduling
static bool check_rm_schedulability(const std::vector<Task>& tasks) {
    int n = static_cast<int>(tasks.size());

    // Total utilization check: if U > 1, system is definitely unschedulable
    double u_total = 0.0;
    for (const auto& t : tasks) {
        u_total += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }
    if (u_total > 1.0 + 1e-9) {
        return false;
    }

    // Sort tasks in RM priority order (shorter period = higher priority, tie-breaker: task name)
    std::vector<Task> sorted_tasks = tasks;
    std::sort(sorted_tasks.begin(), sorted_tasks.end(), [](const Task& a, const Task& b) {
        if (a.period != b.period) return a.period < b.period;
        return a.name < b.name;
    });

    for (int i = 0; i < n; ++i) {
        long long c_i = sorted_tasks[i].wcet;
        long long d_i = sorted_tasks[i].deadline;
        long long r = c_i;

        while (true) {
            long long r_next = c_i;
            for (int j = 0; j < i; ++j) {
                long long p_j = sorted_tasks[j].period;
                long long c_j = sorted_tasks[j].wcet;
                long long ceil_val = (r + p_j - 1) / p_j;
                r_next += ceil_val * c_j;
            }

            if (r_next > d_i) {
                return false;
            }
            if (r_next == r) {
                break;
            }
            r = r_next;
        }
    }
    return true;
}

int main(int argc, char* argv[]) {
    std::string input_file;
    std::string algo;
    std::string output_file;

    // Parse command line arguments (-i, -e, -o in any order)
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

    std::string algo_lower = to_lower(algo);
    if (algo_lower != "rm" && algo_lower != "edf") {
        std::cerr << "Error: algorithm must be 'rm' or 'edf'\n";
        return 1;
    }

    // Read taskset from input file
    std::ifstream in(input_file);
    if (!in.is_open()) {
        std::cerr << "Error: cannot open input file " << input_file << "\n";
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
            t.name = tokens[0];
            t.phase = std::stoll(tokens[1]);
            t.period = std::stoll(tokens[2]);
            t.wcet = std::stoll(tokens[3]);
            t.deadline = std::stoll(tokens[4]);
            t.id = task_counter++;
            tasks.push_back(t);
        }
    }
    in.close();

    if (tasks.empty()) {
        std::cerr << "Error: no valid tasks found in input file\n";
        return 1;
    }

    // Compute hyperperiod as LCM of all task periods
    long long hyperperiod = tasks[0].period;
    for (size_t i = 1; i < tasks.size(); ++i) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // Compute total system utilization
    double u_total = 0.0;
    for (const auto& t : tasks) {
        u_total += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // Compute utilization bound and schedulability
    double ub = 0.0;
    bool schedulable = false;

    if (algo_lower == "rm") {
        int n = static_cast<int>(tasks.size());
        ub = n * (std::pow(2.0, 1.0 / n) - 1.0);
        schedulable = check_rm_schedulability(tasks);
    } else { // EDF
        ub = 1.0;
        schedulable = (u_total <= 1.0 + 1e-9);
    }

    // Open output file
    std::ofstream out(output_file);
    if (!out.is_open()) {
        std::cerr << "Error: cannot open output file " << output_file << "\n";
        return 1;
    }

    // Write header according to specification template
    if (algo_lower == "rm") {
        out << "RM\n";
    } else {
        out << "EDF\n";
    }

    out << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n");
    out << std::fixed << std::setprecision(3);
    out << "U = " << u_total << "\n";
    if (algo_lower == "rm") {
        out << "UB = " << ub << "\n";
    } else {
        out << "UB = 1.0\n";
    }
    // Trailing space on HYPERPERIOD line matches reference output format
    out << "HYPERPERIOD = " << hyperperiod << " \n\n";

    // Simulate for one hyperperiod: [0, hyperperiod - 1]
    std::vector<Job> active_jobs;
    int job_id_counter = 0;
    int prev_running_job_id = -1;

    for (long long t = 0; t < hyperperiod; ++t) {
        // 1. Check for deadline misses occurring at time t
        std::vector<std::string> missed_tasks;
        for (auto& job : active_jobs) {
            if (job.remaining_time > 0 && job.absolute_deadline == t && !job.miss_reported) {
                job.miss_reported = true;
                missed_tasks.push_back(job.task_name);
            }
        }
        std::sort(missed_tasks.begin(), missed_tasks.end());

        // 2. Release new jobs at time t
        for (const auto& task : tasks) {
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job j;
                j.id = job_id_counter++;
                j.task_id = task.id;
                j.task_name = task.name;
                j.period = task.period;
                j.release_time = t;
                j.absolute_deadline = t + task.deadline;
                j.remaining_time = task.wcet;
                j.miss_reported = false;
                active_jobs.push_back(j);
            }
        }

        // 3. Select job to execute in this time unit
        int selected_index = -1;
        if (algo_lower == "rm") {
            // RM Priority:
            // 1. Shorter period
            // 2. Task name (alphabetical)
            // 3. Release time (FIFO per task)
            for (size_t i = 0; i < active_jobs.size(); ++i) {
                if (active_jobs[i].remaining_time <= 0) continue;
                if (selected_index == -1) {
                    selected_index = static_cast<int>(i);
                } else {
                    const auto& candidate = active_jobs[i];
                    const auto& best = active_jobs[selected_index];
                    bool better = false;
                    if (candidate.period != best.period) {
                        better = (candidate.period < best.period);
                    } else if (candidate.task_name != best.task_name) {
                        better = (candidate.task_name < best.task_name);
                    } else if (candidate.release_time != best.release_time) {
                        better = (candidate.release_time < best.release_time);
                    } else {
                        better = (candidate.id < best.id);
                    }
                    if (better) selected_index = static_cast<int>(i);
                }
            }
        } else {
            // EDF Priority:
            // 1. Earlier absolute deadline
            // 2. Currently running job to avoid unnecessary context switches
            // 3. Earlier release time (FCFS)
            // 4. Task name (alphabetical)
            for (size_t i = 0; i < active_jobs.size(); ++i) {
                if (active_jobs[i].remaining_time <= 0) continue;
                if (selected_index == -1) {
                    selected_index = static_cast<int>(i);
                } else {
                    const auto& candidate = active_jobs[i];
                    const auto& best = active_jobs[selected_index];
                    bool better = false;
                    if (candidate.absolute_deadline != best.absolute_deadline) {
                        better = (candidate.absolute_deadline < best.absolute_deadline);
                    } else if (candidate.id == prev_running_job_id) {
                        better = true;
                    } else if (best.id == prev_running_job_id) {
                        better = false;
                    } else if (candidate.release_time != best.release_time) {
                        better = (candidate.release_time < best.release_time);
                    } else if (candidate.task_name != best.task_name) {
                        better = (candidate.task_name < best.task_name);
                    } else {
                        better = (candidate.id < best.id);
                    }
                    if (better) selected_index = static_cast<int>(i);
                }
            }
        }

        // 4. Execute the chosen job for 1 time unit
        std::string running_task_name = "";
        if (selected_index != -1) {
            running_task_name = active_jobs[selected_index].task_name;
            active_jobs[selected_index].remaining_time -= 1;
            prev_running_job_id = active_jobs[selected_index].id;
        } else {
            prev_running_job_id = -1;
        }

        // 5. Format and print the timeline output line
        // Follow exact instructor output spacing:
        // "<t> <task> " if task runs, "<t> " if idle, followed by " DEADLINE_MISS(...) " if any
        std::string line_out = std::to_string(t) + " ";
        if (!running_task_name.empty()) {
            line_out += running_task_name + " ";
        }
        if (!missed_tasks.empty()) {
            line_out += " ";
            for (size_t m = 0; m < missed_tasks.size(); ++m) {
                if (m > 0) line_out += " ";
                line_out += "DEADLINE_MISS(" + missed_tasks[m] + ")";
            }
            line_out += " ";
        }
        out << line_out << "\n";
    }

    out.close();
    return 0;
}
```
An assumption is made regarding deadline misses and simulation termination: in accordance with hard real-time systems theory and the provided example snippet for `taskset.2.txt`, when one or more jobs miss their deadline in cycle $t$, cycle $t$ is executed and printed along with `DEADLINE_MISS(...)`, and the simulation terminates immediately. Furthermore, a task set is deemed `SCHEDULABLE` if all jobs meet their deadlines throughout the hyperperiod simulation, and `NOT SCHEDULABLE` if any deadline miss occurs.

Makefile
```makefile
CXX = g++
CXXFLAGS = -std=c++17 -Wall -Wextra -O2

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
#include <string>
#include <vector>
#include <algorithm>
#include <iomanip>
#include <cmath>
#include <cctype>

using namespace std;

// Task definition
struct Task {
    string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
};

// Job definition for simulation
struct Job {
    int task_idx;
    string task_name;
    long long arrival_time;
    long long remaining_time;
    long long abs_deadline;
    long long period;
};

// Execution log entry for each time cycle
struct CycleLog {
    long long time_unit;
    string executed_task;
    vector<string> deadline_misses;
};

// Helper to trim leading/trailing whitespace
static string trim(const string& s) {
    size_t start = 0;
    while (start < s.size() && isspace(static_cast<unsigned char>(s[start]))) {
        start++;
    }
    size_t end = s.size();
    while (end > start && isspace(static_cast<unsigned char>(s[end - 1]))) {
        end--;
    }
    return s.substr(start, end - start);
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

// Comparison for Rate-Monotone (RM)
// Primary: shorter period
// Secondary: task name alphabetical
// Tertiary: arrival time (FIFO)
static bool rm_comparator(const Job* a, const Job* b) {
    if (a->period != b->period) {
        return a->period < b->period;
    }
    if (a->task_name != b->task_name) {
        return a->task_name < b->task_name;
    }
    return a->arrival_time < b->arrival_time;
}

// Comparison for Earliest Deadline First (EDF)
// Primary: earlier absolute deadline
// Secondary: arrival time (FIFO)
// Tertiary: task name alphabetical
static bool edf_comparator(const Job* a, const Job* b) {
    if (a->abs_deadline != b->abs_deadline) {
        return a->abs_deadline < b->abs_deadline;
    }
    if (a->arrival_time != b->arrival_time) {
        return a->arrival_time < b->arrival_time;
    }
    return a->task_name < b->task_name;
}

int main(int argc, char* argv[]) {
    string input_file;
    string algorithm_arg;
    string output_file;

    // Parse command line flags
    for (int i = 1; i < argc; ++i) {
        string arg = argv[i];
        if (arg == "-i" && i + 1 < argc) {
            input_file = argv[++i];
        } else if (arg == "-e" && i + 1 < argc) {
            algorithm_arg = argv[++i];
        } else if (arg == "-o" && i + 1 < argc) {
            output_file = argv[++i];
        }
    }

    if (input_file.empty() || algorithm_arg.empty() || output_file.empty()) {
        cerr << "Usage: " << argv[0] << " -i <input_file> -e <rm|edf> -o <output_file>" << endl;
        return 1;
    }

    string algo = algorithm_arg;
    for (char& c : algo) c = tolower(c);

    // Read tasks from input file
    ifstream fin(input_file);
    if (!fin.is_open()) {
        cerr << "Error: Could not open input file: " << input_file << endl;
        return 1;
    }

    vector<Task> tasks;
    string line;
    while (getline(fin, line)) {
        string trimmed = trim(line);
        if (trimmed.empty()) continue;

        stringstream ss(trimmed);
        string name_str, phase_str, period_str, wcet_str, deadline_str;

        if (getline(ss, name_str, ',') &&
            getline(ss, phase_str, ',') &&
            getline(ss, period_str, ',') &&
            getline(ss, wcet_str, ',') &&
            getline(ss, deadline_str)) {
            
            Task t;
            t.name = trim(name_str);
            t.phase = stoll(trim(phase_str));
            t.period = stoll(trim(period_str));
            t.wcet = stoll(trim(wcet_str));
            t.deadline = stoll(trim(deadline_str));
            tasks.push_back(t);
        }
    }
    fin.close();

    if (tasks.empty()) {
        cerr << "Error: No tasks found in input file." << endl;
        return 1;
    }

    int n = static_cast<int>(tasks.size());

    // Compute Hyperperiod = LCM of all task periods
    long long hyperperiod = tasks[0].period;
    for (size_t i = 1; i < tasks.size(); ++i) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // Compute Utilization U = sum(c_i / p_i)
    double total_utilization = 0.0;
    for (const auto& t : tasks) {
        total_utilization += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // Compute Utilization Bound (UB)
    double ub_val = 0.0;
    string ub_str;
    if (algo == "rm") {
        ub_val = static_cast<double>(n) * (pow(2.0, 1.0 / n) - 1.0);
        ostringstream oss;
        oss << fixed << setprecision(3) << ub_val;
        ub_str = oss.str();
    } else {
        // For EDF, UB is reported as 1.0
        ub_str = "1.0";
    }

    // Simulation structures
    vector<Job> active_jobs;
    vector<CycleLog> logs;
    bool schedulable = true;

    // Simulate cycle by cycle
    for (long long t = 0; t < hyperperiod; ++t) {
        CycleLog current_log;
        current_log.time_unit = t;
        current_log.executed_task = "";

        // 1. Check for deadline misses on active jobs whose deadline is exactly at current cycle t
        vector<string> misses_this_cycle;
        for (const auto& job : active_jobs) {
            if (job.abs_deadline == t && job.remaining_time > 0) {
                misses_this_cycle.push_back(job.task_name);
            }
        }

        // Sort deadline misses alphabetically by task name
        sort(misses_this_cycle.begin(), misses_this_cycle.end());
        misses_this_cycle.erase(unique(misses_this_cycle.begin(), misses_this_cycle.end()), misses_this_cycle.end());
        current_log.deadline_misses = misses_this_cycle;

        // 2. Release new jobs arriving at time t
        for (int i = 0; i < n; ++i) {
            if (t >= tasks[i].phase && (t - tasks[i].phase) % tasks[i].period == 0) {
                Job j;
                j.task_idx = i;
                j.task_name = tasks[i].name;
                j.arrival_time = t;
                j.remaining_time = tasks[i].wcet;
                j.abs_deadline = t + tasks[i].deadline;
                j.period = tasks[i].period;
                active_jobs.push_back(j);
            }
        }

        // 3. Schedule highest priority ready job
        Job* chosen_job = nullptr;
        for (auto& job : active_jobs) {
            if (job.remaining_time > 0) {
                if (chosen_job == nullptr) {
                    chosen_job = &job;
                } else {
                    bool higher_prio = false;
                    if (algo == "rm") {
                        higher_prio = rm_comparator(&job, chosen_job);
                    } else {
                        higher_prio = edf_comparator(&job, chosen_job);
                    }
                    if (higher_prio) {
                        chosen_job = &job;
                    }
                }
            }
        }

        if (chosen_job != nullptr) {
            current_log.executed_task = chosen_job->task_name;
            chosen_job->remaining_time--;
        }

        // Record log for this cycle
        logs.push_back(current_log);

        // Remove fully completed jobs
        active_jobs.erase(
            remove_if(active_jobs.begin(), active_jobs.end(), [](const Job& j) {
                return j.remaining_time <= 0;
            }),
            active_jobs.end()
        );

        // 4. If any deadline was missed, system is NOT SCHEDULABLE and simulation halts
        if (!misses_this_cycle.empty()) {
            schedulable = false;
            break;
        }
    }

    // Write output file
    ofstream fout(output_file);
    if (!fout.is_open()) {
        cerr << "Error: Could not open output file: " << output_file << endl;
        return 1;
    }

    // Header formatting
    fout << (algo == "rm" ? "RM" : "EDF") << "\n";
    fout << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    fout << "U = " << fixed << setprecision(3) << total_utilization << "\n";
    fout << "UB = " << ub_str << "\n";
    fout << "HYPERPERIOD = " << hyperperiod << " \n";
    fout << "\n";

    // Cycle-by-cycle schedule
    for (const auto& log : logs) {
        fout << log.time_unit << " ";
        if (!log.executed_task.empty()) {
            fout << log.executed_task << " ";
        }
        if (!log.deadline_misses.empty()) {
            fout << " ";
            for (const auto& miss : log.deadline_misses) {
                fout << "DEADLINE_MISS(" << miss << ") ";
            }
        }
        fout << "\n";
    }

    fout.close();
    return 0;
}
```
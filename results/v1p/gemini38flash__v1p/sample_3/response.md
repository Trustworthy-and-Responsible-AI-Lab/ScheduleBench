Makefile
```makefile
CXX = g++
CXXFLAGS = -O3 -Wall -Wextra -std=c++17

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched
```

sched.cpp
```cpp
#include <iostream>
#include <fstream>
#include <sstream>
#include <vector>
#include <string>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <cstring>
#include <cctype>

using namespace std;

// Real-Time Task Representation
struct Task {
    string name;
    long long phase;     // phi_i
    long long period;    // p_i
    long long wcet;      // c_i
    long long deadline;  // d_i
    int index;           // Definition order in the input file
};

// Real-Time Job Representation
struct Job {
    int id;
    int task_index;
    string task_name;
    long long release_time;
    long long deadline;       // Absolute deadline: release_time + task.deadline
    long long remaining_time; // Remaining execution time
};

// Greatest Common Divisor
long long gcd(long long a, long long b) {
    while (b) {
        long long t = b;
        b = a % b;
        a = t;
    }
    return a;
}

// Least Common Multiple
long long lcm(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcd(a, b)) * b;
}

// String trimming helpers
string trim(const string& s) {
    size_t start = 0;
    while (start < s.size() && (isspace((unsigned char)s[start]) || s[start] == '\r')) {
        start++;
    }
    size_t end = s.size();
    while (end > start && (isspace((unsigned char)s[end - 1]) || s[end - 1] == '\r')) {
        end--;
    }
    return s.substr(start, end - start);
}

// Assumption Notes:
// 1. Tie-breaking policy:
//    - For RM: Shorter period has higher priority. If periods are equal, task defined earlier
//      in the input file has higher priority. For jobs of the same task, earlier release (FIFO).
//    - For EDF: Earlier absolute deadline has higher priority. If absolute deadlines are equal,
//      earlier release time (FIFO) has higher priority. If release times are also equal,
//      task defined earlier in the input file has higher priority.
// 2. Deadline misses and execution:
//    - A deadline miss occurs at cycle t if an active job has absolute deadline == t and remaining > 0.
//    - Jobs that miss deadlines are not dropped; they remain in the queue and complete their execution.
//    - Deadline misses for a job are reported once, at the cycle t = job.deadline.
// 3. Schedulability verdict determination:
//    - As specified, a miss-free simulation of 1 hyperperiod proves schedulability when all phases are 0.
//    - With non-zero phases, the verdict is determined by checking for deadline misses up to
//      max(phi_i) + 2 * Hyperperiod (or if U > 1.0).
// 4. Output Formatting:
//    - Follows the reference template and sample files precisely:
//      - Algorithm name, verdict (SCHEDULABLE / NOT SCHEDULABLE), U (3 decimals),
//        UB (3 decimals for RM, "1.0" for EDF), HYPERPERIOD (with trailing space), empty line.
//      - Simulation trace: "<Time Unit> <Task Name or BLANK if empty> <DEADLINE_MISS(Task) if any>"
//      - Preserves the space formatting demonstrated in the public sample output files.

int main(int argc, char* argv[]) {
    string input_filename;
    string output_filename;
    string algo_str;

    // Parse command line arguments (-i, -e, -o in any order)
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "-i") == 0 && i + 1 < argc) {
            input_filename = argv[++i];
        } else if (strcmp(argv[i], "-e") == 0 && i + 1 < argc) {
            algo_str = argv[++i];
        } else if (strcmp(argv[i], "-o") == 0 && i + 1 < argc) {
            output_filename = argv[++i];
        }
    }

    if (input_filename.empty() || output_filename.empty() || algo_str.empty()) {
        cerr << "Usage: " << argv[0] << " -i <input_file> -e <rm|edf> -o <output_file>\n";
        return 1;
    }

    // Normalize algorithm string to uppercase
    for (auto& c : algo_str) {
        c = toupper((unsigned char)c);
    }
    if (algo_str != "RM" && algo_str != "EDF") {
        cerr << "Error: Algorithm must be 'rm' or 'edf'\n";
        return 1;
    }

    // Read input file
    ifstream infile(input_filename);
    if (!infile.is_open()) {
        cerr << "Error: Cannot open input file " << input_filename << "\n";
        return 1;
    }

    vector<Task> tasks;
    string line;
    int task_idx = 0;
    while (getline(infile, line)) {
        string clean_line = trim(line);
        if (clean_line.empty()) continue;

        stringstream ss(clean_line);
        string token;
        vector<string> tokens;
        while (getline(ss, token, ',')) {
            tokens.push_back(trim(token));
        }

        if (tokens.size() < 5) continue;

        Task t;
        t.name = tokens[0];
        t.phase = stoll(tokens[1]);
        t.period = stoll(tokens[2]);
        t.wcet = stoll(tokens[3]);
        t.deadline = stoll(tokens[4]);
        t.index = task_idx++;
        tasks.push_back(t);
    }
    infile.close();

    int n = (int)tasks.size();
    if (n == 0) {
        cerr << "Error: No tasks found in input file\n";
        return 1;
    }

    // Compute Hyperperiod = LCM of all periods
    long long hyperperiod = tasks[0].period;
    for (int i = 1; i < n; i++) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // Compute Utilization U = sum(c_i / p_i)
    double U = 0.0;
    for (const auto& t : tasks) {
        U += (double)t.wcet / (double)t.period;
    }

    // Compute Utilization Bound UB
    double UB_rm = (double)n * (std::pow(2.0, 1.0 / (double)n) - 1.0);

    // Determine simulation length for schedulability check
    long long max_phase = 0;
    for (const auto& t : tasks) {
        if (t.phase > max_phase) max_phase = t.phase;
    }
    long long sim_length = max_phase == 0 ? hyperperiod : (max_phase + 2 * hyperperiod);

    // Simulation Data Structures
    vector<Job> active_jobs;
    int job_counter = 0;
    bool has_deadline_miss = false;

    // Vectors to store output trace for cycle 0 to hyperperiod - 1
    vector<string> trace_tasks(hyperperiod, "");
    vector<vector<string>> trace_misses(hyperperiod);

    // Simulate cycle by cycle
    for (long long t = 0; t < sim_length; t++) {
        // 1. Check for deadline misses at start of cycle t
        vector<string> cycle_misses;
        for (const auto& job : active_jobs) {
            if (job.deadline == t && job.remaining_time > 0) {
                cycle_misses.push_back(job.task_name);
            }
        }

        if (!cycle_misses.empty()) {
            has_deadline_miss = true;
            sort(cycle_misses.begin(), cycle_misses.end());
            // Remove duplicates if any
            cycle_misses.erase(unique(cycle_misses.begin(), cycle_misses.end()), cycle_misses.end());
            if (t < hyperperiod) {
                trace_misses[t] = cycle_misses;
            }
        }

        // 2. Release new jobs at cycle t
        for (const auto& task : tasks) {
            if (t >= task.phase && ((t - task.phase) % task.period == 0)) {
                Job j;
                j.id = job_counter++;
                j.task_index = task.index;
                j.task_name = task.name;
                j.release_time = t;
                j.deadline = t + task.deadline;
                j.remaining_time = task.wcet;
                active_jobs.push_back(j);
            }
        }

        // 3. Scheduler chooses highest priority ready job
        int chosen_idx = -1;

        if (algo_str == "RM") {
            for (int i = 0; i < (int)active_jobs.size(); i++) {
                if (active_jobs[i].remaining_time <= 0) continue;
                if (chosen_idx == -1) {
                    chosen_idx = i;
                } else {
                    const auto& best_job = active_jobs[chosen_idx];
                    const auto& cur_job = active_jobs[i];
                    long long best_period = tasks[best_job.task_index].period;
                    long long cur_period = tasks[cur_job.task_index].period;

                    if (cur_period < best_period) {
                        chosen_idx = i;
                    } else if (cur_period == best_period) {
                        if (cur_job.task_index < best_job.task_index) {
                            chosen_idx = i;
                        } else if (cur_job.task_index == best_job.task_index) {
                            if (cur_job.release_time < best_job.release_time) {
                                chosen_idx = i;
                            }
                        }
                    }
                }
            }
        } else { // EDF
            for (int i = 0; i < (int)active_jobs.size(); i++) {
                if (active_jobs[i].remaining_time <= 0) continue;
                if (chosen_idx == -1) {
                    chosen_idx = i;
                } else {
                    const auto& best_job = active_jobs[chosen_idx];
                    const auto& cur_job = active_jobs[i];

                    if (cur_job.deadline < best_job.deadline) {
                        chosen_idx = i;
                    } else if (cur_job.deadline == best_job.deadline) {
                        if (cur_job.release_time < best_job.release_time) {
                            chosen_idx = i;
                        } else if (cur_job.release_time == best_job.release_time) {
                            if (cur_job.task_index < best_job.task_index) {
                                chosen_idx = i;
                            }
                        }
                    }
                }
            }
        }

        // 4. Execute chosen job
        if (chosen_idx != -1) {
            active_jobs[chosen_idx].remaining_time--;
            if (t < hyperperiod) {
                trace_tasks[t] = active_jobs[chosen_idx].task_name;
            }
            // Remove completed job
            if (active_jobs[chosen_idx].remaining_time == 0) {
                active_jobs.erase(active_jobs.begin() + chosen_idx);
            }
        }

        // If beyond hyperperiod and a miss occurred, verdict is known: can stop early
        if (t >= hyperperiod && has_deadline_miss) {
            break;
        }
    }

    // Determine Schedulability verdict
    // If utilization exceeds 1.0 (overloaded), system is not schedulable.
    // If any deadline miss occurred during simulation, system is not schedulable.
    bool schedulable = true;
    if (U > 1.0 + 1e-9 || has_deadline_miss) {
        schedulable = false;
    }

    // Open Output File
    ofstream outfile(output_filename);
    if (!outfile.is_open()) {
        cerr << "Error: Cannot open output file " << output_filename << "\n";
        return 1;
    }

    // Header formatting
    outfile << algo_str << "\n";
    outfile << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    outfile << fixed << setprecision(3);
    outfile << "U = " << U << "\n";
    if (algo_str == "RM") {
        outfile << "UB = " << UB_rm << "\n";
    } else {
        outfile << "UB = 1.0\n";
    }
    outfile << "HYPERPERIOD = " << hyperperiod << " \n";
    outfile << "\n"; // Empty line

    // Write trace for 1 Hyperperiod
    for (long long t = 0; t < hyperperiod; t++) {
        string line_out = to_string(t) + " ";
        if (!trace_tasks[t].empty()) {
            line_out += trace_tasks[t] + " ";
        }
        if (!trace_misses[t].empty()) {
            line_out += " ";
            for (size_t m = 0; m < trace_misses[t].size(); m++) {
                if (m > 0) line_out += " ";
                line_out += "DEADLINE_MISS(" + trace_misses[t][m] + ")";
            }
            line_out += " ";
        }
        outfile << line_out << "\n";
    }

    outfile.close();
    return 0;
}
```
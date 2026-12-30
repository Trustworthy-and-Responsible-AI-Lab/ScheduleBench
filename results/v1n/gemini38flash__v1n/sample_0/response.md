An assumption made is that if a deadline miss occurs, the simulator reports the deadline miss at that cycle (which executes the scheduled task) and then terminates the simulation, as shown in the taskset 2 example. Ties between jobs with the same deadline under EDF prioritize the currently running task (avoiding unnecessary preemption), followed by earlier release time (FCFS), followed by order of appearance in the input file.

Here is the complete implementation.

Makefile
```makefile
CXX = g++
CXXFLAGS = -O3 -Wall -Wextra -std=c++17

TARGET = sched
SRCS = sched.cpp

all: $(TARGET)

$(TARGET): $(SRCS)
	$(CXX) $(CXXFLAGS) -o $(TARGET) $(SRCS)

clean:
	rm -f $(TARGET)

.PHONY: all clean
```

sched.cpp
```cpp
#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <queue>
#include <cmath>
#include <iomanip>
#include <algorithm>
#include <cctype>
#include <cstdint>

using namespace std;

// Structure representing task specification parameters
struct Task {
    int id;                 // Order in input file
    string name;            // Task name
    long long phase;        // Initial offset (phi)
    long long period;       // Period (p)
    long long wcet;         // Worst-case execution time (c)
    long long deadline;     // Relative deadline (d)
};

// Structure representing an instantiated job of a task
struct Job {
    int task_id;
    string task_name;
    long long release_time;
    long long absolute_deadline;
    long long remaining_time;
    long long period;
};

// Trim whitespace from both ends of a string
static inline string trim(const string& s) {
    size_t start = s.find_first_not_of(" \t\r\n");
    if (start == string::npos) return "";
    size_t end = s.find_last_not_of(" \t\r\n");
    return s.substr(start, end - start + 1);
}

// Compute Greatest Common Divisor
static uint64_t gcd(uint64_t a, uint64_t b) {
    while (b) {
        a %= b;
        swap(a, b);
    }
    return a;
}

// Compute Least Common Multiple
static uint64_t lcm(uint64_t a, uint64_t b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcd(a, b)) * b;
}

int main(int argc, char* argv[]) {
    string input_file = "";
    string algo_str = "";
    string output_file = "";

    // Parse command line arguments in any order
    for (int i = 1; i < argc; ++i) {
        string arg = argv[i];
        if (arg == "-i" && i + 1 < argc) {
            input_file = argv[++i];
        } else if (arg == "-e" && i + 1 < argc) {
            algo_str = argv[++i];
        } else if (arg == "-o" && i + 1 < argc) {
            output_file = argv[++i];
        }
    }

    if (input_file.empty() || algo_str.empty() || output_file.empty()) {
        cerr << "Usage: " << argv[0] << " -i <input_file> -e <rm|edf> -o <output_file>" << endl;
        return 1;
    }

    // Normalize algorithm string to lowercase
    string algo_lower = algo_str;
    for (char &c : algo_lower) c = tolower(c);

    bool is_edf = false;
    if (algo_lower == "rm") {
        is_edf = false;
    } else if (algo_lower == "edf") {
        is_edf = true;
    } else {
        cerr << "Error: Unknown algorithm '" << algo_str << "'. Must be 'rm' or 'edf'." << endl;
        return 1;
    }

    // Read input file
    ifstream infile(input_file);
    if (!infile.is_open()) {
        cerr << "Error: Unable to open input file '" << input_file << "'" << endl;
        return 1;
    }

    vector<Task> tasks;
    string line;
    int task_counter = 0;
    while (getline(infile, line)) {
        string trimmed = trim(line);
        if (trimmed.empty()) continue;

        stringstream ss(trimmed);
        string token;
        vector<string> tokens;
        while (getline(ss, token, ',')) {
            tokens.push_back(trim(token));
        }

        if (tokens.size() == 5) {
            Task t;
            t.id = task_counter++;
            t.name = tokens[0];
            t.phase = stoll(tokens[1]);
            t.period = stoll(tokens[2]);
            t.wcet = stoll(tokens[3]);
            t.deadline = stoll(tokens[4]);
            tasks.push_back(t);
        }
    }
    infile.close();

    if (tasks.empty()) {
        cerr << "Error: No valid tasks found in input file." << endl;
        return 1;
    }

    // Calculate total utilization U
    double U = 0.0;
    for (const auto& t : tasks) {
        U += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // Calculate utilization bound UB
    int n = static_cast<int>(tasks.size());
    double ub_val = 0.0;
    if (!is_edf) {
        ub_val = n * (pow(2.0, 1.0 / n) - 1.0);
    }

    // Calculate Hyperperiod (LCM of periods)
    uint64_t hyperperiod = tasks[0].period;
    for (size_t i = 1; i < tasks.size(); ++i) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // Job queues for each task to guarantee FIFO execution per task
    vector<queue<Job>> task_queues(n);

    vector<string> schedule_lines;
    bool schedulable = true;
    int last_running_task_id = -1;

    // Simulate cycle by cycle up to hyperperiod
    for (uint64_t t = 0; t < hyperperiod; ++t) {
        // 1. Release jobs arriving at time t
        for (int i = 0; i < n; ++i) {
            if (static_cast<long long>(t) >= tasks[i].phase &&
                (static_cast<long long>(t) - tasks[i].phase) % tasks[i].period == 0) {
                Job j;
                j.task_id = tasks[i].id;
                j.task_name = tasks[i].name;
                j.release_time = static_cast<long long>(t);
                j.absolute_deadline = static_cast<long long>(t) + tasks[i].deadline;
                j.remaining_time = tasks[i].wcet;
                j.period = tasks[i].period;
                task_queues[i].push(j);
            }
        }

        // 2. Check for deadline misses at time t
        // A deadline miss occurs if an active job's absolute deadline <= t
        vector<string> misses;
        for (int i = 0; i < n; ++i) {
            if (!task_queues[i].empty()) {
                const Job& front_job = task_queues[i].front();
                if (front_job.absolute_deadline <= static_cast<long long>(t) && front_job.remaining_time > 0) {
                    misses.push_back(front_job.task_name);
                }
            }
        }
        sort(misses.begin(), misses.end());
        misses.erase(unique(misses.begin(), misses.end()), misses.end());

        // 3. Select the highest priority ready job
        int selected_task_id = -1;

        if (!is_edf) {
            // Rate-Monotone (RM): Static priority by period; ties broken by task input order
            for (int i = 0; i < n; ++i) {
                if (!task_queues[i].empty()) {
                    if (selected_task_id == -1) {
                        selected_task_id = i;
                    } else {
                        long long p_curr = tasks[i].period;
                        long long p_best = tasks[selected_task_id].period;
                        if (p_curr < p_best) {
                            selected_task_id = i;
                        } else if (p_curr == p_best) {
                            if (tasks[i].id < tasks[selected_task_id].id) {
                                selected_task_id = i;
                            }
                        }
                    }
                }
            }
        } else {
            // Earliest Deadline First (EDF): Dynamic priority by absolute deadline
            // Ties broken by: 1) currently running task, 2) earlier release time (FCFS), 3) task input order
            for (int i = 0; i < n; ++i) {
                if (!task_queues[i].empty()) {
                    if (selected_task_id == -1) {
                        selected_task_id = i;
                    } else {
                        const Job& j_curr = task_queues[i].front();
                        const Job& j_best = task_queues[selected_task_id].front();

                        if (j_curr.absolute_deadline < j_best.absolute_deadline) {
                            selected_task_id = i;
                        } else if (j_curr.absolute_deadline == j_best.absolute_deadline) {
                            if (i == last_running_task_id) {
                                selected_task_id = i;
                            } else if (selected_task_id == last_running_task_id) {
                                // Keep currently running task
                            } else if (j_curr.release_time < j_best.release_time) {
                                selected_task_id = i;
                            } else if (j_curr.release_time == j_best.release_time) {
                                if (tasks[i].id < tasks[selected_task_id].id) {
                                    selected_task_id = i;
                                }
                            }
                        }
                    }
                }
            }
        }

        // 4. Execute the chosen job for 1 time unit
        string executed_task_name = "";
        if (selected_task_id != -1) {
            Job& active_job = task_queues[selected_task_id].front();
            executed_task_name = active_job.task_name;
            active_job.remaining_time--;
            last_running_task_id = selected_task_id;

            if (active_job.remaining_time == 0) {
                task_queues[selected_task_id].pop();
                last_running_task_id = -1;
            }
        } else {
            last_running_task_id = -1;
        }

        // 5. Format cycle output line according to specification
        string out_line = to_string(t) + " ";
        if (!executed_task_name.empty()) {
            out_line += executed_task_name + " ";
        }
        if (!misses.empty()) {
            out_line += " ";
            for (const auto& m : misses) {
                out_line += "DEADLINE_MISS(" + m + ") ";
            }
        }
        schedule_lines.push_back(out_line);

        // 6. If any deadline was missed, stop simulation
        if (!misses.empty()) {
            schedulable = false;
            break;
        }
    }

    // Write output file
    ofstream outfile(output_file);
    if (!outfile.is_open()) {
        cerr << "Error: Unable to open output file '" << output_file << "'" << endl;
        return 1;
    }

    outfile << (is_edf ? "EDF" : "RM") << "\n";
    outfile << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    outfile << fixed << setprecision(3) << "U = " << U << "\n";
    if (is_edf) {
        outfile << "UB = 1.0\n";
    } else {
        outfile << fixed << setprecision(3) << "UB = " << ub_val << "\n";
    }
    outfile << "HYPERPERIOD = " << hyperperiod << " \n";
    outfile << "\n";

    for (const auto& l : schedule_lines) {
        outfile << l << "\n";
    }
    outfile.close();

    return 0;
}
```
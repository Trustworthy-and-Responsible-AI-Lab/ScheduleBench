Here is the complete, working solution implementing the real-time scheduling simulators for Rate-Monotonic (RM) and Earliest Deadline First (EDF) according to the specification.

### Assumptions
1. **Time Units & Granularity**: Discrete integer time units are assumed for simulation ($[t, t+1)$). Simulation runs for $t = 0, \dots, \text{HYPERPERIOD}-1$.
2. **EDF Schedulability Test**: Schedulability is determined by $U \le 1.0$, as specified in the handout.
3. **RM Schedulability Test**: While utilization bound $UB_n = n(2^{1/n}-1)$ is computed and displayed, the definitive schedulability classification uses Response-Time Analysis (RTA) with $hp(i)$ ordered by period (and task name as tie-breaker).
4. **Tie-breaking Policies**:
   - For RM: smaller period has higher priority. If periods are equal, task names are compared alphabetically.
   - For EDF: earlier absolute deadline has higher priority. If deadlines are equal, earlier job release time (FIFO) is prioritized. If release times are also equal, task names are compared alphabetically.
5. **Miss Handling**: Jobs that miss deadlines are not dropped; they remain in their task's FIFO queue and continue execution until their worst-case execution time requirement is satisfied. Deadline misses are reported at the cycle $t = d_{\text{job}}$ when the uncompleted job reaches its absolute deadline.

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
#include <deque>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <unistd.h>

using namespace std;

// Real-time task definition
struct Task {
    string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
    int id;
};

// Job instance released during simulation
struct Job {
    string task_name;
    int task_id;
    long long release_time;
    long long absolute_deadline;
    long long remaining_time;
};

// Helper: Trim leading and trailing whitespace
static string trim(const string& s) {
    size_t start = s.find_first_not_of(" \t\r\n");
    if (start == string::npos) return "";
    size_t end = s.find_last_not_of(" \t\r\n");
    return s.substr(start, end - start + 1);
}

// Helper: Split string by comma
static vector<string> split_comma(const string& s) {
    vector<string> tokens;
    stringstream ss(s);
    string item;
    while (getline(ss, item, ',')) {
        tokens.push_back(trim(item));
    }
    return tokens;
}

// Compute Greatest Common Divisor
static long long gcd(long long a, long long b) {
    while (b != 0) {
        long long t = b;
        b = a % b;
        a = t;
    }
    return a;
}

// Compute Least Common Multiple
static long long lcm(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcd(a, b)) * b;
}

int main(int argc, char* argv[]) {
    string input_file = "";
    string algo = "";
    string output_file = "";

    // Parse command line arguments
    int opt;
    while ((opt = getopt(argc, argv, "i:e:o:")) != -1) {
        switch (opt) {
            case 'i': input_file = optarg; break;
            case 'e': algo = optarg; break;
            case 'o': output_file = optarg; break;
            default:
                cerr << "Usage: " << argv[0] << " -i <input> -e <rm|edf> -o <output>\n";
                return 1;
        }
    }

    if (input_file.empty() || algo.empty() || output_file.empty()) {
        cerr << "Error: Missing required arguments.\n";
        return 1;
    }

    // Convert algorithm argument to lowercase
    transform(algo.begin(), algo.end(), algo.begin(), ::tolower);
    if (algo != "rm" && algo != "edf") {
        cerr << "Error: Algorithm must be 'rm' or 'edf'.\n";
        return 1;
    }

    // Read input file
    ifstream fin(input_file);
    if (!fin.is_open()) {
        cerr << "Error: Could not open input file " << input_file << "\n";
        return 1;
    }

    vector<Task> tasks;
    string line;
    int task_counter = 0;
    while (getline(fin, line)) {
        string trimmed = trim(line);
        if (trimmed.empty()) continue;
        vector<string> tokens = split_comma(trimmed);
        if (tokens.size() < 5) continue;

        Task t;
        t.name = tokens[0];
        t.phase = stoll(tokens[1]);
        t.period = stoll(tokens[2]);
        t.wcet = stoll(tokens[3]);
        t.deadline = stoll(tokens[4]);
        t.id = task_counter++;
        tasks.push_back(t);
    }
    fin.close();

    if (tasks.empty()) {
        cerr << "Error: No valid tasks found in input file.\n";
        return 1;
    }

    int n = tasks.size();

    // 1. Calculate system utilization (U)
    double U = 0.0;
    for (const auto& t : tasks) {
        U += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // 2. Calculate Hyperperiod (LCM of all task periods)
    long long hyperperiod = tasks[0].period;
    for (size_t i = 1; i < tasks.size(); ++i) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // 3. Schedulability analysis
    bool is_schedulable = false;
    double UB = 0.0;

    if (algo == "rm") {
        UB = static_cast<double>(n) * (pow(2.0, 1.0 / static_cast<double>(n)) - 1.0);

        // RM Response-Time Analysis (RTA)
        // Sort tasks by priority: shorter period first, tie-break by name
        vector<Task> sorted_tasks = tasks;
        sort(sorted_tasks.begin(), sorted_tasks.end(), [](const Task& a, const Task& b) {
            if (a.period != b.period) return a.period < b.period;
            return a.name < b.name;
        });

        if (U > 1.0 + 1e-9) {
            is_schedulable = false;
        } else {
            is_schedulable = true;
            for (size_t i = 0; i < sorted_tasks.size(); ++i) {
                long long R = sorted_tasks[i].wcet;
                while (true) {
                    long long R_next = sorted_tasks[i].wcet;
                    for (size_t j = 0; j < i; ++j) {
                        long long ceil_term = (R + sorted_tasks[j].period - 1) / sorted_tasks[j].period;
                        R_next += ceil_term * sorted_tasks[j].wcet;
                    }
                    if (R_next > sorted_tasks[i].deadline) {
                        is_schedulable = false;
                        break;
                    }
                    if (R_next == R) {
                        break;
                    }
                    R = R_next;
                }
                if (!is_schedulable) break;
            }
        }
    } else { // edf
        UB = 1.0;
        is_schedulable = (U <= 1.0 + 1e-9);
    }

    // 4. Open output file and write header
    ofstream fout(output_file);
    if (!fout.is_open()) {
        cerr << "Error: Could not open output file " << output_file << "\n";
        return 1;
    }

    if (algo == "rm") {
        fout << "RM\n";
    } else {
        fout << "EDF\n";
    }
    fout << (is_schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";

    char buf[128];
    snprintf(buf, sizeof(buf), "U = %.3f\n", U);
    fout << buf;

    if (algo == "rm") {
        snprintf(buf, sizeof(buf), "UB = %.3f\n", UB);
        fout << buf;
    } else {
        fout << "UB = 1.0\n";
    }

    fout << "HYPERPERIOD = " << hyperperiod << " \n\n";

    // 5. Discrete-event simulation for one hyperperiod [0, hyperperiod - 1]
    vector<deque<Job>> task_queues(n);

    for (long long t = 0; t < hyperperiod; ++t) {
        // Step 5a: Release jobs arriving at time t
        for (int i = 0; i < n; ++i) {
            if (t >= tasks[i].phase && (t - tasks[i].phase) % tasks[i].period == 0) {
                Job j;
                j.task_name = tasks[i].name;
                j.task_id = i;
                j.release_time = t;
                j.absolute_deadline = t + tasks[i].deadline;
                j.remaining_time = tasks[i].wcet;
                task_queues[i].push_back(j);
            }
        }

        // Step 5b: Check for deadline misses occurring at time t
        vector<string> misses;
        for (int i = 0; i < n; ++i) {
            for (const auto& job : task_queues[i]) {
                if (job.absolute_deadline == t && job.remaining_time > 0) {
                    misses.push_back(tasks[i].name);
                }
            }
        }
        sort(misses.begin(), misses.end());

        // Step 5c: Select job to execute
        int best_task = -1;
        for (int i = 0; i < n; ++i) {
            if (task_queues[i].empty()) continue;

            if (best_task == -1) {
                best_task = i;
            } else {
                const Job& cand = task_queues[i].front();
                const Job& curr = task_queues[best_task].front();

                if (algo == "rm") {
                    // Priority by period; tie-break by name
                    if (tasks[i].period < tasks[best_task].period) {
                        best_task = i;
                    } else if (tasks[i].period == tasks[best_task].period) {
                        if (tasks[i].name < tasks[best_task].name) {
                            best_task = i;
                        }
                    }
                } else { // edf
                    // Priority by absolute deadline; tie-break by release time, then name
                    if (cand.absolute_deadline < curr.absolute_deadline) {
                        best_task = i;
                    } else if (cand.absolute_deadline == curr.absolute_deadline) {
                        if (cand.release_time < curr.release_time) {
                            best_task = i;
                        } else if (cand.release_time == curr.release_time) {
                            if (tasks[i].name < tasks[best_task].name) {
                                best_task = i;
                            }
                        }
                    }
                }
            }
        }

        // Step 5d: Execute selected job
        string running_task = "";
        if (best_task != -1) {
            Job& active_job = task_queues[best_task].front();
            running_task = active_job.task_name;
            active_job.remaining_time--;
            if (active_job.remaining_time == 0) {
                task_queues[best_task].pop_front();
            }
        }

        // Step 5e: Format output line
        string out_line = to_string(t) + " ";
        if (!running_task.empty()) {
            out_line += running_task + " ";
        }
        if (!misses.empty()) {
            out_line += " ";
            for (size_t m = 0; m < misses.size(); ++m) {
                if (m > 0) out_line += " ";
                out_line += "DEADLINE_MISS(" + misses[m] + ")";
            }
            out_line += " ";
        }
        fout << out_line << "\n";
    }

    fout.close();
    return 0;
}
```
Makefile
```makefile
CXX = g++
CXXFLAGS = -Wall -Wextra -O2 -std=c++17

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
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <cctype>

using namespace std;

// Structure representing a real-time task specification
struct Task {
    string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
    int input_index;
};

// Structure representing an instantiated job of a task
struct Job {
    int task_index;
    string task_name;
    long long arrival_time;
    long long deadline;
    long long remaining_time;
    long long initial_wcet;
    bool deadline_miss_reported;
};

// Helper: Trim leading and trailing whitespace from string
static inline string trim(const string& s) {
    size_t start = s.find_first_not_of(" \t\r\n");
    if (start == string::npos) return "";
    size_t end = s.find_last_not_of(" \t\r\n");
    return s.substr(start, end - start + 1);
}

// Helper: Greatest Common Divisor
static long long gcd(long long a, long long b) {
    while (b != 0) {
        long long temp = a % b;
        a = b;
        b = temp;
    }
    return a;
}

// Helper: Least Common Multiple
static long long lcm(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcd(a, b)) * b;
}

// Response-Time Analysis (RTA) for Rate-Monotone Scheduling
// Assumption: Priorities are assigned by shorter period, with ties broken by input order.
// Assumes worst-case synchronous arrival (critical instant) as per standard RTA.
static bool check_rm_schedulability(const vector<Task>& tasks) {
    int n = static_cast<int>(tasks.size());
    if (n == 0) return true;

    // Create priority ranking: shorter period -> higher priority; tie-break: lower input_index
    vector<int> prio_order(n);
    for (int i = 0; i < n; ++i) prio_order[i] = i;

    sort(prio_order.begin(), prio_order.end(), [&](int a, int b) {
        if (tasks[a].period != tasks[b].period) {
            return tasks[a].period < tasks[b].period;
        }
        return tasks[a].input_index < tasks[b].input_index;
    });

    for (int i = 0; i < n; ++i) {
        int curr_idx = prio_order[i];
        long long c_i = tasks[curr_idx].wcet;
        long long d_i = tasks[curr_idx].deadline;

        long long R = c_i;
        while (true) {
            long long next_R = c_i;
            for (int j = 0; j < i; ++j) {
                int hp_idx = prio_order[j];
                long long p_j = tasks[hp_idx].period;
                long long c_j = tasks[hp_idx].wcet;
                long long count = (R + p_j - 1) / p_j; // ceil(R / p_j)
                next_R += count * c_j;
            }

            if (next_R > d_i) {
                return false; // Deadline exceeded
            }
            if (next_R == R) {
                break; // Converged and R <= d_i
            }
            R = next_R;
        }
    }

    return true;
}

int main(int argc, char* argv[]) {
    string input_path = "";
    string algo_str = "";
    string output_path = "";

    // Parse command line arguments (-i, -e, -o in any order)
    for (int i = 1; i < argc; ++i) {
        string arg = argv[i];
        if (arg == "-i" && i + 1 < argc) {
            input_path = argv[++i];
        } else if (arg == "-e" && i + 1 < argc) {
            algo_str = argv[++i];
        } else if (arg == "-o" && i + 1 < argc) {
            output_path = argv[++i];
        }
    }

    if (input_path.empty() || algo_str.empty() || output_path.empty()) {
        cerr << "Usage: " << argv[0] << " -i <input_file> -e <rm|edf> -o <output_file>" << endl;
        return 1;
    }

    string algo_upper = algo_str;
    for (char& c : algo_upper) c = toupper(static_cast<unsigned char>(c));

    if (algo_upper != "RM" && algo_upper != "EDF") {
        cerr << "Error: Scheduling algorithm must be 'rm' or 'edf'" << endl;
        return 1;
    }

    // Read input file
    ifstream fin(input_path);
    if (!fin.is_open()) {
        cerr << "Error: Unable to open input file: " << input_path << endl;
        return 1;
    }

    vector<Task> tasks;
    string line;
    int task_counter = 0;
    while (getline(fin, line)) {
        string trimmed = trim(line);
        if (trimmed.empty()) continue;

        stringstream ss(trimmed);
        string name_str, phi_str, p_str, c_str, d_str;

        if (getline(ss, name_str, ',') &&
            getline(ss, phi_str, ',') &&
            getline(ss, p_str, ',') &&
            getline(ss, c_str, ',') &&
            getline(ss, d_str)) {
            
            Task t;
            t.name = trim(name_str);
            t.phase = stoll(trim(phi_str));
            t.period = stoll(trim(p_str));
            t.wcet = stoll(trim(c_str));
            t.deadline = stoll(trim(d_str));
            t.input_index = task_counter++;
            tasks.push_back(t);
        }
    }
    fin.close();

    if (tasks.empty()) {
        cerr << "Error: No tasks loaded from input file" << endl;
        return 1;
    }

    int n = static_cast<int>(tasks.size());

    // Compute Hyperperiod = LCM of all periods
    long long hyperperiod = tasks[0].period;
    for (int i = 1; i < n; ++i) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // Compute Total Utilization U
    double U = 0.0;
    for (int i = 0; i < n; ++i) {
        U += static_cast<double>(tasks[i].wcet) / static_cast<double>(tasks[i].period);
    }

    // Schedulability Tests
    bool schedulable = false;
    double UB_val = 0.0;

    if (algo_upper == "RM") {
        UB_val = static_cast<double>(n) * (pow(2.0, 1.0 / static_cast<double>(n)) - 1.0);
        // Under RM, RTA is exact for synchronous tasksets and sufficient for arbitrary phases
        schedulable = check_rm_schedulability(tasks);
    } else {
        // EDF Schedulability: U <= 1.0
        UB_val = 1.0;
        schedulable = (U <= 1.0000000001);
    }

    // Prepare Output File
    ofstream fout(output_path);
    if (!fout.is_open()) {
        cerr << "Error: Unable to open output file: " << output_path << endl;
        return 1;
    }

    // Print Header
    // Note: Retaining trailing spaces where sample outputs consistently format them
    fout << algo_upper << "\n";
    fout << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    fout << fixed << setprecision(3);
    fout << "U = " << U << "\n";
    if (algo_upper == "RM") {
        fout << "UB = " << UB_val << "\n";
    } else {
        fout << "UB = 1.0\n";
    }
    fout << "HYPERPERIOD = " << hyperperiod << " \n\n";

    // Simulation over [0, hyperperiod)
    vector<Job> job_pool;
    int last_running_job_idx = -1;

    for (long long t = 0; t < hyperperiod; ++t) {
        // 1. Release new jobs at time t
        for (int i = 0; i < n; ++i) {
            if (t >= tasks[i].phase && (t - tasks[i].phase) % tasks[i].period == 0) {
                Job j;
                j.task_index = i;
                j.task_name = tasks[i].name;
                j.arrival_time = t;
                j.deadline = t + tasks[i].deadline;
                j.remaining_time = tasks[i].wcet;
                j.initial_wcet = tasks[i].wcet;
                j.deadline_miss_reported = false;
                job_pool.push_back(j);
            }
        }

        // 2. Check for deadline misses occurring at cycle t
        // A job misses its deadline if its absolute deadline equals t and it is not completed.
        vector<string> misses;
        for (size_t k = 0; k < job_pool.size(); ++k) {
            if (job_pool[k].remaining_time > 0 && job_pool[k].deadline == t && !job_pool[k].deadline_miss_reported) {
                misses.push_back(job_pool[k].task_name);
                job_pool[k].deadline_miss_reported = true;
            }
        }
        sort(misses.begin(), misses.end());

        // 3. Select which job to execute
        // FIFO order per task: only the oldest unfinished job of any task is eligible to run
        vector<int> eligible_jobs;
        vector<bool> task_has_eligible_job(n, false);

        for (size_t k = 0; k < job_pool.size(); ++k) {
            if (job_pool[k].remaining_time > 0) {
                int tidx = job_pool[k].task_index;
                if (!task_has_eligible_job[tidx]) {
                    task_has_eligible_job[tidx] = true;
                    eligible_jobs.push_back(static_cast<int>(k));
                }
            }
        }

        int selected_job_idx = -1;

        if (!eligible_jobs.empty()) {
            if (algo_upper == "RM") {
                // Rate-Monotone: static priority based on shorter period, tie-broken by input index
                selected_job_idx = eligible_jobs[0];
                for (size_t k = 1; k < eligible_jobs.size(); ++k) {
                    int cand_idx = eligible_jobs[k];
                    int curr_tidx = job_pool[selected_job_idx].task_index;
                    int cand_tidx = job_pool[cand_idx].task_index;

                    bool cand_is_higher = false;
                    if (tasks[cand_tidx].period != tasks[curr_tidx].period) {
                        cand_is_higher = tasks[cand_tidx].period < tasks[curr_tidx].period;
                    } else {
                        cand_is_higher = tasks[cand_tidx].input_index < tasks[curr_tidx].input_index;
                    }

                    if (cand_is_higher) {
                        selected_job_idx = cand_idx;
                    }
                }
            } else {
                // EDF: dynamic priority based on earliest absolute deadline
                // Tie-breaking assumption:
                // 1. If currently running job is still eligible and shares the earliest deadline, avoid preemption.
                // 2. Otherwise, earlier arrival time (FCFS).
                // 3. Otherwise, lower task input index.
                long long min_d = job_pool[eligible_jobs[0]].deadline;
                for (int e_idx : eligible_jobs) {
                    if (job_pool[e_idx].deadline < min_d) {
                        min_d = job_pool[e_idx].deadline;
                    }
                }

                // Check if last running job is eligible and has the minimum deadline
                bool last_still_optimal = false;
                if (last_running_job_idx != -1 && job_pool[last_running_job_idx].remaining_time > 0) {
                    if (find(eligible_jobs.begin(), eligible_jobs.end(), last_running_job_idx) != eligible_jobs.end()) {
                        if (job_pool[last_running_job_idx].deadline == min_d) {
                            selected_job_idx = last_running_job_idx;
                            last_still_optimal = true;
                        }
                    }
                }

                if (!last_still_optimal) {
                    int best_idx = -1;
                    for (int cand_idx : eligible_jobs) {
                        if (job_pool[cand_idx].deadline != min_d) continue;

                        if (best_idx == -1) {
                            best_idx = cand_idx;
                        } else {
                            if (job_pool[cand_idx].arrival_time != job_pool[best_idx].arrival_time) {
                                if (job_pool[cand_idx].arrival_time < job_pool[best_idx].arrival_time) {
                                    best_idx = cand_idx;
                                }
                            } else {
                                int cand_tidx = job_pool[cand_idx].task_index;
                                int best_tidx = job_pool[best_idx].task_index;
                                if (tasks[cand_tidx].input_index < tasks[best_tidx].input_index) {
                                    best_idx = cand_idx;
                                }
                            }
                        }
                    }
                    selected_job_idx = best_idx;
                }
            }
        }

        // 4. Execute the selected job
        string executed_task = "";
        if (selected_job_idx != -1) {
            executed_task = job_pool[selected_job_idx].task_name;
            job_pool[selected_job_idx].remaining_time--;
            last_running_job_idx = selected_job_idx;
        } else {
            last_running_job_idx = -1;
        }

        // 5. Output timeline row for cycle t
        // Template: <Time Unit> <Task Name or BLANK if empty> <DEADLINE_MISS(Taskname) if any>
        // Formatting adheres strictly to public sample test patterns
        if (misses.empty()) {
            if (!executed_task.empty()) {
                fout << t << " " << executed_task << " \n";
            } else {
                fout << t << " \n";
            }
        } else {
            string miss_str = "";
            for (size_t m = 0; m < misses.size(); ++m) {
                if (m > 0) miss_str += " ";
                miss_str += "DEADLINE_MISS(" + misses[m] + ")";
            }

            if (!executed_task.empty()) {
                fout << t << " " << executed_task << "  " << miss_str << " \n";
            } else {
                fout << t << "   " << miss_str << " \n";
            }
        }
    }

    fout.close();
    return 0;
}
```
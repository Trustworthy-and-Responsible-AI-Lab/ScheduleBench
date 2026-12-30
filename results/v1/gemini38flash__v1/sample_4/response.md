An end-to-end real-time scheduling simulator implementing Rate-Monotone (RM) and Earliest Deadline First (EDF) schedulers is provided below.

### Design Decisions and Assumptions
1. **Tie-breaking policy**:
   - For **RM**: Tasks with smaller periods have higher priority. If periods are identical, task names are compared lexicographically (`T1 < T2`). Within the same task, jobs are dispatched in FIFO order (earliest release time).
   - For **EDF**: Jobs with earlier absolute deadlines have higher priority. Ties are broken first by earliest release time (arrival time), then lexicographically by task name.
2. **Deadline Miss Handling**:
   - Deadline misses are checked at each integer cycle $t$ for all uncompleted active jobs with `absolute_deadline == t`.
   - Jobs are not aborted upon missing a deadline; they continue to execute until their worst-case execution time requirement is satisfied.
   - When multiple deadline misses occur in the same cycle, they are reported alphabetically by task name.
3. **Schedulability Analysis**:
   - For **RM**: Total utilization $U$ and utilization bound $UB_n = n(2^{1/n}-1)$ are computed. Schedulability is determined by synchronous response-time analysis (RTA) for each task against its relative deadline ($R_i \le D_i$).
   - For **EDF**: Schedulability is determined by system utilization ($U \le 1.0$).
4. **Hyperperiod**:
   - Computed as the Least Common Multiple (LCM) of all task periods. The simulation runs for exactly $H$ cycles, indexed from $0$ to $H-1$.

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
#include <numeric>
#include <cmath>
#include <iomanip>
#include <algorithm>
#include <getopt.h>

struct Task {
    std::string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
    int id;
};

struct Job {
    int task_id;
    std::string task_name;
    long long release_time;
    long long absolute_deadline;
    long long remaining_time;
    long long period;
    bool missed_deadline_reported;
    long long job_id;
};

static std::string trim(const std::string& str) {
    size_t first = str.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) return "";
    size_t last = str.find_last_not_of(" \t\r\n");
    return str.substr(first, (last - first + 1));
}

static long long gcd(long long a, long long b) {
    while (b != 0) {
        long long temp = b;
        b = a % b;
        a = temp;
    }
    return a;
}

static long long lcm(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcd(a, b)) * b;
}

int main(int argc, char* argv[]) {
    std::string input_file = "";
    std::string output_file = "";
    std::string algorithm = "";

    int opt;
    while ((opt = getopt(argc, argv, "i:e:o:")) != -1) {
        switch (opt) {
            case 'i':
                input_file = optarg;
                break;
            case 'e':
                algorithm = optarg;
                break;
            case 'o':
                output_file = optarg;
                break;
            default:
                std::cerr << "Usage: " << argv[0] << " -i <input> -e <rm|edf> -o <output>\n";
                return 1;
        }
    }

    if (input_file.empty() || algorithm.empty() || output_file.empty()) {
        std::cerr << "Error: Missing required arguments.\n";
        return 1;
    }

    std::transform(algorithm.begin(), algorithm.end(), algorithm.begin(), ::tolower);
    if (algorithm != "rm" && algorithm != "edf") {
        std::cerr << "Error: Algorithm must be 'rm' or 'edf'.\n";
        return 1;
    }

    std::ifstream in(input_file);
    if (!in.is_open()) {
        std::cerr << "Error: Could not open input file: " << input_file << "\n";
        return 1;
    }

    std::vector<Task> tasks;
    std::string line;
    int task_counter = 0;

    while (std::getline(in, line)) {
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
        std::cerr << "Error: No tasks found in input file.\n";
        return 1;
    }

    // Compute Hyperperiod
    long long hyperperiod = tasks[0].period;
    for (size_t i = 1; i < tasks.size(); ++i) {
        hyperperiod = lcm(hyperperiod, tasks[i].period);
    }

    // Compute Total Utilization
    double U = 0.0;
    for (const auto& t : tasks) {
        U += static_cast<double>(t.wcet) / static_cast<double>(t.period);
    }

    // Schedulability Tests
    bool schedulable = false;
    double UB_rm = 0.0;

    if (algorithm == "rm") {
        double n = static_cast<double>(tasks.size());
        UB_rm = n * (std::pow(2.0, 1.0 / n) - 1.0);

        if (U > 1.0 + 1e-9) {
            schedulable = false;
        } else {
            // Rate-Monotonic Response-Time Analysis
            std::vector<Task> rm_sorted = tasks;
            std::sort(rm_sorted.begin(), rm_sorted.end(), [](const Task& a, const Task& b) {
                if (a.period != b.period) return a.period < b.period;
                return a.name < b.name;
            });

            schedulable = true;
            for (size_t i = 0; i < rm_sorted.size(); ++i) {
                long long R = rm_sorted[i].wcet;
                while (true) {
                    long long R_next = rm_sorted[i].wcet;
                    for (size_t j = 0; j < i; ++j) {
                        long long ceil_val = (R + rm_sorted[j].period - 1) / rm_sorted[j].period;
                        R_next += ceil_val * rm_sorted[j].wcet;
                    }
                    if (R_next > rm_sorted[i].deadline) {
                        schedulable = false;
                        break;
                    }
                    if (R_next == R) {
                        break;
                    }
                    R = R_next;
                }
                if (!schedulable) break;
            }
        }
    } else { // EDF
        schedulable = (U <= 1.0 + 1e-9);
    }

    std::ofstream out(output_file);
    if (!out.is_open()) {
        std::cerr << "Error: Could not open output file: " << output_file << "\n";
        return 1;
    }

    // Write Header Block
    if (algorithm == "rm") {
        out << "RM\n";
        out << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n");
        out << "U = " << std::fixed << std::setprecision(3) << U << "\n";
        out << "UB = " << std::fixed << std::setprecision(3) << UB_rm << "\n";
        out << "HYPERPERIOD = " << hyperperiod << " \n\n";
    } else {
        out << "EDF\n";
        out << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n");
        out << "U = " << std::fixed << std::setprecision(3) << U << "\n";
        out << "UB = 1.0\n";
        out << "HYPERPERIOD = " << hyperperiod << " \n\n";
    }

    // Discrete Event Simulation for one Hyperperiod
    std::vector<Job> active_jobs;
    long long next_job_id = 0;

    for (long long t = 0; t < hyperperiod; ++t) {
        // 1. Release new jobs at time t
        for (const auto& task : tasks) {
            if (t >= task.phase && (t - task.phase) % task.period == 0) {
                Job job;
                job.task_id = task.id;
                job.task_name = task.name;
                job.release_time = t;
                job.absolute_deadline = t + task.deadline;
                job.remaining_time = task.wcet;
                job.period = task.period;
                job.missed_deadline_reported = false;
                job.job_id = next_job_id++;
                active_jobs.push_back(job);
            }
        }

        // 2. Detect deadline misses occurring at time t
        std::vector<std::string> misses_this_cycle;
        for (auto& job : active_jobs) {
            if (job.absolute_deadline == t && job.remaining_time > 0 && !job.missed_deadline_reported) {
                job.missed_deadline_reported = true;
                misses_this_cycle.push_back(job.task_name);
            }
        }
        std::sort(misses_this_cycle.begin(), misses_this_cycle.end());

        // 3. Select highest-priority job to run in cycle [t, t+1)
        int selected_idx = -1;
        for (size_t i = 0; i < active_jobs.size(); ++i) {
            if (active_jobs[i].remaining_time <= 0) continue;

            if (selected_idx == -1) {
                selected_idx = static_cast<int>(i);
                continue;
            }

            const Job& curr = active_jobs[i];
            const Job& best = active_jobs[selected_idx];

            if (algorithm == "rm") {
                // RM Priority: shorter period > alphabetical task name > FIFO arrival > job_id
                if (curr.period != best.period) {
                    if (curr.period < best.period) selected_idx = static_cast<int>(i);
                } else if (curr.task_name != best.task_name) {
                    if (curr.task_name < best.task_name) selected_idx = static_cast<int>(i);
                } else if (curr.release_time != best.release_time) {
                    if (curr.release_time < best.release_time) selected_idx = static_cast<int>(i);
                } else {
                    if (curr.job_id < best.job_id) selected_idx = static_cast<int>(i);
                }
            } else {
                // EDF Priority: earlier deadline > earlier arrival > alphabetical task name > job_id
                if (curr.absolute_deadline != best.absolute_deadline) {
                    if (curr.absolute_deadline < best.absolute_deadline) selected_idx = static_cast<int>(i);
                } else if (curr.release_time != best.release_time) {
                    if (curr.release_time < best.release_time) selected_idx = static_cast<int>(i);
                } else if (curr.task_name != best.task_name) {
                    if (curr.task_name < best.task_name) selected_idx = static_cast<int>(i);
                } else {
                    if (curr.job_id < best.job_id) selected_idx = static_cast<int>(i);
                }
            }
        }

        std::string running_task_name = "";
        if (selected_idx != -1) {
            running_task_name = active_jobs[selected_idx].task_name;
            active_jobs[selected_idx].remaining_time -= 1;
        }

        // 4. Construct output line matching format specifications exactly
        std::string line_out = std::to_string(t) + " ";
        if (!running_task_name.empty()) {
            line_out += running_task_name + " ";
        }
        if (!misses_this_cycle.empty()) {
            line_out += " ";
            for (size_t m = 0; m < misses_this_cycle.size(); ++m) {
                if (m > 0) line_out += " ";
                line_out += "DEADLINE_MISS(" + misses_this_cycle[m] + ")";
            }
            line_out += " ";
        }

        out << line_out << "\n";

        // Remove jobs that finished execution
        active_jobs.erase(
            std::remove_if(active_jobs.begin(), active_jobs.end(), [](const Job& j) {
                return j.remaining_time <= 0;
            }),
            active_jobs.end()
        );
    }

    out.close();
    return 0;
}
```
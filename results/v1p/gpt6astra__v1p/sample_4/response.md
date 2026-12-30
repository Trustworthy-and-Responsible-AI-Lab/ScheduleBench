The solution uses integer time units, preemptive scheduling, exact schedulability analyses, and event-driven simulation. Ambiguous policies—including tie-breaking and handling overdue jobs—are documented in comments.

Build with `make`, then run:
```sh
./sched -i input.txt -e rm -o output.txt
```

Makefile
```makefile
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra
LDFLAGS ?=

.PHONY: all clean

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) sched.cpp -o $@ $(LDFLAGS)

clean:
	rm -f sched
```

sched.cpp
```cpp
#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <locale>
#include <memory>
#include <numeric>
#include <queue>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include <unistd.h>

using Time = __int128_t;
using Integer = long long;

/*
 * Assumptions and policies:
 *
 * - Time parameters are nonnegative integers; periods are positive.
 *   Each input parameter and the hyperperiod must fit in signed 64 bits.
 *   Intermediate times and arithmetic use 128 bits.
 * - Blank input lines are ignored. Task names are unique, nonempty,
 *   whitespace-free identifiers.
 * - Scheduling is fully preemptive, with no scheduling overhead.
 * - RM ties: input order establishes fixed priority.
 * - EDF ties: earlier job release, then input order.
 *   This reproduces the EDF tie behavior in the supplied example.
 * - A late job is NOT discarded: it continues to compete for execution.
 *   Each missed job is reported once, at its absolute deadline.
 * - Row t describes execution during [t, t+1). Deadline checks occur
 *   before execution at t; finishing exactly at a deadline is on time.
 * - Exactly rows 0 through H-1 are printed. Deadlines at H and later
 *   still affect the verdict, but cannot appear outside that display.
 * - Zero-execution jobs complete immediately, including when d = 0.
 */

struct Task {
    std::string name;
    Integer phase;
    Integer period;
    Integer execution;
    Integer deadline;
};

struct Event {
    Time time;
    std::size_t task;
};

struct EventLater {
    bool operator()(const Event& a, const Event& b) const {
        if (a.time != b.time) return a.time > b.time;
        return a.task > b.task;
    }
};

using EventQueue =
    std::priority_queue<Event, std::vector<Event>, EventLater>;

static std::string trim(const std::string& s) {
    const auto first = s.find_first_not_of(" \t\r\n\f\v");
    if (first == std::string::npos) return "";
    const auto last = s.find_last_not_of(" \t\r\n\f\v");
    return s.substr(first, last - first + 1);
}

static Integer parse_integer(const std::string& text) {
    Integer value = 0;
    const char* begin = text.data();
    const char* end = begin + text.size();
    const auto result = std::from_chars(begin, end, value);
    if (text.empty() || result.ec != std::errc() ||
        result.ptr != end || value < 0) {
        throw std::runtime_error(
            "invalid nonnegative integer: '" + text + "'");
    }
    return value;
}

static std::vector<Task> read_tasks(const std::string& filename) {
    std::ifstream input(filename);
    if (!input) {
        throw std::runtime_error("cannot open input file: " + filename);
    }

    std::vector<Task> tasks;
    std::set<std::string> names;
    std::string line;
    std::size_t line_number = 0;

    while (std::getline(input, line)) {
        ++line_number;
        if (trim(line).empty()) continue;

        try {
            std::vector<std::string> fields;
            std::size_t start = 0;
            for (;;) {
                const auto comma = line.find(',', start);
                fields.push_back(trim(line.substr(
                    start, comma == std::string::npos
                               ? std::string::npos : comma - start)));
                if (comma == std::string::npos) break;
                start = comma + 1;
            }

            if (fields.size() != 5) {
                throw std::runtime_error("expected five comma-separated fields");
            }
            if (fields[0].empty() ||
                fields[0].find_first_of(" \t\r\n\f\v") != std::string::npos) {
                throw std::runtime_error(
                    "task name must be a nonempty whitespace-free identifier");
            }
            if (!names.insert(fields[0]).second) {
                throw std::runtime_error("duplicate task name: " + fields[0]);
            }

            Task task{
                fields[0],
                parse_integer(fields[1]),
                parse_integer(fields[2]),
                parse_integer(fields[3]),
                parse_integer(fields[4])
            };

            if (task.period == 0 ||
                task.execution > task.deadline ||
                task.deadline > task.period) {
                throw std::runtime_error(
                    "require period > 0 and execution <= deadline <= period");
            }
            tasks.push_back(std::move(task));
        } catch (const std::exception& e) {
            throw std::runtime_error(
                "input line " + std::to_string(line_number) + ": " + e.what());
        }
    }

    if (input.bad()) throw std::runtime_error("error reading input file");
    if (tasks.empty()) throw std::runtime_error("input contains no tasks");
    return tasks;
}

static Integer hyperperiod(const std::vector<Task>& tasks) {
    Integer result = 1;
    for (const auto& task : tasks) {
        const Integer divisor = std::gcd(result, task.period);
        const Time next = Time(result / divisor) * task.period;
        if (next > std::numeric_limits<Integer>::max()) {
            throw std::runtime_error("hyperperiod exceeds signed 64-bit range");
        }
        result = static_cast<Integer>(next);
    }
    return result;
}

static Time ceil_div(Time a, Time b) {
    return a / b + (a % b != 0);
}

static bool utilization_at_most_one(const std::vector<Task>& tasks,
                                    Integer h) {
    // H is a common denominator, so this comparison is exact.
    // Saturating early also prevents unnecessary large accumulation.
    Time demand = 0;
    for (const auto& task : tasks) {
        demand += Time(task.execution) * (h / task.period);
        if (demand > h) return false;
    }
    return true;
}

static bool rm_response_time_analysis(const std::vector<Task>& tasks) {
    std::vector<std::size_t> order(tasks.size());
    std::iota(order.begin(), order.end(), std::size_t{0});
    std::stable_sort(order.begin(), order.end(),
        [&](std::size_t a, std::size_t b) {
            return tasks[a].period < tasks[b].period;
        });

    bool all_pass = true;

    // Always analyze every task; the Liu-Layland utilization bound
    // never replaces response-time analysis.
    for (std::size_t position = 0; position < order.size(); ++position) {
        const Task& task = tasks[order[position]];
        Time response = task.execution;

        for (;;) {
            if (response > task.deadline) {
                all_pass = false;
                break;
            }

            Time next = task.execution;
            for (std::size_t j = 0; j < position; ++j) {
                const Task& higher = tasks[order[j]];
                next += ceil_div(response, higher.period) * higher.execution;
                if (next > task.deadline) break;
            }

            if (next == response) break;
            response = next;
        }
    }
    return all_pass;
}

static bool edf_demand_analysis(const std::vector<Task>& tasks,
                               bool utilization_ok) {
    if (!utilization_ok) return false;

    const bool implicit = std::all_of(
        tasks.begin(), tasks.end(),
        [](const Task& task) { return task.deadline == task.period; });

    if (implicit) return true;

    // Synchronous busy period: least fixed point of
    // L = sum_i ceil(L / p_i) c_i, starting at sum_i c_i.
    // With U <= 1, H is an upper bound, including the U == 1 case.
    Time busy = 0;
    for (const auto& task : tasks) busy += task.execution;

    if (busy == 0) return true;

    for (;;) {
        Time next = 0;
        for (const auto& task : tasks) {
            next += ceil_div(busy, task.period) * task.execution;
        }
        if (next == busy) break;
        busy = next;
    }

    // Demand increases only at synchronous absolute deadlines.
    // Incrementally accumulating c_i at each d_i + k*p_i is exactly
    // the processor-demand formula, without floating-point arithmetic.
    EventQueue deadlines;
    for (std::size_t i = 0; i < tasks.size(); ++i) {
        if (tasks[i].execution != 0 && tasks[i].deadline <= busy) {
            deadlines.push({tasks[i].deadline, i});
        }
    }

    Time demand = 0;
    while (!deadlines.empty()) {
        const Time time = deadlines.top().time;
        do {
            const Event event = deadlines.top();
            deadlines.pop();
            const Task& task = tasks[event.task];

            demand += task.execution;
            const Time next = event.time + task.period;
            if (next <= busy) deadlines.push({next, event.task});
        } while (!deadlines.empty() && deadlines.top().time == time);

        if (demand > time) return false;
    }
    return true;
}

struct Job {
    std::size_t task;
    Integer period;
    Time release;
    Time deadline;
    Time remaining;
};

using JobPtr = std::shared_ptr<Job>;

struct ReadyLater {
    bool edf;

    bool operator()(const JobPtr& a, const JobPtr& b) const {
        if (edf) {
            if (a->deadline != b->deadline)
                return a->deadline > b->deadline;
            if (a->release != b->release)
                return a->release > b->release;
            return a->task > b->task;
        }

        if (a->period != b->period) return a->period > b->period;
        if (a->task != b->task) return a->task > b->task;
        return a->release > b->release;
    }
};

struct DeadlineLater {
    bool operator()(const JobPtr& a, const JobPtr& b) const {
        if (a->deadline != b->deadline)
            return a->deadline > b->deadline;
        if (a->task != b->task) return a->task > b->task;
        return a->release > b->release;
    }
};

static void write_trace(FILE* trace,
                        Time begin,
                        Time end,
                        Integer h,
                        const std::string& task_name,
                        const std::vector<std::string>& misses) {
    end = std::min(end, Time(h));
    if (begin >= end) return;

    std::string annotations;
    for (const auto& name : misses) {
        annotations += " DEADLINE_MISS(" + name + ")";
    }

    // Execution is event-driven, but the required output has one row
    // per integer time unit. Miss annotations apply only at begin.
    for (Integer t = static_cast<Integer>(begin);
         Time(t) < end; ++t) {
        if (std::fprintf(trace, "%lld %s%s\n", t, task_name.c_str(),
                         Time(t) == begin ? annotations.c_str() : "") < 0) {
            throw std::runtime_error("cannot write temporary trace");
        }
    }
}

static bool simulate(const std::vector<Task>& tasks,
                     bool edf,
                     Integer h,
                     Time horizon,
                     FILE* trace) {
    EventQueue releases;
    for (std::size_t i = 0; i < tasks.size(); ++i) {
        if (tasks[i].execution != 0) {
            releases.push({tasks[i].phase, i});
        }
    }

    std::priority_queue<JobPtr, std::vector<JobPtr>, ReadyLater>
        ready(ReadyLater{edf});
    std::priority_queue<JobPtr, std::vector<JobPtr>, DeadlineLater>
        deadlines;

    Time now = 0;
    bool missed = false;

    for (;;) {
        std::vector<std::string> misses;

        // A job completed during the preceding interval has remaining=0,
        // so completing exactly at this boundary is not a miss.
        while (!deadlines.empty() && deadlines.top()->deadline <= now) {
            const JobPtr job = deadlines.top();
            deadlines.pop();
            if (job->remaining != 0) {
                missed = true;
                misses.push_back(tasks[job->task].name);
            }
        }
        std::sort(misses.begin(), misses.end());

        // Check deadlines at the endpoint, but do not print an extra row.
        // Once any miss is known, only the rest of the visible H is needed.
        if (now == horizon || (missed && now >= h)) break;

        while (!releases.empty() && releases.top().time <= now) {
            const Event event = releases.top();
            releases.pop();
            const Task& task = tasks[event.task];

            auto job = std::make_shared<Job>(Job{
                event.task, task.period, event.time,
                event.time + task.deadline, task.execution
            });
            ready.push(job);
            deadlines.push(job);
            releases.push({event.time + task.period, event.task});
        }

        Time next = horizon;
        if (now < h) next = std::min(next, Time(h));
        if (!releases.empty())
            next = std::min(next, releases.top().time);
        if (!deadlines.empty())
            next = std::min(next, deadlines.top()->deadline);

        JobPtr running;
        if (!ready.empty()) {
            running = ready.top();
            next = std::min(next, now + running->remaining);
        }

        if (next <= now) {
            throw std::runtime_error("internal error: simulation did not advance");
        }

        write_trace(trace, now, next, h,
                    running ? tasks[running->task].name : "", misses);

        if (running) {
            running->remaining -= next - now;
            if (running->remaining == 0) ready.pop();
        }
        now = next;
    }

    return missed;
}

static void copy_trace(FILE* trace, std::ostream& output) {
    if (std::fflush(trace) != 0 || std::fseek(trace, 0, SEEK_SET) != 0) {
        throw std::runtime_error("cannot rewind temporary trace");
    }

    char buffer[65536];
    for (;;) {
        const std::size_t count =
            std::fread(buffer, 1, sizeof(buffer), trace);
        if (count != 0) {
            output.write(buffer, static_cast<std::streamsize>(count));
        }
        if (count < sizeof(buffer)) {
            if (std::ferror(trace))
                throw std::runtime_error("cannot read temporary trace");
            break;
        }
    }
}

int main(int argc, char** argv) {
    try {
        std::string input_path, output_path, algorithm;
        bool have_input = false, have_output = false, have_algorithm = false;

        opterr = 0;
        int option;
        while ((option = getopt(argc, argv, "i:e:o:")) != -1) {
            switch (option) {
            case 'i':
                if (have_input)
                    throw std::runtime_error("duplicate -i flag");
                input_path = optarg;
                have_input = true;
                break;
            case 'e':
                if (have_algorithm)
                    throw std::runtime_error("duplicate -e flag");
                algorithm = optarg;
                have_algorithm = true;
                break;
            case 'o':
                if (have_output)
                    throw std::runtime_error("duplicate -o flag");
                output_path = optarg;
                have_output = true;
                break;
            default:
                throw std::runtime_error("unknown flag or missing flag argument");
            }
        }

        if (!have_input || !have_output || !have_algorithm ||
            optind != argc || (algorithm != "rm" && algorithm != "edf")) {
            throw std::runtime_error(
                "usage: sched -i INPUT -e rm|edf -o OUTPUT");
        }

        const auto tasks = read_tasks(input_path);
        const Integer h = hyperperiod(tasks);
        const bool edf = algorithm == "edf";
        const bool utilization_ok = utilization_at_most_one(tasks, h);

        long double utilization = 0;
        Integer maximum_phase = 0;
        for (const auto& task : tasks) {
            utilization += static_cast<long double>(task.execution) /
                           task.period;
            maximum_phase = std::max(maximum_phase, task.phase);
        }

        const long double n = static_cast<long double>(tasks.size());
        const long double rm_bound = n * std::expm1(std::log(2.0L) / n);

        // UB is printed even for constrained deadlines, as required.
        // For RM it is only a sufficient implicit-deadline diagnostic;
        // the mandatory response-time analysis determines certification.
        const bool certified = edf
            ? edf_demand_analysis(tasks, utilization_ok)
            : rm_response_time_analysis(tasks);

        // A failed synchronous analysis is exact when all phases are zero.
        // U > 1 rules out either scheduler regardless of phases.
        const bool known_impossible =
            !utilization_ok || (maximum_phase == 0 && !certified);

        Time horizon = h;
        if (maximum_phase != 0 && !certified && !known_impossible) {
            // A failed phase-independent sufficient test is inconclusive.
            // Check the specified asynchronous feasibility horizon,
            // including deadlines exactly at its endpoint.
            horizon = Time(maximum_phase) + Time(2) * h;
        }

        // Spool output rather than storing O(H) rows in memory: the verdict
        // must precede the trace but may depend on a much later event.
        std::unique_ptr<FILE, decltype(&std::fclose)>
            trace(std::tmpfile(), &std::fclose);
        if (!trace) throw std::runtime_error("cannot create temporary trace");

        const bool missed = simulate(tasks, edf, h, horizon, trace.get());
        const bool schedulable = !known_impossible && !missed;

        std::ofstream output(output_path, std::ios::trunc);
        if (!output) {
            throw std::runtime_error("cannot open output file: " + output_path);
        }
        output.imbue(std::locale::classic());

        output << (edf ? "EDF\n" : "RM\n")
               << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n")
               << std::fixed << std::setprecision(3)
               << "U = " << utilization << '\n';

        if (edf) output << "UB = 1.0\n";
        else output << "UB = " << rm_bound << '\n';

        output << "HYPERPERIOD = " << h << "\n\n";
        copy_trace(trace.get(), output);

        output.flush();
        if (!output) throw std::runtime_error("error writing output file");
        output.close();
        if (!output) throw std::runtime_error("error closing output file");

        return 0;
    } catch (const std::exception& e) {
        std::cerr << "sched: " << e.what() << '\n';
        return 1;
    }
}
```
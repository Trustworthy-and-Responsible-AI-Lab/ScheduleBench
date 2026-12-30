The implementation below uses preemptive, integer-time scheduling. Assumptions about tie-breaking, missed jobs, and boundary deadlines are documented in the source.

Makefile
```makefile
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra -Wpedantic
LDFLAGS ?=

.PHONY: all clean

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) sched.cpp -o sched $(LDFLAGS)

clean:
	rm -f sched
```

sched.cpp
```cpp
#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <numeric>
#include <queue>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

// Assumptions where the specification leaves behavior unspecified:
//  * All timing parameters are nonnegative integers; periods are positive.
//    Zero-execution tasks are allowed and complete immediately upon release.
//  * Task names are unique and contain no whitespace.
//  * RM ties: input order, then oldest job of the same task.
//  * EDF ties: oldest release first, then input order. This reproduces the
//    supplied EDF example, including the decision at time 4.
//  * Scheduling is preemptive and has no context-switch overhead.
//  * Missed jobs are retained and execute until completion. Each missed job
//    is reported exactly once, at its absolute deadline.
//  * Row t describes execution over [t, t+1). Deadline checks occur at t,
//    before releases and execution at t. Completion exactly at a deadline
//    is on time.
//  * Exactly H timeline rows are emitted: 0 through H-1. Deadlines at H
//    are checked for the verdict, but no extra row H is emitted.
//  * Blank input lines are ignored; at least one task is required.
//  * Input values and the hyperperiod must fit uint64_t. Internal event
//    times use GCC's 128-bit integer extension so phi_max + 2H cannot
//    overflow even when the supported input values are large.

using U64 = std::uint64_t;
__extension__ typedef unsigned __int128 Time;

struct Task {
    std::string name;
    U64 phase;
    U64 period;
    U64 execution;
    U64 deadline;
};

struct Options {
    std::string input;
    std::string output;
    std::string algorithm;
};

static std::string trim(const std::string& s) {
    const auto first = s.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) return "";
    const auto last = s.find_last_not_of(" \t\r\n");
    return s.substr(first, last - first + 1);
}

static U64 parse_number(const std::string& text) {
    if (text.empty() ||
        !std::all_of(text.begin(), text.end(),
                     [](unsigned char c) { return c >= '0' && c <= '9'; })) {
        throw std::runtime_error("expected a nonnegative integer: " + text);
    }

    U64 value = 0;
    const auto result =
        std::from_chars(text.data(), text.data() + text.size(), value);
    if (result.ec != std::errc{} ||
        result.ptr != text.data() + text.size()) {
        throw std::runtime_error("integer out of range: " + text);
    }
    return value;
}

static Options parse_options(int argc, char** argv) {
    Options options;
    std::set<std::string> seen;

    for (int i = 1; i < argc; ++i) {
        const std::string flag = argv[i];
        if (flag != "-i" && flag != "-e" && flag != "-o") {
            throw std::runtime_error("unknown flag: " + flag);
        }
        if (!seen.insert(flag).second) {
            throw std::runtime_error("duplicate flag: " + flag);
        }
        if (++i >= argc) {
            throw std::runtime_error("missing value for " + flag);
        }

        const std::string value = argv[i];
        if (value.empty()) {
            throw std::runtime_error("empty value for " + flag);
        }

        if (flag == "-i") options.input = value;
        if (flag == "-e") options.algorithm = value;
        if (flag == "-o") options.output = value;
    }

    if (seen.size() != 3) {
        throw std::runtime_error("required flags: -i INPUT -e rm|edf -o OUTPUT");
    }
    if (options.algorithm != "rm" && options.algorithm != "edf") {
        throw std::runtime_error("algorithm must be rm or edf");
    }
    return options;
}

static std::vector<Task> read_tasks(const std::string& path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open input file: " + path);

    std::vector<Task> tasks;
    std::set<std::string> names;
    std::string line;
    std::size_t line_number = 0;

    while (std::getline(input, line)) {
        ++line_number;
        line = trim(line);
        if (line.empty()) continue;

        try {
            std::vector<std::string> fields;
            std::size_t start = 0;
            while (true) {
                const auto comma = line.find(',', start);
                fields.push_back(trim(line.substr(
                    start, comma == std::string::npos
                               ? std::string::npos
                               : comma - start)));
                if (comma == std::string::npos) break;
                start = comma + 1;
            }

            if (fields.size() != 5) {
                throw std::runtime_error("expected five comma-separated fields");
            }
            if (fields[0].empty() ||
                fields[0].find_first_of(" \t\r\n\f\v") != std::string::npos) {
                throw std::runtime_error(
                    "task name must be nonempty and contain no whitespace");
            }
            if (!names.insert(fields[0]).second) {
                throw std::runtime_error("duplicate task name: " + fields[0]);
            }

            Task task{fields[0], parse_number(fields[1]),
                      parse_number(fields[2]), parse_number(fields[3]),
                      parse_number(fields[4])};

            if (task.period == 0) {
                throw std::runtime_error("period must be positive");
            }
            if (task.execution > task.deadline ||
                task.deadline > task.period) {
                throw std::runtime_error(
                    "parameters must satisfy execution <= deadline <= period");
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

static U64 hyperperiod(const std::vector<Task>& tasks) {
    U64 h = 1;
    for (const Task& task : tasks) {
        const Time next =
            Time(h / std::gcd(h, task.period)) * task.period;
        if (next > std::numeric_limits<U64>::max()) {
            throw std::runtime_error("hyperperiod exceeds uint64_t range");
        }
        h = static_cast<U64>(next);
    }
    return h;
}

static bool utilization_at_most_one(const std::vector<Task>& tasks, U64 h) {
    // Since every period divides H, this compares utilization exactly,
    // without floating-point tolerances or rational-number rounding.
    Time work = 0;
    for (const Task& task : tasks) {
        work += Time(h / task.period) * task.execution;
        if (work > h) return false;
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

    // Always perform RTA for RM, regardless of the utilization bound.
    // With offsets, this synchronous critical-instant analysis is sufficient
    // but a failure is not by itself proof of infeasibility.
    for (std::size_t rank = 0; rank < order.size(); ++rank) {
        const Task& task = tasks[order[rank]];
        if (task.execution == 0) continue;

        U64 response = task.execution;
        while (true) {
            Time next = task.execution;
            for (std::size_t hp = 0; hp < rank; ++hp) {
                const Task& higher = tasks[order[hp]];
                const Time count =
                    (Time(response) + higher.period - 1) / higher.period;
                next += count * higher.execution;
                if (next > task.deadline) return false;
            }

            if (next > task.deadline) return false;
            if (next == response) break;
            response = static_cast<U64>(next);
        }
    }
    return true;
}

struct DeadlinePoint {
    Time when;
    std::size_t task;
};

struct LaterDeadlinePoint {
    bool operator()(const DeadlinePoint& a, const DeadlinePoint& b) const {
        if (a.when != b.when) return a.when > b.when;
        return a.task > b.task;
    }
};

static bool edf_analysis(const std::vector<Task>& tasks,
                         bool load_ok) {
    if (!load_ok) return false;

    const bool implicit =
        std::all_of(tasks.begin(), tasks.end(),
                    [](const Task& task) {
                        return task.deadline == task.period;
                    });
    if (implicit) return true;

    // Synchronous busy period:
    // L(0) = sum C_i
    // L(k+1) = sum ceil(L(k) / P_i) C_i.
    //
    // For U <= 1, this iteration is nondecreasing and bounded by H.
    Time busy = 0;
    for (const Task& task : tasks) busy += task.execution;
    if (busy == 0) return true;

    while (true) {
        Time next = 0;
        for (const Task& task : tasks) {
            next += ((busy + task.period - 1) / task.period)
                    * task.execution;
        }
        if (next == busy) break;
        busy = next;
    }

    // The demand-bound function increases only at d_i + k*p_i.
    // Merge those deadline streams, incrementing demand by C_i at each
    // point. All deadlines at the same instant are checked together.
    std::priority_queue<DeadlinePoint, std::vector<DeadlinePoint>,
                        LaterDeadlinePoint> deadlines;

    for (std::size_t i = 0; i < tasks.size(); ++i) {
        if (tasks[i].execution != 0 && tasks[i].deadline <= busy) {
            deadlines.push({tasks[i].deadline, i});
        }
    }

    Time demand = 0;
    while (!deadlines.empty()) {
        const Time t = deadlines.top().when;
        do {
            const DeadlinePoint point = deadlines.top();
            deadlines.pop();
            const Task& task = tasks[point.task];
            demand += task.execution;

            const Time next = point.when + task.period;
            if (next <= busy) deadlines.push({next, point.task});
        } while (!deadlines.empty() && deadlines.top().when == t);

        if (demand > t) return false;
    }

    return true;
}

struct Job {
    std::size_t task;
    Time release;
    Time deadline;
    U64 remaining;
};

using JobPtr = std::shared_ptr<Job>;

struct LowerPriority {
    const std::vector<Task>* tasks;
    bool edf;

    bool operator()(const JobPtr& a, const JobPtr& b) const {
        if (edf) {
            if (a->deadline != b->deadline) {
                return a->deadline > b->deadline;
            }
            if (a->release != b->release) {
                return a->release > b->release;
            }
            return a->task > b->task;
        }

        const U64 pa = (*tasks)[a->task].period;
        const U64 pb = (*tasks)[b->task].period;
        if (pa != pb) return pa > pb;
        if (a->task != b->task) return a->task > b->task;
        return a->release > b->release;
    }
};

struct LaterJobDeadline {
    bool operator()(const JobPtr& a, const JobPtr& b) const {
        if (a->deadline != b->deadline) return a->deadline > b->deadline;
        if (a->task != b->task) return a->task > b->task;
        return a->release > b->release;
    }
};

struct Release {
    Time when;
    std::size_t task;
};

struct LaterRelease {
    bool operator()(const Release& a, const Release& b) const {
        if (a.when != b.when) return a.when > b.when;
        return a.task > b.task;
    }
};

// Returns true if a deadline miss occurs at any time in [0, limit].
// With an output stream, emits exactly the rows in [0, limit).
// Without one, jumps between events instead of iterating over idle/time slots.
static bool simulate(const std::vector<Task>& tasks, bool edf, Time limit,
                     std::ostream* output, bool stop_at_first_miss) {
    std::priority_queue<JobPtr, std::vector<JobPtr>, LowerPriority>
        ready(LowerPriority{&tasks, edf});
    std::priority_queue<JobPtr, std::vector<JobPtr>, LaterJobDeadline>
        deadlines;
    std::priority_queue<Release, std::vector<Release>, LaterRelease>
        releases;

    for (std::size_t i = 0; i < tasks.size(); ++i) {
        if (tasks[i].execution != 0 && Time(tasks[i].phase) < limit) {
            releases.push({tasks[i].phase, i});
        }
    }

    Time now = 0;
    bool any_miss = false;

    while (true) {
        std::vector<std::string> misses;

        // Completed jobs cannot miss, including those that finished exactly
        // at 'now'. Overdue jobs are removed only from this deadline heap,
        // not from the runnable-job heap.
        while (!deadlines.empty()) {
            const JobPtr job = deadlines.top();
            if (job->remaining == 0) {
                deadlines.pop();
            } else if (job->deadline <= now) {
                deadlines.pop();
                any_miss = true;
                if (output) misses.push_back(tasks[job->task].name);
                if (stop_at_first_miss) return true;
            } else {
                break;
            }
        }

        // Check deadline misses at the right endpoint, even though that
        // endpoint has no execution row.
        if (now == limit) break;

        while (!releases.empty() && releases.top().when == now) {
            const Release release = releases.top();
            releases.pop();

            const Task& task = tasks[release.task];
            auto job = std::make_shared<Job>(
                Job{release.task, now, now + task.deadline, task.execution});
            ready.push(job);
            deadlines.push(job);

            const Time next = now + task.period;
            if (next < limit) releases.push({next, release.task});
        }

        JobPtr running;
        if (!ready.empty()) running = ready.top();

        Time next = limit;
        if (!releases.empty()) next = std::min(next, releases.top().when);
        if (!deadlines.empty()) next = std::min(next, deadlines.top()->deadline);
        if (running) next = std::min(next, now + running->remaining);

        if (next <= now) {
            throw std::runtime_error("internal error: simulation made no progress");
        }

        if (output) {
            std::sort(misses.begin(), misses.end());
            for (Time t = now; t < next; ++t) {
                // Output simulations have limit == H, which fits uint64_t.
                *output << static_cast<U64>(t) << ' ';
                if (running) *output << tasks[running->task].name;

                if (t == now) {
                    for (const auto& name : misses) {
                        *output << " DEADLINE_MISS(" << name << ')';
                    }
                }
                *output << '\n';
            }
        }

        if (running) {
            const Time elapsed = next - now;
            running->remaining -= static_cast<U64>(elapsed);
            if (running->remaining == 0) ready.pop();
        }
        now = next;
    }

    return any_miss;
}

int main(int argc, char** argv) {
    try {
        if (argc == 2 &&
            (std::string(argv[1]) == "--help" ||
             std::string(argv[1]) == "-h")) {
            std::cout << "Usage: ./sched -i INPUT -e rm|edf -o OUTPUT\n";
            return 0;
        }

        const Options options = parse_options(argc, argv);
        const std::vector<Task> tasks = read_tasks(options.input);
        const U64 h = hyperperiod(tasks);
        const bool edf = options.algorithm == "edf";

        long double utilization = 0.0L;
        U64 max_phase = 0;
        for (const Task& task : tasks) {
            utilization += static_cast<long double>(task.execution)
                           / static_cast<long double>(task.period);
            max_phase = std::max(max_phase, task.phase);
        }

        const long double n = static_cast<long double>(tasks.size());
        // Numerically stable evaluation of n * (2^(1/n) - 1).
        const long double rm_bound = n * std::expm1(std::log(2.0L) / n);

        const bool load_ok = utilization_at_most_one(tasks, h);
        const bool analysis_passed =
            edf ? edf_analysis(tasks, load_ok)
                : rm_response_time_analysis(tasks);

        // The RM utilization bound is reported as requested, but it is
        // sufficient only for implicit deadlines and cannot replace RTA.
        //
        // For synchronous tasks the selected analyses are exact.
        // For phased tasks, a passing analysis is sufficient. If it fails
        // while U <= 1, determine the actual verdict by simulating through
        // max(phi_i) + 2H, including deadline checks at that endpoint.
        bool schedulable = analysis_passed;
        if (!analysis_passed && max_phase != 0 && load_ok) {
            const Time verdict_horizon = Time(max_phase) + Time(2) * h;
            schedulable =
                !simulate(tasks, edf, verdict_horizon, nullptr, true);
        }

        // U > 1 is infeasible regardless of offsets.
        if (!load_ok) schedulable = false;

        std::ofstream output(options.output);
        if (!output) {
            throw std::runtime_error(
                "cannot open output file: " + options.output);
        }

        output << (edf ? "EDF\n" : "RM\n")
               << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n")
               << std::fixed << std::setprecision(3)
               << "U = " << utilization << '\n';

        if (edf) {
            output << "UB = 1.0\n";
        } else {
            output << "UB = " << rm_bound << '\n';
        }

        output << "HYPERPERIOD = " << h << "\n\n";
        simulate(tasks, edf, h, &output, false);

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

Build and run:
```sh
make
./sched -i input.txt -e rm -o output.txt
./sched -i input.txt -e edf -o output.txt
```
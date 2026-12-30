The implementation below uses preemptive, single-core scheduling with integer time units. It includes RM response-time analysis, EDF processor-demand analysis, and extended simulation when non-zero phases make those analyses inconclusive. Tie-breaking and other assumptions are documented in the source.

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
	$(CXX) $(CXXFLAGS) sched.cpp -o sched $(LDFLAGS)

clean:
	rm -f sched
```

sched.cpp
```cpp
#include <algorithm>
#include <cmath>
#include <cctype>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <numeric>
#include <queue>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using Int = long long;
using Wide = __int128_t;

/*
Assumptions resolving unspecified details:
  * All time parameters are non-negative integers; periods are positive.
    Zero execution times (including zero deadlines) are allowed.
  * Scheduling is fully preemptive, with no scheduling/context-switch cost.
  * RM ties: input-file order establishes a fixed task priority.
  * EDF ties: earlier job release first, then input-file order.
    In particular, an older job keeps precedence over a newly released
    job with the same absolute deadline, matching the supplied example.
  * A row t describes execution during [t, t+1). Deadlines are checked at
    t before releases and execution. Finishing exactly at t is on time.
  * Late jobs remain runnable; each missed deadline is reported once.
  * Only rows 0 through H-1 are printed. A miss at H or later can still
    affect the verdict, but is not printed outside the required window.
  * Task names are unique nonempty tokens without whitespace. Blank
    input lines are ignored.
  * Input parameters and the hyperperiod must fit a signed 64-bit integer.
    Intermediate time arithmetic uses 128 bits to avoid overflow.
*/

struct Task {
    std::string name;
    Int phase;
    Int period;
    Int execution;
    Int deadline;
};

static std::string trim(const std::string& s) {
    const auto first = s.find_first_not_of(" \t\r\n");
    if (first == std::string::npos)
        return "";
    const auto last = s.find_last_not_of(" \t\r\n");
    return s.substr(first, last - first + 1);
}

static Int parse_integer(const std::string& text) {
    const std::string s = trim(text);
    if (s.empty())
        throw std::runtime_error("empty integer field");

    Int value = 0;
    for (unsigned char ch : s) {
        if (ch < '0' || ch > '9')
            throw std::runtime_error("expected a non-negative integer: " + s);
        const int digit = ch - '0';
        if (value > (std::numeric_limits<Int>::max() - digit) / 10)
            throw std::runtime_error("integer is too large: " + s);
        value = value * 10 + digit;
    }
    return value;
}

static std::vector<Task> read_tasks(const std::string& filename) {
    std::ifstream in(filename);
    if (!in)
        throw std::runtime_error("cannot open input file: " + filename);

    std::vector<Task> tasks;
    std::string line;
    std::size_t line_number = 0;

    while (std::getline(in, line)) {
        ++line_number;
        if (trim(line).empty())
            continue;

        try {
            std::vector<std::string> fields;
            std::size_t start = 0;
            for (;;) {
                const auto comma = line.find(',', start);
                if (comma == std::string::npos) {
                    fields.push_back(trim(line.substr(start)));
                    break;
                }
                fields.push_back(trim(line.substr(start, comma - start)));
                start = comma + 1;
            }
            if (fields.size() != 5)
                throw std::runtime_error("expected exactly five comma-separated fields");

            const auto& name = fields[0];
            if (name.empty())
                throw std::runtime_error("empty task name");
            for (unsigned char ch : name) {
                if (std::isspace(ch) || std::iscntrl(ch))
                    throw std::runtime_error("task names must not contain whitespace/control characters");
            }
            for (const Task& task : tasks) {
                if (task.name == name)
                    throw std::runtime_error("duplicate task name: " + name);
            }

            Task task{
                name,
                parse_integer(fields[1]),
                parse_integer(fields[2]),
                parse_integer(fields[3]),
                parse_integer(fields[4])
            };

            if (task.period == 0)
                throw std::runtime_error("period must be positive");
            if (task.execution > task.deadline || task.deadline > task.period)
                throw std::runtime_error("must satisfy execution <= deadline <= period");

            tasks.push_back(std::move(task));
        } catch (const std::exception& e) {
            throw std::runtime_error(
                "input line " + std::to_string(line_number) + ": " + e.what());
        }
    }

    if (in.bad())
        throw std::runtime_error("error reading input file");
    if (tasks.empty())
        throw std::runtime_error("input contains no tasks");

    return tasks;
}

static Int hyperperiod(const std::vector<Task>& tasks) {
    Int h = 1;
    for (const Task& task : tasks) {
        const Wide next = Wide(h / std::gcd(h, task.period)) * task.period;
        if (next > std::numeric_limits<Int>::max())
            throw std::runtime_error("hyperperiod exceeds signed 64-bit range");
        h = static_cast<Int>(next);
    }
    return h;
}

static Wide ceil_div(Wide a, Wide b) {
    return a / b + (a % b != 0);
}

/* Exact U <= 1 test, using the common denominator H rather than floating
   point. Saturating above H prevents unnecessary large accumulations. */
static bool utilization_at_most_one(const std::vector<Task>& tasks, Int h) {
    Wide work = 0;
    for (const Task& task : tasks) {
        work += Wide(task.execution) * (h / task.period);
        if (work > h)
            return false;
    }
    return true;
}

/* Always performed for RM, regardless of the utilization bound.
   Exact for synchronous constrained-deadline tasks; sufficient otherwise. */
static bool rm_response_time_analysis(const std::vector<Task>& tasks) {
    std::vector<std::size_t> order(tasks.size());
    std::iota(order.begin(), order.end(), 0);
    std::stable_sort(order.begin(), order.end(),
        [&](std::size_t a, std::size_t b) {
            return tasks[a].period < tasks[b].period;
        });

    bool all_pass = true;
    for (std::size_t rank = 0; rank < order.size(); ++rank) {
        const Task& task = tasks[order[rank]];
        Wide response = task.execution;

        for (;;) {
            Wide next = task.execution;
            for (std::size_t hp = 0; hp < rank; ++hp) {
                const Task& higher = tasks[order[hp]];
                next += ceil_div(response, higher.period) * higher.execution;
                if (next > task.deadline)
                    break;
            }

            if (next > task.deadline) {
                all_pass = false;
                break;
            }
            if (next == response)
                break;
            response = next;
        }
    }
    return all_pass;
}

/* With U <= 1 the least synchronous busy-period fixed point is <= H:
   H itself is a fixed point or an upper bound. Integer iterations increase
   monotonically, including when U == 1. */
static Wide synchronous_busy_period(const std::vector<Task>& tasks, Int h) {
    Wide length = 0;
    for (const Task& task : tasks)
        length += task.execution;

    if (length == 0)
        return 0;

    for (;;) {
        Wide next = 0;
        for (const Task& task : tasks) {
            next += ceil_div(length, task.period) * task.execution;
            if (next > h)
                throw std::runtime_error("internal busy-period bound violation");
        }
        if (next == length)
            return length;
        length = next;
    }
}

/* Exact for synchronous tasks, sufficient for tasks with offsets. */
static bool edf_analysis(const std::vector<Task>& tasks, Int h, bool u_ok) {
    if (!u_ok)
        return false;

    const bool implicit = std::all_of(tasks.begin(), tasks.end(),
        [](const Task& task) { return task.deadline == task.period; });
    if (implicit)
        return true;

    const Wide busy = synchronous_busy_period(tasks, h);

    using Event = std::pair<Wide, std::size_t>;
    std::priority_queue<Event, std::vector<Event>, std::greater<Event>> deadlines;
    for (std::size_t i = 0; i < tasks.size(); ++i) {
        // Zero-cost tasks cannot change processor demand.
        if (tasks[i].execution > 0 && tasks[i].deadline <= busy)
            deadlines.push({tasks[i].deadline, i});
    }

    while (!deadlines.empty()) {
        const Wide t = deadlines.top().first;
        Wide demand = 0;
        for (const Task& task : tasks) {
            if (t >= task.deadline) {
                demand += ((t - task.deadline) / task.period + 1)
                          * task.execution;
                if (demand > t)
                    return false;
            }
        }

        // Check duplicate absolute deadlines only once.
        while (!deadlines.empty() && deadlines.top().first == t) {
            const std::size_t i = deadlines.top().second;
            deadlines.pop();
            const Wide next = t + tasks[i].period;
            if (next <= busy)
                deadlines.push({next, i});
        }
    }
    return true;
}

struct Job {
    std::size_t task;
    Wide release;
    Wide deadline;
    Wide remaining;
};
using JobPtr = std::shared_ptr<Job>;

struct ReadyOrder {
    const std::vector<Task>* tasks;
    bool rm;

    bool operator()(const JobPtr& a, const JobPtr& b) const {
        if (rm) {
            const Int pa = (*tasks)[a->task].period;
            const Int pb = (*tasks)[b->task].period;
            if (pa != pb)
                return pa > pb;
            if (a->task != b->task)
                return a->task > b->task;
            return a->release > b->release;
        }

        if (a->deadline != b->deadline)
            return a->deadline > b->deadline;
        if (a->release != b->release)
            return a->release > b->release;
        return a->task > b->task;
    }
};

struct DeadlineOrder {
    bool operator()(const JobPtr& a, const JobPtr& b) const {
        if (a->deadline != b->deadline)
            return a->deadline > b->deadline;
        if (a->task != b->task)
            return a->task > b->task;
        return a->release > b->release;
    }
};

/*
Event-driven simulation. The output, if requested, is expanded to one row
per time unit. A no-output verification can jump across long idle gaps.

The endpoint horizon is inclusive for deadline checks, exclusive for
execution and printed rows.
*/
static bool simulate(const std::vector<Task>& tasks, bool rm,
                     Wide horizon, std::ostream* output,
                     bool stop_at_first_miss) {
    using Release = std::pair<Wide, std::size_t>;
    std::priority_queue<Release, std::vector<Release>, std::greater<Release>> releases;

    std::priority_queue<JobPtr, std::vector<JobPtr>, ReadyOrder>
        ready(ReadyOrder{&tasks, rm});
    std::priority_queue<JobPtr, std::vector<JobPtr>, DeadlineOrder> deadlines;

    for (std::size_t i = 0; i < tasks.size(); ++i) {
        // A zero-cost job completes immediately at release.
        if (tasks[i].execution > 0 && tasks[i].phase < horizon)
            releases.push({tasks[i].phase, i});
    }

    bool miss_free = true;
    Wide now = 0;

    for (;;) {
        std::vector<std::string> misses;
        while (!deadlines.empty() && deadlines.top()->deadline <= now) {
            JobPtr job = deadlines.top();
            deadlines.pop();
            if (job->remaining > 0)
                misses.push_back(tasks[job->task].name);
        }

        if (!misses.empty()) {
            miss_free = false;
            if (stop_at_first_miss)
                return false;
            std::sort(misses.begin(), misses.end());
        }

        if (now == horizon)
            break;

        while (!releases.empty() && releases.top().first == now) {
            const std::size_t i = releases.top().second;
            releases.pop();
            const Task& task = tasks[i];

            JobPtr job = std::make_shared<Job>(Job{
                i, now, now + task.deadline, task.execution
            });
            ready.push(job);
            deadlines.push(job);

            const Wide next_release = now + task.period;
            if (next_release < horizon)
                releases.push({next_release, i});
        }

        JobPtr running;
        if (!ready.empty())
            running = ready.top();

        Wide next = horizon;
        if (!releases.empty())
            next = std::min(next, releases.top().first);
        if (!deadlines.empty())
            next = std::min(next, deadlines.top()->deadline);
        if (running)
            next = std::min(next, now + running->remaining);

        if (next <= now)
            throw std::runtime_error("internal simulation progress failure");

        if (output) {
            // Output simulation is always limited to H, which fits Int.
            for (Wide t = now; t < next; ++t) {
                *output << static_cast<Int>(t) << ' ';
                if (running)
                    *output << tasks[running->task].name;

                if (t == now) {
                    for (const std::string& name : misses)
                        *output << " DEADLINE_MISS(" << name << ')';
                }
                *output << '\n';
            }
        }

        if (running) {
            running->remaining -= next - now;
            if (running->remaining == 0)
                ready.pop();
        }
        now = next;
    }

    return miss_free;
}

struct Options {
    std::string input;
    std::string algorithm;
    std::string output;
    bool help = false;
};

static Options parse_options(int argc, char** argv) {
    Options options;
    for (int i = 1; i < argc; ++i) {
        const std::string flag = argv[i];
        if (flag == "-h" || flag == "--help") {
            options.help = true;
            continue;
        }

        std::string* destination = nullptr;
        if (flag == "-i")
            destination = &options.input;
        else if (flag == "-e")
            destination = &options.algorithm;
        else if (flag == "-o")
            destination = &options.output;
        else
            throw std::runtime_error("unknown option: " + flag);

        if (!destination->empty())
            throw std::runtime_error("duplicate option: " + flag);
        if (++i == argc || std::string(argv[i]).empty())
            throw std::runtime_error("missing value for " + flag);
        *destination = argv[i];
    }

    if (!options.help) {
        if (options.input.empty() || options.algorithm.empty() ||
            options.output.empty())
            throw std::runtime_error("required options are -i, -e, and -o");
        if (options.algorithm != "rm" && options.algorithm != "edf")
            throw std::runtime_error("-e must be rm or edf");
    }
    return options;
}

int main(int argc, char** argv) {
    try {
        const Options options = parse_options(argc, argv);
        if (options.help) {
            std::cout << "Usage: " << argv[0]
                      << " -i INPUT -e rm|edf -o OUTPUT\n";
            return 0;
        }

        const std::vector<Task> tasks = read_tasks(options.input);
        const Int h = hyperperiod(tasks);
        const bool rm = options.algorithm == "rm";
        const bool u_ok = utilization_at_most_one(tasks, h);

        long double utilization = 0;
        Int max_phase = 0;
        for (const Task& task : tasks) {
            utilization += static_cast<long double>(task.execution) / task.period;
            max_phase = std::max(max_phase, task.phase);
        }

        // The RM utilization bound is reported, but never substitutes
        // for response-time analysis, even with implicit deadlines.
        const bool analysis_pass = rm
            ? rm_response_time_analysis(tasks)
            : edf_analysis(tasks, h, u_ok);

        bool schedulable;
        if (!u_ok) {
            // Permanent overload is impossible to schedule for any phases.
            schedulable = false;
        } else if (analysis_pass) {
            schedulable = true;
        } else if (max_phase == 0) {
            // The applicable synchronous analysis is exact.
            schedulable = false;
        } else {
            // A failed sufficient test must not reject a feasible offset
            // task set. Check through the specified asynchronous horizon,
            // including deadlines exactly at that endpoint.
            const Wide horizon = Wide(max_phase) + Wide(2) * h;
            schedulable = simulate(tasks, rm, horizon, nullptr, true);
        }

        std::ofstream out(options.output);
        if (!out)
            throw std::runtime_error("cannot open output file: " + options.output);

        out << (rm ? "RM" : "EDF") << '\n'
            << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << '\n'
            << std::fixed << std::setprecision(3)
            << "U = " << utilization << '\n';

        if (rm) {
            const long double n = static_cast<long double>(tasks.size());
            const long double bound = n * std::expm1(std::log(2.0L) / n);
            out << "UB = " << bound << '\n';
        } else {
            out << "UB = 1.0\n";
        }

        out << "HYPERPERIOD = " << h << "\n\n";
        simulate(tasks, rm, h, &out, false);

        out.close();
        if (!out)
            throw std::runtime_error("error writing output file: " + options.output);

        // Unschedulability is a normal result, not a program error.
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "sched: " << e.what() << '\n';
        return 1;
    }
}
```
The implementation uses integer time units, preemptive scheduling, and separate jobs for overlapping task releases. Ambiguities—including tie-breaking, missed-job handling, and the hyperperiod boundary—are documented in comments.

Makefile
```makefile
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra -Wpedantic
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
#include <tuple>
#include <vector>

using Time = std::uint64_t;

static constexpr Time INPUT_LIMIT =
    static_cast<Time>(std::numeric_limits<std::int64_t>::max());

struct Task {
    std::string name;
    Time phase;
    Time period;
    Time execution;
    Time deadline; // Relative deadline; a job's absolute deadline is release + D.
};

struct Options {
    std::string input;
    std::string output;
    bool edf = false;
};

static std::string trim(const std::string& s) {
    const auto first = s.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) return "";
    const auto last = s.find_last_not_of(" \t\r\n");
    return s.substr(first, last - first + 1);
}

static Options parseOptions(int argc, char** argv) {
    Options options;
    bool haveInput = false, haveOutput = false, haveAlgorithm = false;

    for (int i = 1; i < argc; ++i) {
        const std::string flag = argv[i];
        if (flag != "-i" && flag != "-o" && flag != "-e")
            throw std::runtime_error("unknown option: " + flag);
        if (++i == argc)
            throw std::runtime_error("missing value for " + flag);

        const std::string value = argv[i];
        if (flag == "-i") {
            if (haveInput) throw std::runtime_error("duplicate -i");
            options.input = value;
            haveInput = true;
        } else if (flag == "-o") {
            if (haveOutput) throw std::runtime_error("duplicate -o");
            options.output = value;
            haveOutput = true;
        } else {
            if (haveAlgorithm) throw std::runtime_error("duplicate -e");
            if (value != "rm" && value != "edf")
                throw std::runtime_error("-e must be rm or edf");
            options.edf = value == "edf";
            haveAlgorithm = true;
        }
    }

    if (!haveInput || !haveOutput || !haveAlgorithm)
        throw std::runtime_error(
            "usage: ./sched -i INPUT -e rm|edf -o OUTPUT");

    return options;
}

static Time parseTime(const std::string& text) {
    // Assumption: the unit-by-unit output implies integral input times.
    // Limit individual parameters to INT64_MAX so release + deadline and
    // release + period are representable in uint64_t during simulation.
    if (text.empty())
        throw std::runtime_error("empty numeric field");

    Time value = 0;
    const auto result =
        std::from_chars(text.data(), text.data() + text.size(), value);

    if (result.ec != std::errc() ||
        result.ptr != text.data() + text.size() ||
        value > INPUT_LIMIT) {
        throw std::runtime_error(
            "expected a nonnegative integer no larger than INT64_MAX: " + text);
    }
    return value;
}

static std::vector<Task> readTasks(const std::string& filename) {
    std::ifstream input(filename);
    if (!input)
        throw std::runtime_error("cannot open input file: " + filename);

    std::vector<Task> tasks;
    std::set<std::string> names;
    std::string line;
    std::size_t lineNumber = 0;

    while (std::getline(input, line)) {
        ++lineNumber;
        if (trim(line).empty()) continue;

        try {
            std::vector<std::string> fields;
            std::size_t start = 0;
            while (true) {
                const auto comma = line.find(',', start);
                if (comma == std::string::npos) {
                    fields.push_back(trim(line.substr(start)));
                    break;
                }
                fields.push_back(trim(line.substr(start, comma - start)));
                start = comma + 1;
            }

            if (fields.size() != 5)
                throw std::runtime_error("expected exactly five CSV fields");

            // Names must be single output tokens; duplicate names would make
            // deadline-miss reports ambiguous.
            if (fields[0].empty() ||
                fields[0].find_first_of(" \t\r\n") != std::string::npos)
                throw std::runtime_error("task name must be a nonempty token");

            Task task{fields[0], parseTime(fields[1]), parseTime(fields[2]),
                      parseTime(fields[3]), parseTime(fields[4])};

            if (task.period == 0 || task.deadline == 0)
                throw std::runtime_error("period and deadline must be positive");
            if (!names.insert(task.name).second)
                throw std::runtime_error("duplicate task name: " + task.name);

            // Zero execution time is allowed: such jobs complete on release.
            tasks.push_back(std::move(task));
        } catch (const std::exception& error) {
            throw std::runtime_error(
                filename + ":" + std::to_string(lineNumber) + ": " +
                error.what());
        }
    }

    if (input.bad())
        throw std::runtime_error("error reading input file: " + filename);
    if (tasks.empty())
        throw std::runtime_error("input contains no tasks");

    return tasks;
}

static Time hyperperiod(const std::vector<Task>& tasks) {
    Time result = 1;
    for (const auto& task : tasks) {
        const Time quotient = result / std::gcd(result, task.period);
        if (quotient > INPUT_LIMIT / task.period)
            throw std::runtime_error("hyperperiod exceeds INT64_MAX");
        result = quotient * task.period;
    }
    return result;
}

static long double utilization(const std::vector<Task>& tasks) {
    // Compensated summation reduces rounding error near U = 1.
    long double sum = 0;
    long double correction = 0;
    for (const auto& task : tasks) {
        const long double term =
            static_cast<long double>(task.execution) / task.period;
        const long double adjusted = term - correction;
        const long double next = sum + adjusted;
        correction = (next - sum) - adjusted;
        sum = next;
    }
    return sum;
}

static bool rmResponseTimeTest(const std::vector<Task>& tasks) {
    std::vector<std::size_t> order(tasks.size());
    std::iota(order.begin(), order.end(), std::size_t{0});

    // Assumption: equal RM periods are ordered by input-file position.
    std::stable_sort(order.begin(), order.end(),
        [&](std::size_t a, std::size_t b) {
            return tasks[a].period < tasks[b].period;
        });

    bool allPass = true;
    for (std::size_t i = 0; i < order.size(); ++i) {
        const Task& task = tasks[order[i]];
        Time response = task.execution;
        bool passes = response <= task.deadline;

        // Always run response-time analysis, irrespective of the utilization
        // bound. Equality with the deadline is successful: completing at D
        // meets the deadline. Use the explicit relative deadline, not P, where
        // the assignment's prose and final displayed inequality disagree.
        while (passes) {
            Time next = task.execution;
            for (std::size_t j = 0; j < i; ++j) {
                const Task& higher = tasks[order[j]];
                const Time jobs =
                    response / higher.period +
                    (response % higher.period != 0);

                // Check against the deadline before multiplying or adding,
                // avoiding overflow even for very large input parameters.
                if (higher.execution != 0 &&
                    jobs > (task.deadline - next) / higher.execution) {
                    passes = false;
                    break;
                }
                next += jobs * higher.execution;
            }

            if (!passes || next == response) break;
            response = next;
        }
        if (!passes) allPass = false;
    }
    return allPass;
}

struct Job {
    std::size_t task;
    Time release;
    Time deadline;
    Time remaining;
};

using JobPtr = std::shared_ptr<Job>;

struct ReadyLater {
    const std::vector<Task>* tasks;
    bool edf;

    bool operator()(const JobPtr& a, const JobPtr& b) const {
        if (edf) {
            // Assumption: equal EDF deadlines use earlier release first,
            // then input-file order. This reproduces the supplied EDF trace.
            return std::tie(a->deadline, a->release, a->task) >
                   std::tie(b->deadline, b->release, b->task);
        }

        // RM task priority is fixed; overlapping jobs of one task use FIFO.
        return std::make_tuple((*tasks)[a->task].period, a->task, a->release) >
               std::make_tuple((*tasks)[b->task].period, b->task, b->release);
    }
};

struct DeadlineLater {
    bool operator()(const JobPtr& a, const JobPtr& b) const {
        return std::tie(a->deadline, a->task, a->release) >
               std::tie(b->deadline, b->task, b->release);
    }
};

struct Release {
    Time time;
    std::size_t task;
};

struct ReleaseLater {
    bool operator()(const Release& a, const Release& b) const {
        return std::tie(a.time, a.task) > std::tie(b.time, b.task);
    }
};

static bool simulate(const std::vector<Task>& tasks, Time horizon,
                     bool edf, std::ostream* output) {
    std::priority_queue<JobPtr, std::vector<JobPtr>, ReadyLater>
        ready(ReadyLater{&tasks, edf});
    std::priority_queue<JobPtr, std::vector<JobPtr>, DeadlineLater> deadlines;
    std::priority_queue<Release, std::vector<Release>, ReleaseLater> releases;

    for (std::size_t i = 0; i < tasks.size(); ++i)
        if (tasks[i].phase < horizon)
            releases.push(Release{tasks[i].phase, i});

    bool anyMiss = false;

    auto collectMisses = [&](Time time) {
        std::vector<std::string> misses;
        while (!deadlines.empty() && deadlines.top()->deadline <= time) {
            const JobPtr job = deadlines.top();
            deadlines.pop();

            if (job->remaining != 0) {
                anyMiss = true;
                misses.push_back(tasks[job->task].name);
            }
        }

        // Task-name ordering is lexicographic, not numeric-suffix ordering.
        std::sort(misses.begin(), misses.end());
        return misses;
    };

    // Assumption: simulate exactly [0, H), not [phase, phase + H).
    // At integer t, check deadlines, release jobs, then execute [t, t+1).
    // Thus completion in [D-1, D) is on time; work remaining at D is late.
    for (Time time = 0; time < horizon; ++time) {
        const auto misses = collectMisses(time);

        while (!releases.empty() && releases.top().time == time) {
            const Release release = releases.top();
            releases.pop();
            const Task& task = tasks[release.task];

            if (task.execution != 0) {
                auto job = std::make_shared<Job>(
                    Job{release.task, time, time + task.deadline,
                        task.execution});
                ready.push(job);
                deadlines.push(job);
            }

            const Time next = time + task.period;
            if (next < horizon)
                releases.push(Release{next, release.task});
        }

        JobPtr running;
        if (!ready.empty()) {
            running = ready.top();
            ready.pop();
        }

        if (output) {
            // Preserve a blank task field when the CPU is idle.
            *output << time << ' ';
            if (running) *output << tasks[running->task].name;
            *output << ' ';
            for (std::size_t i = 0; i < misses.size(); ++i) {
                if (i != 0) *output << ' ';
                *output << "DEADLINE_MISS(" << misses[i] << ')';
            }
            *output << '\n';
        }

        if (running) {
            --running->remaining;
            if (running->remaining != 0)
                ready.push(running);
        }

        // Assumption: missed jobs are not discarded. Each is reported once,
        // at its deadline, and remains runnable until it completes.
    }

    // A miss exactly at H affects the header, but H is outside the requested
    // output interval, so do not add an extra execution row or move its marker
    // incorrectly to H-1. Jobs with deadlines after H are not declared late.
    collectMisses(horizon);
    return anyMiss;
}

int main(int argc, char** argv) {
    try {
        const Options options = parseOptions(argc, argv);
        const std::vector<Task> tasks = readTasks(options.input);
        const Time horizon = hyperperiod(tasks);
        const long double u = utilization(tasks);
        const long double n = static_cast<long double>(tasks.size());
        const long double bound =
            options.edf ? 1.0L : n * std::expm1(std::log(2.0L) / n);

        // Assumption: use the assignment's specified analytic tests for the
        // header, additionally rejecting any observed deadline miss.
        //
        // Theory caveat: EDF's U <= 1 criterion is exact for implicit deadlines
        // (D=P), not general relative deadlines. The supplied single-job RM
        // recurrence is not an exact general arbitrary-deadline/offset test
        // either. We implement those requested tests, rather than silently
        // claiming a stronger infinite-horizon analysis. One hyperperiod of
        // simulation alone is not such a proof for arbitrary offsets/D.
        //
        // A small floating-point tolerance handles roundoff at U = 1.
        const long double tolerance =
            32 * std::numeric_limits<long double>::epsilon();
        const bool analyticPass =
            options.edf ? u <= 1.0L + tolerance
                        : rmResponseTimeTest(tasks);

        // Two deterministic passes let the header incorporate observed misses
        // without keeping an entire hyperperiod's text output in memory.
        const bool observedMiss =
            simulate(tasks, horizon, options.edf, nullptr);
        const bool schedulable = analyticPass && !observedMiss;

        std::ofstream output(options.output, std::ios::trunc);
        if (!output)
            throw std::runtime_error(
                "cannot open output file: " + options.output);

        output << (options.edf ? "EDF\n" : "RM\n")
               << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n")
               << std::fixed << std::setprecision(3)
               << "U = " << u << '\n';

        if (options.edf)
            output << "UB = 1.0\n";
        else
            output << "UB = " << bound << '\n';

        output << "HYPERPERIOD = " << horizon << "\n\n";

        simulate(tasks, horizon, options.edf, &output);
        output.close();
        if (!output)
            throw std::runtime_error(
                "error writing output file: " + options.output);

        return 0;
    } catch (const std::exception& error) {
        std::cerr << "sched: " << error.what() << '\n';
        return 1;
    }
}
```

Build and run:
```sh
make
./sched -i input.txt -e rm -o output.txt
./sched -e edf -o output.txt -i input.txt
```
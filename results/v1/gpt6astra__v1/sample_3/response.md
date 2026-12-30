Build with `make`, then run:
```sh
./sched -i input.txt -e rm -o output.txt
```

Assumptions about tie-breaking, integer time, schedulability tests, and hyperperiod boundaries are documented in the source.

Makefile
```makefile
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra
CPPFLAGS ?=
LDFLAGS ?=
LDLIBS ?=

.PHONY: all clean

all: sched

sched: sched.cpp
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) sched.cpp -o $@ $(LDFLAGS) $(LDLIBS)

clean:
	rm -f sched
```

sched.cpp
```cpp
#include <algorithm>
#include <cctype>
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
#include <utility>
#include <vector>

using Time = long long;
// Linux gcc/g++ supports this type. It prevents overflow when computing
// absolute deadlines, future releases, and response-time intermediate values.
using Wide = __int128_t;

struct Task {
    std::string name;
    Time phase;
    Time period;
    Time execution;
    Time deadline;
};

struct Options {
    std::string input;
    std::string output;
    bool edf = false;
};

static std::string trim(const std::string& text) {
    std::size_t first = 0;
    std::size_t last = text.size();

    while (first < last &&
           std::isspace(static_cast<unsigned char>(text[first]))) {
        ++first;
    }
    while (last > first &&
           std::isspace(static_cast<unsigned char>(text[last - 1]))) {
        --last;
    }

    return text.substr(first, last - first);
}

static void usage(std::ostream& out) {
    out << "Usage: ./sched -i INPUT -e rm|edf -o OUTPUT\n";
}

static Options parseOptions(int argc, char** argv) {
    Options options;
    bool haveInput = false;
    bool haveOutput = false;
    bool haveAlgorithm = false;

    for (int i = 1; i < argc; ++i) {
        const std::string flag = argv[i];

        if (flag != "-i" && flag != "-e" && flag != "-o") {
            throw std::runtime_error("unknown argument: " + flag);
        }
        if (i + 1 >= argc) {
            throw std::runtime_error("missing value for " + flag);
        }

        const std::string value = argv[++i];
        if (value.empty()) {
            throw std::runtime_error("empty value for " + flag);
        }

        if (flag == "-i") {
            if (haveInput) {
                throw std::runtime_error("duplicate -i flag");
            }
            haveInput = true;
            options.input = value;
        } else if (flag == "-o") {
            if (haveOutput) {
                throw std::runtime_error("duplicate -o flag");
            }
            haveOutput = true;
            options.output = value;
        } else {
            if (haveAlgorithm) {
                throw std::runtime_error("duplicate -e flag");
            }
            if (value != "rm" && value != "edf") {
                throw std::runtime_error("-e must be rm or edf");
            }
            haveAlgorithm = true;
            options.edf = value == "edf";
        }
    }

    if (!haveInput || !haveOutput || !haveAlgorithm) {
        throw std::runtime_error("-i, -e, and -o are all required");
    }
    return options;
}

static Time parseTime(const std::string& text) {
    // Assumption: all time parameters are nonnegative decimal integers,
    // since the requested output describes individual integer CPU cycles.
    if (text.empty()) {
        throw std::runtime_error("empty numeric field");
    }

    Time result = 0;
    constexpr Time maximum = std::numeric_limits<Time>::max();

    for (unsigned char ch : text) {
        if (ch < '0' || ch > '9') {
            throw std::runtime_error(
                "expected a nonnegative integer, got: " + text);
        }
        const int digit = ch - '0';
        if (result > (maximum - digit) / 10) {
            throw std::runtime_error("integer is too large: " + text);
        }
        result = result * 10 + digit;
    }

    return result;
}

static std::vector<Task> readTasks(const std::string& filename) {
    std::ifstream input(filename);
    if (!input) {
        throw std::runtime_error("cannot open input file: " + filename);
    }

    std::vector<Task> tasks;
    std::set<std::string> names;
    std::string line;
    std::size_t lineNumber = 0;

    while (std::getline(input, line)) {
        ++lineNumber;
        line = trim(line);
        if (line.empty()) {
            continue; // Assumption: blank input lines may be ignored.
        }

        try {
            std::vector<std::string> fields;
            std::size_t start = 0;

            for (;;) {
                const std::size_t comma = line.find(',', start);
                if (comma == std::string::npos) {
                    fields.push_back(trim(line.substr(start)));
                    break;
                }
                fields.push_back(trim(line.substr(start, comma - start)));
                start = comma + 1;
            }

            if (fields.size() != 5) {
                throw std::runtime_error(
                    "expected exactly five comma-separated fields");
            }

            // Names must be unique output tokens. Reject characters that
            // would make the required whitespace-delimited output ambiguous.
            if (fields[0].empty()) {
                throw std::runtime_error("task name is empty");
            }
            for (unsigned char ch : fields[0]) {
                if (std::isspace(ch) || std::iscntrl(ch) ||
                    ch == '(' || ch == ')') {
                    throw std::runtime_error(
                        "invalid character in task name");
                }
            }
            if (!names.insert(fields[0]).second) {
                throw std::runtime_error(
                    "duplicate task name: " + fields[0]);
            }

            Task task{
                fields[0],
                parseTime(fields[1]),
                parseTime(fields[2]),
                parseTime(fields[3]),
                parseTime(fields[4])
            };

            if (task.period == 0) {
                throw std::runtime_error("period must be positive");
            }

            // Zero execution is allowed and completes immediately.
            // Zero relative deadline is allowed; positive execution then
            // causes a miss immediately upon release.
            tasks.push_back(std::move(task));
        } catch (const std::exception& error) {
            throw std::runtime_error(
                "input line " + std::to_string(lineNumber) +
                ": " + error.what());
        }
    }

    if (input.bad()) {
        throw std::runtime_error("error while reading input file");
    }
    if (tasks.empty()) {
        throw std::runtime_error("input contains no tasks");
    }

    return tasks;
}

static Time hyperperiod(const std::vector<Task>& tasks) {
    Time result = 1;

    for (const Task& task : tasks) {
        const Time factor = task.period / std::gcd(result, task.period);
        if (result > std::numeric_limits<Time>::max() / factor) {
            throw std::runtime_error(
                "hyperperiod exceeds the supported 64-bit time range");
        }
        result *= factor;
    }

    return result;
}

static bool edfUtilizationTest(const std::vector<Task>& tasks, Time h) {
    // Because every period divides H, sum(C_i * H/P_i) <= H is an exact
    // integer version of U <= 1. Floating-point rounding cannot change it.
    Wide demand = 0;
    for (const Task& task : tasks) {
        demand += static_cast<Wide>(task.execution) * (h / task.period);
        if (demand > h) {
            return false;
        }
    }
    return true;
}

static bool rmResponseTimeTest(const std::vector<Task>& tasks) {
    std::vector<std::size_t> order(tasks.size());
    std::iota(order.begin(), order.end(), std::size_t{0});

    // Assumption: equal RM periods are resolved by input order, establishing
    // one permanent fixed-priority order for both analysis and simulation.
    std::stable_sort(order.begin(), order.end(),
                     [&](std::size_t a, std::size_t b) {
                         return tasks[a].period < tasks[b].period;
                     });

    bool allPass = true;

    for (std::size_t position = 0; position < order.size(); ++position) {
        const Task& task = tasks[order[position]];

        if (task.execution == 0) {
            continue;
        }

        Wide response = task.execution;
        bool passes = true;

        for (;;) {
            // Assumption: D is a relative deadline. Completion exactly at
            // the deadline succeeds, so use <= D rather than the conflicting
            // strict "< T_i" expression in the specification.
            if (response > task.deadline) {
                passes = false;
                break;
            }

            Wide next = task.execution;

            for (std::size_t higher = 0; higher < position; ++higher) {
                const Task& hp = tasks[order[higher]];
                const Wide jobs =
                    (response + hp.period - 1) / hp.period;
                next += jobs * hp.execution;

                // All remaining terms are nonnegative; stop before any
                // unnecessarily large accumulation.
                if (next > task.deadline) {
                    break;
                }
            }

            if (next == response) {
                break;
            }
            response = next;
        }

        // Analyze every task, even after discovering an earlier failure.
        allPass = allPass && passes;
    }

    return allPass;
}

struct Job {
    std::size_t task;
    Wide release;
    Wide deadline;
    Time remaining;
};

using JobPtr = std::shared_ptr<Job>;

struct ReadyCompare {
    const std::vector<Task>* tasks;
    bool edf;

    bool operator()(const JobPtr& a, const JobPtr& b) const {
        if (edf) {
            if (a->deadline != b->deadline) {
                return a->deadline > b->deadline;
            }

            // Assumption: equal EDF absolute deadlines are ordered by
            // earlier release, then input order. This reproduces the
            // example, including T3 continuing at t=4 and t=18.
            if (a->release != b->release) {
                return a->release > b->release;
            }
            return a->task > b->task;
        }

        const Time pa = (*tasks)[a->task].period;
        const Time pb = (*tasks)[b->task].period;
        if (pa != pb) {
            return pa > pb;
        }
        if (a->task != b->task) {
            return a->task > b->task;
        }

        // Overlapping jobs of one task execute in release order.
        return a->release > b->release;
    }
};

struct DeadlineCompare {
    bool operator()(const JobPtr& a, const JobPtr& b) const {
        if (a->deadline != b->deadline) {
            return a->deadline > b->deadline;
        }
        if (a->task != b->task) {
            return a->task > b->task;
        }
        return a->release > b->release;
    }
};

static bool simulate(const std::vector<Task>& tasks,
                     bool edf,
                     Time h,
                     std::FILE* timeline) {
    std::priority_queue<JobPtr, std::vector<JobPtr>, ReadyCompare>
        ready(ReadyCompare{&tasks, edf});

    std::priority_queue<JobPtr, std::vector<JobPtr>, DeadlineCompare>
        deadlines;

    using Release = std::pair<Wide, std::size_t>;
    std::priority_queue<Release, std::vector<Release>,
                        std::greater<Release>> releases;

    for (std::size_t i = 0; i < tasks.size(); ++i) {
        if (tasks[i].phase < h) {
            releases.emplace(tasks[i].phase, i);
        }
    }

    bool missed = false;

    auto collectMisses = [&](Wide now) {
        std::vector<std::size_t> misses;

        while (!deadlines.empty() && deadlines.top()->deadline <= now) {
            JobPtr job = deadlines.top();
            deadlines.pop();

            if (job->remaining > 0) {
                misses.push_back(job->task);
                missed = true;
            }
        }

        std::sort(misses.begin(), misses.end(),
                  [&](std::size_t a, std::size_t b) {
                      return tasks[a].name < tasks[b].name;
                  });
        return misses;
    };

    // Assumption: "one hyperperiod" means [0,H), not [max_phase,max_phase+H).
    // Row t describes execution over [t,t+1).
    for (Time now = 0; now < h; ++now) {
        while (!releases.empty() && releases.top().first == now) {
            const std::size_t id = releases.top().second;
            releases.pop();
            const Task& task = tasks[id];

            if (task.execution > 0) {
                auto job = std::make_shared<Job>(Job{
                    id,
                    now,
                    static_cast<Wide>(now) + task.deadline,
                    task.execution
                });
                ready.push(job);
                deadlines.push(job);
            }

            const Wide next = static_cast<Wide>(now) + task.period;
            if (next < h) {
                releases.emplace(next, id);
            }
        }

        // Releases precede this check so zero-deadline jobs are handled.
        // Previous-cycle execution is already accounted for: a job that
        // finished at exactly 'now' is not late.
        const auto misses = collectMisses(now);

        const char* runningName = "";
        if (!ready.empty()) {
            JobPtr running = ready.top();
            runningName = tasks[running->task].name.c_str();
            --running->remaining;
            if (running->remaining == 0) {
                ready.pop();
            }
        }

        std::fprintf(timeline, "%lld %s", now, runningName);
        for (std::size_t id : misses) {
            std::fprintf(timeline, " DEADLINE_MISS(%s)",
                         tasks[id].name.c_str());
        }
        std::fputc('\n', timeline);

        // Assumption: late jobs are retained and execute to completion;
        // each miss is reported once, at its absolute deadline.
    }

    // H is an endpoint, not an execution cycle. A miss exactly at H affects
    // the status, but no extra row H is emitted, preserving exactly H rows.
    // Jobs released at H belong to the next hyperperiod and are not created.
    collectMisses(h);

    if (std::ferror(timeline)) {
        throw std::runtime_error("failed to write temporary timeline");
    }

    return missed;
}

int main(int argc, char** argv) {
    try {
        if (argc == 2 &&
            (std::string(argv[1]) == "-h" ||
             std::string(argv[1]) == "--help")) {
            usage(std::cout);
            return 0;
        }

        const Options options = parseOptions(argc, argv);
        const std::vector<Task> tasks = readTasks(options.input);
        const Time h = hyperperiod(tasks);

        long double utilization = 0.0L;
        for (const Task& task : tasks) {
            utilization += static_cast<long double>(task.execution) /
                           static_cast<long double>(task.period);
        }

        const long double n = static_cast<long double>(tasks.size());
        const long double rmBound =
            n * std::expm1(std::log(2.0L) / n);

        /*
         * Schedulability interpretation:
         *
         * Use the analyses explicitly requested by the assignment:
         *   RM: always perform the response-time fixed-point test.
         *       The utilization bound is reported, not used to reject a
         *       task set that passes response-time analysis.
         *   EDF: use U <= 1.
         *
         * Additionally, an actual miss in the simulated interval always
         * makes the result NOT SCHEDULABLE.
         *
         * Important theoretical assumption: the assignment's EDF utilization
         * criterion is an exact theorem for implicit deadlines (D=P).
         * The given single-job RM recurrence is the standard test for
         * implicit/constrained deadlines and is phase-independent.
         * We honor these prescribed tests rather than claiming they provide
         * exact infinite-horizon analysis for arbitrary offsets and D>P.
         * The simulator itself supports all supplied relative deadlines and
         * offsets, including overlapping jobs.
         */
        const bool analysisPasses =
            options.edf ? edfUtilizationTest(tasks, h)
                        : rmResponseTimeTest(tasks);

        // Spool rows instead of keeping an entire hyperperiod in RAM. This
        // also lets observed misses influence the header before it is written.
        std::unique_ptr<std::FILE, decltype(&std::fclose)>
            timeline(std::tmpfile(), &std::fclose);

        if (!timeline) {
            throw std::runtime_error("cannot create temporary timeline");
        }

        const bool observedMiss =
            simulate(tasks, options.edf, h, timeline.get());
        const bool schedulable = analysisPasses && !observedMiss;

        if (std::fflush(timeline.get()) != 0 ||
            std::fseek(timeline.get(), 0, SEEK_SET) != 0) {
            throw std::runtime_error("cannot rewind temporary timeline");
        }

        // Input has already been fully read, so even identical input/output
        // pathnames do not corrupt the simulation.
        std::ofstream output(options.output,
                             std::ios::out | std::ios::binary);
        if (!output) {
            throw std::runtime_error(
                "cannot open output file: " + options.output);
        }
        output.imbue(std::locale::classic());

        output << (options.edf ? "EDF\n" : "RM\n")
               << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n")
               << std::fixed << std::setprecision(3)
               << "U = " << utilization << '\n'
               << "UB = ";

        if (options.edf) {
            output << "1.0\n";
        } else {
            output << rmBound << '\n';
        }

        output << "HYPERPERIOD = " << h << "\n\n";

        char buffer[65536];
        for (;;) {
            const std::size_t count =
                std::fread(buffer, 1, sizeof(buffer), timeline.get());
            if (count != 0) {
                output.write(buffer, static_cast<std::streamsize>(count));
            }
            if (count < sizeof(buffer)) {
                if (std::ferror(timeline.get())) {
                    throw std::runtime_error(
                        "failed to read temporary timeline");
                }
                break;
            }
        }

        output.close();
        if (!output) {
            throw std::runtime_error("failed to write output file");
        }

        return 0;
    } catch (const std::exception& error) {
        std::cerr << "sched: " << error.what() << '\n';
        return 1;
    }
}
```
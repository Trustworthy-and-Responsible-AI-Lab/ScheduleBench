The implementation below uses preemptive, unit-time scheduling and reproduces the supplied RM and EDF examples. Assumptions about ties, deadline boundaries, and schedulability tests are documented in the source.

Makefile
```makefile
CXX ?= g++
CPPFLAGS ?=
CXXFLAGS ?= -O2 -Wall -Wextra
LDFLAGS ?=
LDLIBS ?=

.PHONY: all clean

all: sched

sched: sched.cpp
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++17 sched.cpp $(LDFLAGS) $(LDLIBS) -o $@

clean:
	rm -f sched
```

sched.cpp
```cpp
#include <algorithm>
#include <charconv>
#include <cmath>
#include <cctype>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <numeric>
#include <queue>
#include <stdexcept>
#include <string>
#include <system_error>
#include <tuple>
#include <vector>

/*
 * Assumptions and interpretation of specification ambiguities:
 *
 * 1. Parameters are integer time units. Phases and execution times are
 *    nonnegative; periods and relative deadlines are positive.
 *    Task names are unique, whitespace-free tokens.
 *
 * 2. A job released at r has absolute deadline r + d. Executing during
 *    [t, t+1) consumes one unit. Completion exactly at a deadline succeeds.
 *    Unfinished jobs are reported at their absolute deadline, before the
 *    execution interval beginning there.
 *
 * 3. Missed jobs are retained, not discarded. Each job is reported only once.
 *    Multiple outstanding jobs of the same task are represented separately.
 *
 * 4. RM ties: task name in lexicographic order establishes a fixed priority.
 *    Jobs of the same task execute oldest first.
 *    EDF ties: earlier release, then lexicographic task name. This gives the
 *    tie behavior in the supplied EDF example.
 *
 * 5. Simulate [0, H), without shifting the horizon by task phases.
 *    There are exactly H trace lines. Deadlines at H are checked for the
 *    status, but have no trace line because H is outside this interval.
 *
 * 6. The analytical tests are the tests requested in the assignment:
 *    RM response-time iteration, and EDF utilization <= 1.
 *    RM compares response time with the relative deadline, inclusively;
 *    the prose deadline rule takes precedence over the inconsistent R < T
 *    expression. Exceeding the RM utilization bound alone does not fail RM.
 *    Utilization <= 1 is also required for RM, since it is necessary for
 *    any indefinitely recurring task set.
 *
 *    The supplied analytical tests are not a general exact analysis for
 *    arbitrary offsets and arbitrary relative deadlines. We apply them
 *    as specified, and any deadline miss observed in the simulation
 *    overrides a passing analytical result.
 *
 * 7. Blank input lines are ignored. Numeric inputs and the hyperperiod
 *    must fit in a signed 64-bit positive range. Internal absolute
 *    deadlines use unsigned 64-bit values to allow r + d safely.
 */

using Time = std::uint64_t;
using Wide = unsigned __int128;

constexpr Time MAX_INPUT =
    static_cast<Time>(std::numeric_limits<std::int64_t>::max());

enum class Algorithm { RM, EDF };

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
    Algorithm algorithm = Algorithm::RM;
    bool help = false;
};

[[noreturn]] static void fail(const std::string& message)
{
    throw std::runtime_error(message);
}

static std::string trim(const std::string& text)
{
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

static Options parseOptions(int argc, char** argv)
{
    Options result;

    if (argc == 2 &&
        (std::string(argv[1]) == "--help" ||
         std::string(argv[1]) == "-h")) {
        result.help = true;
        return result;
    }

    bool haveInput = false;
    bool haveOutput = false;
    bool haveAlgorithm = false;

    for (int i = 1; i < argc; ++i) {
        const std::string flag = argv[i];

        if (flag != "-i" && flag != "-o" && flag != "-e") {
            fail("Unknown argument: " + flag);
        }
        if (i + 1 >= argc) {
            fail("Missing value for " + flag);
        }
        const std::string value = argv[++i];

        if (flag == "-i") {
            if (haveInput) {
                fail("Duplicate -i option");
            }
            result.input = value;
            haveInput = true;
        } else if (flag == "-o") {
            if (haveOutput) {
                fail("Duplicate -o option");
            }
            result.output = value;
            haveOutput = true;
        } else {
            if (haveAlgorithm) {
                fail("Duplicate -e option");
            }
            if (value == "rm") {
                result.algorithm = Algorithm::RM;
            } else if (value == "edf") {
                result.algorithm = Algorithm::EDF;
            } else {
                fail("Algorithm must be rm or edf");
            }
            haveAlgorithm = true;
        }
    }

    if (!haveInput || !haveOutput || !haveAlgorithm ||
        result.input.empty() || result.output.empty()) {
        fail("Usage: ./sched -i INPUT -e rm|edf -o OUTPUT");
    }

    return result;
}

static Time parseNumber(const std::string& text, std::size_t lineNumber)
{
    Time value = 0;
    const char* begin = text.data();
    const char* end = begin + text.size();
    const auto conversion = std::from_chars(begin, end, value);

    if (text.empty() || conversion.ec != std::errc{} ||
        conversion.ptr != end || value > MAX_INPUT) {
        fail("Invalid nonnegative integer on input line " +
             std::to_string(lineNumber) + ": " + text);
    }

    return value;
}

static std::vector<Task> readTasks(const std::string& path)
{
    std::ifstream input(path);
    if (!input) {
        fail("Cannot open input file: " + path);
    }

    std::vector<Task> tasks;
    std::string line;
    std::size_t lineNumber = 0;

    while (std::getline(input, line)) {
        ++lineNumber;
        line = trim(line);
        if (line.empty()) {
            continue;
        }

        std::vector<std::string> fields;
        std::size_t start = 0;

        while (true) {
            const std::size_t comma = line.find(',', start);
            if (comma == std::string::npos) {
                fields.push_back(trim(line.substr(start)));
                break;
            }
            fields.push_back(trim(line.substr(start, comma - start)));
            start = comma + 1;
        }

        if (fields.size() != 5) {
            fail("Expected five comma-separated fields on input line " +
                 std::to_string(lineNumber));
        }

        if (fields[0].empty() ||
            std::any_of(fields[0].begin(), fields[0].end(),
                        [](unsigned char ch) { return std::isspace(ch); })) {
            fail("Task name must be a nonempty, whitespace-free token on "
                 "input line " + std::to_string(lineNumber));
        }

        Task task{
            fields[0],
            parseNumber(fields[1], lineNumber),
            parseNumber(fields[2], lineNumber),
            parseNumber(fields[3], lineNumber),
            parseNumber(fields[4], lineNumber)
        };

        if (task.period == 0 || task.deadline == 0) {
            fail("Period and deadline must be positive on input line " +
                 std::to_string(lineNumber));
        }

        tasks.push_back(std::move(task));
    }

    if (input.bad()) {
        fail("Error reading input file: " + path);
    }
    if (tasks.empty()) {
        fail("Input must contain at least one task");
    }

    // Indices now also encode lexicographic task-name order.
    std::sort(tasks.begin(), tasks.end(),
              [](const Task& a, const Task& b) {
                  return a.name < b.name;
              });

    for (std::size_t i = 1; i < tasks.size(); ++i) {
        if (tasks[i - 1].name == tasks[i].name) {
            fail("Duplicate task name: " + tasks[i].name);
        }
    }

    return tasks;
}

static Time hyperperiod(const std::vector<Task>& tasks)
{
    Time result = 1;

    for (const Task& task : tasks) {
        const Time reduced = result / std::gcd(result, task.period);

        if (reduced > MAX_INPUT / task.period) {
            fail("Hyperperiod exceeds the supported 64-bit range");
        }

        result = reduced * task.period;
    }

    return result;
}

static long double utilization(const std::vector<Task>& tasks)
{
    // Compensated summation reduces error near utilization 1.
    long double sum = 0.0L;
    long double compensation = 0.0L;

    for (const Task& task : tasks) {
        const long double term =
            static_cast<long double>(task.execution) /
            static_cast<long double>(task.period);

        const long double adjusted = term - compensation;
        const long double next = sum + adjusted;
        compensation = (next - sum) - adjusted;
        sum = next;
    }

    return sum;
}

static bool utilizationAtMostOne(long double value)
{
    // This tolerance handles floating-point rounding only; it is unrelated
    // to the three-decimal formatting used in the output.
    const long double tolerance =
        16.0L * std::numeric_limits<long double>::epsilon();

    return value <= 1.0L + tolerance;
}

static bool rmResponseTimeTest(const std::vector<Task>& tasks)
{
    std::vector<std::size_t> priority(tasks.size());
    std::iota(priority.begin(), priority.end(), std::size_t{0});

    std::sort(priority.begin(), priority.end(),
              [&](std::size_t a, std::size_t b) {
                  return std::tie(tasks[a].period, a) <
                         std::tie(tasks[b].period, b);
              });

    for (std::size_t rank = 0; rank < priority.size(); ++rank) {
        const Task& task = tasks[priority[rank]];

        // A zero-execution job completes immediately on release.
        if (task.execution == 0) {
            continue;
        }

        Time response = task.execution;
        if (response > task.deadline) {
            return false;
        }

        while (true) {
            Wide next = task.execution;

            for (std::size_t higher = 0; higher < rank; ++higher) {
                const Task& hp = tasks[priority[higher]];

                const Time releases =
                    response / hp.period +
                    (response % hp.period != 0 ? 1 : 0);

                next += static_cast<Wide>(releases) * hp.execution;

                // Early termination also keeps arithmetic safely bounded.
                if (next > task.deadline) {
                    return false;
                }
            }

            const Time nextResponse = static_cast<Time>(next);
            if (nextResponse == response) {
                break;
            }

            response = nextResponse;
        }
    }

    return true;
}

struct Job {
    std::size_t task;
    Time release;
    Time deadline;
    Time remaining;
};

using JobPtr = std::shared_ptr<Job>;

struct ReadyOrder {
    const std::vector<Task>* tasks;
    Algorithm algorithm;

    // priority_queue places the element for which this comparison is
    // false against all lower-priority elements at the top.
    bool operator()(const JobPtr& a, const JobPtr& b) const
    {
        if (algorithm == Algorithm::RM) {
            return std::make_tuple(
                       (*tasks)[a->task].period, a->task, a->release) >
                   std::make_tuple(
                       (*tasks)[b->task].period, b->task, b->release);
        }

        return std::tie(a->deadline, a->release, a->task) >
               std::tie(b->deadline, b->release, b->task);
    }
};

struct DeadlineOrder {
    bool operator()(const JobPtr& a, const JobPtr& b) const
    {
        return std::tie(a->deadline, a->task, a->release) >
               std::tie(b->deadline, b->task, b->release);
    }
};

static bool simulate(const std::vector<Task>& tasks,
                     Algorithm algorithm,
                     Time horizon,
                     std::FILE* trace)
{
    std::priority_queue<JobPtr, std::vector<JobPtr>, ReadyOrder> ready(
        ReadyOrder{&tasks, algorithm});

    std::priority_queue<JobPtr, std::vector<JobPtr>, DeadlineOrder> deadlines;

    bool noMisses = true;

    auto collectMisses = [&](Time now) {
        std::vector<std::size_t> missed;

        while (!deadlines.empty() && deadlines.top()->deadline <= now) {
            JobPtr job = deadlines.top();
            deadlines.pop();

            if (job->remaining != 0) {
                missed.push_back(job->task);
                noMisses = false;
            }
        }

        // Task indices follow lexicographic name order.
        std::sort(missed.begin(), missed.end());
        return missed;
    };

    for (Time now = 0; now < horizon; ++now) {
        const std::vector<std::size_t> missed = collectMisses(now);

        for (std::size_t i = 0; i < tasks.size(); ++i) {
            const Task& task = tasks[i];

            if (task.execution == 0 || now < task.phase ||
                (now - task.phase) % task.period != 0) {
                continue;
            }

            // now < MAX_INPUT and deadline <= MAX_INPUT, so the sum
            // fits in the unsigned 64-bit Time type.
            JobPtr job = std::make_shared<Job>(
                Job{i, now, now + task.deadline, task.execution});

            ready.push(job);
            deadlines.push(job);
        }

        std::string row = std::to_string(now) + " ";

        if (!ready.empty()) {
            JobPtr running = ready.top();
            ready.pop();

            row += tasks[running->task].name;
            --running->remaining;

            if (running->remaining != 0) {
                ready.push(running);
            }
        }

        for (const std::size_t taskIndex : missed) {
            row += " DEADLINE_MISS(" + tasks[taskIndex].name + ")";
        }
        row += '\n';

        if (std::fwrite(row.data(), 1, row.size(), trace) != row.size()) {
            fail("Cannot write temporary simulation trace");
        }
    }

    // Completion during [H-1, H) has already been accounted for.
    (void)collectMisses(horizon);

    return noMisses;
}

static void writeOutput(const std::string& path,
                        Algorithm algorithm,
                        bool schedulable,
                        long double load,
                        long double rmBound,
                        Time horizon,
                        std::FILE* trace)
{
    if (std::fflush(trace) != 0 ||
        std::fseek(trace, 0, SEEK_SET) != 0) {
        fail("Cannot rewind temporary simulation trace");
    }

    std::ofstream output(path, std::ios::binary | std::ios::trunc);
    if (!output) {
        fail("Cannot open output file: " + path);
    }

    output << (algorithm == Algorithm::RM ? "RM\n" : "EDF\n")
           << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n")
           << std::fixed << std::setprecision(3)
           << "U = " << load << '\n'
           << "UB = ";

    if (algorithm == Algorithm::RM) {
        output << rmBound;
    } else {
        output << "1.0";
    }

    output << "\nHYPERPERIOD = " << horizon << "\n\n";

    char buffer[65536];

    while (true) {
        const std::size_t count =
            std::fread(buffer, 1, sizeof(buffer), trace);

        if (count != 0) {
            output.write(buffer, static_cast<std::streamsize>(count));
            if (!output) {
                fail("Error writing output file: " + path);
            }
        }

        if (count < sizeof(buffer)) {
            if (std::ferror(trace)) {
                fail("Error reading temporary simulation trace");
            }
            break;
        }
    }

    output.close();
    if (!output) {
        fail("Error closing output file: " + path);
    }
}

int main(int argc, char** argv)
{
    try {
        const Options options = parseOptions(argc, argv);

        if (options.help) {
            std::cout << "Usage: ./sched -i INPUT -e rm|edf -o OUTPUT\n";
            return 0;
        }

        const std::vector<Task> tasks = readTasks(options.input);
        const Time horizon = hyperperiod(tasks);
        const long double load = utilization(tasks);
        const long double n = static_cast<long double>(tasks.size());

        // expm1 avoids cancellation for large task counts.
        const long double rmBound = n * std::expm1(std::log(2.0L) / n);

        bool analyticalPass;
        if (options.algorithm == Algorithm::RM) {
            // Always run RTA, regardless of the RM utilization bound.
            const bool responseTimePass = rmResponseTimeTest(tasks);
            analyticalPass =
                responseTimePass && utilizationAtMostOne(load);
        } else {
            analyticalPass = utilizationAtMostOne(load);
        }

        // Spool to an automatically removed temporary file rather than
        // storing H lines in memory. This lets observed misses affect the
        // header without running the entire simulation twice.
        std::unique_ptr<std::FILE, decltype(&std::fclose)> trace(
            std::tmpfile(), &std::fclose);

        if (!trace) {
            fail("Cannot create temporary simulation trace");
        }

        const bool simulationPass =
            simulate(tasks, options.algorithm, horizon, trace.get());

        writeOutput(options.output,
                    options.algorithm,
                    analyticalPass && simulationPass,
                    load,
                    rmBound,
                    horizon,
                    trace.get());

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
./sched -i input.txt -e edf -o output.txt
```
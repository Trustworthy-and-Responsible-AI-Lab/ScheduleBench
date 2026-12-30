Below is a complete C++17 implementation. Build with `make`, run with `./sched -i input.txt -e rm -o output.txt`, and run the included tests with `make test`.

Assumptions concerning integer time, priority ties, deadline boundaries, and the scope of the specified schedulability tests are documented in the source.

Makefile
```makefile
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra -Wpedantic
LDFLAGS ?=

.PHONY: all test clean

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) sched.cpp -o sched $(LDFLAGS)

test: sched
	python3 tests.py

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
#include <memory>
#include <numeric>
#include <queue>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using Time = long long;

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
    bool rm = false;
};

static std::string trim(const std::string& text) {
    const auto first = text.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) {
        return {};
    }
    const auto last = text.find_last_not_of(" \t\r\n");
    return text.substr(first, last - first + 1);
}

static Options parse_options(int argc, char** argv) {
    Options options;
    bool have_input = false;
    bool have_output = false;
    bool have_algorithm = false;

    for (int i = 1; i < argc; ++i) {
        const std::string flag = argv[i];

        if (flag != "-i" && flag != "-o" && flag != "-e") {
            throw std::runtime_error("unknown flag: " + flag);
        }
        if (i + 1 >= argc) {
            throw std::runtime_error("missing value for " + flag);
        }

        const std::string value = argv[++i];
        if (value.empty()) {
            throw std::runtime_error("empty value for " + flag);
        }

        if (flag == "-i") {
            if (have_input) {
                throw std::runtime_error("duplicate -i flag");
            }
            have_input = true;
            options.input = value;
        } else if (flag == "-o") {
            if (have_output) {
                throw std::runtime_error("duplicate -o flag");
            }
            have_output = true;
            options.output = value;
        } else {
            if (have_algorithm) {
                throw std::runtime_error("duplicate -e flag");
            }
            if (value != "rm" && value != "edf") {
                throw std::runtime_error("-e must be rm or edf");
            }
            have_algorithm = true;
            options.rm = value == "rm";
        }
    }

    if (!have_input || !have_output || !have_algorithm) {
        throw std::runtime_error(
            "usage: ./sched -i INPUT -e {rm|edf} -o OUTPUT");
    }
    return options;
}

static Time parse_time(const std::string& text) {
    // Assumption: all time parameters are decimal integers.
    // Phases and execution times may be zero; periods/deadlines must be positive.
    if (text.empty() ||
        text.find_first_not_of("0123456789") != std::string::npos) {
        throw std::runtime_error("expected a nonnegative integer: " + text);
    }

    Time result = 0;
    const auto parsed =
        std::from_chars(text.data(), text.data() + text.size(), result);

    if (parsed.ec != std::errc() ||
        parsed.ptr != text.data() + text.size()) {
        throw std::runtime_error("integer is out of range: " + text);
    }
    return result;
}

static std::vector<Task> read_tasks(const std::string& filename) {
    std::ifstream input(filename);
    if (!input) {
        throw std::runtime_error("cannot open input file: " + filename);
    }

    std::vector<Task> tasks;
    std::string line;
    std::size_t line_number = 0;

    while (std::getline(input, line)) {
        ++line_number;
        line = trim(line);

        // Blank lines and whole-line '#' comments are accepted as an extension.
        if (line.empty() || line.front() == '#') {
            continue;
        }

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

            if (fields.size() != 5) {
                throw std::runtime_error("expected exactly five CSV fields");
            }

            // Names are unique single tokens so the output remains unambiguous.
            if (fields[0].empty() ||
                fields[0].find_first_of(" \t\r\n()") != std::string::npos) {
                throw std::runtime_error(
                    "task name must be a nonempty token without parentheses");
            }
            for (const Task& task : tasks) {
                if (task.name == fields[0]) {
                    throw std::runtime_error("duplicate task name: " + fields[0]);
                }
            }

            Task task{
                fields[0],
                parse_time(fields[1]),
                parse_time(fields[2]),
                parse_time(fields[3]),
                parse_time(fields[4])
            };

            if (task.period == 0 || task.deadline == 0) {
                throw std::runtime_error("period and deadline must be positive");
            }
            tasks.push_back(std::move(task));
        } catch (const std::exception& error) {
            throw std::runtime_error(
                filename + ":" + std::to_string(line_number) + ": " +
                error.what());
        }
    }

    if (input.bad()) {
        throw std::runtime_error("error reading input file: " + filename);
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
            throw std::runtime_error("hyperperiod exceeds 64-bit integer range");
        }
        result *= factor;
    }
    return result;
}

static long double utilization(const std::vector<Task>& tasks) {
    long double result = 0.0L;
    for (const Task& task : tasks) {
        result += static_cast<long double>(task.execution) / task.period;
    }
    return result;
}

static bool utilization_at_most_one(long double u, std::size_t count) {
    // Account only for floating-point summation roundoff near exactly U = 1.
    const long double tolerance =
        8.0L * std::numeric_limits<long double>::epsilon() *
        static_cast<long double>(count);
    return u <= 1.0L + tolerance;
}

static bool rm_response_time_analysis(const std::vector<Task>& tasks) {
    std::vector<std::size_t> order(tasks.size());
    std::iota(order.begin(), order.end(), std::size_t{0});

    // Assumption: equal RM periods use input order as a fixed priority tie-break.
    std::stable_sort(order.begin(), order.end(),
        [&](std::size_t a, std::size_t b) {
            return tasks[a].period < tasks[b].period;
        });

    bool all_pass = true;

    // Always perform RTA; the Liu-Layland bound is not a rejection test.
    for (std::size_t position = 0; position < order.size(); ++position) {
        const Task& task = tasks[order[position]];

        /*
         * The specified single-job recurrence is used.
         * Deadline equality is accepted: finishing at D meets the deadline.
         *
         * Assumption for D > P: require R <= min(D, P), which makes this
         * single-job test conservative rather than incorrectly applying it
         * to overlapping jobs of the same task. An exact arbitrary-deadline
         * RM test would require multi-job busy-window analysis.
         *
         * Phases are deliberately not used in this standard critical-instant
         * sufficient test; particular staggered phases can do better.
         */
        const Time limit = std::min(task.deadline, task.period);
        Time response = task.execution;
        bool passes = response <= limit;

        while (passes) {
            Time next = task.execution;

            for (std::size_t higher = 0; higher < position; ++higher) {
                const Task& hp = tasks[order[higher]];
                if (hp.execution == 0) {
                    continue;
                }

                const Time releases =
                    response / hp.period + (response % hp.period != 0);

                // Stop once the limit is exceeded, without overflowing.
                if (releases > (limit - next) / hp.execution) {
                    passes = false;
                    break;
                }
                next += releases * hp.execution;
            }

            if (!passes || next == response) {
                break;
            }
            response = next;
        }

        // Do not short-circuit: analyze every task.
        if (!passes) {
            all_pass = false;
        }
    }
    return all_pass;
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
    bool rm;

    bool operator()(const JobPtr& a, const JobPtr& b) const {
        if (rm) {
            const Time pa = (*tasks)[a->task].period;
            const Time pb = (*tasks)[b->task].period;
            if (pa != pb) {
                return pa > pb;
            }
            if (a->task != b->task) {
                return a->task > b->task;
            }
            return a->release > b->release;
        }

        if (a->deadline != b->deadline) {
            return a->deadline > b->deadline;
        }

        /*
         * Assumption: equal EDF absolute deadlines use FIFO release order,
         * then input order. Later releases therefore do not preempt an
         * earlier released job with the same deadline. This reproduces the
         * example EDF trace.
         */
        if (a->release != b->release) {
            return a->release > b->release;
        }
        return a->task > b->task;
    }
};

struct DeadlineOrder {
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

static bool simulate(
    const std::vector<Task>& tasks, bool rm, Time horizon, std::FILE* trace)
{
    std::priority_queue<JobPtr, std::vector<JobPtr>, ReadyOrder>
        ready(ReadyOrder{&tasks, rm});

    std::priority_queue<JobPtr, std::vector<JobPtr>, DeadlineOrder> deadlines;

    using Release = std::pair<Time, std::size_t>;
    std::priority_queue<
        Release, std::vector<Release>, std::greater<Release>> releases;

    for (std::size_t i = 0; i < tasks.size(); ++i) {
        if (tasks[i].phase < horizon && tasks[i].execution != 0) {
            releases.emplace(tasks[i].phase, i);
        }
    }

    bool any_miss = false;

    auto collect_misses = [&](Time now) {
        std::vector<std::size_t> missed;

        while (!deadlines.empty()) {
            const JobPtr job = deadlines.top();

            // A completed job never needs another deadline check.
            if (job->remaining == 0) {
                deadlines.pop();
                continue;
            }
            if (job->deadline > now) {
                break;
            }

            deadlines.pop();
            missed.push_back(job->task);
            any_miss = true;
        }

        std::sort(missed.begin(), missed.end(),
            [&](std::size_t a, std::size_t b) {
                return tasks[a].name < tasks[b].name;
            });
        return missed;
    };

    /*
     * Time row t describes execution over [t, t+1).
     * At its start, a job with absolute deadline t and remaining work has
     * missed its deadline. Work completed during [t-1, t) is on time.
     *
     * Missed jobs are NOT discarded: they retain their original priorities
     * and deadlines and run until complete. Each miss is reported once.
     *
     * Simulation starts empty at time 0 and covers exactly [0, H), not an
     * offset-shifted interval. No releases are fabricated before a phase.
     */
    for (Time now = 0; now < horizon; ++now) {
        const auto missed = collect_misses(now);

        while (!releases.empty() && releases.top().first == now) {
            const auto event = releases.top();
            releases.pop();

            const std::size_t index = event.second;
            const Task& task = tasks[index];

            if (task.deadline > std::numeric_limits<Time>::max() - now) {
                throw std::runtime_error(
                    "absolute deadline exceeds 64-bit range for " + task.name);
            }

            auto job = std::make_shared<Job>(
                Job{index, now, now + task.deadline, task.execution});
            ready.push(job);
            deadlines.push(job);

            // Enqueue the next release only if it is inside [0, H).
            // This form also avoids overflow in now + period.
            if (task.period < horizon - now) {
                releases.emplace(now + task.period, index);
            }
        }

        const char* running_name = "";
        if (!ready.empty()) {
            const JobPtr running = ready.top();
            running_name = tasks[running->task].name.c_str();
            --running->remaining;
            if (running->remaining == 0) {
                ready.pop();
            }
        }

        std::fprintf(trace, "%lld %s", now, running_name);
        for (const std::size_t index : missed) {
            std::fprintf(
                trace, " DEADLINE_MISS(%s)", tasks[index].name.c_str());
        }
        std::fputc('\n', trace);
    }

    /*
     * A miss at H affects the verdict, but is not printed on an extra row:
     * the requested trace contains exactly rows 0 through H-1.
     * Jobs whose deadlines are after H are not deemed missed at H.
     */
    collect_misses(horizon);

    if (std::ferror(trace)) {
        throw std::runtime_error("failed to write temporary simulation trace");
    }

    return any_miss;
}

static void write_output(
    const Options& options,
    bool schedulable,
    long double u,
    long double bound,
    Time horizon,
    std::FILE* trace)
{
    if (std::fflush(trace) != 0 ||
        std::fseek(trace, 0, SEEK_SET) != 0) {
        throw std::runtime_error("cannot rewind temporary simulation trace");
    }

    std::ofstream output(options.output, std::ios::binary);
    if (!output) {
        throw std::runtime_error("cannot open output file: " + options.output);
    }

    output << (options.rm ? "RM\n" : "EDF\n");
    output << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n");
    output << std::fixed << std::setprecision(3);
    output << "U = " << u << '\n';
    if (options.rm) {
        output << "UB = " << bound << '\n';
    } else {
        output << "UB = 1.0\n";
    }
    output << "HYPERPERIOD = " << horizon << "\n\n";

    char buffer[65536];
    for (;;) {
        const std::size_t count = std::fread(buffer, 1, sizeof(buffer), trace);
        if (count != 0) {
            output.write(buffer, static_cast<std::streamsize>(count));
        }
        if (count < sizeof(buffer)) {
            if (std::ferror(trace)) {
                throw std::runtime_error("failed to read temporary trace");
            }
            break;
        }
    }

    output.close();
    if (!output) {
        throw std::runtime_error("failed to write output file: " + options.output);
    }
}

int main(int argc, char** argv) {
    try {
        const Options options = parse_options(argc, argv);
        const std::vector<Task> tasks = read_tasks(options.input);
        const Time horizon = hyperperiod(tasks);
        const long double u = utilization(tasks);
        const long double n = static_cast<long double>(tasks.size());

        // expm1 avoids cancellation for large numbers of tasks.
        const long double bound =
            n * std::expm1(std::log(2.0L) / n);

        bool analysis_passes = utilization_at_most_one(u, tasks.size());
        if (options.rm) {
            const bool response_times_pass = rm_response_time_analysis(tasks);
            analysis_passes = analysis_passes && response_times_pass;
        }

        /*
         * The assignment prescribes utilization-based EDF analysis.
         * U <= 1 is exact for implicit deadlines (D = P), but is not a
         * general feasibility test for arbitrary relative deadlines.
         *
         * Assumption: use the requested test and additionally reject any
         * deadline miss found in the requested finite simulation. For
         * non-implicit deadlines, "SCHEDULABLE" means these specified checks
         * passed, not that an additional arbitrary-deadline demand analysis
         * was performed. Likewise, phase-independent RM RTA is sufficient
         * and may reject sets feasible only because of particular offsets.
         */

        // Disk-backed spooling avoids keeping an entire hyperperiod in RAM
        // and permits the final verdict to incorporate observed misses.
        std::unique_ptr<std::FILE, decltype(&std::fclose)>
            trace(std::tmpfile(), &std::fclose);
        if (!trace) {
            throw std::runtime_error("cannot create temporary trace file");
        }

        const bool missed =
            simulate(tasks, options.rm, horizon, trace.get());

        write_output(
            options, analysis_passes && !missed, u, bound, horizon, trace.get());

        // Unschedulable task sets are valid inputs, not program errors.
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "sched: " << error.what() << '\n';
        return 1;
    }
}
```

tests.py
```python
#!/usr/bin/env python3
"""Regression tests; all fixtures and outputs are created in a temporary directory."""

from pathlib import Path
import subprocess
import tempfile

SCHED = Path(__file__).resolve().parent / "sched"

TASKSET_1 = """\
T1, 0, 4, 1, 4
T2, 0, 6, 2, 6
T3, 0, 8, 2, 8
"""

TASKSET_2 = """\
T1, 0, 4, 1, 4
T2, 0, 5, 2, 5
T3, 0, 7, 2, 7
"""


def run_taskset(directory, text, algorithm):
    input_path = directory / "input.txt"
    output_path = directory / "output.txt"
    input_path.write_text(text, encoding="utf-8")

    # Deliberately use a different flag order from the specification's example.
    subprocess.run(
        [
            str(SCHED),
            "-o", str(output_path),
            "-e", algorithm,
            "-i", str(input_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    lines = output_path.read_text(encoding="utf-8").splitlines()
    assert lines[5] == "", "Expected exactly one blank separator line"
    return lines


def assert_trace(lines, expected):
    actual = [line.split() for line in lines[6:]]
    wanted = [
        [str(time)] + ([] if task == "-" else [task])
        for time, task in enumerate(expected.split())
    ]
    assert actual == wanted, (actual, wanted)


def main():
    with tempfile.TemporaryDirectory(prefix="sched-tests-") as temporary:
        directory = Path(temporary)

        lines = run_taskset(directory, TASKSET_1, "rm")
        assert lines[:5] == [
            "RM",
            "SCHEDULABLE",
            "U = 0.833",
            "UB = 0.780",
            "HYPERPERIOD = 24",
        ]
        assert_trace(
            lines,
            "T1 T2 T2 T3 T1 T3 T2 T2 T1 T3 T3 - "
            "T1 T2 T2 - T1 T3 T2 T2 T1 T3 - -",
        )

        lines = run_taskset(directory, TASKSET_1, "edf")
        assert lines[:5] == [
            "EDF",
            "SCHEDULABLE",
            "U = 0.833",
            "UB = 1.0",
            "HYPERPERIOD = 24",
        ]
        assert_trace(
            lines,
            "T1 T2 T2 T3 T3 T1 T2 T2 T1 T3 T3 - "
            "T1 T2 T2 - T1 T3 T3 T2 T2 T1 - -",
        )

        lines = run_taskset(directory, TASKSET_2, "rm")
        assert lines[1] == "NOT SCHEDULABLE"
        assert lines[2] == "U = 0.936"
        assert lines[4] == "HYPERPERIOD = 140"
        assert lines[6 + 7].split() == [
            "7", "T3", "DEADLINE_MISS(T3)"
        ]

        lines = run_taskset(directory, TASKSET_2, "edf")
        assert lines[1] == "SCHEDULABLE"
        assert not any("DEADLINE_MISS" in line for line in lines)

        # Completion exactly at a deadline succeeds, including at H.
        for algorithm in ("rm", "edf"):
            lines = run_taskset(directory, "A, 0, 2, 2, 2\n", algorithm)
            assert lines[1] == "SCHEDULABLE"
            assert_trace(lines, "A A")

        # Phase handling and idle processor slots.
        lines = run_taskset(directory, "A, 2, 5, 1, 5\n", "edf")
        assert_trace(lines, "- - A - -")

        # Equal RM periods use input order, not lexical name order.
        lines = run_taskset(
            directory, "Z, 0, 4, 1, 4\nA, 0, 4, 1, 4\n", "rm"
        )
        assert_trace(lines, "Z A - -")

        # Multiple misses at the same instant are sorted by task name.
        lines = run_taskset(
            directory,
            "Z, 0, 5, 3, 1\nA, 0, 5, 3, 1\n",
            "rm",
        )
        assert lines[1] == "NOT SCHEDULABLE"
        assert lines[7].split() == [
            "1", "Z", "DEADLINE_MISS(A)", "DEADLINE_MISS(Z)"
        ]
        assert sum(line.count("DEADLINE_MISS") for line in lines) == 2

        # Zero execution consumes no processor time.
        lines = run_taskset(directory, "A, 0, 3, 0, 1\n", "edf")
        assert lines[1] == "SCHEDULABLE"
        assert_trace(lines, "- - -")

        # A miss at H changes the verdict without adding a row H.
        lines = run_taskset(directory, "A, 0, 2, 3, 2\n", "edf")
        assert lines[1] == "NOT SCHEDULABLE"
        assert len(lines[6:]) == 2

        # Detect constrained-deadline failure even though U <= 1.
        lines = run_taskset(directory, "A, 0, 5, 2, 1\n", "edf")
        assert lines[1] == "NOT SCHEDULABLE"
        assert lines[7].split() == ["1", "A", "DEADLINE_MISS(A)"]

        # Invalid arguments return nonzero and explain the problem on stderr.
        result = subprocess.run(
            [str(SCHED), "-e", "invalid"],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0
        assert result.stderr

        # Invalid input must not crash or silently succeed.
        bad_input = directory / "bad.txt"
        bad_input.write_text("A, 0, 0, 1, 1\n", encoding="utf-8")
        result = subprocess.run(
            [
                str(SCHED),
                "-i", str(bad_input),
                "-e", "rm",
                "-o", str(directory / "bad-output.txt"),
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0
        assert result.stderr

    print("All tests passed.")


if __name__ == "__main__":
    main()
```
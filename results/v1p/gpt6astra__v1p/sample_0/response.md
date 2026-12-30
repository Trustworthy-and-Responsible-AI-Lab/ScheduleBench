The implementation below uses integer time units, preemptive scheduling, and event-driven simulation. Ambiguous policies—including tie-breaking and handling overdue jobs—are documented in source comments.

Build and run:
```sh
make
./sched -i input.txt -e rm -o output.txt
```

Makefile
```makefile
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra
LDFLAGS ?=

.PHONY: all clean test

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) sched.cpp -o $@ $(LDFLAGS)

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
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <numeric>
#include <queue>
#include <set>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

using Integer = std::int64_t;

// GCC on Linux supports 128-bit integers. Event timestamps can exceed the
// 64-bit hyperperiod when phases and the extended verification horizon are
// added. Intermediate arithmetic also uses this wider type.
using Time = __int128_t;

struct Task {
    std::string name;
    Integer phase;
    Integer period;
    Integer execution;
    Integer deadline;
};

enum class Algorithm { RM, EDF };
enum class AnalysisResult { Schedulable, NotSchedulable, Inconclusive };

struct Options {
    std::string input;
    std::string output;
    Algorithm algorithm;
};

static std::string trim(const std::string& text) {
    const auto first = text.find_first_not_of(" \t\r\n");
    if (first == std::string::npos)
        return "";
    const auto last = text.find_last_not_of(" \t\r\n");
    return text.substr(first, last - first + 1);
}

static Integer parseInteger(const std::string& text) {
    // Assumption: all input times are nonnegative integral time units.
    // Fractional times are incompatible with the required unit-by-unit trace.
    if (text.empty() ||
        !std::all_of(text.begin(), text.end(),
                     [](char c) { return c >= '0' && c <= '9'; })) {
        throw std::runtime_error("expected a nonnegative integer: " + text);
    }

    Integer value = 0;
    const auto result =
        std::from_chars(text.data(), text.data() + text.size(), value);

    if (result.ec != std::errc() ||
        result.ptr != text.data() + text.size()) {
        throw std::runtime_error("integer is out of range: " + text);
    }
    return value;
}

static Options parseOptions(int argc, char** argv) {
    Options options;
    bool inputSeen = false;
    bool outputSeen = false;
    bool algorithmSeen = false;

    for (int i = 1; i < argc; ++i) {
        const std::string flag = argv[i];

        if (flag != "-i" && flag != "-o" && flag != "-e")
            throw std::runtime_error("unknown argument: " + flag);

        if (++i == argc)
            throw std::runtime_error("missing value for " + flag);

        const std::string value = argv[i];

        if (flag == "-i") {
            if (inputSeen)
                throw std::runtime_error("duplicate -i flag");
            inputSeen = true;
            options.input = value;
        } else if (flag == "-o") {
            if (outputSeen)
                throw std::runtime_error("duplicate -o flag");
            outputSeen = true;
            options.output = value;
        } else {
            if (algorithmSeen)
                throw std::runtime_error("duplicate -e flag");
            algorithmSeen = true;

            if (value == "rm")
                options.algorithm = Algorithm::RM;
            else if (value == "edf")
                options.algorithm = Algorithm::EDF;
            else
                throw std::runtime_error("-e must be rm or edf");
        }
    }

    if (!inputSeen || !outputSeen || !algorithmSeen)
        throw std::runtime_error("all of -i, -e, and -o are required");

    return options;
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
        if (trim(line).empty())
            continue; // Assumption: blank input lines may be ignored.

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
                throw std::runtime_error("expected exactly five comma-separated fields");
            if (fields[0].empty())
                throw std::runtime_error("task name cannot be empty");

            // Assumption: names uniquely identify tasks in miss annotations.
            if (!names.insert(fields[0]).second)
                throw std::runtime_error("duplicate task name: " + fields[0]);

            Task task{
                fields[0],
                parseInteger(fields[1]),
                parseInteger(fields[2]),
                parseInteger(fields[3]),
                parseInteger(fields[4])
            };

            if (task.period == 0)
                throw std::runtime_error("period must be positive");
            if (task.execution > task.deadline ||
                task.deadline > task.period) {
                throw std::runtime_error(
                    "task must satisfy execution <= deadline <= period");
            }

            // Zero-execution tasks are allowed and complete at release.
            tasks.push_back(std::move(task));
        } catch (const std::exception& error) {
            throw std::runtime_error(
                "line " + std::to_string(lineNumber) + ": " + error.what());
        }
    }

    if (input.bad())
        throw std::runtime_error("error while reading input file");
    if (tasks.empty())
        throw std::runtime_error("the task set cannot be empty");

    return tasks;
}

static Integer hyperperiod(const std::vector<Task>& tasks) {
    Integer result = 1;
    for (const auto& task : tasks) {
        const Integer divisor = std::gcd(result, task.period);
        const Time next = Time(result / divisor) * task.period;

        // Explicitly reject an unrepresentable hyperperiod rather than
        // silently overflowing. Each individual input integer is also int64.
        if (next > std::numeric_limits<Integer>::max())
            throw std::runtime_error("hyperperiod exceeds signed 64-bit range");

        result = static_cast<Integer>(next);
    }
    return result;
}

static bool allSynchronous(const std::vector<Task>& tasks) {
    return std::all_of(tasks.begin(), tasks.end(),
                       [](const Task& task) { return task.phase == 0; });
}

static bool allImplicit(const std::vector<Task>& tasks) {
    return std::all_of(tasks.begin(), tasks.end(),
                       [](const Task& task) {
                           return task.deadline == task.period;
                       });
}

static Time utilizationNumerator(const std::vector<Task>& tasks,
                                 Integer h) {
    // U = numerator / H exactly, avoiding floating-point boundary decisions.
    Time numerator = 0;
    for (const auto& task : tasks)
        numerator += Time(task.execution) * (h / task.period);
    return numerator;
}

static bool responseTimeAnalysis(const std::vector<Task>& tasks) {
    std::vector<std::size_t> order(tasks.size());
    std::iota(order.begin(), order.end(), std::size_t(0));

    // Assumption: equal RM periods use input order as a permanent
    // fixed-priority tie-break. The simulator uses precisely the same order.
    std::sort(order.begin(), order.end(),
              [&](std::size_t a, std::size_t b) {
                  return std::tie(tasks[a].period, a) <
                         std::tie(tasks[b].period, b);
              });

    bool allPass = true;

    // Always perform RTA, regardless of the utilization-bound result.
    for (std::size_t rank = 0; rank < order.size(); ++rank) {
        const Task& task = tasks[order[rank]];

        if (task.execution == 0)
            continue;

        Time response = task.execution;

        while (true) {
            Time next = task.execution;

            for (std::size_t higher = 0; higher < rank; ++higher) {
                const Task& hp = tasks[order[higher]];
                const Time releases =
                    response / hp.period + (response % hp.period != 0);
                next += releases * hp.execution;

                // All further terms are nonnegative. Early termination also
                // keeps arithmetic bounded even for overloaded task sets.
                if (next > task.deadline)
                    break;
            }

            if (next > task.deadline) {
                allPass = false;
                break;
            }
            if (next == response)
                break;
            response = next;
        }
    }

    return allPass;
}

struct DemandEvent {
    Time deadline;
    std::size_t task;
};

struct DemandLater {
    bool operator()(const DemandEvent& a, const DemandEvent& b) const {
        if (a.deadline != b.deadline)
            return a.deadline > b.deadline;
        return a.task > b.task;
    }
};

static bool processorDemandAnalysis(const std::vector<Task>& tasks,
                                    Integer h,
                                    Time utilization) {
    if (utilization > h)
        return false;

    if (allImplicit(tasks))
        return true; // U <= 1 is exact for implicit deadlines.

    // Synchronous busy period:
    // B(0) = sum C_i
    // B(k+1) = sum ceil(B(k) / P_i) C_i.
    //
    // For U <= 1 the monotone integer iteration is bounded by H, including
    // U == 1, so no floating-point convergence test or arbitrary cap is used.
    Time busy = 0;
    for (const auto& task : tasks)
        busy += task.execution;

    if (busy == 0)
        return true;

    while (true) {
        Time next = 0;
        for (const auto& task : tasks) {
            const Time releases =
                busy / task.period + (busy % task.period != 0);
            next += releases * task.execution;
        }
        if (next == busy)
            break;
        busy = next;
    }

    // The demand-bound function changes only at d_i + k*p_i. Merging
    // these sequences evaluates every relevant deadline without scanning
    // intervening integer times.
    std::priority_queue<DemandEvent,
                        std::vector<DemandEvent>,
                        DemandLater> events;

    for (std::size_t i = 0; i < tasks.size(); ++i) {
        if (tasks[i].execution != 0 && tasks[i].deadline <= busy)
            events.push({tasks[i].deadline, i});
    }

    Time demand = 0;
    while (!events.empty()) {
        const Time deadline = events.top().deadline;

        do {
            const DemandEvent event = events.top();
            events.pop();

            const Task& task = tasks[event.task];
            demand += task.execution;

            const Time nextDeadline = event.deadline + task.period;
            if (nextDeadline <= busy)
                events.push({nextDeadline, event.task});
        } while (!events.empty() && events.top().deadline == deadline);

        if (demand > deadline)
            return false;
    }

    return true;
}

static AnalysisResult analyze(const std::vector<Task>& tasks,
                              Algorithm algorithm,
                              Integer h,
                              Time utilization) {
    const bool pass = algorithm == Algorithm::RM
        ? responseTimeAnalysis(tasks)
        : processorDemandAnalysis(tasks, h, utilization);

    if (pass)
        return AnalysisResult::Schedulable;

    // U > 1 is impossible for either scheduler, independent of phases.
    // Otherwise failure of these synchronous analyses is exact only when
    // all phases are zero. Offset task sets require extended simulation.
    if (utilization > h || allSynchronous(tasks))
        return AnalysisResult::NotSchedulable;

    return AnalysisResult::Inconclusive;
}

struct Release {
    Time time;
    std::size_t task;
};

struct ReleaseLater {
    bool operator()(const Release& a, const Release& b) const {
        if (a.time != b.time)
            return a.time > b.time;
        return a.task > b.task;
    }
};

struct Job {
    std::size_t task;
    Time release;
    Time deadline;
    Integer remaining;
};

using JobPointer = std::shared_ptr<Job>;

struct ReadyLater {
    const std::vector<Task>* tasks;
    Algorithm algorithm;

    bool operator()(const JobPointer& a, const JobPointer& b) const {
        if (algorithm == Algorithm::RM) {
            const Integer pa = (*tasks)[a->task].period;
            const Integer pb = (*tasks)[b->task].period;

            if (pa != pb)
                return pa > pb;
            if (a->task != b->task)
                return a->task > b->task;
            return a->release > b->release;
        }

        if (a->deadline != b->deadline)
            return a->deadline > b->deadline;

        // Assumption: EDF ties use earlier job release, then input order.
        // Thus an older job wins against a newly released job with the
        // same absolute deadline, matching the supplied EDF example.
        if (a->release != b->release)
            return a->release > b->release;
        return a->task > b->task;
    }
};

struct DeadlineLater {
    bool operator()(const JobPointer& a, const JobPointer& b) const {
        if (a->deadline != b->deadline)
            return a->deadline > b->deadline;
        if (a->task != b->task)
            return a->task > b->task;
        return a->release > b->release;
    }
};

// Simulates [0, end), and checks deadline misses at end as well.
// With trace == nullptr, returns immediately on the first miss.
// Otherwise prints exactly one line for each integer time in [0, end).
static bool simulate(const std::vector<Task>& tasks,
                     Algorithm algorithm,
                     Time end,
                     std::ostream* trace) {
    std::priority_queue<Release, std::vector<Release>, ReleaseLater> releases;
    std::priority_queue<JobPointer, std::vector<JobPointer>, ReadyLater>
        ready(ReadyLater{&tasks, algorithm});
    std::priority_queue<JobPointer, std::vector<JobPointer>, DeadlineLater>
        deadlines;

    for (std::size_t i = 0; i < tasks.size(); ++i) {
        // A zero-execution job completes immediately and cannot miss.
        if (tasks[i].execution > 0)
            releases.push({tasks[i].phase, i});
    }

    Time now = 0;
    bool anyMiss = false;

    while (true) {
        std::vector<std::string> misses;

        // Execution during the preceding interval has already been deducted.
        // A job completing exactly at its deadline therefore does not miss.
        // Misses at time t are detected before executing [t, t+1).
        while (!deadlines.empty() && deadlines.top()->deadline <= now) {
            const JobPointer job = deadlines.top();
            deadlines.pop();

            if (job->remaining > 0) {
                anyMiss = true;
                if (trace)
                    misses.push_back(tasks[job->task].name);
            }
        }

        if (!trace && anyMiss)
            return true;

        // The boundary deadline is checked, but there is deliberately no
        // output row at H: the requested trace is 0 through H-1.
        if (now >= end)
            return anyMiss;

        while (!releases.empty() && releases.top().time <= now) {
            const Release release = releases.top();
            releases.pop();
            const Task& task = tasks[release.task];

            auto job = std::make_shared<Job>(Job{
                release.task,
                release.time,
                release.time + task.deadline,
                task.execution
            });

            ready.push(job);
            deadlines.push(job);
            releases.push({release.time + task.period, release.task});
        }

        while (!ready.empty() && ready.top()->remaining == 0)
            ready.pop();

        JobPointer running;
        if (!ready.empty())
            running = ready.top();

        // Assumption: missed jobs are retained and execute until completion,
        // rather than being dropped. Each job is reported only once, when
        // its absolute deadline is reached.
        //
        // Scheduling is preemptive, with no dispatch/preemption overhead.
        // Between releases, deadlines, and completions the selected job
        // cannot change, so simulation can jump directly to the next event.
        Time next = end;
        if (!releases.empty())
            next = std::min(next, releases.top().time);
        if (!deadlines.empty())
            next = std::min(next, deadlines.top()->deadline);
        if (running)
            next = std::min(next, now + running->remaining);

        if (next <= now)
            throw std::logic_error("simulation failed to advance");

        if (trace) {
            std::sort(misses.begin(), misses.end());

            // Trace calls always use the signed-64-bit hyperperiod as end.
            for (Time time = now; time < next; ++time) {
                *trace << static_cast<Integer>(time) << ' ';
                if (running)
                    *trace << tasks[running->task].name;

                if (time == now) {
                    for (const auto& name : misses)
                        *trace << " DEADLINE_MISS(" << name << ')';
                }
                *trace << '\n';
            }
        }

        if (running)
            running->remaining -= static_cast<Integer>(next - now);
        now = next;
    }
}

int main(int argc, char** argv) {
    try {
        if (argc == 2 &&
            (std::string(argv[1]) == "-h" ||
             std::string(argv[1]) == "--help")) {
            std::cout << "Usage: ./sched -i INPUT -e rm|edf -o OUTPUT\n";
            return 0;
        }

        const Options options = parseOptions(argc, argv);
        const std::vector<Task> tasks = readTasks(options.input);
        const Integer h = hyperperiod(tasks);
        const Time utilization = utilizationNumerator(tasks, h);

        const AnalysisResult result =
            analyze(tasks, options.algorithm, h, utilization);

        bool schedulable;
        if (result == AnalysisResult::Schedulable) {
            // A successful sufficient test proves this particular set safe,
            // including when phases are nonzero.
            schedulable = true;
        } else if (result == AnalysisResult::NotSchedulable) {
            schedulable = false;
        } else {
            Integer maxPhase = 0;
            for (const auto& task : tasks)
                maxPhase = std::max(maxPhase, task.phase);

            // Check inclusively through max(phi_i) + 2H. No trace is emitted
            // during verification; idle intervals are skipped in O(1).
            const Time verificationEnd = Time(maxPhase) + Time(2) * h;
            schedulable =
                !simulate(tasks, options.algorithm, verificationEnd, nullptr);
        }

        // Generate the visible trace separately so its header already
        // contains the final verdict, without buffering H output lines.
        std::ofstream output(options.output);
        if (!output)
            throw std::runtime_error("cannot open output file: " + options.output);

        output.exceptions(std::ios::badbit | std::ios::failbit);

        output << (options.algorithm == Algorithm::RM ? "RM\n" : "EDF\n");
        output << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n");

        const long double u =
            static_cast<long double>(utilization) / static_cast<long double>(h);

        output << std::fixed << std::setprecision(3);
        output << "U = " << u << '\n';

        if (options.algorithm == Algorithm::RM) {
            const long double n = static_cast<long double>(tasks.size());
            const long double bound = n * std::expm1(std::log(2.0L) / n);

            // Always print the requested RM utilization bound, but never use
            // it instead of RTA. It is inapplicable to constrained deadlines.
            output << "UB = " << bound << '\n';
        } else {
            output << "UB = 1.0\n";
        }

        output << "HYPERPERIOD = " << h << "\n\n";
        simulate(tasks, options.algorithm, h, &output);
        output.close();

        // Unschedulability is a normal result, not a program error.
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "sched: " << error.what() << '\n';
        std::cerr << "Usage: ./sched -i INPUT -e rm|edf -o OUTPUT\n";
        return 1;
    }
}
```

tests.py
```python
#!/usr/bin/env python3
"""Regression tests plus an independent, unit-step scheduling oracle."""

import math
import pathlib
import random
import subprocess
import tempfile


EXECUTABLE = pathlib.Path(__file__).resolve().parent / "sched"


def oracle(tasks, algorithm):
    h = math.lcm(*(task[2] for task in tasks))
    end = max(task[1] for task in tasks) + 2 * h
    jobs = []
    rows = []
    missed = False

    for now in range(end + 1):
        misses = []

        for job in jobs:
            if job["deadline"] == now and job["remaining"] > 0:
                missed = True
                misses.append(tasks[job["task"]][0])

        if now == end:
            break

        for index, (_, phase, period, execution, deadline) in enumerate(tasks):
            if execution and now >= phase and (now - phase) % period == 0:
                jobs.append({
                    "task": index,
                    "release": now,
                    "deadline": now + deadline,
                    "remaining": execution,
                })

        ready = [job for job in jobs if job["remaining"] > 0]

        def priority(job):
            index = job["task"]
            if algorithm == "rm":
                return tasks[index][2], index, job["release"]
            return job["deadline"], job["release"], index

        running = min(ready, key=priority) if ready else None

        if now < h:
            row = str(now) + " "
            if running:
                row += tasks[running["task"]][0]
            for name in sorted(misses):
                row += f" DEADLINE_MISS({name})"
            rows.append(row)

        if running:
            running["remaining"] -= 1

        # Finished jobs cannot produce any later misses.
        jobs = [job for job in jobs if job["remaining"] > 0]

    return not missed, rows, h


def run_case(directory, tasks, algorithm):
    input_file = directory / "input.txt"
    output_file = directory / "output.txt"

    input_file.write_text(
        "".join(", ".join(map(str, task)) + "\n" for task in tasks)
    )

    # Deliberately use a different flag order from the example.
    subprocess.run(
        [
            str(EXECUTABLE),
            "-o", str(output_file),
            "-e", algorithm,
            "-i", str(input_file),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    lines = output_file.read_text().splitlines()
    safe, expected_rows, h = oracle(tasks, algorithm)

    assert lines[0] == algorithm.upper()
    assert lines[1] == ("SCHEDULABLE" if safe else "NOT SCHEDULABLE"), (
        tasks, algorithm, lines[1], safe
    )
    assert lines[4] == f"HYPERPERIOD = {h}"
    assert lines[5] == ""
    assert lines[6:] == expected_rows, (tasks, algorithm)

    utilization = sum(task[3] / task[2] for task in tasks)
    assert abs(float(lines[2].split(" = ")[1]) - utilization) <= 0.000501

    if algorithm == "edf":
        assert lines[3] == "UB = 1.0"
    else:
        n = len(tasks)
        bound = n * math.expm1(math.log(2) / n)
        assert abs(float(lines[3].split(" = ")[1]) - bound) <= 0.000501

    return lines


def main():
    rng = random.Random(1847)

    cases = [
        # Supplied examples.
        [
            ("T1", 0, 4, 1, 4),
            ("T2", 0, 6, 2, 6),
            ("T3", 0, 8, 2, 8),
        ],
        [
            ("T1", 0, 4, 1, 4),
            ("T2", 0, 5, 2, 5),
            ("T3", 0, 7, 2, 7),
        ],
        # Constrained deadlines: U <= 1, but synchronous demand fails.
        [("A", 0, 5, 2, 2), ("B", 0, 5, 2, 2)],
        # The same demand test fails, but offsets make the set feasible.
        [("A", 0, 5, 2, 2), ("B", 2, 5, 2, 2)],
        # The entire displayed hyperperiod is idle; later jobs miss.
        [("A", 30, 5, 2, 2), ("B", 30, 5, 2, 2)],
        # Simultaneous misses must be sorted by task name.
        [
            ("Z", 0, 5, 2, 2),
            ("B", 0, 5, 2, 2),
            ("A", 0, 5, 2, 2),
        ],
        # Exact completion at the deadline; zero-execution tasks.
        [("Full", 0, 4, 4, 4)],
        [("Zero", 9, 3, 0, 0), ("Work", 1, 4, 1, 1)],
        [("Zero", 0, 3, 0, 0)],
        # Miss exactly at H must affect the verdict without an extra row.
        [("A", 0, 2, 2, 2), ("B", 0, 2, 1, 2)],
    ]

    for _ in range(100):
        tasks = []
        for index in range(rng.randint(1, 4)):
            period = rng.randint(1, 6)
            deadline = rng.randint(1, period)
            execution = rng.randint(0, deadline)
            phase = rng.randint(0, 15)
            tasks.append((f"T{index}", phase, period, execution, deadline))
        cases.append(tasks)

    with tempfile.TemporaryDirectory() as temporary:
        directory = pathlib.Path(temporary)
        for tasks in cases:
            for algorithm in ("rm", "edf"):
                lines = run_case(directory, tasks, algorithm)
                if tasks == cases[1] and algorithm == "rm":
                    assert lines[6 + 7] == "7 T3 DEADLINE_MISS(T3)"

    print(f"Passed {2 * len(cases)} scheduler tests.")


if __name__ == "__main__":
    main()
```
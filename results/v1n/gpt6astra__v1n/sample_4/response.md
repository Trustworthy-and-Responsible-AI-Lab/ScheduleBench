Build with `make`, then run:
```sh
./sched -i input.txt -e rm -o output.txt
```

The implementation performs exact schedulability checking using deadline detection and periodic-state repetition, rather than treating RM’s sufficient utilization bound as a necessary condition. Assumptions about ties, deadline boundaries, and input values are documented in the source.

Makefile
```makefile
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra -Wpedantic
LDFLAGS ?=

.PHONY: all clean test

all: sched

sched: main.cpp
	$(CXX) $(CXXFLAGS) main.cpp -o $@ $(LDFLAGS)

test: sched
	python3 tests.py

clean:
	rm -f sched
```

main.cpp
```cpp
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <functional>
#include <iomanip>
#include <iostream>
#include <limits>
#include <locale>
#include <memory>
#include <numeric>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using Time = std::int64_t;

/*
Assumptions and policies:
  * All times are integer time units. Phase and execution time are nonnegative;
    period and relative deadline are positive. Zero-execution jobs finish
    immediately upon release.
  * All time calculations must fit in signed 64-bit integers. Overflow is
    reported as an error rather than silently changing the schedule.
  * Deadlines are relative to each job's release, not necessarily its period.
  * Scheduling is fully preemptive, with zero scheduling/context-switch cost.
  * RM priorities are (period, input order). Jobs of one task execute FIFO.
  * EDF ties retain the currently running job; otherwise input order, then
    release order, breaks ties. This reproduces the supplied EDF example.
  * A job unfinished at time d misses its deadline at d, before execution of
    [d, d+1). Finishing at d is on time. Late jobs are retained, and each miss
    is reported once. Multiple outstanding jobs of a task are supported.
  * The trace covers [0, H), even when phases exceed H. If there are misses
    exactly at H, an additional boundary-event line at H, with no executing
    task, reports them. This line does not represent another execution cycle.
  * SCHEDULABLE describes the indefinitely recurring task set, not merely
    the displayed hyperperiod. Analysis therefore continues beyond H when
    needed, without extending the execution trace.
  * Names are unique, nonempty whitespace-free tokens. Blank input lines are
    ignored. All other nonblank lines must contain exactly five CSV fields.
*/

static Time checkedAdd(Time a, Time b, const char* context) {
    if (a < 0 || b < 0 ||
        a > std::numeric_limits<Time>::max() - b) {
        throw std::runtime_error(std::string("time overflow: ") + context);
    }
    return a + b;
}

static std::string trim(const std::string& s) {
    std::size_t first = 0;
    while (first < s.size() &&
           std::isspace(static_cast<unsigned char>(s[first]))) {
        ++first;
    }

    std::size_t last = s.size();
    while (last > first &&
           std::isspace(static_cast<unsigned char>(s[last - 1]))) {
        --last;
    }
    return s.substr(first, last - first);
}

static Time parseTime(const std::string& s) {
    if (s.empty()) {
        throw std::runtime_error("empty numeric field");
    }

    // Permit a leading '+' but reject decimals, exponents, and negative values.
    std::size_t begin = (s[0] == '+') ? 1 : 0;
    if (begin == s.size()) {
        throw std::runtime_error("invalid integer: " + s);
    }
    for (std::size_t i = begin; i < s.size(); ++i) {
        if (s[i] < '0' || s[i] > '9') {
            throw std::runtime_error("invalid nonnegative integer: " + s);
        }
    }

    Time value = 0;
    for (std::size_t i = begin; i < s.size(); ++i) {
        const Time digit = s[i] - '0';
        if (value > (std::numeric_limits<Time>::max() - digit) / 10) {
            throw std::runtime_error("integer out of range: " + s);
        }
        value = value * 10 + digit;
    }
    return value;
}

struct Task {
    std::string name;
    Time phase;
    Time period;
    Time execution;
    Time deadline;
};

static std::vector<Task> readTasks(const std::string& path) {
    std::ifstream in(path);
    if (!in) {
        throw std::runtime_error("cannot open input file: " + path);
    }

    std::vector<Task> tasks;
    std::set<std::string> names;
    std::string line;
    std::size_t lineNumber = 0;

    while (std::getline(in, line)) {
        ++lineNumber;
        if (trim(line).empty()) {
            continue;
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
                throw std::runtime_error("expected exactly five CSV fields");
            }

            const std::string& name = fields[0];
            if (name.empty() ||
                std::any_of(name.begin(), name.end(), [](unsigned char c) {
                    return std::isspace(c) != 0;
                })) {
                throw std::runtime_error(
                    "task name must be a nonempty whitespace-free token");
            }
            if (!names.insert(name).second) {
                throw std::runtime_error("duplicate task name: " + name);
            }

            Task task{name, parseTime(fields[1]), parseTime(fields[2]),
                      parseTime(fields[3]), parseTime(fields[4])};

            if (task.period == 0 || task.deadline == 0) {
                throw std::runtime_error("period and deadline must be positive");
            }
            tasks.push_back(std::move(task));
        } catch (const std::exception& e) {
            throw std::runtime_error(
                path + ":" + std::to_string(lineNumber) + ": " + e.what());
        }
    }

    if (in.bad()) {
        throw std::runtime_error("error reading input file: " + path);
    }
    if (tasks.empty()) {
        throw std::runtime_error("input contains no tasks");
    }
    return tasks;
}

static Time hyperperiod(const std::vector<Task>& tasks) {
    Time h = 1;
    for (const Task& task : tasks) {
        const Time reduced = h / std::gcd(h, task.period);
        if (reduced > std::numeric_limits<Time>::max() / task.period) {
            throw std::runtime_error("hyperperiod exceeds signed 64-bit range");
        }
        h = reduced * task.period;
    }
    return h;
}

enum class Algorithm { RM, EDF };

struct Job {
    std::size_t task;
    Time release;
    Time deadline;
    Time remaining;
};

class Simulator {
public:
    using Sink = std::function<void(
        Time, Time, const std::string&, const std::vector<std::string>&)>;

    Simulator(const std::vector<Task>& tasks, Algorithm algorithm)
        : tasks_(tasks), algorithm_(algorithm) {
        for (const Task& task : tasks_) {
            nextRelease_.push_back(task.phase);
        }
    }

    Time now() const {
        return now_;
    }

    std::vector<std::string> missesNow() const {
        std::vector<std::string> misses;
        for (const auto& job : jobs_) {
            if (job->remaining > 0 && job->deadline == now_) {
                misses.push_back(tasks_[job->task].name);
            }
        }
        // Lexicographic task-name order, as requested.
        std::sort(misses.begin(), misses.end());
        return misses;
    }

    /*
    Advance through [now, limit), stopping only at releases, deadlines,
    completions, or limit. The sink expands constant-execution intervals into
    individual output rows. Events exactly at limit remain unprocessed.
    */
    bool advanceTo(Time limit, bool stopOnMiss, const Sink& sink = Sink{}) {
        if (limit < now_) {
            throw std::runtime_error("internal error: time moved backwards");
        }

        bool sawMiss = false;
        while (now_ < limit) {
            const auto misses = missesNow();
            if (!misses.empty()) {
                sawMiss = true;
                if (stopOnMiss) {
                    return false;
                }
            }

            releaseJobs();
            chooseJob();

            Time end = limit;

            for (Time release : nextRelease_) {
                if (release > now_) {
                    end = std::min(end, release);
                }
            }
            for (const auto& job : jobs_) {
                if (job->deadline > now_) {
                    end = std::min(end, job->deadline);
                }
            }

            // Compare against the available interval before adding, avoiding
            // overflow when a very long job extends beyond this limit.
            if (running_ && running_->remaining < end - now_) {
                end = now_ + running_->remaining;
            }

            if (end <= now_) {
                throw std::runtime_error("internal error: no simulation progress");
            }

            if (sink) {
                const std::string name =
                    running_ ? tasks_[running_->task].name : "";
                sink(now_, end, name, misses);
            }

            if (running_) {
                running_->remaining -= end - now_;
                if (running_->remaining == 0) {
                    const auto completed = running_;
                    jobs_.erase(
                        std::remove(jobs_.begin(), jobs_.end(), completed),
                        jobs_.end());
                    running_.reset();
                }
            }

            now_ = end;
        }
        return !sawMiss;
    }

    /*
    Canonical state immediately before events at now_.

    This is used only on a miss-free analysis path, so all pending deadlines
    and next releases are at or after now_. Absolute job release times need
    not be stored: task identity and relative absolute deadline determine
    relative release time. The vector preserves release/insertion order.
    */
    std::vector<Time> state() const {
        std::vector<Time> result;
        result.reserve(nextRelease_.size() + 1 + 4 * jobs_.size());

        for (Time release : nextRelease_) {
            result.push_back(release - now_);
        }

        result.push_back(static_cast<Time>(jobs_.size()));
        for (const auto& job : jobs_) {
            result.push_back(static_cast<Time>(job->task));
            result.push_back(job->deadline - now_);
            result.push_back(job->remaining);
            result.push_back(job == running_ ? 1 : 0);
        }
        return result;
    }

private:
    const std::vector<Task>& tasks_;
    Algorithm algorithm_;
    Time now_ = 0;
    std::vector<Time> nextRelease_;
    std::vector<std::shared_ptr<Job>> jobs_;
    std::shared_ptr<Job> running_;

    void releaseJobs() {
        for (std::size_t i = 0; i < tasks_.size(); ++i) {
            if (nextRelease_[i] != now_) {
                continue;
            }

            const Task& task = tasks_[i];
            if (task.execution != 0) {
                jobs_.push_back(std::make_shared<Job>(Job{
                    i, now_,
                    checkedAdd(now_, task.deadline, "absolute deadline"),
                    task.execution
                }));
            }
            nextRelease_[i] =
                checkedAdd(now_, task.period, "next periodic release");
        }
    }

    bool precedes(const std::shared_ptr<Job>& a,
                  const std::shared_ptr<Job>& b) const {
        if (algorithm_ == Algorithm::RM) {
            const Time pa = tasks_[a->task].period;
            const Time pb = tasks_[b->task].period;
            if (pa != pb) {
                return pa < pb;
            }
        } else if (a->deadline != b->deadline) {
            return a->deadline < b->deadline;
        }

        if (a->task != b->task) {
            return a->task < b->task;
        }
        return a->release < b->release;
    }

    void chooseJob() {
        std::shared_ptr<Job> best;
        for (const auto& job : jobs_) {
            if (!best || precedes(job, best)) {
                best = job;
            }
        }

        // Equal EDF deadlines do not cause an unnecessary preemption.
        if (algorithm_ == Algorithm::EDF && running_ && best &&
            running_->deadline == best->deadline) {
            best = running_;
        }
        running_ = best;
    }
};

static bool isSchedulable(const std::vector<Task>& tasks,
                          Algorithm algorithm, Time h) {
    Simulator sim(tasks, algorithm);

    Time lastPhase = 0;
    for (const Task& task : tasks) {
        lastPhase = std::max(lastPhase, task.phase);
    }

    // Check the entire startup transient, including staggered phases.
    if (!sim.advanceTo(lastPhase, true)) {
        return false;
    }

    /*
    Once all tasks have started, release patterns repeat every H.

    At boundaries lastPhase + k*H, equal normalized states have identical
    futures under our deterministic scheduling policies. Thus a repeated
    state proves indefinite schedulability.

    Before the first miss, only jobs released within the largest relative
    deadline can remain pending. Integer times, bounded remaining execution,
    and bounded relative deadlines therefore give finitely many such states.
    Consequently analysis either encounters a miss or eventually repeats a
    state (subject to available memory and the documented integer range).

    No floating-point utilization comparison is used as an exact test:
    RM's utilization bound is sufficient, not necessary, and arbitrary
    relative deadlines require more than EDF's U <= 1 test.
    */
    std::set<std::vector<Time>> seen;
    for (;;) {
        if (!sim.missesNow().empty()) {
            return false;
        }
        if (!seen.insert(sim.state()).second) {
            return true;
        }

        const Time end = checkedAdd(sim.now(), h, "analysis horizon");
        if (!sim.advanceTo(end, true)) {
            return false;
        }
    }
}

static void writeRow(std::ostream& out, Time time, const std::string& name,
                     const std::vector<std::string>& misses) {
    out << time << ' ' << name;
    for (const std::string& task : misses) {
        out << " DEADLINE_MISS(" << task << ')';
    }
    out << '\n';
}

struct Options {
    std::string input;
    std::string output;
    Algorithm algorithm;
};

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
        if (flag != "-i" && flag != "-o" && flag != "-e") {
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
            options.input = value;
            haveInput = true;
        } else if (flag == "-o") {
            if (haveOutput) {
                throw std::runtime_error("duplicate -o flag");
            }
            options.output = value;
            haveOutput = true;
        } else {
            if (haveAlgorithm) {
                throw std::runtime_error("duplicate -e flag");
            }
            if (value == "rm") {
                options.algorithm = Algorithm::RM;
            } else if (value == "edf") {
                options.algorithm = Algorithm::EDF;
            } else {
                throw std::runtime_error("algorithm must be rm or edf");
            }
            haveAlgorithm = true;
        }
    }

    if (!haveInput || !haveOutput || !haveAlgorithm) {
        throw std::runtime_error("required flags are -i, -e, and -o");
    }
    return options;
}

int main(int argc, char** argv) {
    try {
        if (argc == 2 &&
            (std::string(argv[1]) == "--help" ||
             std::string(argv[1]) == "-h")) {
            usage(std::cout);
            return 0;
        }

        const Options options = parseOptions(argc, argv);
        const std::vector<Task> tasks = readTasks(options.input);
        const Time h = hyperperiod(tasks);

        long double utilization = 0;
        for (const Task& task : tasks) {
            utilization += static_cast<long double>(task.execution) /
                           static_cast<long double>(task.period);
        }

        const long double n = static_cast<long double>(tasks.size());
        const long double bound = n * std::expm1(std::log(2.0L) / n);
        const bool schedulable =
            isSchedulable(tasks, options.algorithm, h);

        std::ofstream out(options.output);
        if (!out) {
            throw std::runtime_error(
                "cannot open output file: " + options.output);
        }
        out.imbue(std::locale::classic());
        out.exceptions(std::ios::badbit | std::ios::failbit);

        out << (options.algorithm == Algorithm::RM ? "RM\n" : "EDF\n");
        out << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n");
        out << std::fixed << std::setprecision(3);
        out << "U = " << utilization << '\n';
        if (options.algorithm == Algorithm::RM) {
            out << "UB = " << bound << '\n';
        } else {
            out << "UB = 1.0\n";
        }
        out << "HYPERPERIOD = " << h << "\n\n";

        Simulator trace(tasks, options.algorithm);
        trace.advanceTo(
            h, false,
            [&out](Time begin, Time end, const std::string& name,
                   const std::vector<std::string>& misses) {
                static const std::vector<std::string> noMisses;
                for (Time t = begin; t < end; ++t) {
                    writeRow(out, t, name, t == begin ? misses : noMisses);
                }
            });

        const auto boundaryMisses = trace.missesNow();
        if (!boundaryMisses.empty()) {
            writeRow(out, h, "", boundaryMisses);
        }

        out.close();
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "sched: " << e.what() << '\n';
        return 1;
    }
}
```

tests.py
```python
#!/usr/bin/env python3
"""Self-contained regression tests. Run with `make test`."""

import pathlib
import subprocess
import tempfile

SCHED = pathlib.Path(__file__).resolve().parent / "sched"


def run(taskset, algorithm):
    with tempfile.TemporaryDirectory() as directory:
        directory = pathlib.Path(directory)
        source = directory / "input.txt"
        output = directory / "output.txt"
        source.write_text(taskset, encoding="utf-8")

        # Deliberately use a different flag order than the specification example.
        subprocess.run(
            [
                str(SCHED),
                "-o", str(output),
                "-e", algorithm,
                "-i", str(source),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return output.read_text(encoding="utf-8").splitlines()


def check_example():
    tasks = """\
T1, 0, 4, 1, 4
T2, 0, 6, 2, 6
T3, 0, 8, 2, 8
"""
    expected = {
        "rm": [
            "T1", "T2", "T2", "T3", "T1", "T3", "T2", "T2",
            "T1", "T3", "T3", "", "T1", "T2", "T2", "",
            "T1", "T3", "T2", "T2", "T1", "T3", "", "",
        ],
        "edf": [
            "T1", "T2", "T2", "T3", "T3", "T1", "T2", "T2",
            "T1", "T3", "T3", "", "T1", "T2", "T2", "",
            "T1", "T3", "T3", "T2", "T2", "T1", "", "",
        ],
    }

    for algorithm in ("rm", "edf"):
        lines = run(tasks, algorithm)
        assert lines[:6] == [
            algorithm.upper(),
            "SCHEDULABLE",
            "U = 0.833",
            "UB = 0.780" if algorithm == "rm" else "UB = 1.0",
            "HYPERPERIOD = 24",
            "",
        ]
        assert len(lines[6:]) == 24
        for time, (line, name) in enumerate(zip(lines[6:], expected[algorithm])):
            assert line.split() == [str(time)] + ([name] if name else [])


def check_misses():
    tasks = """\
T1, 0, 4, 1, 4
T2, 0, 5, 2, 5
T3, 0, 7, 2, 7
"""
    lines = run(tasks, "rm")
    assert lines[1] == "NOT SCHEDULABLE"
    assert lines[6 + 7].split() == ["7", "T3", "DEADLINE_MISS(T3)"]
    assert not any("DEADLINE_MISS" in line for line in lines[6:13])

    # Equal RM periods use input order; misses use task-name order.
    lines = run("Z,0,10,10,1\nA,0,10,10,1\n", "rm")
    assert lines[7].split() == [
        "1", "Z", "DEADLINE_MISS(A)", "DEADLINE_MISS(Z)"
    ]

    # Completion exactly at a deadline is on time.
    for algorithm in ("rm", "edf"):
        lines = run("A,0,2,2,2\n", algorithm)
        assert lines[1] == "SCHEDULABLE"
        assert not any("DEADLINE_MISS" in line for line in lines)

        # A miss exactly at H is represented by a boundary-event row.
        lines = run("A,0,1,2,1\n", algorithm)
        assert lines[1] == "NOT SCHEDULABLE"
        assert lines[-1].split() == ["1", "DEADLINE_MISS(A)"]


def check_offsets_and_deadlines():
    for algorithm in ("rm", "edf"):
        # Analysis must not claim success just because [0,H) is idle.
        lines = run("A,10,2,2,1\n", algorithm)
        assert lines[1] == "NOT SCHEDULABLE"
        assert [line.split() for line in lines[6:]] == [["0"], ["1"]]

        # Zero-execution tasks never miss deadlines.
        lines = run("A,0,3,0,1\n", algorithm)
        assert lines[1] == "SCHEDULABLE"
        assert [line.split() for line in lines[6:]] == [
            ["0"], ["1"], ["2"]
        ]

        # Arbitrary deadlines greater than periods are accepted.
        lines = run("A,1,3,1,8\nB,0,4,1,6\n", algorithm)
        assert lines[1] == "SCHEDULABLE"

        # U <= 1 alone is insufficient for constrained deadlines.
        lines = run("A,0,10,2,1\n", algorithm)
        assert lines[1] == "NOT SCHEDULABLE"
        assert lines[7].split() == ["1", "A", "DEADLINE_MISS(A)"]


if __name__ == "__main__":
    check_example()
    check_misses()
    check_offsets_and_deadlines()
    print("All tests passed.")
```
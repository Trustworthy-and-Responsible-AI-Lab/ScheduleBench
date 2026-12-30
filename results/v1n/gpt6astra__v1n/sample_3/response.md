The implementation uses exact schedule/state analysis rather than treating the RM utilization bound as a necessary condition. Tie-breaking, deadline handling, and hyperperiod-boundary assumptions are documented in the source.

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
#include <iomanip>
#include <iostream>
#include <limits>
#include <list>
#include <locale>
#include <numeric>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

using Time = std::int64_t;

struct Task {
    std::string name;
    Time phase;
    Time period;
    Time execution;
    Time deadline;
};

struct Job {
    std::size_t task;
    Time release;
    Time deadline;
    Time remaining;
};

/*
Assumptions resolving unspecified details:
  * Time parameters are integers. Phases and execution times are nonnegative;
    periods and relative deadlines are positive.
  * A release at r has absolute deadline r + relative_deadline.
  * Executing on line t consumes CPU during [t, t+1). Completion exactly at a
    deadline is timely. An unfinished job is reported at its deadline, before
    execution in that interval.
  * Missed jobs remain ready and each miss is reported only once.
  * RM ties use input order, giving a genuinely fixed task priority.
  * EDF retains the running job when absolute deadlines tie (as in the sample).
    Otherwise ties use input order, then the older release.
  * Names are unique, nonempty, whitespace-free tokens. Blank input lines and
    full-line '#' comments are allowed.
  * The displayed execution window is [0, H), not [max_phase, max_phase+H).
    If jobs miss exactly at H, an additional timestamp-H line reports those
    misses, with a blank task field: it is a boundary event, not extra execution.
  * SCHEDULABLE describes the infinite periodic task set, including offsets and
    arbitrary relative deadlines, not merely the displayed first hyperperiod.
  * All input values, the hyperperiod, and computed timestamps must fit int64_t.
    Overflow is a reported error, never silently wrapped.
*/

static Time checked_add(Time a, Time b) {
    if (a < 0 || b < 0 ||
        a > std::numeric_limits<Time>::max() - b) {
        throw std::runtime_error("timestamp exceeds signed 64-bit range");
    }
    return a + b;
}

static std::string trim(const std::string& s) {
    const auto first = s.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) {
        return "";
    }
    const auto last = s.find_last_not_of(" \t\r\n");
    return s.substr(first, last - first + 1);
}

static Time parse_integer(const std::string& text) {
    std::size_t used = 0;
    long long value;
    try {
        value = std::stoll(text, &used, 10);
    } catch (const std::exception&) {
        throw std::runtime_error("invalid or out-of-range integer: " + text);
    }
    if (used != text.size() ||
        value < std::numeric_limits<Time>::min() ||
        value > std::numeric_limits<Time>::max()) {
        throw std::runtime_error("invalid or out-of-range integer: " + text);
    }
    return static_cast<Time>(value);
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
        line = trim(line);
        if (line.empty() || line.front() == '#') {
            continue;
        }

        try {
            std::vector<std::string> fields;
            std::size_t start = 0;
            for (;;) {
                const auto comma = line.find(',', start);
                fields.push_back(trim(line.substr(
                    start, comma == std::string::npos
                               ? std::string::npos
                               : comma - start)));
                if (comma == std::string::npos) {
                    break;
                }
                start = comma + 1;
            }

            if (fields.size() != 5) {
                throw std::runtime_error("expected five comma-separated fields");
            }

            if (fields[0].empty() ||
                std::any_of(fields[0].begin(), fields[0].end(),
                            [](unsigned char c) { return std::isspace(c); })) {
                throw std::runtime_error(
                    "task name must be a nonempty whitespace-free token");
            }

            Task task{
                fields[0],
                parse_integer(fields[1]),
                parse_integer(fields[2]),
                parse_integer(fields[3]),
                parse_integer(fields[4])
            };

            if (task.phase < 0 || task.execution < 0 ||
                task.period <= 0 || task.deadline <= 0) {
                throw std::runtime_error(
                    "require phase >= 0, execution >= 0, period > 0, deadline > 0");
            }
            if (!names.insert(task.name).second) {
                throw std::runtime_error("duplicate task name: " + task.name);
            }

            tasks.push_back(task);
        } catch (const std::exception& e) {
            throw std::runtime_error(
                filename + ":" + std::to_string(line_number) + ": " + e.what());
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
    for (const auto& task : tasks) {
        const Time quotient = result / std::gcd(result, task.period);
        if (quotient > std::numeric_limits<Time>::max() / task.period) {
            throw std::runtime_error("hyperperiod exceeds signed 64-bit range");
        }
        result = quotient * task.period;
    }
    return result;
}

/*
Event-driven, preemptive, single-core simulation. Events are releases,
deadlines, completions, and externally supplied stopping points.
The trace writer expands event intervals into individual time-unit lines.
*/
class Simulator {
public:
    Simulator(const std::vector<Task>& tasks, bool edf)
        : tasks_(tasks), edf_(edf) {
        for (const auto& task : tasks_) {
            next_release_.push_back(task.phase);
        }
    }

    Simulator(const Simulator&) = delete;
    Simulator& operator=(const Simulator&) = delete;

    Time now() const {
        return now_;
    }

    std::vector<std::string> misses_now() const {
        std::vector<std::string> result;
        for (const auto& job : jobs_) {
            if (job.deadline == now_) {
                result.push_back(tasks_[job.task].name);
            }
        }
        // Lexicographic task-name order, not priority or input order.
        std::sort(result.begin(), result.end());
        return result;
    }

    // Called exactly once at each visited timestamp, before advancing.
    std::vector<std::string> process_events() {
        auto misses = misses_now();

        for (std::size_t i = 0; i < tasks_.size(); ++i) {
            if (next_release_[i] != now_) {
                continue;
            }

            const auto& task = tasks_[i];
            if (task.execution > 0) {
                jobs_.push_back(Job{
                    i, now_, checked_add(now_, task.deadline), task.execution
                });
            }
            // Zero-execution jobs finish immediately and need no ready entry.
            next_release_[i] = checked_add(now_, task.period);
        }

        select_job();
        return misses;
    }

    std::string running_name() const {
        return running_ ? tasks_[running_->task].name : "";
    }

    Time next_event(Time limit) const {
        if (limit <= now_) {
            throw std::logic_error("simulation limit must be in the future");
        }

        Time end = limit;
        for (Time release : next_release_) {
            end = std::min(end, release);
        }
        for (const auto& job : jobs_) {
            // Already missed deadlines do not generate repeated events.
            if (job.deadline > now_) {
                end = std::min(end, job.deadline);
            }
        }
        if (running_ && running_->remaining <= end - now_) {
            end = now_ + running_->remaining;
        }

        if (end <= now_) {
            throw std::logic_error("simulation failed to advance");
        }
        return end;
    }

    void advance(Time end) {
        if (end <= now_) {
            throw std::logic_error("invalid simulation advance");
        }

        if (running_) {
            const Time elapsed = end - now_;
            if (elapsed > running_->remaining) {
                throw std::logic_error("execution exceeded remaining demand");
            }
            running_->remaining -= elapsed;

            if (running_->remaining == 0) {
                for (auto it = jobs_.begin(); it != jobs_.end(); ++it) {
                    if (&*it == running_) {
                        jobs_.erase(it);
                        break;
                    }
                }
                running_ = nullptr;
            }
        }
        now_ = end;
    }

    /*
    Normalized state at a hyperperiod-spaced checkpoint. Absolute timestamps
    are removed. The running-job marker preserves EDF's continuation tie rule.
    List order is deterministic and preserved by translation of the schedule.
    */
    std::vector<Time> normalized_state() const {
        std::vector<Time> state;
        for (Time release : next_release_) {
            state.push_back(release - now_);
        }
        for (const auto& job : jobs_) {
            state.push_back(static_cast<Time>(job.task));
            state.push_back(job.release - now_);
            state.push_back(job.deadline - now_);
            state.push_back(job.remaining);
            state.push_back(&job == running_ ? 1 : 0);
        }
        return state;
    }

private:
    bool precedes(const Job& a, const Job& b) const {
        if (edf_) {
            if (a.deadline != b.deadline) {
                return a.deadline < b.deadline;
            }
        } else {
            const Time pa = tasks_[a.task].period;
            const Time pb = tasks_[b.task].period;
            if (pa != pb) {
                return pa < pb;
            }
        }

        if (a.task != b.task) {
            return a.task < b.task;
        }
        return a.release < b.release;
    }

    void select_job() {
        Job* best = nullptr;
        for (auto& job : jobs_) {
            if (!best || precedes(job, *best)) {
                best = &job;
            }
        }

        if (edf_ && running_ && best &&
            running_->deadline == best->deadline) {
            return;
        }
        running_ = best;
    }

    const std::vector<Task>& tasks_;
    bool edf_;
    Time now_ = 0;
    std::vector<Time> next_release_;
    std::list<Job> jobs_;
    Job* running_ = nullptr;
};

static bool is_schedulable(const std::vector<Task>& tasks,
                           bool edf, Time h) {
    if (std::all_of(tasks.begin(), tasks.end(),
                    [](const Task& t) { return t.execution == 0; })) {
        return true;
    }

    Simulator simulation(tasks, edf);
    Time checkpoint = 0;
    for (const auto& task : tasks) {
        checkpoint = std::max(checkpoint, task.phase);
    }

    /*
    Once all tasks have started, release patterns repeat every H.
    At max_phase + k*H, a repeated normalized state proves that all future
    execution repeats without misses.

    Before a miss, outstanding jobs have bounded ages (less than their
    relative deadlines) and bounded integer remaining execution. Consequently
    there are finitely many normalized states: eventually either a miss occurs
    or a state repeats. This handles offsets and deadlines different from
    periods, where a utilization-only test or one-H simulation is insufficient.

    RM's Liu-Layland bound is sufficient, not necessary, even for implicit
    deadlines; it is therefore reported but never used to reject task sets.
    */
    std::set<std::vector<Time>> seen;

    for (;;) {
        if (!simulation.process_events().empty()) {
            return false;
        }

        if (simulation.now() == checkpoint) {
            if (!seen.insert(simulation.normalized_state()).second) {
                return true;
            }
            checkpoint = checked_add(checkpoint, h);
        }

        simulation.advance(simulation.next_event(checkpoint));
    }
}

static void write_row(std::ostream& output, Time time,
                      const std::string& name,
                      const std::vector<std::string>& misses) {
    output << time << ' ' << name;
    for (const auto& task : misses) {
        output << " DEADLINE_MISS(" << task << ')';
    }
    output << '\n';
}

static void write_output(const std::string& filename,
                         const std::vector<Task>& tasks,
                         bool edf, Time h, bool schedulable) {
    std::ofstream output(filename);
    if (!output) {
        throw std::runtime_error("cannot open output file: " + filename);
    }
    output.imbue(std::locale::classic());

    long double utilization = 0;
    for (const auto& task : tasks) {
        utilization += static_cast<long double>(task.execution) / task.period;
    }

    const long double n = static_cast<long double>(tasks.size());
    const long double bound = n * std::expm1(std::log(2.0L) / n);

    output << (edf ? "EDF\n" : "RM\n")
           << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n")
           << std::fixed << std::setprecision(3)
           << "U = " << utilization << '\n'
           << "UB = ";
    if (edf) {
        output << "1.0\n";
    } else {
        output << bound << '\n';
    }
    output << "HYPERPERIOD = " << h << "\n\n";

    Simulator simulation(tasks, edf);
    const std::vector<std::string> no_misses;

    while (simulation.now() < h) {
        const auto misses = simulation.process_events();
        const Time start = simulation.now();
        const Time end = simulation.next_event(h);
        const std::string name = simulation.running_name();

        for (Time time = start; time < end; ++time) {
            write_row(output, time, name,
                      time == start ? misses : no_misses);
        }
        simulation.advance(end);
    }

    // Report boundary misses at their actual timestamp, never at H-1.
    const auto boundary_misses = simulation.misses_now();
    if (!boundary_misses.empty()) {
        write_row(output, h, "", boundary_misses);
    }

    output.flush();
    if (!output) {
        throw std::runtime_error("error writing output file: " + filename);
    }
    output.close();
    if (output.fail()) {
        throw std::runtime_error("error closing output file: " + filename);
    }
}

static void usage(std::ostream& output) {
    output << "Usage: ./sched -i INPUT -e rm|edf -o OUTPUT\n";
}

int main(int argc, char* argv[]) {
    try {
        std::string input_file;
        std::string output_file;
        std::string algorithm;
        std::set<std::string> supplied;

        if (argc == 2 &&
            (std::string(argv[1]) == "--help" ||
             std::string(argv[1]) == "-h")) {
            usage(std::cout);
            return 0;
        }

        for (int i = 1; i < argc; ++i) {
            const std::string flag = argv[i];
            if (flag != "-i" && flag != "-e" && flag != "-o") {
                throw std::runtime_error("unknown argument: " + flag);
            }
            if (!supplied.insert(flag).second) {
                throw std::runtime_error("duplicate flag: " + flag);
            }
            if (i + 1 == argc) {
                throw std::runtime_error("missing value for " + flag);
            }

            const std::string value = argv[++i];
            if (flag == "-i") {
                input_file = value;
            } else if (flag == "-o") {
                output_file = value;
            } else {
                algorithm = value;
            }
        }

        if (supplied.size() != 3 ||
            input_file.empty() || output_file.empty()) {
            throw std::runtime_error("all of -i, -e, and -o are required");
        }
        if (algorithm != "rm" && algorithm != "edf") {
            throw std::runtime_error("-e must be rm or edf");
        }

        const auto tasks = read_tasks(input_file);
        const Time h = hyperperiod(tasks);
        const bool edf = algorithm == "edf";
        const bool schedulable = is_schedulable(tasks, edf, h);

        write_output(output_file, tasks, edf, h, schedulable);
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "sched: " << e.what() << '\n';
        usage(std::cerr);
        return 1;
    }
}
```

tests.py
```python
#!/usr/bin/env python3
"""Regression tests; run with make test. No third-party dependencies."""

from pathlib import Path
import subprocess
import tempfile

EXECUTABLE = Path(__file__).resolve().parent / "sched"


def simulate(text, algorithm):
    with tempfile.TemporaryDirectory() as directory:
        directory = Path(directory)
        input_file = directory / "input.txt"
        output_file = directory / "output.txt"
        input_file.write_text(text, encoding="utf-8")

        # Deliberately use a flag order different from the specification example.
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
        lines = output_file.read_text(encoding="utf-8").splitlines()

    assert lines[5] == "", "Missing empty line after header"
    rows = {}
    for line in lines[6:]:
        fields = line.split()
        time = int(fields[0])
        assert time not in rows
        rows[time] = fields[1:]
    return lines[:5], rows


def main():
    sample = """\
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

    for algorithm, names in expected.items():
        header, rows = simulate(sample, algorithm)
        assert header == [
            algorithm.upper(),
            "SCHEDULABLE",
            "U = 0.833",
            "UB = 0.780" if algorithm == "rm" else "UB = 1.0",
            "HYPERPERIOD = 24",
        ]
        assert rows == {
            time: [name] if name else []
            for time, name in enumerate(names)
        }

    header, rows = simulate(
        "T1,0,4,1,4\nT2,0,5,2,5\nT3,0,7,2,7\n", "rm"
    )
    assert header[1] == "NOT SCHEDULABLE"
    assert header[2] == "U = 0.936"
    assert rows[7] == ["T3", "DEADLINE_MISS(T3)"]

    # Completion at the deadline is timely.
    header, rows = simulate("T,0,2,2,2\n", "edf")
    assert header[1] == "SCHEDULABLE"
    assert rows == {0: ["T"], 1: ["T"]}

    # A miss at H is a boundary notification, not execution beyond H.
    header, rows = simulate("T,0,2,3,2\n", "rm")
    assert header[1] == "NOT SCHEDULABLE"
    assert rows == {
        0: ["T"],
        1: ["T"],
        2: ["DEADLINE_MISS(T)"],
    }

    # Sort simultaneous misses lexicographically, independently of priorities.
    header, rows = simulate("Z,0,4,2,1\nA,0,4,2,1\n", "rm")
    assert header[1] == "NOT SCHEDULABLE"
    assert rows[1] == ["Z", "DEADLINE_MISS(A)", "DEADLINE_MISS(Z)"]

    # Equal-period RM priorities follow input order, not task-name order.
    header, rows = simulate("Z,0,4,1,4\nA,0,4,1,4\n", "rm")
    assert header[1] == "SCHEDULABLE"
    assert rows[0] == ["Z"]
    assert rows[1] == ["A"]

    # An offset beyond the first H must not hide future unschedulability.
    header, rows = simulate("Late,10,2,3,2\n", "edf")
    assert header[1] == "NOT SCHEDULABLE"
    assert rows == {0: [], 1: []}

    # Arbitrary relative deadlines: overload may miss only after the first H.
    header, rows = simulate("T,0,2,3,5\n", "edf")
    assert header[1] == "NOT SCHEDULABLE"
    assert rows == {0: ["T"], 1: ["T"]}

    # Zero execution and nonzero phases.
    header, rows = simulate("Zero,3,4,0,1\n", "rm")
    assert header[1] == "SCHEDULABLE"
    assert all(not row for row in rows.values())

    # Feasible constrained deadlines with asynchronous releases.
    for algorithm in ("rm", "edf"):
        header, _ = simulate("A,0,4,1,1\nB,1,4,1,1\n", algorithm)
        assert header[1] == "SCHEDULABLE"

    print("All tests passed.")


if __name__ == "__main__":
    main()
```
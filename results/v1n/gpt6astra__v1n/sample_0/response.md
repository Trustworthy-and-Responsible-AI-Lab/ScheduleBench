The implementation uses preemptive scheduling, preserves unfinished jobs after deadline misses, and performs an exact periodic-state schedulability check rather than treating the RM utilization bound as a necessary condition. Ambiguities and tie-breaking rules are documented in the source.

Build with `make`, run with `./sched -i input.txt -e rm -o output.txt`, and run the included tests with `make test`.

Makefile
```makefile
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra
CPPFLAGS ?=
LDFLAGS ?=
LDLIBS ?=

.PHONY: all clean test

all: sched

sched: sched.cpp
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) sched.cpp $(LDFLAGS) $(LDLIBS) -o $@

test: sched
	python3 tests.py

clean:
	rm -f sched
```

sched.cpp
```cpp
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <numeric>
#include <optional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/*
Assumptions and policies where the specification is ambiguous:

* Time parameters are integers. Phase, execution time, and relative deadline
  are nonnegative; period is positive. Zero-execution jobs complete on release.
* Task names are unique, nonempty tokens without whitespace or commas.
  Empty input lines are ignored.
* Execution is fully preemptive, with no scheduling/context-switch overhead.
* RM has fixed priorities: shorter period, then earlier input-file position.
  Jobs of the same task execute in release order.
* EDF uses absolute job deadlines. Equal deadlines do not preempt the
  currently running job. Otherwise, ties use earlier release time, then
  earlier input-file position. This reproduces the supplied EDF example.
* A row labeled t describes execution over [t, t+1). An incomplete job whose
  deadline is t misses at the beginning of that row. Completion exactly at
  a deadline is on time.
* Missed jobs remain runnable until completion. Each missed job is reported
  only once. Simultaneous reports are sorted lexicographically by task name.
* The output covers exactly [0, H): H rows, including idle rows. A miss at H
  or later affects schedulability but is not printed outside that interval.
* "SCHEDULABLE" means that ALL future periodic jobs meet their deadlines,
  including tasks whose initial phases lie beyond the displayed hyperperiod.
  The RM utilization bound is sufficient only under its usual assumptions;
  exceeding it does not by itself mean that the task set is unschedulable.
* Times and intermediate absolute timestamps must fit in signed 64-bit
  integers, with the largest value reserved as an infinity sentinel.
  Arithmetic overflow is diagnosed instead of silently wrapping.
*/

using Time = std::int64_t;
constexpr Time INF = std::numeric_limits<Time>::max();

enum class Algorithm { RM, EDF };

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
    bool reported = false;
};

struct JobKey {
    std::size_t task;
    Time release;
};

static Time checked_add(Time a, Time b) {
    if (a < 0 || b < 0 || a >= INF || b >= INF ||
        b > (INF - 1) - a) {
        throw std::runtime_error("time arithmetic exceeds supported 64-bit range");
    }
    return a + b;
}

static std::string trim(const std::string& s) {
    std::size_t begin = 0;
    while (begin < s.size() &&
           std::isspace(static_cast<unsigned char>(s[begin]))) {
        ++begin;
    }
    std::size_t end = s.size();
    while (end > begin &&
           std::isspace(static_cast<unsigned char>(s[end - 1]))) {
        --end;
    }
    return s.substr(begin, end - begin);
}

static Time parse_time(const std::string& text, const std::string& field,
                       std::size_t line) {
    const std::string s = trim(text);
    if (s.empty() ||
        !std::all_of(s.begin(), s.end(), [](unsigned char ch) {
            return std::isdigit(ch) != 0;
        })) {
        throw std::runtime_error(
            "line " + std::to_string(line) + ": " + field +
            " must be a nonnegative integer");
    }

    try {
        std::size_t used = 0;
        const long long value = std::stoll(s, &used, 10);
        if (used != s.size() || value < 0 || value >= INF) {
            throw std::out_of_range("time");
        }
        return static_cast<Time>(value);
    } catch (const std::exception&) {
        throw std::runtime_error(
            "line " + std::to_string(line) + ": " + field +
            " is outside the supported time range");
    }
}

static std::vector<Task> read_tasks(const std::string& filename) {
    std::ifstream in(filename);
    if (!in) {
        throw std::runtime_error("cannot open input file: " + filename);
    }

    std::vector<Task> tasks;
    std::set<std::string> names;
    std::string line;
    std::size_t line_number = 0;

    while (std::getline(in, line)) {
        ++line_number;
        if (trim(line).empty()) {
            continue;
        }

        std::vector<std::string> fields;
        std::size_t start = 0;
        for (;;) {
            const std::size_t comma = line.find(',', start);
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
            throw std::runtime_error(
                "line " + std::to_string(line_number) +
                ": expected exactly five comma-separated fields");
        }

        const std::string& name = fields[0];
        if (name.empty() ||
            std::any_of(name.begin(), name.end(), [](unsigned char ch) {
                return std::isspace(ch) != 0;
            })) {
            throw std::runtime_error(
                "line " + std::to_string(line_number) +
                ": task name must be a nonempty token without whitespace");
        }
        if (!names.insert(name).second) {
            throw std::runtime_error(
                "line " + std::to_string(line_number) +
                ": duplicate task name: " + name);
        }

        Task task{
            name,
            parse_time(fields[1], "phase", line_number),
            parse_time(fields[2], "period", line_number),
            parse_time(fields[3], "execution time", line_number),
            parse_time(fields[4], "deadline", line_number)
        };
        if (task.period == 0) {
            throw std::runtime_error(
                "line " + std::to_string(line_number) +
                ": period must be positive");
        }
        tasks.push_back(std::move(task));
    }

    if (in.bad()) {
        throw std::runtime_error("error reading input file: " + filename);
    }
    if (tasks.empty()) {
        throw std::runtime_error("input contains no tasks");
    }
    return tasks;
}

static Time hyperperiod(const std::vector<Task>& tasks) {
    Time h = 1;
    for (const Task& task : tasks) {
        const Time factor = task.period / std::gcd(h, task.period);
        if (h > (INF - 1) / factor) {
            throw std::runtime_error("hyperperiod exceeds supported 64-bit range");
        }
        h *= factor;
    }
    return h;
}

/*
The engine advances between scheduling events. Trace generation expands each
constant-execution interval into individual time-unit rows. Analysis therefore
does not have to visit every idle or uninterrupted execution time unit.
*/
class Engine {
public:
    Engine(const std::vector<Task>& tasks, Algorithm algorithm)
        : tasks_(tasks), algorithm_(algorithm), next_release_(tasks.size()) {
        for (std::size_t i = 0; i < tasks.size(); ++i) {
            // Zero-execution tasks never require processor service.
            next_release_[i] =
                tasks[i].execution == 0 ? INF : tasks[i].phase;
        }
    }

    Time now() const {
        return now_;
    }

    /*
    Completions at now_ have already been removed by advance().
    Release new jobs, then detect all deadlines at this instant.
    */
    std::vector<std::string> process_events() {
        for (std::size_t i = 0; i < tasks_.size(); ++i) {
            if (next_release_[i] == now_) {
                const Task& task = tasks_[i];
                jobs_.push_back(Job{
                    i, now_, checked_add(now_, task.deadline),
                    task.execution, false
                });
                next_release_[i] = checked_add(now_, task.period);
            }
        }

        std::vector<std::string> misses;
        for (Job& job : jobs_) {
            if (!job.reported && job.deadline <= now_) {
                job.reported = true;
                misses.push_back(tasks_[job.task].name);
            }
        }
        std::sort(misses.begin(), misses.end());
        return misses;
    }

    std::optional<std::size_t> choose() const {
        if (jobs_.empty()) {
            return std::nullopt;
        }

        std::size_t best = 0;
        for (std::size_t i = 1; i < jobs_.size(); ++i) {
            if (higher_priority(jobs_[i], jobs_[best])) {
                best = i;
            }
        }

        // EDF equal-deadline ties preserve the executing job.
        if (algorithm_ == Algorithm::EDF && running_) {
            for (std::size_t i = 0; i < jobs_.size(); ++i) {
                if (same_job(jobs_[i], *running_) &&
                    jobs_[i].deadline == jobs_[best].deadline) {
                    return i;
                }
            }
        }
        return best;
    }

    const std::string& selected_name(std::size_t selected) const {
        return tasks_[jobs_[selected].task].name;
    }

    Time next_event(Time limit,
                    const std::optional<std::size_t>& selected) const {
        Time end = limit;

        for (Time release : next_release_) {
            end = std::min(end, release);
        }
        for (const Job& job : jobs_) {
            if (!job.reported) {
                end = std::min(end, job.deadline);
            }
        }

        if (end <= now_) {
            throw std::logic_error("internal error: event did not advance time");
        }

        // Avoid computing an unnecessary, potentially overflowing completion
        // timestamp when the stopping limit is earlier.
        if (selected) {
            const Time remaining = jobs_[*selected].remaining;
            if (remaining < end - now_) {
                end = now_ + remaining;
            }
        }
        return end;
    }

    void advance(Time end, const std::optional<std::size_t>& selected) {
        const Time elapsed = end - now_;
        if (elapsed <= 0) {
            throw std::logic_error("internal error: nonpositive advance");
        }

        if (selected) {
            Job& job = jobs_[*selected];
            if (elapsed > job.remaining) {
                throw std::logic_error("internal error: execution overrun");
            }
            running_ = JobKey{job.task, job.release};
            job.remaining -= elapsed;

            if (job.remaining == 0) {
                jobs_.erase(jobs_.begin() +
                            static_cast<std::ptrdiff_t>(*selected));
                running_.reset();
            }
        } else {
            running_.reset();
        }
        now_ = end;
    }

    /*
    At equal hyperperiod boundaries after all initial phases, releases have
    the same pattern relative to now_. This serialization contains every
    remaining scheduler state component, including the incumbent EDF job.
    Absolute job identities are normalized by subtracting now_.
    */
    std::string normalized_state() const {
        std::ostringstream out;
        if (running_) {
            out << "R" << running_->task << ':'
                << running_->release - now_;
        } else {
            out << "I";
        }
        out << '|';

        for (Time release : next_release_) {
            if (release == INF) {
                out << "X;";
            } else {
                out << release - now_ << ';';
            }
        }
        out << '|';

        for (const Job& job : jobs_) {
            out << job.task << ',' << job.release - now_ << ','
                << job.deadline - now_ << ',' << job.remaining << ','
                << job.reported << ';';
        }
        return out.str();
    }

private:
    static bool same_job(const Job& job, const JobKey& key) {
        return job.task == key.task && job.release == key.release;
    }

    bool higher_priority(const Job& a, const Job& b) const {
        if (algorithm_ == Algorithm::RM) {
            const Time pa = tasks_[a.task].period;
            const Time pb = tasks_[b.task].period;
            if (pa != pb) {
                return pa < pb;
            }
            if (a.task != b.task) {
                return a.task < b.task;
            }
            return a.release < b.release;
        }

        if (a.deadline != b.deadline) {
            return a.deadline < b.deadline;
        }
        if (a.release != b.release) {
            return a.release < b.release;
        }
        return a.task < b.task;
    }

    const std::vector<Task>& tasks_;
    Algorithm algorithm_;
    Time now_ = 0;
    std::vector<Time> next_release_;
    std::vector<Job> jobs_;
    std::optional<JobKey> running_;
};

/*
Check necessary conditions exactly, without floating-point utilization
comparisons. H is divisible by every period, so the work released in a
steady-state hyperperiod is integral. GCC's 128-bit intermediate safely
holds each product of two supported 64-bit nonnegative values.
*/
static bool necessary_conditions(const std::vector<Task>& tasks, Time h) {
    Time total_work = 0;
    for (const Task& task : tasks) {
        if (task.execution > task.deadline) {
            return false;
        }
        const __int128 work =
            static_cast<__int128>(task.execution) * (h / task.period);
        if (work > static_cast<__int128>(h - total_work)) {
            return false;
        }
        total_work += static_cast<Time>(work);
    }
    return true;
}

static bool is_schedulable(const std::vector<Task>& tasks,
                           Algorithm algorithm, Time h) {
    if (!necessary_conditions(tasks, h)) {
        return false;
    }

    bool any_work = false;
    Time last_phase = 0;
    for (const Task& task : tasks) {
        if (task.execution > 0) {
            any_work = true;
            last_phase = std::max(last_phase, task.phase);
        }
    }
    if (!any_work) {
        return true;
    }

    // First hyperperiod boundary at or after every active task's first release.
    Time boundary = last_phase;
    const Time remainder = boundary % h;
    if (remainder != 0) {
        boundary = checked_add(boundary, h - remainder);
    }

    Engine engine(tasks, algorithm);
    std::set<std::string> seen;

    /*
    If a miss occurs, reject immediately. Otherwise, unfinished jobs are
    younger than their finite relative deadlines. With integral times this
    gives finitely many normalized states at hyperperiod boundaries.
    A repeated state, together with deterministic scheduling and periodic
    future releases, proves that the future repeats without any misses.
    This also handles offsets and deadlines longer than periods.
    */
    for (;;) {
        if (!engine.process_events().empty()) {
            return false;
        }

        if (engine.now() == boundary) {
            if (!seen.insert(engine.normalized_state()).second) {
                return true;
            }
            boundary = checked_add(boundary, h);
        }

        const auto selected = engine.choose();
        const Time end = engine.next_event(boundary, selected);
        engine.advance(end, selected);
    }
}

static void write_trace(std::ostream& out, const std::vector<Task>& tasks,
                        Algorithm algorithm, Time h) {
    Engine engine(tasks, algorithm);

    while (engine.now() < h) {
        const auto misses = engine.process_events();
        const auto selected = engine.choose();
        const Time begin = engine.now();
        const Time end = engine.next_event(h, selected);

        const std::string name =
            selected ? engine.selected_name(*selected) : "";

        for (Time t = begin; t < end; ++t) {
            // Retain an empty task-name column on idle rows.
            out << t << ' ' << name;
            if (t == begin) {
                for (const std::string& missed : misses) {
                    out << " DEADLINE_MISS(" << missed << ')';
                }
            }
            out << '\n';
        }

        engine.advance(end, selected);
    }
}

struct Options {
    std::string input;
    std::string output;
    Algorithm algorithm = Algorithm::RM;
};

static void usage(std::ostream& out) {
    out << "Usage: ./sched -i INPUT -e {rm|edf} -o OUTPUT\n";
}

static Options parse_options(int argc, char** argv) {
    Options options;
    bool have_input = false;
    bool have_output = false;
    bool have_algorithm = false;

    for (int i = 1; i < argc; ++i) {
        const std::string flag = argv[i];
        if (flag != "-i" && flag != "-o" && flag != "-e") {
            throw std::runtime_error("unknown argument: " + flag);
        }
        if (i + 1 >= argc) {
            throw std::runtime_error("missing value for " + flag);
        }
        const std::string value = argv[++i];

        if (flag == "-i") {
            if (have_input) {
                throw std::runtime_error("duplicate -i option");
            }
            options.input = value;
            have_input = true;
        } else if (flag == "-o") {
            if (have_output) {
                throw std::runtime_error("duplicate -o option");
            }
            options.output = value;
            have_output = true;
        } else {
            if (have_algorithm) {
                throw std::runtime_error("duplicate -e option");
            }
            if (value == "rm") {
                options.algorithm = Algorithm::RM;
            } else if (value == "edf") {
                options.algorithm = Algorithm::EDF;
            } else {
                throw std::runtime_error("algorithm must be rm or edf");
            }
            have_algorithm = true;
        }
    }

    if (!have_input || !have_output || !have_algorithm) {
        throw std::runtime_error("-i, -e, and -o are all required");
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

        const Options options = parse_options(argc, argv);
        const auto tasks = read_tasks(options.input);
        const Time h = hyperperiod(tasks);

        long double utilization = 0;
        for (const Task& task : tasks) {
            utilization += static_cast<long double>(task.execution) /
                           static_cast<long double>(task.period);
        }

        const bool schedulable =
            is_schedulable(tasks, options.algorithm, h);

        std::ofstream out(options.output, std::ios::trunc);
        if (!out) {
            throw std::runtime_error(
                "cannot open output file: " + options.output);
        }

        out << (options.algorithm == Algorithm::RM ? "RM" : "EDF") << '\n';
        out << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << '\n';
        out << std::fixed << std::setprecision(3);
        out << "U = " << utilization << '\n';

        if (options.algorithm == Algorithm::RM) {
            const long double n = static_cast<long double>(tasks.size());
            // expm1 avoids cancellation for large task sets.
            const long double bound = n * std::expm1(std::log(2.0L) / n);
            out << "UB = " << bound << '\n';
        } else {
            out << "UB = 1.0\n";
        }

        out << "HYPERPERIOD = " << h << "\n\n";
        write_trace(out, tasks, options.algorithm, h);
        out.close();
        if (!out) {
            throw std::runtime_error(
                "error writing output file: " + options.output);
        }
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "sched: " << error.what() << '\n';
        usage(std::cerr);
        return 1;
    }
}
```

tests.py
```python
#!/usr/bin/env python3
"""Self-contained regression tests; run with `make test`."""

import pathlib
import subprocess
import tempfile

EXECUTABLE = pathlib.Path(__file__).resolve().parent / "sched"


def simulate(text, algorithm):
    with tempfile.TemporaryDirectory() as directory:
        directory = pathlib.Path(directory)
        source = directory / "input.txt"
        output = directory / "output.txt"
        source.write_text(text, encoding="utf-8")

        # Deliberately use an order different from the example invocation.
        subprocess.run(
            [
                str(EXECUTABLE),
                "-o", str(output),
                "-e", algorithm,
                "-i", str(source),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        lines = output.read_text(encoding="utf-8").splitlines()

    assert lines[0] == algorithm.upper()
    assert lines[5] == ""
    horizon = int(lines[4].split("=", 1)[1])
    rows = lines[6:]
    assert len(rows) == horizon

    names = []
    reports = []
    for time, row in enumerate(rows):
        fields = row.split()
        assert int(fields[0]) == time
        rest = fields[1:]
        if rest and not rest[0].startswith("DEADLINE_MISS("):
            names.append(rest.pop(0))
        else:
            names.append("")
        reports.append(rest)

    return lines[:5], names, reports


def test_public_example():
    text = """\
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
        header, names, reports = simulate(text, algorithm)
        assert header == [
            algorithm.upper(),
            "SCHEDULABLE",
            "U = 0.833",
            "UB = 0.780" if algorithm == "rm" else "UB = 1.0",
            "HYPERPERIOD = 24",
        ]
        assert names == expected[algorithm]
        assert not any(reports)


def test_public_miss():
    text = """\
T1, 0, 4, 1, 4
T2, 0, 5, 2, 5
T3, 0, 7, 2, 7
"""
    header, names, reports = simulate(text, "rm")
    assert header[1] == "NOT SCHEDULABLE"
    assert header[2] == "U = 0.936"
    assert names[:8] == ["T1", "T2", "T2", "T3", "T1", "T2", "T2", "T3"]
    assert not any(reports[:7])
    assert reports[7] == ["DEADLINE_MISS(T3)"]

    header, _, reports = simulate(text, "edf")
    assert header[1] == "SCHEDULABLE"
    assert not any(reports)


def test_deadline_semantics():
    for algorithm in ("rm", "edf"):
        # Completion exactly at a deadline is on time.
        header, names, reports = simulate("A,0,4,2,2\n", algorithm)
        assert header[1] == "SCHEDULABLE"
        assert names == ["A", "A", "", ""]
        assert not any(reports)

        # The miss is reported at t=1, not on the preceding execution row.
        header, names, reports = simulate("A,0,4,2,1\n", algorithm)
        assert header[1] == "NOT SCHEDULABLE"
        assert names == ["A", "A", "", ""]
        assert reports == [[], ["DEADLINE_MISS(A)"], [], []]

        # Misses at the excluded endpoint affect status, but add no row.
        header, names, reports = simulate("A,0,2,3,2\n", algorithm)
        assert header[1] == "NOT SCHEDULABLE"
        assert len(names) == 2
        assert not any(reports)


def test_sorted_simultaneous_misses():
    text = """\
Z,0,5,2,1
A,0,5,2,1
"""
    for algorithm in ("rm", "edf"):
        header, _, reports = simulate(text, algorithm)
        assert header[1] == "NOT SCHEDULABLE"
        assert reports[1] == ["DEADLINE_MISS(A)", "DEADLINE_MISS(Z)"]


def test_phases_and_long_deadlines():
    for algorithm in ("rm", "edf"):
        header, names, reports = simulate("A,10,4,1,1\n", algorithm)
        assert header[1] == "SCHEDULABLE"
        assert names == [""] * 4
        assert not any(reports)

        # Overlapping job windows: a relative deadline exceeds the period.
        header, _, reports = simulate("A,1,3,3,7\n", algorithm)
        assert header[1] == "SCHEDULABLE"
        assert not any(reports)

        # The first displayed hyperperiod succeeds, but a later release
        # makes the system infeasible. This requires checking beyond H.
        text = "A,0,4,2,2\nB,8,4,1,1\n"
        header, _, reports = simulate(text, algorithm)
        assert header[1] == "NOT SCHEDULABLE"
        assert not any(reports)


def test_zero_execution():
    for algorithm in ("rm", "edf"):
        header, names, reports = simulate("A,0,3,0,0\n", algorithm)
        assert header[1] == "SCHEDULABLE"
        assert names == ["", "", ""]
        assert not any(reports)


def test_invalid_input():
    with tempfile.TemporaryDirectory() as directory:
        directory = pathlib.Path(directory)
        source = directory / "bad.txt"
        output = directory / "output.txt"
        for text in (
            "",
            "A,0,0,1,1\n",
            "A,0,3,-1,3\n",
            "A,0,3,1\n",
            "A,0,3,1,3\nA,0,4,1,4\n",
        ):
            source.write_text(text, encoding="utf-8")
            result = subprocess.run(
                [
                    str(EXECUTABLE),
                    "-i", str(source),
                    "-e", "rm",
                    "-o", str(output),
                ],
                capture_output=True,
                text=True,
            )
            assert result.returncode != 0
            assert result.stderr


if __name__ == "__main__":
    test_public_example()
    test_public_miss()
    test_deadline_semantics()
    test_sorted_simultaneous_misses()
    test_phases_and_long_deadlines()
    test_zero_execution()
    test_invalid_input()
    print("All tests passed.")
```
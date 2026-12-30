The implementation uses exact simulation with periodic-state detection for schedulability, rather than treating the RM utilization bound as a necessary condition. Ambiguous policies—tie-breaking, overdue jobs, and misses at the hyperperiod boundary—are documented in comments.

Build with `make`, then run:
```sh
./sched -i taskset.1.txt -e rm -o output.txt
```

Makefile
```makefile
CXX := g++
CXXFLAGS := -std=c++17 -O2 -Wall -Wextra

.PHONY: all clean

all: sched

sched: main.cpp
	$(CXX) $(CXXFLAGS) main.cpp -o sched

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
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_set>
#include <vector>

// Assumptions and policies:
// - Input parameters are integral time units. Phase and execution time are
//   nonnegative; period and relative deadline are positive.
// - Input parameters and the hyperperiod must fit signed 64-bit integers.
//   Internal absolute times use checked 128-bit arithmetic.
// - Simulation starts at time 0, with no jobs released before their phase.
// - Execution is preemptive, on one CPU, with no scheduling overhead.
// - A job released at r has absolute deadline r + relative_deadline.
// - [t, t+1) is the execution interval printed on row t. Completion at a
//   deadline is on time; unfinished work at that instant is a deadline miss.
// - Equal scheduling priorities retain the currently running job. Otherwise,
//   ties use input task order, then oldest release of that task. In particular,
//   EDF does NOT preempt merely because an equal-deadline job arrives.
// - Missed jobs remain eligible and execute until complete; each missed job
//   is reported exactly once. Multiple pending jobs per task are supported.
// - SCHEDULABLE means all future jobs meet their deadlines, not merely those
//   observed in the printed hyperperiod.
// - The execution trace covers [0,H). If a miss occurs exactly at H, an extra
//   row "H <blank task> DEADLINE_MISS(...)" records that boundary event,
//   without simulating CPU execution beyond the hyperperiod.
// - Blank input lines are ignored. Task names must be unique, nonempty,
//   whitespace-free tokens.

using Time = __int128_t;
using Int = std::int64_t;

static constexpr Time MAX_TIME =
    ((static_cast<Time>(1) << 126) - 1) * 2 + 1;

static Time addTime(Time a, Time b) {
    if (a < 0 || b < 0 || a > MAX_TIME - b) {
        throw std::runtime_error("internal time range exceeded");
    }
    return a + b;
}

static std::string timeString(Time value) {
    if (value == 0) return "0";
    std::string result;
    while (value > 0) {
        result.push_back(static_cast<char>('0' + value % 10));
        value /= 10;
    }
    std::reverse(result.begin(), result.end());
    return result;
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

static Int parseInteger(const std::string& text, std::size_t line) {
    try {
        std::size_t consumed = 0;
        long long value = std::stoll(text, &consumed, 10);
        if (consumed != text.size()) {
            throw std::invalid_argument("trailing characters");
        }
        if (value < std::numeric_limits<Int>::min() ||
            value > std::numeric_limits<Int>::max()) {
            throw std::out_of_range("integer");
        }
        return static_cast<Int>(value);
    } catch (const std::exception&) {
        throw std::runtime_error(
            "line " + std::to_string(line) +
            ": invalid signed 64-bit integer '" + text + "'");
    }
}

struct Task {
    std::string name;
    Int phase;
    Int period;
    Int execution;
    Int deadline;
};

static std::vector<Task> readTasks(const std::string& path) {
    std::ifstream input(path);
    if (!input) {
        throw std::runtime_error("cannot open input file: " + path);
    }

    std::vector<Task> tasks;
    std::set<std::string> names;
    std::string line;
    std::size_t lineNumber = 0;

    while (std::getline(input, line)) {
        ++lineNumber;
        line = trim(line);
        if (line.empty()) continue;

        std::vector<std::string> fields;
        std::size_t start = 0;
        while (true) {
            std::size_t comma = line.find(',', start);
            if (comma == std::string::npos) {
                fields.push_back(trim(line.substr(start)));
                break;
            }
            fields.push_back(trim(line.substr(start, comma - start)));
            start = comma + 1;
        }

        auto fail = [&](const std::string& message) {
            throw std::runtime_error(
                "line " + std::to_string(lineNumber) + ": " + message);
        };

        if (fields.size() != 5) {
            fail("expected name, phase, period, execution time, deadline");
        }
        if (fields[0].empty()) fail("empty task name");
        for (unsigned char ch : fields[0]) {
            if (std::isspace(ch) || std::iscntrl(ch)) {
                fail("task names cannot contain whitespace/control characters");
            }
        }
        if (!names.insert(fields[0]).second) {
            fail("duplicate task name '" + fields[0] + "'");
        }

        Task task{
            fields[0],
            parseInteger(fields[1], lineNumber),
            parseInteger(fields[2], lineNumber),
            parseInteger(fields[3], lineNumber),
            parseInteger(fields[4], lineNumber)
        };

        if (task.phase < 0 || task.execution < 0) {
            fail("phase and execution time must be nonnegative");
        }
        if (task.period <= 0 || task.deadline <= 0) {
            fail("period and deadline must be positive");
        }

        tasks.push_back(task);
    }

    if (input.bad()) {
        throw std::runtime_error("error reading input file: " + path);
    }
    if (tasks.empty()) {
        throw std::runtime_error("input contains no tasks");
    }
    return tasks;
}

static Int hyperperiod(const std::vector<Task>& tasks) {
    Int result = 1;
    for (const Task& task : tasks) {
        Int divisor = std::gcd(result, task.period);
        Time next = static_cast<Time>(result / divisor) * task.period;
        if (next > std::numeric_limits<Int>::max()) {
            throw std::runtime_error(
                "hyperperiod exceeds supported signed 64-bit range");
        }
        result = static_cast<Int>(next);
    }
    return result;
}

enum class Algorithm { RM, EDF };

struct Job {
    std::size_t task;
    Time release;
    Time deadline;
    Time remaining;
    bool missReported = false;
};

class Simulator {
public:
    Simulator(const std::vector<Task>& tasks, Algorithm algorithm)
        : tasks_(tasks), algorithm_(algorithm) {
        for (const Task& task : tasks_) {
            nextRelease_.push_back(task.phase);
        }
    }

    Simulator(const Simulator&) = delete;
    Simulator& operator=(const Simulator&) = delete;

    Time now() const {
        return now_;
    }

    // Process all instantaneous events at now_, then select execution.
    // Completion from the preceding interval was handled by advanceTo().
    std::vector<std::string> prepare() {
        std::vector<std::string> misses;

        for (Job& job : jobs_) {
            if (!job.missReported && job.deadline <= now_) {
                job.missReported = true;
                misses.push_back(tasks_[job.task].name);
            }
        }
        // Lexicographic task-name order, preserving repeated names if
        // distinct jobs of a task were to miss at the same instant.
        std::sort(misses.begin(), misses.end());

        for (std::size_t i = 0; i < tasks_.size(); ++i) {
            if (nextRelease_[i] < now_) {
                throw std::logic_error("a release event was skipped");
            }
            if (nextRelease_[i] == now_) {
                const Task& task = tasks_[i];
                if (task.execution > 0) {
                    jobs_.push_back(Job{
                        i, now_, addTime(now_, task.deadline),
                        task.execution, false
                    });
                }
                // A zero-execution job completes immediately at release.
                nextRelease_[i] = addTime(now_, task.period);
            }
        }

        Job* best = nullptr;
        for (Job& job : jobs_) {
            if (best == nullptr || deterministicLess(job, *best)) {
                best = &job;
            }
        }

        // Preserve the executing job when its scheduling priority ties
        // the best ready priority. This reproduces the supplied EDF trace.
        if (running_ != nullptr && best != nullptr &&
            priority(*running_) == priority(*best)) {
            best = running_;
        }
        running_ = best;

        return misses;
    }

    std::string runningName() const {
        return running_ == nullptr ? "" : tasks_[running_->task].name;
    }

    // Earliest event strictly after now_, capped at limit.
    Time nextEvent(Time limit) const {
        if (limit <= now_) {
            throw std::logic_error("event limit must be in the future");
        }

        Time next = limit;
        for (Time release : nextRelease_) {
            if (release <= now_) {
                throw std::logic_error("unprocessed release event");
            }
            next = std::min(next, release);
        }
        for (const Job& job : jobs_) {
            if (!job.missReported && job.deadline > now_) {
                next = std::min(next, job.deadline);
            }
        }
        if (running_ != nullptr) {
            next = std::min(next, addTime(now_, running_->remaining));
        }
        return next;
    }

    void advanceTo(Time target) {
        if (target <= now_) {
            throw std::logic_error("simulation must advance");
        }

        Time elapsed = target - now_;
        if (running_ != nullptr) {
            if (elapsed > running_->remaining) {
                throw std::logic_error("completion event was skipped");
            }
            running_->remaining -= elapsed;
            if (running_->remaining == 0) {
                Job* completed = running_;
                running_ = nullptr;
                for (auto it = jobs_.begin(); it != jobs_.end(); ++it) {
                    if (&*it == completed) {
                        jobs_.erase(it);
                        break;
                    }
                }
            }
        }
        now_ = target;
    }

    // Called only during miss-free analysis at equally phased H boundaries.
    // Future release offsets are identical at these boundaries. A job's
    // relative deadline follows from its task and age, so need not be stored.
    // The list order and running marker retain all tie-breaking state.
    std::string normalizedState() const {
        std::string state;
        for (const Job& job : jobs_) {
            state += std::to_string(job.task);
            state += ':';
            state += timeString(now_ - job.release);
            state += ':';
            state += timeString(job.remaining);
            state += (&job == running_) ? ":R;" : ":-;";
        }
        return state;
    }

private:
    Time priority(const Job& job) const {
        if (algorithm_ == Algorithm::RM) {
            return tasks_[job.task].period;
        }
        return job.deadline;
    }

    bool deterministicLess(const Job& a, const Job& b) const {
        Time pa = priority(a);
        Time pb = priority(b);
        if (pa != pb) return pa < pb;
        if (a.task != b.task) return a.task < b.task;
        return a.release < b.release;
    }

    const std::vector<Task>& tasks_;
    Algorithm algorithm_;
    Time now_ = 0;
    std::vector<Time> nextRelease_;
    std::list<Job> jobs_;
    Job* running_ = nullptr;
};

static bool isSchedulable(const std::vector<Task>& tasks,
                          Algorithm algorithm, Int h) {
    Simulator simulator(tasks, algorithm);

    Time anchor = 0;
    for (const Task& task : tasks) {
        anchor = std::max(anchor, static_cast<Time>(task.phase));
    }

    Time boundary = anchor;
    std::unordered_set<std::string> seen;

    // The RM utilization bound is sufficient, not necessary, for the usual
    // implicit-deadline model. It is therefore reported, but NOT used to
    // reject task sets. U <= 1 alone is also insufficient for general EDF
    // inputs with arbitrary relative deadlines.
    //
    // Exact test:
    // 1. Stop at the first deadline miss.
    // 2. After every task has started, compare states H time units apart.
    //    A repeated state implies identical future scheduling forever.
    //
    // If there is no miss, each pending job is younger than its finite
    // relative deadline. Thus only finitely many normalized integer states
    // are possible, and a state eventually repeats. This handles offsets
    // and deadlines greater than periods as well as constrained deadlines.
    // Like other exact simulation tests, the worst-case cost can be large.
    while (true) {
        if (!simulator.prepare().empty()) {
            return false;
        }

        if (simulator.now() == boundary) {
            if (!seen.insert(simulator.normalizedState()).second) {
                return true;
            }
            boundary = addTime(boundary, h);
        }

        simulator.advanceTo(simulator.nextEvent(boundary));
    }
}

static void writeRow(std::ostream& out, Time time,
                     const std::string& task,
                     const std::vector<std::string>& misses) {
    out << timeString(time) << ' ' << task;
    for (const std::string& name : misses) {
        out << " DEADLINE_MISS(" << name << ')';
    }
    out << '\n';
}

static void writeTrace(std::ostream& out, const std::vector<Task>& tasks,
                       Algorithm algorithm, Int h) {
    Simulator simulator(tasks, algorithm);
    const std::vector<std::string> noMisses;

    while (simulator.now() < h) {
        auto misses = simulator.prepare();
        std::string running = simulator.runningName();
        Time start = simulator.now();
        Time end = simulator.nextEvent(h);

        // Scheduling does not change inside this event interval, but the
        // required output still contains one line per integer time unit.
        for (Time time = start; time < end; ++time) {
            writeRow(out, time, running,
                     time == start ? misses : noMisses);
        }

        simulator.advanceTo(end);
    }

    // Completion at H has already occurred. Report any unfinished jobs
    // whose deadline is H, without claiming CPU execution on [H,H+1).
    auto boundaryMisses = simulator.prepare();
    if (!boundaryMisses.empty()) {
        writeRow(out, h, "", boundaryMisses);
    }
}

struct Options {
    std::string input;
    std::string output;
    Algorithm algorithm;
};

static Options parseArguments(int argc, char** argv) {
    std::string input, output, algorithm;
    std::set<std::string> seen;

    for (int i = 1; i < argc; ++i) {
        std::string flag = argv[i];
        if (flag != "-i" && flag != "-o" && flag != "-e") {
            throw std::runtime_error("unknown argument: " + flag);
        }
        if (!seen.insert(flag).second) {
            throw std::runtime_error("duplicate flag: " + flag);
        }
        if (i + 1 >= argc) {
            throw std::runtime_error("missing value for " + flag);
        }

        std::string value = argv[++i];
        if (value.empty()) {
            throw std::runtime_error("empty value for " + flag);
        }

        if (flag == "-i") input = value;
        else if (flag == "-o") output = value;
        else algorithm = value;
    }

    if (input.empty() || output.empty() || algorithm.empty()) {
        throw std::runtime_error("required flags: -i, -e, -o");
    }
    if (algorithm != "rm" && algorithm != "edf") {
        throw std::runtime_error("-e must be rm or edf");
    }

    return Options{
        input, output,
        algorithm == "rm" ? Algorithm::RM : Algorithm::EDF
    };
}

int main(int argc, char** argv) {
    try {
        Options options = parseArguments(argc, argv);
        std::vector<Task> tasks = readTasks(options.input);
        Int h = hyperperiod(tasks);

        long double utilization = 0.0L;
        for (const Task& task : tasks) {
            utilization += static_cast<long double>(task.execution) /
                           static_cast<long double>(task.period);
        }

        bool schedulable = isSchedulable(tasks, options.algorithm, h);

        // Read and analyze before opening output, so an output path equal
        // to the input path does not truncate input before it is consumed.
        std::ofstream output(options.output);
        if (!output) {
            throw std::runtime_error(
                "cannot open output file: " + options.output);
        }
        output.exceptions(std::ios::badbit | std::ios::failbit);
        output.imbue(std::locale::classic());

        output << (options.algorithm == Algorithm::RM ? "RM\n" : "EDF\n");
        output << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n");
        output << std::fixed << std::setprecision(3);
        output << "U = " << utilization << '\n';

        if (options.algorithm == Algorithm::RM) {
            long double n = static_cast<long double>(tasks.size());
            // expm1 avoids cancellation for large task counts.
            long double bound = n * std::expm1(std::log(2.0L) / n);
            output << "UB = " << bound << '\n';
        } else {
            output << "UB = 1.0\n";
        }

        output << "HYPERPERIOD = " << h << "\n\n";
        writeTrace(output, tasks, options.algorithm, h);
        output.close();
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "sched: " << error.what() << '\n'
                  << "Usage: ./sched -i INPUT -e rm|edf -o OUTPUT\n";
        return 1;
    }
}
```
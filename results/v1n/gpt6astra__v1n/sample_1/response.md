The implementation below uses exact simulation-based schedulability checking rather than treating RM’s utilization bound as a necessary condition. Assumptions about ties, overdue jobs, and hyperperiod-boundary misses are documented in the source.

Build with `make`, then run:
```sh
./sched -i taskset.1.txt -e rm -o output.txt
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
#include <charconv>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <numeric>
#include <set>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/*
 * Assumptions where the specification leaves behavior unspecified:
 *
 * - Times are nonnegative integers. Periods are positive. Deadlines are
 *   relative to each job's release; phases are absolute first-release times.
 * - The scheduler is preemptive, work-conserving, and has no overhead.
 * - RM ties use input-file order, giving each task a fixed priority.
 * - EDF ties retain the currently executing unfinished job. Otherwise,
 *   input-file order wins. This reproduces the supplied EDF example.
 * - Multiple jobs of one task are allowed; older equal-priority jobs run first.
 * - Missed jobs are retained and eventually executed, not discarded.
 * - Completion at time d meets a deadline of d. A miss at time d is reported
 *   before execution of [d, d+1), once per job.
 * - Zero-execution jobs complete immediately, including with deadline zero.
 * - Names are unique, case-sensitive strings; surrounding whitespace is ignored.
 *   Blank lines and lines beginning with '#' are ignored.
 *
 * The execution trace covers [0, H). If unfinished jobs released before H
 * miss at exactly H, an additional boundary-only row "H  DEADLINE_MISS(...)"
 * is written. It represents no CPU execution, but avoids hiding a miss or
 * incorrectly reporting it at H-1. No jobs are released at this final boundary.
 *
 * SCHEDULABLE means all releases, not merely the displayed first hyperperiod,
 * meet their deadlines. For arbitrary phases/deadlines, the checker continues
 * until a miss or a repeated normalized scheduler state proves the result.
 *
 * Numeric input and the hyperperiod must fit signed 64-bit integers. Internal
 * absolute times use GCC's 128-bit integer type to accommodate sums and
 * subsequent hyperperiods without ordinary 64-bit overflow.
 */

using Int = std::int64_t;
using Time = __int128;

struct Task {
    std::string name;
    Int phase;
    Int period;
    Int execution;
    Int deadline;
};

struct Options {
    std::string input;
    std::string output;
    std::string algorithm;
    bool help = false;
};

static std::string trim(const std::string& text) {
    std::size_t first = 0;
    while (first < text.size() &&
           std::isspace(static_cast<unsigned char>(text[first]))) {
        ++first;
    }

    std::size_t last = text.size();
    while (last > first &&
           std::isspace(static_cast<unsigned char>(text[last - 1]))) {
        --last;
    }
    return text.substr(first, last - first);
}

static Options parse_options(int argc, char** argv) {
    Options options;
    std::set<std::string> seen;

    for (int i = 1; i < argc; ++i) {
        const std::string flag = argv[i];

        if (flag == "-h" || flag == "--help") {
            options.help = true;
            continue;
        }
        if (flag != "-i" && flag != "-e" && flag != "-o") {
            throw std::runtime_error("unknown option: " + flag);
        }
        if (!seen.insert(flag).second) {
            throw std::runtime_error("duplicate option: " + flag);
        }
        if (++i >= argc) {
            throw std::runtime_error("missing value for " + flag);
        }

        if (flag == "-i") {
            options.input = argv[i];
        } else if (flag == "-o") {
            options.output = argv[i];
        } else {
            options.algorithm = argv[i];
        }
    }

    if (options.help) {
        return options;
    }

    if (options.input.empty() || options.output.empty() ||
        options.algorithm.empty()) {
        throw std::runtime_error("required options: -i INPUT -e rm|edf -o OUTPUT");
    }
    if (options.algorithm != "rm" && options.algorithm != "edf") {
        throw std::runtime_error("-e must be rm or edf");
    }
    return options;
}

static Int parse_integer(const std::string& text, std::size_t line_number) {
    Int result = 0;
    const char* begin = text.data();
    const char* end = begin + text.size();
    const auto parsed = std::from_chars(begin, end, result);

    if (text.empty() || parsed.ec != std::errc() ||
        parsed.ptr != end || result < 0) {
        throw std::runtime_error(
            "line " + std::to_string(line_number) +
            ": expected a nonnegative signed-64-bit integer, got '" +
            text + "'");
    }
    return result;
}

static std::vector<Task> read_tasks(const std::string& path) {
    std::ifstream input(path);
    if (!input) {
        throw std::runtime_error("cannot open input file: " + path);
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

        const std::string prefix =
            "line " + std::to_string(line_number) + ": ";

        if (fields.size() != 5) {
            throw std::runtime_error(prefix +
                                     "expected five comma-separated fields");
        }
        if (fields[0].empty()) {
            throw std::runtime_error(prefix + "empty task name");
        }
        if (!names.insert(fields[0]).second) {
            throw std::runtime_error(prefix +
                                     "duplicate task name: " + fields[0]);
        }

        Task task{
            fields[0],
            parse_integer(fields[1], line_number),
            parse_integer(fields[2], line_number),
            parse_integer(fields[3], line_number),
            parse_integer(fields[4], line_number)
        };

        if (task.period == 0) {
            throw std::runtime_error(prefix + "period must be positive");
        }
        tasks.push_back(std::move(task));
    }

    if (input.bad()) {
        throw std::runtime_error("error reading input file: " + path);
    }
    if (tasks.empty()) {
        throw std::runtime_error("input must contain at least one task");
    }
    return tasks;
}

static Int hyperperiod(const std::vector<Task>& tasks) {
    Int result = 1;

    for (const Task& task : tasks) {
        const Int divisor = std::gcd(result, task.period);
        const Time next =
            static_cast<Time>(result / divisor) * task.period;

        if (next > std::numeric_limits<Int>::max()) {
            throw std::runtime_error(
                "hyperperiod exceeds the signed-64-bit supported range");
        }
        result = static_cast<Int>(next);
    }
    return result;
}

struct Job {
    std::size_t task;
    Time release;
    Time deadline;
    Time remaining;
    bool miss_reported = false;
};

class Simulator {
public:
    Simulator(const std::vector<Task>& tasks, bool edf)
        : tasks_(tasks), edf_(edf) {
        next_release_.reserve(tasks.size());
        for (const Task& task : tasks) {
            next_release_.push_back(task.phase);
        }
    }

    Time time() const {
        return now_;
    }

    const std::string* running_name() const {
        if (!current_) {
            return nullptr;
        }
        return &tasks_[current_->task].name;
    }

    /*
     * Process this instant in order:
     *   completion, releases, deadline checks, dispatch.
     * This ensures a job completing at its deadline does not miss it.
     */
    std::vector<std::string> prepare(bool release_jobs = true) {
        if (current_ && current_->remaining == 0) {
            current_.reset();
        }

        active_.erase(
            std::remove_if(
                active_.begin(), active_.end(),
                [](const std::shared_ptr<Job>& job) {
                    return job->remaining == 0;
                }),
            active_.end());

        if (release_jobs) {
            for (std::size_t i = 0; i < tasks_.size(); ++i) {
                const Task& task = tasks_[i];

                // Zero-execution tasks need no release events or ready jobs.
                if (task.execution == 0) {
                    continue;
                }

                if (next_release_[i] == now_) {
                    active_.push_back(std::make_shared<Job>(Job{
                        i,
                        now_,
                        now_ + task.deadline,
                        task.execution,
                        false
                    }));
                    next_release_[i] += task.period;
                } else if (next_release_[i] < now_) {
                    throw std::logic_error("simulation skipped a release");
                }
            }
        }

        std::vector<std::string> misses;
        for (const auto& job : active_) {
            if (!job->miss_reported && job->deadline <= now_) {
                job->miss_reported = true;
                misses.push_back(tasks_[job->task].name);
            }
        }

        // Sort names lexicographically; retain duplicates for distinct jobs.
        std::sort(misses.begin(), misses.end());

        std::shared_ptr<Job> best;
        for (const auto& job : active_) {
            if (!best || preferred(*job, *best)) {
                best = job;
            }
        }

        // EDF avoids preemption solely because of an equal deadline.
        if (edf_ && current_ && best &&
            current_->deadline == best->deadline) {
            best = current_;
        }
        current_ = best;

        return misses;
    }

    void advance(Time duration) {
        if (duration <= 0) {
            throw std::logic_error("nonpositive simulation advance");
        }
        if (current_) {
            if (duration > current_->remaining) {
                throw std::logic_error("simulation skipped a completion");
            }
            current_->remaining -= duration;
        }
        now_ += duration;
    }

    // Called after prepare(). Nothing affecting dispatch occurs before this.
    Time next_event() const {
        const Time infinity = static_cast<Time>(1) << 120;
        Time next = infinity;

        for (std::size_t i = 0; i < tasks_.size(); ++i) {
            if (tasks_[i].execution != 0) {
                next = std::min(next, next_release_[i]);
            }
        }

        if (current_) {
            next = std::min(next, now_ + current_->remaining);
        }

        for (const auto& job : active_) {
            if (!job->miss_reported) {
                next = std::min(next, job->deadline);
            }
        }

        if (next <= now_) {
            throw std::logic_error("unprocessed event at current time");
        }
        return next;
    }

    /*
     * At hyperperiod boundaries after all phases, future releases have the
     * same relative timing. A state therefore needs only pending jobs'
     * task/deadline/remaining-work tuples and the selected EDF tie incumbent.
     * A job's release is recoverable from its deadline and task parameters.
     */
    std::vector<Time> normalized_state() const {
        std::vector<std::shared_ptr<Job>> ordered = active_;
        std::sort(
            ordered.begin(), ordered.end(),
            [](const std::shared_ptr<Job>& a,
               const std::shared_ptr<Job>& b) {
                if (a->task != b->task) {
                    return a->task < b->task;
                }
                return a->release < b->release;
            });

        std::vector<Time> state;
        state.reserve(2 + 3 * ordered.size());

        state.push_back(current_ ? static_cast<Time>(current_->task) : -1);
        state.push_back(current_ ? current_->deadline - now_ : 0);

        for (const auto& job : ordered) {
            state.push_back(static_cast<Time>(job->task));
            state.push_back(job->deadline - now_);
            state.push_back(job->remaining);
        }
        return state;
    }

private:
    bool preferred(const Job& a, const Job& b) const {
        if (edf_) {
            if (a.deadline != b.deadline) {
                return a.deadline < b.deadline;
            }
        } else {
            if (tasks_[a.task].period != tasks_[b.task].period) {
                return tasks_[a.task].period < tasks_[b.task].period;
            }
        }

        if (a.task != b.task) {
            return a.task < b.task;
        }
        return a.release < b.release;
    }

    const std::vector<Task>& tasks_;
    bool edf_;
    Time now_ = 0;
    std::vector<Time> next_release_;
    std::vector<std::shared_ptr<Job>> active_;
    std::shared_ptr<Job> current_;
};

static bool is_schedulable(const std::vector<Task>& tasks,
                           bool edf, Int h) {
    /*
     * Exact utilization comparison:
     * sum(C_i / P_i) <= 1 iff sum(C_i * (H / P_i)) <= H.
     * Accumulation stops as soon as it exceeds H, avoiding large sums.
     */
    Time demand = 0;
    bool any_work = false;
    bool implicit_deadlines = true;
    Time max_phase = 0;

    for (const Task& task : tasks) {
        if (task.execution > task.deadline) {
            return false;
        }

        demand += static_cast<Time>(task.execution) * (h / task.period);
        if (demand > h) {
            return false;
        }

        any_work = any_work || task.execution != 0;
        implicit_deadlines =
            implicit_deadlines && task.deadline == task.period;
        max_phase = std::max(max_phase, static_cast<Time>(task.phase));
    }

    if (!any_work) {
        return true;
    }

    // Exact EDF theorem for implicit deadlines, including phased releases.
    if (edf && implicit_deadlines) {
        return true;
    }

    /*
     * With no misses, each pending job's age is bounded by its relative
     * deadline. At H-aligned boundaries, the normalized state space is finite.
     * Since dispatch and releases are deterministic, repeating a state proves
     * that all subsequent execution repeats safely.
     *
     * Event-driven advancement avoids iterating through every idle time unit
     * during this potentially longer-than-one-hyperperiod analysis.
     */
    const Time H = h;
    const Time first_boundary = ((max_phase + H - 1) / H) * H;

    Simulator simulator(tasks, edf);
    std::set<std::vector<Time>> visited;

    for (;;) {
        if (!simulator.prepare().empty()) {
            return false;
        }

        const Time now = simulator.time();
        if (now >= first_boundary && now % H == 0) {
            auto state = simulator.normalized_state();
            if (!visited.insert(std::move(state)).second) {
                return true;
            }
        }

        const Time boundary =
            now < first_boundary ? first_boundary : (now / H + 1) * H;
        const Time next = std::min(simulator.next_event(), boundary);
        simulator.advance(next - now);
    }
}

static void write_trace_row(std::ostream& output, Int time,
                            const std::string* running,
                            const std::vector<std::string>& misses) {
    output << time << ' ';
    if (running) {
        output << *running;
    }

    for (const std::string& name : misses) {
        output << " DEADLINE_MISS(" << name << ')';
    }
    output << '\n';
}

static void write_output(const Options& options,
                         const std::vector<Task>& tasks,
                         Int h, bool schedulable) {
    const bool edf = options.algorithm == "edf";

    long double utilization = 0;
    for (const Task& task : tasks) {
        utilization +=
            static_cast<long double>(task.execution) / task.period;
    }

    const long double n = static_cast<long double>(tasks.size());
    // expm1 avoids cancellation for large task counts.
    const long double bound = n * std::expm1(std::log(2.0L) / n);

    std::ofstream output(options.output);
    if (!output) {
        throw std::runtime_error(
            "cannot open output file: " + options.output);
    }

    output << (edf ? "EDF\n" : "RM\n");
    output << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n");
    output << std::fixed << std::setprecision(3);
    output << "U = " << utilization << '\n';
    if (edf) {
        output << "UB = 1.0\n";
    } else {
        output << "UB = " << bound << '\n';
    }
    output << "HYPERPERIOD = " << h << "\n\n";

    Simulator simulator(tasks, edf);
    for (Int time = 0; time < h; ++time) {
        const auto misses = simulator.prepare();
        write_trace_row(output, time, simulator.running_name(), misses);
        simulator.advance(1);
    }

    // Check completion/deadlines at H without releasing or executing new jobs.
    const auto boundary_misses = simulator.prepare(false);
    if (!boundary_misses.empty()) {
        write_trace_row(output, h, nullptr, boundary_misses);
    }

    output.close();
    if (!output) {
        throw std::runtime_error(
            "error writing output file: " + options.output);
    }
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
        const bool schedulable =
            is_schedulable(tasks, options.algorithm == "edf", h);

        write_output(options, tasks, h, schedulable);
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "sched: " << error.what() << '\n';
        return 1;
    }
}
```
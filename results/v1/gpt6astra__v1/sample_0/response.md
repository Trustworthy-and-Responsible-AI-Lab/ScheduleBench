The implementation below builds a native `sched` executable. Assumptions about tie-breaking, deadline boundaries, and nonstandard task parameters are documented in comments.

Makefile
```makefile
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++17 -Wall -Wextra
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
#include <cstdio>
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

using Time = long long;
using Wide = __int128_t;

struct Task {
    std::string name;
    Time phase;
    Time period;
    Time execution;
    Time deadline;
};

enum class Algorithm { RM, EDF };

struct Options {
    std::string input;
    std::string output;
    Algorithm algorithm = Algorithm::RM;
};

static std::string trim(const std::string& text) {
    const auto first = text.find_first_not_of(" \t\r\n");
    if (first == std::string::npos)
        return "";
    const auto last = text.find_last_not_of(" \t\r\n");
    return text.substr(first, last - first + 1);
}

static Time parse_time(const std::string& text) {
    // Assumption: time parameters are nonnegative decimal integers.
    // Fractional times cannot be represented by the required per-unit output.
    if (text.empty() ||
        !std::all_of(text.begin(), text.end(),
                     [](char c) { return c >= '0' && c <= '9'; })) {
        throw std::runtime_error("invalid nonnegative integer: '" + text + "'");
    }

    Time value = 0;
    const auto result =
        std::from_chars(text.data(), text.data() + text.size(), value);

    if (result.ec != std::errc{} ||
        result.ptr != text.data() + text.size()) {
        throw std::runtime_error("integer out of range: '" + text + "'");
    }
    return value;
}

static Options parse_options(int argc, char** argv) {
    Options options;
    bool have_input = false, have_output = false, have_algorithm = false;

    for (int i = 1; i < argc; ++i) {
        const std::string flag = argv[i];

        if (flag != "-i" && flag != "-o" && flag != "-e")
            throw std::runtime_error("unknown argument: " + flag);
        if (i + 1 >= argc)
            throw std::runtime_error("missing value for " + flag);

        const std::string value = argv[++i];
        if (value.empty())
            throw std::runtime_error("empty value for " + flag);

        if (flag == "-i") {
            if (have_input)
                throw std::runtime_error("duplicate -i option");
            options.input = value;
            have_input = true;
        } else if (flag == "-o") {
            if (have_output)
                throw std::runtime_error("duplicate -o option");
            options.output = value;
            have_output = true;
        } else {
            if (have_algorithm)
                throw std::runtime_error("duplicate -e option");
            if (value == "rm")
                options.algorithm = Algorithm::RM;
            else if (value == "edf")
                options.algorithm = Algorithm::EDF;
            else
                throw std::runtime_error("-e must be rm or edf");
            have_algorithm = true;
        }
    }

    if (!have_input || !have_output || !have_algorithm)
        throw std::runtime_error("required options: -i FILE -e rm|edf -o FILE");

    return options;
}

static std::vector<Task> read_tasks(const std::string& filename) {
    std::ifstream input(filename);
    if (!input)
        throw std::runtime_error("cannot open input file: " + filename);

    std::vector<Task> tasks;
    std::set<std::string> names;
    std::string line;
    std::size_t line_number = 0;

    while (std::getline(input, line)) {
        ++line_number;
        line = trim(line);
        if (line.empty())
            continue;

        try {
            std::vector<std::string> fields;
            std::size_t start = 0;
            while (true) {
                const auto comma = line.find(',', start);
                fields.push_back(trim(line.substr(
                    start, comma == std::string::npos
                               ? std::string::npos
                               : comma - start)));
                if (comma == std::string::npos)
                    break;
                start = comma + 1;
            }

            if (fields.size() != 5)
                throw std::runtime_error("expected exactly five comma-separated fields");

            // Names must fit in the output format's single task-name column.
            if (fields[0].empty() ||
                fields[0].find_first_of(" \t\r\n()") != std::string::npos) {
                throw std::runtime_error(
                    "task names must be nonempty tokens without whitespace or parentheses");
            }
            if (!names.insert(fields[0]).second)
                throw std::runtime_error("duplicate task name: " + fields[0]);

            Task task{
                fields[0],
                parse_time(fields[1]),
                parse_time(fields[2]),
                parse_time(fields[3]),
                parse_time(fields[4])
            };

            if (task.period == 0 || task.deadline == 0)
                throw std::runtime_error("period and relative deadline must be positive");

            // Zero-execution tasks are permitted and complete at release.
            tasks.push_back(std::move(task));
        } catch (const std::exception& error) {
            throw std::runtime_error(
                "input line " + std::to_string(line_number) + ": " + error.what());
        }
    }

    if (input.bad())
        throw std::runtime_error("error reading input file");
    if (tasks.empty())
        throw std::runtime_error("input must contain at least one task");

    return tasks;
}

static Time hyperperiod(const std::vector<Task>& tasks) {
    Time result = 1;
    for (const Task& task : tasks) {
        const Time factor = result / std::gcd(result, task.period);
        if (factor > std::numeric_limits<Time>::max() / task.period)
            throw std::runtime_error("hyperperiod exceeds the supported integer range");
        result = factor * task.period;
    }
    return result;
}

struct Analysis {
    long double utilization = 0;
    long double bound = 0;
    bool passed = true;
};

static Analysis analyze(const std::vector<Task>& tasks,
                        Algorithm algorithm, Time horizon) {
    Analysis result;

    // Since every period divides H, sum(C_i * H/P_i) <= H is an exact,
    // integer utilization test. Floating point is used only for display.
    Wide used = 0;
    bool utilization_ok = true;

    for (const Task& task : tasks) {
        result.utilization +=
            static_cast<long double>(task.execution) / task.period;

        if (utilization_ok) {
            const Wide contribution =
                static_cast<Wide>(task.execution) * (horizon / task.period);
            if (contribution > static_cast<Wide>(horizon) - used)
                utilization_ok = false;
            else
                used += contribution;
        }
    }

    if (algorithm == Algorithm::EDF) {
        result.bound = 1.0L;
        result.passed = utilization_ok;
        return result;
    }

    const long double n = static_cast<long double>(tasks.size());
    result.bound = n * std::expm1(std::log(2.0L) / n);

    std::vector<std::size_t> priority(tasks.size());
    std::iota(priority.begin(), priority.end(), 0);

    // Assumption: equal RM periods are resolved by input-file order.
    std::stable_sort(priority.begin(), priority.end(),
                     [&](std::size_t a, std::size_t b) {
                         return tasks[a].period < tasks[b].period;
                     });

    bool response_times_ok = true;

    // Always perform RM response-time analysis, even above or below UB.
    // UB is a sufficient bound, not a reason to reject a task set by itself.
    for (std::size_t rank = 0; rank < priority.size(); ++rank) {
        const Task& task = tasks[priority[rank]];

        if (task.execution == 0)
            continue;

        Wide response = task.execution;
        const Wide limit = task.deadline;

        // Assumption: the prose's R <= relative deadline takes precedence
        // over the specification's inconsistent strict R < period formula.
        // Phase offsets are ignored in this prescribed synchronous RTA.
        bool task_ok = response <= limit;

        while (task_ok) {
            Wide next = task.execution;

            for (std::size_t higher = 0; higher < rank; ++higher) {
                const Task& hp = tasks[priority[higher]];
                const Wide jobs =
                    (response + static_cast<Wide>(hp.period) - 1) / hp.period;
                const Wide interference = jobs * hp.execution;

                // Check before accumulation, avoiding overflow of a sum.
                if (interference > limit - next) {
                    task_ok = false;
                    break;
                }
                next += interference;
            }

            if (!task_ok)
                break;
            if (next == response)
                break;
            response = next;
        }

        if (!task_ok)
            response_times_ok = false;
    }

    result.passed = utilization_ok && response_times_ok;
    return result;
}

struct Job {
    std::size_t task;
    Time release;
    Wide deadline;
    Time remaining;
};

using JobPtr = std::shared_ptr<Job>;

struct ReadyOrder {
    const std::vector<Task>* tasks;
    Algorithm algorithm;

    bool operator()(const JobPtr& a, const JobPtr& b) const {
        // priority_queue puts the element considered "smallest" here on top.
        if (algorithm == Algorithm::RM) {
            return std::make_tuple((*tasks)[a->task].period, a->task, a->release) >
                   std::make_tuple((*tasks)[b->task].period, b->task, b->release);
        }

        // Assumption: equal EDF absolute deadlines use FIFO release order;
        // simultaneous releases use input-file order. This matches the
        // supplied EDF trace, including the decisions at times 4 and 18.
        return std::make_tuple(a->deadline, a->release, a->task) >
               std::make_tuple(b->deadline, b->release, b->task);
    }
};

struct DeadlineOrder {
    bool operator()(const JobPtr& a, const JobPtr& b) const {
        return std::make_tuple(a->deadline, a->task, a->release) >
               std::make_tuple(b->deadline, b->task, b->release);
    }
};

struct Release {
    Time time;
    std::size_t task;
};

struct ReleaseOrder {
    bool operator()(const Release& a, const Release& b) const {
        return std::tie(a.time, a.task) > std::tie(b.time, b.task);
    }
};

class TemporaryFile {
public:
    TemporaryFile() : file_(std::tmpfile()) {
        if (!file_)
            throw std::runtime_error("cannot create temporary schedule file");
    }

    ~TemporaryFile() {
        std::fclose(file_);
    }

    TemporaryFile(const TemporaryFile&) = delete;
    TemporaryFile& operator=(const TemporaryFile&) = delete;

    void append(const std::string& text) {
        if (std::fwrite(text.data(), 1, text.size(), file_) != text.size())
            throw std::runtime_error("cannot write temporary schedule file");
    }

    void copy_to(std::ostream& output) {
        if (std::fflush(file_) != 0 || std::fseek(file_, 0, SEEK_SET) != 0)
            throw std::runtime_error("cannot rewind temporary schedule file");

        char buffer[65536];
        std::size_t count;
        while ((count = std::fread(buffer, 1, sizeof(buffer), file_)) != 0) {
            output.write(buffer, static_cast<std::streamsize>(count));
            if (!output)
                throw std::runtime_error("cannot write output file");
        }

        if (std::ferror(file_))
            throw std::runtime_error("cannot read temporary schedule file");
    }

private:
    std::FILE* file_;
};

static bool simulate(const std::vector<Task>& tasks,
                     Algorithm algorithm, Time horizon,
                     TemporaryFile& trace) {
    std::priority_queue<JobPtr, std::vector<JobPtr>, ReadyOrder>
        ready(ReadyOrder{&tasks, algorithm});
    std::priority_queue<JobPtr, std::vector<JobPtr>, DeadlineOrder> deadlines;
    std::priority_queue<Release, std::vector<Release>, ReleaseOrder> releases;

    for (std::size_t i = 0; i < tasks.size(); ++i) {
        if (tasks[i].execution != 0 && tasks[i].phase < horizon)
            releases.push(Release{tasks[i].phase, i});
    }

    bool missed_any = false;

    auto check_deadlines = [&](Time time) {
        std::vector<std::string> missed;
        while (!deadlines.empty() &&
               deadlines.top()->deadline <= static_cast<Wide>(time)) {
            JobPtr job = deadlines.top();
            deadlines.pop();

            if (job->remaining > 0) {
                missed.push_back(tasks[job->task].name);
                missed_any = true;
            }
        }
        // Each job is removed from this heap at its deadline, so its miss
        // is reported exactly once, even if it remains unfinished.
        std::sort(missed.begin(), missed.end());
        return missed;
    };

    // Assumption: simulate [0,H), not [max_phase,max_phase+H).
    // Tasks have no releases before their specified nonnegative phase.
    for (Time time = 0; time < horizon; ++time) {
        // Row t describes execution during [t,t+1). Completion at t meets
        // a deadline at t; a job still unfinished at t misses on row t.
        const auto missed = check_deadlines(time);

        while (!releases.empty() && releases.top().time == time) {
            const Release release = releases.top();
            releases.pop();
            const Task& task = tasks[release.task];

            auto job = std::make_shared<Job>(Job{
                release.task,
                time,
                static_cast<Wide>(time) + task.deadline,
                task.execution
            });

            ready.push(job);
            deadlines.push(job);

            const Wide next = static_cast<Wide>(time) + task.period;
            if (next < horizon)
                releases.push(Release{static_cast<Time>(next), release.task});
        }

        std::string running;
        if (!ready.empty()) {
            const JobPtr job = ready.top();
            running = tasks[job->task].name;
            --job->remaining;

            if (job->remaining == 0)
                ready.pop();
        }

        // Assumption: missed jobs are not discarded. They retain their
        // priority and execute until completion; overlapping jobs coexist.
        std::string row = std::to_string(time) + " " + running;
        for (const std::string& name : missed)
            row += " DEADLINE_MISS(" + name + ")";
        row += '\n';
        trace.append(row);
    }

    // H is the closing boundary of the simulated interval. Check it for
    // the header's status, but do not emit an extra row H: the required
    // one-hyperperiod trace contains exactly rows 0 through H-1.
    check_deadlines(horizon);
    return missed_any;
}

int main(int argc, char** argv) {
    try {
        const Options options = parse_options(argc, argv);
        const std::vector<Task> tasks = read_tasks(options.input);
        const Time horizon = hyperperiod(tasks);
        const Analysis analysis = analyze(tasks, options.algorithm, horizon);

        // Spool the trace to disk instead of keeping H output rows in RAM.
        // This also allows an observed miss to override an analytical pass.
        TemporaryFile trace;
        const bool missed =
            simulate(tasks, options.algorithm, horizon, trace);

        // Interpretation for parameters outside the classical implicit-
        // deadline model: use the explicitly requested utilization/RTA
        // tests, with actual misses in this simulation overriding a pass.
        // U <= 1 alone is not a general EDF proof for arbitrary deadlines;
        // synchronous RTA is also not an exact test for arbitrary offsets
        // or overlapping jobs. Thus this mandated status is not claimed
        // to prove infinite-horizon feasibility for those generalizations.
        const bool schedulable = analysis.passed && !missed;

        std::ofstream output(options.output);
        if (!output)
            throw std::runtime_error("cannot open output file: " + options.output);

        output << (options.algorithm == Algorithm::RM ? "RM\n" : "EDF\n");
        output << (schedulable ? "SCHEDULABLE\n" : "NOT SCHEDULABLE\n");
        output << std::fixed << std::setprecision(3);
        output << "U = " << analysis.utilization << '\n';

        if (options.algorithm == Algorithm::RM)
            output << "UB = " << analysis.bound << '\n';
        else
            output << "UB = 1.0\n";

        output << "HYPERPERIOD = " << horizon << "\n\n";
        trace.copy_to(output);

        output.close();
        if (!output)
            throw std::runtime_error("error finishing output file");

        return 0;
    } catch (const std::exception& error) {
        std::cerr << "sched: " << error.what() << '\n';
        std::cerr << "Usage: ./sched -i INPUT -e rm|edf -o OUTPUT\n";
        return 1;
    }
}
```
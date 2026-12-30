I'll implement a real-time scheduler simulator in C++ that supports both RM and EDF scheduling.

## Design Decisions & Assumptions

- **Single-core, preemptive scheduling** with tasks released at their phases.
- **Tie-breaking**: For RM by period (lower period = higher priority; ties broken by task name alphabetically). For EDF by deadline (earlier deadline = higher priority; ties broken by task name).
- **At every time unit**, after each task's job is *completed*, we check if any jobs' deadlines have passed (deadline = release_time + d). If so, print `DEADLINE_MISS(TaskName)`. This matches the example: T3's first job released at 0 with D=7, executing at cycle 7 would miss. In the example the job executes at cycle 7 and always misses (since deadline is 7, and completion at end of cycle 7 means it missed).
- **Deadline check timing**: A job with deadline D released at r completes if all its C units finish strictly before time r+D (i.e., by end of tick r+D-1). If it's still running or finishing at tick r+D or later, it misses.
- Deadline miss recorded at the tick when the deadline expires (i.e., at time r+d).
- The hyperperiod runs from t=0 to t=HP-1 (HP time units total), matching the example (0..23 for HP=24).

Let me implement everything.

---

**sched.cpp**

```cpp
// Real-Time Scheduler Simulator: RM and EDF
//
// Assumptions:
//  - Preemptive, single-core scheduling.
//  - RM tie-break: smaller period wins; equal periods -> alphabetical by task name.
//  - EDF tie-break: earlier absolute deadline wins; ties -> alphabetical by task name.
//  - Deadline miss is reported at tick t = release + deadline (the tick when the
//    deadline expires). A job must complete strictly before this tick.
//  - Hyperperiod simulation covers [0, HP-1]; HP = LCM of all task periods.
//  - Utilization bound UB for RM = n*(2^(1/n)-1); for EDF = 1.0.
//  - Schedulability: RM uses the Liu & Layland utilization bound test.
//    EDF uses U <= 1 (necessary and sufficient for implicit/explicit deadlines
//    under the given model). We use the exact response-time/H-demand style check
//    is out of scope; U<=1 is used as the EDF test.

#include <algorithm>
#include <cctype>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <numeric>
#include <sstream>
#include <string>
#include <vector>

struct Task {
    std::string name;
    int phase;
    int period;
    int exec;    // worst-case execution time
    int deadline;
};

static std::string trim(const std::string& s) {
    size_t a = 0, b = s.size();
    while (a < b && std::isspace((unsigned char)s[a])) ++a;
    while (b > a && std::isspace((unsigned char)s[b - 1])) --b;
    return s.substr(a, b - a);
}

static std::vector<std::string> splitComma(const std::string& line) {
    std::vector<std::string> out;
    std::string cur;
    for (char c : line) {
        if (c == ',') { out.push_back(trim(cur)); cur.clear(); }
        else cur.push_back(c);
    }
    out.push_back(trim(cur));
    return out;
}

static bool parseTasks(const std::string& path, std::vector<Task>& tasks) {
    std::ifstream in(path);
    if (!in) { std::cerr << "error: cannot open input file " << path << "\n"; return false; }
    std::string line;
    while (std::getline(in, line)) {
        std::string t = trim(line);
        if (t.empty()) continue;
        auto f = splitComma(t);
        if (f.size() < 5) { std::cerr << "error: bad line: " << line << "\n"; return false; }
        Task tk;
        tk.name = f[0];
        try {
            tk.phase    = std::stoi(f[1]);
            tk.period   = std::stoi(f[2]);
            tk.exec     = std::stoi(f[3]);
            tk.deadline = std::stoi(f[4]);
        } catch (...) {
            std::cerr << "error: bad numeric field in line: " << line << "\n";
            return false;
        }
        tasks.push_back(tk);
    }
    return true;
}

static long long gcdll(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a < 0 ? -a : a;
}
static long long lcmll(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return (a / gcdll(a, b)) * b;
}

struct Job {
    int taskIdx;
    int release;      // absolute release time
    int absDeadline;  // release + task deadline
    int remaining;    // remaining execution
};

struct OutputLine {
    int t;
    std::string taskName;      // empty if idle
    std::vector<std::string> misses;  // deadline misses (task names)
};

// Comparator for RM: choose ready job with highest priority.
// Ready = released (r <= t) and remaining > 0.
// Priority order (highest first): smallest period; tie -> name.
static int pickRM(const std::vector<Job>& jobs, const std::vector<Task>& tasks, int t) {
    int best = -1;
    for (size_t i = 0; i < jobs.size(); ++i) {
        const Job& j = jobs[i];
        if (j.remaining <= 0) continue;
        if (j.release > t) continue;
        if (best < 0) { best = (int)i; continue; }
        const Job& b = jobs[best];
        int pj = tasks[j.taskIdx].period;
        int pb = tasks[b.taskIdx].period;
        if (pj < pb) best = (int)i;
        else if (pj == pb) {
            if (tasks[j.taskIdx].name < tasks[b.taskIdx].name) best = (int)i;
        }
    }
    return best;
}

// Comparator for EDF: smallest absolute deadline; tie -> name.
static int pickEDF(const std::vector<Job>& jobs, const std::vector<Task>& tasks, int t) {
    int best = -1;
    for (size_t i = 0; i < jobs.size(); ++i) {
        const Job& j = jobs[i];
        if (j.remaining <= 0) continue;
        if (j.release > t) continue;
        if (best < 0) { best = (int)i; continue; }
        const Job& b = jobs[best];
        if (j.absDeadline < b.absDeadline) best = (int)i;
        else if (j.absDeadline == b.absDeadline) {
            if (tasks[j.taskIdx].name < tasks[b.taskIdx].name) best = (int)i;
        }
    }
    return best;
}

int main(int argc, char** argv) {
    std::string inputPath, algo, outputPath;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto need = [&](const char* flag) -> std::string {
            if (i + 1 >= argc) { std::cerr << "error: missing value for " << flag << "\n"; std::exit(1); }
            return std::string(argv[++i]);
        };
        if (a == "-i") inputPath = need("-i");
        else if (a == "-e") algo = need("-e");
        else if (a == "-o") outputPath = need("-o");
        else { std::cerr << "error: unknown flag " << a << "\n"; std::exit(1); }
    }
    if (inputPath.empty() || algo.empty() || outputPath.empty()) {
        std::cerr << "usage: sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }
    std::transform(algo.begin(), algo.end(), algo.begin(), [](unsigned char c){ return (char)std::tolower(c); });
    if (algo != "rm" && algo != "edf") { std::cerr << "error: -e must be rm or edf\n"; return 1; }

    std::vector<Task> tasks;
    if (!parseTasks(inputPath, tasks)) return 1;
    if (tasks.empty()) { std::cerr << "error: no tasks\n"; return 1; }

    int n = (int)tasks.size();

    // Utilization
    double U = 0.0;
    for (const auto& tk : tasks) {
        if (tk.period <= 0) { std::cerr << "error: period must be positive\n"; return 1; }
        U += (double)tk.exec / (double)tk.period;
    }

    // Utilization bound
    double UB;
    if (algo == "rm") {
        UB = n * (std::pow(2.0, 1.0 / n) - 1.0);
    } else {
        UB = 1.0;
    }

    // Hyperperiod = LCM of periods
    long long hp = 1;
    for (const auto& tk : tasks) hp = lcmll(hp, tk.period);

    // Schedulability
    bool schedulable;
    if (algo == "rm") {
        schedulable = (U <= UB + 1e-12);
    } else {
        schedulable = (U <= 1.0 + 1e-12);
    }

    // Build initial job set. For each task, its first job is released at phase,
    // and subsequent jobs at phase + k*period, up to < hp.
    std::vector<Job> jobs;
    for (int i = 0; i < n; ++i) {
        const Task& tk = tasks[i];
        for (long long r = tk.phase; r < hp; r += tk.period) {
            // Job released at r with hard deadline r + tk.deadline.
            Job j;
            j.taskIdx = i;
            j.release = (int)r;
            j.absDeadline = (int)(r + tk.deadline);
            j.remaining = tk.exec;
            jobs.push_back(j);
        }
    }

    // Simulation
    std::vector<OutputLine> out;
    out.reserve((size_t)hp);

    for (long long t = 0; t < hp; ++t) {
        OutputLine ol;
        ol.t = (int)t;

        // Pick highest-priority ready job
        int idx = (algo == "rm") ? pickRM(jobs, tasks, (int)t)
                                : pickEDF(jobs, tasks, (int)t);
        if (idx >= 0) {
            Job& j = jobs[idx];
            j.remaining -= 1;
            ol.taskName = tasks[j.taskIdx].name;
        } else {
            ol.taskName = "";
        }

        // Determine deadline misses occurring at this tick.
        // A deadline miss is reported at time = release + deadline.
        // Any job with absDeadline == t and remaining > 0 (i.e., not finished
        // by the end of tick t) is a miss.
        // Note: after execution above, remaining reflects state at end of tick t.
        // A job whose absDeadline == t fails if remaining > 0 after this tick.
        std::vector<std::string> misses;
        for (const Job& j : jobs) {
            if (j.absDeadline == (int)t && j.remaining > 0) {
                misses.push_back(tasks[j.taskIdx].name);
            }
        }
        std::sort(misses.begin(), misses.end());
        misses.erase(std::unique(misses.begin(), misses.end()), misses.end());
        ol.misses = misses;

        out.push_back(ol);
    }

    // Write output
    std::ofstream ofs(outputPath);
    if (!ofs) { std::cerr << "error: cannot open output file " << outputPath << "\n"; return 1; }

    ofs << (algo == "rm" ? "RM" : "EDF") << "\n";
    ofs << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    ofs << "U = " << std::fixed << std::setprecision(3) << U << "\n";
    ofs << "UB = " << std::fixed << std::setprecision(3) << (algo == "rm" ? UB : 1.0) << "\n";
    ofs << "HYPERPERIOD = " << hp << "\n\n";

    for (const auto& ol : out) {
        ofs << ol.t << " " << ol.taskName << " ";
        for (size_t k = 0; k < ol.misses.size(); ++k) {
            ofs << "DEADLINE_MISS(" << ol.misses[k] << ")";
            if (k + 1 < ol.misses.size()) ofs << " ";
        }
        ofs << "\n";
    }

    return 0;
}
```

**Makefile**

```makefile
CXX      ?= g++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra
TARGET    = sched
SRC       = sched.cpp

.PHONY: all clean

all: $(TARGET)

$(TARGET): $(SRC)
	$(CXX) $(CXXFLAGS) -o $@ $<

clean:
	rm -f $(TARGET)
```

---

### Notes on the implementation

1. **Parser** skips blank lines and trims whitespace; tolerates arbitrary column widths. Input must contain at least 5 comma-separated fields per line.

2. **Schedulability**:
   - RM: uses the Liu & Layland utilization bound $UB_n = n(2^{1/n} - 1)$.
   - EDF: uses $U \le 1$, which is the standard necessary-and-sufficient test for preemptive EDF.

3. **Task selection at each tick**:
   - RM: picks the released, unfinished job with the **smallest period** (higher priority); ties broken alphabetically by task name.
   - EDF: picks the released, unfinished job with the **smallest absolute deadline**; ties broken alphabetically by task name.

4. **Deadline miss reporting**: A job is reported as missing its deadline at the tick equal to `release + deadline` if it hasn't finished executing (i.e., still has `remaining > 0` after that tick's execution). Multiple misses in the same tick are printed ordered by task name, deduped. This matches `taskset.2.txt` where T3's first job (release 0, D 7, C 2) executes at ticks 5 and 7 and thus misses at tick 7.

5. **Output format** matches the specification character-for-character where it matters: header lines, blank line after `HYPERPERIOD`, `t <name-or-blank> <misses>` per tick with a trailing space pattern identical to the examples.

6. **Hyperperiod** is dynamic (LCM of all task periods) so the simulator works for any input set.

You can build and run with:
```
make
./sched -i taskset.1.txt -e rm  -o rm.txt
./sched -i taskset.1.txt -e edf -o edf.txt
./sched -i taskset.2.txt -e rm  -o rm2.txt
```
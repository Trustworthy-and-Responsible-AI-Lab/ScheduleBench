I'll implement the scheduler in C++ with a Makefile.

**Assumptions I'm making (noted where relevant):**
1. For RM, when tasks have equal periods, ties are broken by task name (alphabetically). For EDF, ties are broken by task name too.
2. Deadline miss detection: a job misses its deadline if it's still not completed at time `release + d_i` (i.e., at the cycle where it would otherwise continue/finish). Per the spec, "print the deadline miss in the same cycle as it occurs" — in taskset.2, T3's first job has D=7 but finishes at time 7 in RM output, meaning the miss is reported at cycle 7 (the cycle in which its deadline expires before completion). I'll report the miss at the cycle when `time == release + d` if the job is not yet finished.
3. Hyperperiod = LCM of periods.
4. Blank slot printed as just `<time> ` (trailing space, matching examples).
5. Deadline miss line format: `<time> <TaskName> DEADLINE_MISS(Tx)...` — the task running is shown, then misses appended.

**sched.cpp**

```cpp
// Autonomous Systems MP: RM and EDF single-core scheduler simulator
//
// Assumptions (noted per spec ambiguity):
//  - For RM ties (equal periods), we break by task name alphabetically.
//  - For EDF ties (equal deadlines), we break by task name alphabetically.
//  - A deadline miss is reported at cycle t = release + deadline - 1 + 1 = release + deadline
//    if the job is still not finished by the end of cycle (release + deadline - 1).
//    i.e., deadline at absolute time t means job must complete by end of cycle t-1
//    (or equivalently, by start of cycle t). We report the miss at cycle t.
//  - For taskset.2's T3 job (release 0, d=7), the miss is printed at cycle index 7.
//  - Blank output lines: "<time> " (time, space, then trailing space for empty task).
//  - Deadline miss lines: "<time> <running task> DEADLINE_MISS(Tx) ..." with running
//    task possibly blank if CPU idle but a miss occurred (still print time and misses).
//  - If a job finishes exactly at deadline (finish_time == release + d), it MEETS the deadline.
//    Miss is reported only if completion time > release + deadline.
//  - Order of deadline misses printed: sorted by task name.

#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>
#include <algorithm>
#include <numeric>
#include <iomanip>
#include <set>
#include <map>

struct Task {
    std::string name;
    long phase;
    long period;
    long wcet;
    long deadline;
    double util;
};

struct Job {
    int taskIdx;
    long release;
    long absDeadline;      // release + deadline
    long remaining;        // remaining execution time
    bool missReported;
};

// GCD/LCM
long gcd_l(long a, long b) {
    while (b) { long t = a % b; a = b; b = t; }
    return a;
}
long lcm_l(long a, long b) {
    if (a == 0 || b == 0) return 0;
    return a / gcd_l(a, b) * b;
}

// Parse input file
bool parseInput(const std::string& fname, std::vector<Task>& tasks) {
    std::ifstream in(fname);
    if (!in.is_open()) {
        std::cerr << "Error: cannot open input file " << fname << "\n";
        return false;
    }
    std::string line;
    while (std::getline(in, line)) {
        // Trim
        size_t s = line.find_first_not_of(" \t\r\n");
        if (s == std::string::npos) continue;
        size_t e = line.find_last_not_of(" \t\r\n");
        line = line.substr(s, e - s + 1);
        if (line.empty()) continue;

        std::stringstream ss(line);
        std::string token;
        std::vector<std::string> parts;
        while (std::getline(ss, token, ',')) {
            // trim token
            size_t a = token.find_first_not_of(" \t");
            size_t b = token.find_last_not_of(" \t");
            if (a == std::string::npos) parts.push_back("");
            else parts.push_back(token.substr(a, b - a + 1));
        }
        if (parts.size() < 5) {
            std::cerr << "Error: malformed line: " << line << "\n";
            return false;
        }
        Task t;
        t.name = parts[0];
        t.phase = std::stol(parts[1]);
        t.period = std::stol(parts[2]);
        t.wcet = std::stol(parts[3]);
        t.deadline = std::stol(parts[4]);
        t.util = (t.period > 0) ? (double)t.wcet / (double)t.period : 0.0;
        tasks.push_back(t);
    }
    return true;
}

// Run simulation, write output
void simulate(std::vector<Task>& tasks, const std::string& algo, const std::string& outFile) {
    bool isRM = (algo == "RM" || algo == "rm");

    // Compute utilization
    double U = 0.0;
    for (auto& t : tasks) U += t.util;

    // Utilization bound
    int n = (int)tasks.size();
    double UB;
    if (isRM) {
        if (n == 0) UB = 0.0;
        else UB = (double)n * (std::pow(2.0, 1.0 / (double)n) - 1.0);
    } else {
        UB = 1.0;
    }

    // Hyperperiod
    long hyper = 1;
    for (auto& t : tasks) {
        if (t.period <= 0) { hyper = 0; break; }
        hyper = lcm_l(hyper, t.period);
    }

    // Output prefix content
    std::ostringstream out;
    out << (isRM ? "RM" : "EDF") << "\n";

    // We need to simulate first to determine schedulability, then write header lines.
    // However, schedulability is determined by whether any job misses its deadline.
    // Spec says: print "SCHEDULABLE" if all jobs meet deadlines for one hyperperiod.
    // So we must simulate first, then write header with result.

    // Build all jobs released within [0, hyper)
    // Each task releases jobs at times phase + k*period < hyper
    std::vector<Job> jobs;
    for (int i = 0; i < n; i++) {
        Task& t = tasks[i];
        if (t.period <= 0) continue;
        long rel = t.phase;
        while (rel < hyper) {
            if (rel < 0) { rel += t.period; continue; }
            Job j;
            j.taskIdx = i;
            j.release = rel;
            j.absDeadline = rel + t.deadline;
            j.remaining = t.wcet;
            j.missReported = false;
            jobs.push_back(j);
            rel += t.period;
        }
    }

    // Sort jobs by release (not strictly necessary but useful)
    std::sort(jobs.begin(), jobs.end(), [](const Job& a, const Job& b) {
        if (a.release != b.release) return a.release < b.release;
        return a.taskIdx < b.taskIdx;
    });

    // We'll simulate hyperperiod cycles.
    // Maintain per-cycle info for output.
    struct CycleInfo {
        std::string runningTask;   // "" if idle
        std::vector<std::string> misses;
    };
    std::vector<CycleInfo> timeline(hyper);

    bool schedulable = true;

    // Track which jobs are still active (not finished)
    // We use index into jobs vector as identifier.
    std::vector<bool> finished(jobs.size(), false);

    // Helper to find best ready job at time t
    auto pickJob = [&](long t) -> int {
        int best = -1;
        for (size_t k = 0; k < jobs.size(); k++) {
            if (finished[k]) continue;
            Job& j = jobs[k];
            // Job is released and has work remaining
            if (j.release > t) continue;
            if (j.remaining <= 0) continue;
            if (best == -1) { best = (int)k; continue; }
            Job& bj = jobs[best];
            Task& tnew = tasks[j.taskIdx];
            Task& tbest = tasks[bj.taskIdx];
            if (isRM) {
                // lower period = higher priority
                if (tnew.period < tbest.period) best = (int)k;
                else if (tnew.period == tbest.period) {
                    if (tnew.name < tbest.name) best = (int)k;
                }
            } else {
                // EDF: earlier absDeadline = higher priority
                if (j.absDeadline < bj.absDeadline) best = (int)k;
                else if (j.absDeadline == bj.absDeadline) {
                    // tie-break by period then name (spec ambiguity -> name)
                    if (tnew.name < tbest.name) best = (int)k;
                }
            }
        }
        return best;
    };

    for (long t = 0; t < hyper; t++) {
        // Determine misses that occur AT time t (i.e., deadline == t, job not finished
        // but also not scheduled to complete by end of cycle t-1).
        // Per our convention: a job with absDeadline == t must have finished by end of
        // cycle t-1. If at start of cycle t it's not finished, miss is reported at time t.
        // BUT: the spec's example reports the miss in the cycle where the task is running
        // and its deadline expires. Let's re-read:
        // taskset.2: T3 first job has D=7, job "is only able to finish after 7 cycles",
        // print the deadline miss in the 7th cycle. Timeline starts at 0, so "7th cycle"
        // means time index 7 (0-indexed). At time 7, T3 executes and completes there.
        // So the miss is reported at t == release + deadline == 7.
        //
        // So the rule: at each cycle t, first execute the chosen job. Then, at end of
        // cycle, check jobs whose absDeadline == t and are still not finished (remaining > 0)
        // OR jobs that just finished but completion_time > absDeadline.
        //
        // Simplify: a job MISSES its deadline if completion_time > absDeadline.
        // Completion time = cycle in which it finishes (exclusive: it finishes after
        // executing during that cycle). We report the miss at time = absDeadline.

        int chosen = pickJob(t);

        // A job's deadline expires at absDeadline. If at time t == absDeadline, the job
        // still has remaining work OR just finished in this cycle, then it's a miss.
        // Let's check jobs whose absDeadline == t.
        // For a job that finishes in this cycle t: it executed during cycle t, finishing
        // at time t+1. If t+1 > absDeadline, miss. If absDeadline == t, then t+1 > t -> miss.
        // Wait, that would say any job finishing at absDeadline misses, but the spec says
        // jobs meeting deadline are OK. Typically deadline d means must complete by time d
        // (i.e., finish at time <= d). In discrete simulation where execution occupies
        // [t, t+1), finishing at time t means execution during cycle t-1.
        //
        // Re-examine taskset.2 RM output:
        //  0 T1
        //  1 T2
        //  2 T2
        //  3 T3
        //  4 T1
        //  5 T2
        //  6 T2
        //  7 T3  DEADLINE_MISS(T3)
        // T3 job released at 0 with c=2, d=7. It runs at cycle 3 (1 unit) and cycle 7 (1 unit).
        // So it completes at end of cycle 7 (time 8 boundary). absDeadline = 0 + 7 = 7.
        // It finishes at time 8 > 7 -> miss reported at time 7.
        //
        // Under this convention, a job with deadline d released at r must complete its
        // last execution unit during cycle r+d-1 or earlier, so that finish time <= r+d.
        // Actually completion at end of cycle t means finish time = t+1. Requirement:
        // t+1 <= r + d  =>  t <= r + d - 1.
        // For T3 taskset.2: r=0, d=7, must finish by end of cycle 6. It runs at 3 and 7,
        // finishes end of cycle 7 (time 8) -> miss.
        //
        // Miss reported at time = r + d = 7. Good.
        //
        // So: at time t = absDeadline, check if job still has remaining > 0 before
        // executing at time t, OR if it just finished at time t (remaining becomes 0 at
        // time t). In both cases, the job's finish > absDeadline.
        // In taskset.2 at t=7, T3 is chosen and executes 1 unit (2 -> 1). At end,
        // remaining = 1 > 0. Hmm, it's not finished. So even simpler: at time t = absDeadline,
        // if remaining > 0 (before or after this cycle's execution), report miss.
        //
        // Actually T3 in taskset.2 executes total 2 units: at cycle 3 (remaining 2->1)
        // and cycle 7 (remaining 1->0). So at time 7, after execution remaining = 0.
        // It DID finish, but at time 8 > 7. So we must check finish time.
        //
        // Cleanest rule: after executing a job during cycle t, if it now has remaining==0,
        // its finish time = t+1. If finish time > absDeadline, it's a miss reported at t.
        // Also, if at time t == absDeadline, job still has remaining > 0 (even if not chosen
        // because higher priority running), it's definitely a miss. Report at t.
        // Also, if a job is not finished and its absDeadline < t, it already missed
        // (shouldn't happen if we report on time, but be safe).

        // Execute
        if (chosen >= 0) {
            Job& j = jobs[chosen];
            j.remaining -= 1;
            timeline[t].runningTask = tasks[j.taskIdx].name;
            if (j.remaining == 0) {
                finished[chosen] = true;
                long finishTime = t + 1;
                if (finishTime > j.absDeadline) {
                    // miss, report at absDeadline (which is <= t)
                    // Since finishTime = t+1 > absDeadline, absDeadline <= t.
                    // If absDeadline == t, report at t. If absDeadline < t (shouldn't
                    // normally happen with correct scheduling), report at absDeadline.
                    // We'll report at absDeadline to be safe, but that may be in the past.
                    // For safety, if absDeadline <= t, report at t.
                    long reportTime = j.absDeadline;
                    if (reportTime < t) reportTime = t; // past report cannot be undone; report now
                    if (reportTime >= 0 && reportTime < hyper) {
                        if (!j.missReported) {
                            j.missReported = true;
                            timeline[reportTime].misses.push_back(tasks[j.taskIdx].name);
                            schedulable = false;
                        }
                    }
                }
            }
        } else {
            // idle
            timeline[t].runningTask = "";
        }

        // Also check any job whose absDeadline == t is still unfinished (remaining > 0)
        // and hasn't been reported. This handles the case where a job is preempted and
        // definitely cannot finish by deadline.
        for (size_t k = 0; k < jobs.size(); k++) {
            if (finished[k]) continue;
            Job& j = jobs[k];
            if (j.missReported) continue;
            if (j.release > t) continue;
            if (j.absDeadline == t && j.remaining > 0) {
                // Must finish by end of cycle t-1; still has work -> miss
                j.missReported = true;
                timeline[t].misses.push_back(tasks[j.taskIdx].name);
                schedulable = false;
            }
        }
    }

    // Write output
    std::ofstream fout(outFile);
    if (!fout.is_open()) {
        std::cerr << "Error: cannot open output file " << outFile << "\n";
        return;
    }

    fout << (isRM ? "RM" : "EDF") << "\n";
    fout << (schedulable ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    fout << "U = " << std::fixed << std::setprecision(3) << U << "\n";
    fout << "UB = " << std::fixed << std::setprecision(3) << UB << "\n";
    fout << "HYPERPERIOD = " << hyper << " \n";
    fout << "\n";

    for (long t = 0; t < hyper; t++) {
        fout << t << " " << timeline[t].runningTask << " ";
        // sort misses by task name
        std::vector<std::string> ms = timeline[t].misses;
        std::sort(ms.begin(), ms.end());
        for (auto& m : ms) {
            fout << "DEADLINE_MISS(" << m << ") ";
        }
        fout << "\n";
    }
}

int main(int argc, char** argv) {
    std::string inputFile, outputFile, algo;

    for (int i = 1; i < argc; i++) {
        std::string arg = argv[i];
        if (arg == "-i" && i + 1 < argc) { inputFile = argv[++i]; }
        else if (arg == "-e" && i + 1 < argc) { algo = argv[++i]; }
        else if (arg == "-o" && i + 1 < argc) { outputFile = argv[++i]; }
        else {
            std::cerr << "Unknown argument: " << arg << "\n";
            return 1;
        }
    }

    if (inputFile.empty() || algo.empty() || outputFile.empty()) {
        std::cerr << "Usage: ./sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }

    std::vector<Task> tasks;
    if (!parseInput(inputFile, tasks)) return 1;

    simulate(tasks, algo, outputFile);
    return 0;
}
```

**Makefile**

```make
CXX = g++
CXXFLAGS = -O2 -std=c++17 -Wall

TARGET = sched
SRC = sched.cpp

all: $(TARGET)

$(TARGET): $(SRC)
	$(CXX) $(CXXFLAGS) -o $(TARGET) $(SRC)

clean:
	rm -f $(TARGET)

.PHONY: all clean
```

**taskset.1.txt** (for reference/testing, not part of the deliverable but useful)

Actually, since you provided the task files inline, the build just needs `sched` to consume files given via `-i`. I'll include them for convenience:

**taskset.1.txt**

```
T1, 0, 4, 1, 4
T2, 0, 6, 2, 6
T3, 0, 8, 2, 8
```

**taskset.2.txt**

```
T1, 0, 4, 1, 4
T2, 0, 5, 2, 5
T3, 0, 7, 2, 7
```

**Build & run:**

```
make
./sched -i taskset.1.txt -e rm  -o out_rm1.txt
./sched -i taskset.1.txt -e edf -o out_edf1.txt
./sched -i taskset.2.txt -e rm  -o out_rm2.txt
```

**Expected output for taskset.1 RM:**

```
RM
SCHEDULABLE
U = 0.833
UB = 0.780
HYPERPERIOD = 24 

0 T1 
1 T2 
2 T2 
3 T3 
4 T1 
5 T3 
6 T2 
7 T2 
8 T1 
9 T3 
10 T3 
11 
12 T1 
13 T2 
14 T2 
15 
16 T1 
17 T3 
18 T2 
19 T2 
20 T1 
21 T3 
22 
23 
```

**Expected output for taskset.1 EDF** matches the spec. **For taskset.2 RM**, the first miss appears at cycle 7 with `DEADLINE_MISS(T3)`, matching the spec's example.
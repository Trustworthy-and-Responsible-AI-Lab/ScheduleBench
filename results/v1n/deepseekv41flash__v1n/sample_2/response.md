# Assumptions
- A task is schedulable *analytically* if:
  - RM: Liu & Layland bound `n*(2^(1/n)-1)` OR response-time analysis passes if U > UB (I'll do exact RTA on RM to report SCHEDULABLE/NOT SCHEDULABLE accurately).
  - EDF: U ≤ 1.0.
- Simulation runs one full hyperperiod starting at time 0.
- Ties broken by: RM → lower priority number (already assigned by shorter period), then task name; EDF → earlier deadline, then task name.
- Deadline miss is reported at the cycle when the deadline expires (release + deadline), i.e., cycle index equal to released_time + deadline.
- We use discrete time units (one job runs per tick for `c` consecutive ticks).

I'll implement in C++ for clean priority queues and easy parsing.

**Makefile**

```makefile
CXX = g++
CXXFLAGS = -O2 -Wall -std=c++17

all: sched

sched: sched.cpp
	$(CXX) $(CXXFLAGS) -o sched sched.cpp

clean:
	rm -f sched

.PHONY: all clean
```

**sched.cpp**

```cpp
// Real-Time Scheduler Simulator: RM and EDF
// Assumptions:
//  - Single core, discrete time units (1 job runs per tick).
//  - Simulation starts at t=0, runs for one hyperperiod.
//  - RM tie-break: shorter period wins (already encoded via priority), then task name.
//  - EDF tie-break: earlier absolute deadline, then task name.
//  - Schedulability check: RM uses utilization bound AND exact RTA (RTA is authoritative).
//                          EDF uses U <= 1.0.
//  - Deadline miss printed at tick == release + deadline.
#include <bits/stdc++.h>
using namespace std;

struct Task {
    string name;
    long long phase;
    long long period;
    long long wcet;
    long long deadline;
};

struct Job {
    int taskIdx;
    string name;
    long long release;
    long long absDeadline;
    long long remaining;
    long long period;   // for RM priority (shorter = higher)
};

static string trim(const string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    if (a == string::npos) return "";
    size_t b = s.find_last_not_of(" \t\r\n");
    return s.substr(a, b - a + 1);
}

static vector<string> splitCSV(const string& line) {
    vector<string> out;
    stringstream ss(line);
    string tok;
    while (getline(ss, tok, ',')) out.push_back(trim(tok));
    return out;
}

static long long gcdll(long long a, long long b) {
    while (b) { long long t = a % b; a = b; b = t; }
    return a;
}
static long long lcmll(long long a, long long b) {
    if (a == 0 || b == 0) return 0;
    return a / gcdll(a, b) * b;
}

// Exact Response Time Analysis for RM (priority order: shorter period = higher prio)
// Task i is schedulable iff R_i <= D_i, where
// R = C_i + sum_{j in hp(i)} ceil(R / T_j) * C_j
static bool rtaSchedulable(const vector<Task>& tasks) {
    int n = tasks.size();
    // order by period ascending (RM priority)
    vector<int> order(n);
    iota(order.begin(), order.end(), 0);
    stable_sort(order.begin(), order.end(), [&](int a, int b){
        if (tasks[a].period != tasks[b].period) return tasks[a].period < tasks[b].period;
        return tasks[a].name < tasks[b].name;
    });
    for (int idx = 0; idx < n; ++idx) {
        int i = order[idx];
        long long C = tasks[i].wcet;
        long long D = tasks[i].deadline;
        long long R = C;
        // iterate until fixed point or exceeds D
        while (true) {
            long long sum = C;
            for (int k = 0; k < idx; ++k) {
                int j = order[k];
                sum += ((R + tasks[j].period - 1) / tasks[j].period) * tasks[j].wcet;
            }
            if (sum == R) break;
            R = sum;
            if (R > D) return false;
        }
        if (R > D) return false;
    }
    return true;
}

int main(int argc, char** argv) {
    string inFile, outFile, algo;
    for (int i = 1; i < argc; ++i) {
        string a = argv[i];
        if (a == "-i" && i + 1 < argc) inFile = argv[++i];
        else if (a == "-e" && i + 1 < argc) algo = argv[++i];
        else if (a == "-o" && i + 1 < argc) outFile = argv[++i];
    }
    if (inFile.empty() || outFile.empty() || algo.empty()) {
        cerr << "usage: sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }
    // normalize algorithm
    for (auto& c : algo) c = tolower(c);
    bool isRM = (algo == "rm");
    bool isEDF = (algo == "edf");
    if (!isRM && !isEDF) {
        cerr << "unknown algorithm: " << algo << "\n";
        return 1;
    }

    ifstream fin(inFile);
    if (!fin) { cerr << "cannot open input\n"; return 1; }

    vector<Task> tasks;
    string line;
    while (getline(fin, line)) {
        string t = trim(line);
        if (t.empty()) continue;
        auto parts = splitCSV(t);
        if (parts.size() < 5) continue;
        Task task;
        task.name = parts[0];
        task.phase = stoll(parts[1]);
        task.period = stoll(parts[2]);
        task.wcet = stoll(parts[3]);
        task.deadline = stoll(parts[4]);
        tasks.push_back(task);
    }
    int n = tasks.size();

    // Utilization
    double U = 0.0;
    for (auto& t : tasks) U += (double)t.wcet / (double)t.period;

    // Utilization bound (RM)
    double UB = 1.0;
    if (isRM && n > 0) {
        UB = (double)n * (pow(2.0, 1.0 / (double)n) - 1.0);
    }

    // Hyperperiod
    long long H = 1;
    for (auto& t : tasks) H = lcmll(H, t.period);
    if (H <= 0) H = 1;

    // Schedulability
    bool sched;
    if (isRM) {
        // RTA is the exact test; UB is only sufficient.
        sched = rtaSchedulable(tasks);
    } else {
        sched = (U <= 1.0 + 1e-9);
    }

    // Build jobs: release at phase + k*period for release < H
    vector<Job> pending; // not yet released
    for (int i = 0; i < n; ++i) {
        long long t0 = tasks[i].phase;
        while (t0 < H) {
            Job j;
            j.taskIdx = i;
            j.name = tasks[i].name;
            j.release = t0;
            j.absDeadline = t0 + tasks[i].deadline;
            j.remaining = tasks[i].wcet;
            j.period = tasks[i].period;
            pending.push_back(j);
            t0 += tasks[i].period;
        }
    }
    // sort pending by release (any order needed?)
    sort(pending.begin(), pending.end(), [](const Job& a, const Job& b){
        if (a.release != b.release) return a.release < b.release;
        return a.name < b.name;
    });

    // Simulation
    // ready comparator depending on algorithm
    auto cmpRM = [](const Job* a, const Job* b) {
        // returns true if a has LOWER priority than b (so b comes first in pq)
        if (a->period != b->period) return a->period > b->period; // higher period = lower prio
        return a->name > b->name;
    };
    auto cmpEDF = [](const Job* a, const Job* b) {
        if (a->absDeadline != b->absDeadline) return a->absDeadline > b->absDeadline;
        return a->name > b->name;
    };

    vector<long long> remainingDeadlines; // not used
    // Keep all jobs list alive
    list<Job> allJobs;
    for (auto& j : pending) allJobs.push_back(j);

    // We need pointers to jobs. Since list nodes are stable, gather pointers.
    vector<Job*> jobPtrs;
    jobPtrs.reserve(allJobs.size());
    for (auto& j : allJobs) jobPtrs.push_back(&j);

    // Sort jobPtrs by release for release schedule
    sort(jobPtrs.begin(), jobPtrs.end(), [](Job* a, Job* b){
        if (a->release != b->release) return a->release < b->release;
        return a->name < b->name;
    });

    // Ready priority queue (min-heap based on comparator returning "a lower than b")
    priority_queue<Job*, vector<Job*>, decltype(cmpRM)> readyRM(cmpRM);
    priority_queue<Job*, vector<Job*>, decltype(cmpEDF)> readyEDF(cmpEDF);

    size_t relIdx = 0;
    // Track completed jobs to detect misses. We'll just track remaining.
    // Deadline miss detection: at each tick t, before scheduling, check any job
    // whose absDeadline == t and remaining > 0 -> miss.
    // But the reference output prints miss at the tick where the deadline expires,
    // even if a job would be running? In our examples the miss appears at t=7 for T3
    // whose deadline is 7 and remaining was >0 at start of tick 7.
    // Actually looking at example taskset.2: at t=7 T3 finished 2 ticks? Let's check.
    // T3 release 0, C=2, D=7. t0..t3 occupied, t4 T1, t5 T2, t6 T2, t7: T3 still owes?
    // Yes remaining >0 at start of t7 -> miss reported at t7, but T3 also runs at t7.
    // The reference shows "7 T3  DEADLINE_MISS(T3)" so miss is detected at tick t
    // if absDeadline == t and the job still needs to run (remaining > 0 BEFORE scheduling).
    // We print miss for jobs whose deadline == t and remaining > 0.

    // Output
    ostringstream out;
    out << (isRM ? "RM" : "EDF") << "\n";
    out << (sched ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    out << fixed << setprecision(3);
    out << "U = " << U << "\n";
    out << "UB = " << UB << "\n";
    out << "HYPERPERIOD = " << H << " \n";
    out << "\n";

    for (long long t = 0; t < H; ++t) {
        // release jobs at time t
        while (relIdx < jobPtrs.size() && jobPtrs[relIdx]->release == t) {
            if (isRM) readyRM.push(jobPtrs[relIdx]);
            else readyEDF.push(jobPtrs[relIdx]);
            relIdx++;
        }

        // Detect deadline misses AT time t (deadline == t and remaining > 0)
        vector<string> misses;
        for (auto* j : jobPtrs) {
            if (j->absDeadline == t && j->remaining > 0) {
                misses.push_back(j->name);
            }
        }
        sort(misses.begin(), misses.end());

        // Choose next job
        string running = "";
        if (isRM) {
            while (!readyRM.empty() && readyRM.top()->remaining <= 0) readyRM.pop();
            if (!readyRM.empty()) {
                Job* j = readyRM.top();
                running = j->name;
                j->remaining--;
                // Do NOT pop if remaining > 0 (will re-check next tick)
                if (j->remaining <= 0) readyRM.pop();
            }
        } else {
            while (!readyEDF.empty() && readyEDF.top()->remaining <= 0) readyEDF.pop();
            if (!readyEDF.empty()) {
                Job* j = readyEDF.top();
                running = j->name;
                j->remaining--;
                if (j->remaining <= 0) readyEDF.pop();
            }
        }

        out << t << " " << running << " ";
        for (auto& m : misses) out << "DEADLINE_MISS(" << m << ") ";
        out << "\n";
    }

    ofstream fout(outFile);
    if (!fout) { cerr << "cannot open output\n"; return 1; }
    fout << out.str();
    fout.close();
    return 0;
}
```
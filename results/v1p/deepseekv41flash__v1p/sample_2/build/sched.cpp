// Real-Time Scheduler Simulator: RM and EDF
// Assumptions (spec ambiguities):
//  * EDF tie-break within same deadline: earlier release (FIFO) wins; this
//    matches the provided example where at t=4, T3 (rel 0, d 8) runs before
//    T1 (rel 4, d 8).
//  * RM tie-break: shorter period, then shorter deadline, then earlier
//    release, then name.
//  * A job missing its absolute deadline D is reported at tick D if the job
//    has not completed by the start of tick D.
//  * Output lines use a single space between fields (per spec template).
//  * If all phases are 0, RM uses RTA (exact for d<=p) and EDF uses U<=1
//    (with PDA when d<p). With non-zero phases, we verify via simulation up
//    to max_phase + 2*H (per spec's guidance); display is one hyperperiod.

#include <bits/stdc++.h>
using namespace std;

struct Task {
    string name;
    long long phase, period, exec, deadline;
    int idx;
};

struct Job {
    int taskIdx;
    long long release;
    long long deadline;   // absolute
    long long remaining;
    long long jobIndex;
    bool missed = false;
};

static long long gcdll(long long a, long long b){ while (b){ long long t = a % b; a = b; b = t; } return a < 0 ? -a : a; }
static long long lcmll(long long a, long long b){ return a / gcdll(a, b) * b; }

static string trim(const string& x){
    size_t s = x.find_first_not_of(" \t\r\n");
    if (s == string::npos) return "";
    size_t e = x.find_last_not_of(" \t\r\n");
    return x.substr(s, e - s + 1);
}

static bool parseInput(const string& fname, vector<Task>& tasks){
    ifstream fin(fname);
    if (!fin){ cerr << "Cannot open " << fname << "\n"; return false; }
    string line;
    int idx = 0;
    while (getline(fin, line)){
        string t = trim(line);
        if (t.empty()) continue;
        vector<string> toks;
        stringstream ss(t);
        string s;
        while (getline(ss, s, ',')) toks.push_back(trim(s));
        if (toks.size() < 5) continue;
        Task T;
        T.name = toks[0];
        T.phase = stoll(toks[1]);
        T.period = stoll(toks[2]);
        T.exec = stoll(toks[3]);
        T.deadline = stoll(toks[4]);
        T.idx = idx++;
        tasks.push_back(T);
    }
    return !tasks.empty();
}

static bool rtaRM(const vector<Task>& tasks){
    int n = tasks.size();
    vector<int> order(n);
    iota(order.begin(), order.end(), 0);
    sort(order.begin(), order.end(), [&](int a, int b){
        if (tasks[a].period != tasks[b].period) return tasks[a].period < tasks[b].period;
        if (tasks[a].deadline != tasks[b].deadline) return tasks[a].deadline < tasks[b].deadline;
        if (tasks[a].phase != tasks[b].phase) return tasks[a].phase < tasks[b].phase;
        return tasks[a].name < tasks[b].name;
    });
    for (int k = 0; k < n; ++k){
        int i = order[k];
        long long R = tasks[i].exec;
        for (int it = 0; it < 1000000; ++it){
            long long nR = tasks[i].exec;
            for (int m = 0; m < k; ++m){
                int j = order[m];
                nR += ((R + tasks[j].period - 1) / tasks[j].period) * tasks[j].exec;
            }
            if (nR == R) break;
            R = nR;
            if (R > (long long)1e15) return false;
        }
        if (R > tasks[i].deadline) return false;
    }
    return true;
}

static bool edfPDA(const vector<Task>& tasks){
    long long L = 0;
    for (auto& t : tasks) L += t.exec;
    if (L == 0) return true;
    for (int it = 0; it < 1000000; ++it){
        long long nL = 0;
        for (auto& t : tasks) nL += ((L + t.period - 1) / t.period) * t.exec;
        if (nL == L) break;
        L = nL;
        if (L > (long long)1e15) return false;
    }
    set<long long> deadlines;
    for (auto& t : tasks){
        long long rel = 0;
        while (rel + t.deadline <= L){
            deadlines.insert(rel + t.deadline);
            rel += t.period;
        }
    }
    for (long long tt : deadlines){
        long long demand = 0;
        for (auto& task : tasks){
            if (tt >= task.deadline){
                long long k = (tt - task.deadline) / task.period;
                demand += (k + 1) * task.exec;
            }
        }
        if (demand > tt) return false;
    }
    return true;
}

// Core simulation. If track==true, records timeline (size = simLen) and
// misses map; otherwise just tracks anyMiss.
struct SimOutput {
    vector<string> timeline;
    map<long long, vector<string>> misses;
    bool anyMiss = false;
};

static SimOutput simulate(const vector<Task>& tasks, int algo, long long simLen, bool track){
    SimOutput out;
    if (track) out.timeline.assign(simLen, "");

    int n = tasks.size();
    vector<Job> jobs;
    vector<vector<int>> jobsAtTime(simLen);

    for (int i = 0; i < n; ++i){
        const Task& t = tasks[i];
        if (t.period <= 0) continue;
        long long rel = t.phase;
        long long k = 0;
        while (rel < simLen){
            Job j;
            j.taskIdx = i;
            j.release = rel;
            j.deadline = rel + t.deadline;
            j.remaining = t.exec;
            j.jobIndex = k;
            jobsAtTime[rel].push_back((int)jobs.size());
            jobs.push_back(j);
            rel += t.period;
            ++k;
        }
    }

    auto hp = [&](int ai, int bi) -> bool {
        // returns true if job ai has strictly higher priority than bi
        const Job& a = jobs[ai]; const Job& b = jobs[bi];
        const Task& ta = tasks[a.taskIdx]; const Task& tb = tasks[b.taskIdx];
        if (algo == 0){
            // RM
            if (ta.period != tb.period) return ta.period < tb.period;
            if (ta.deadline != tb.deadline) return ta.deadline < tb.deadline;
            if (a.release != b.release) return a.release < b.release;
            if (ta.name != tb.name) return ta.name < tb.name;
            return a.jobIndex < b.jobIndex;
        } else {
            // EDF
            if (a.deadline != b.deadline) return a.deadline < b.deadline;
            if (a.release != b.release) return a.release < b.release;
            if (ta.name != tb.name) return ta.name < tb.name;
            return a.jobIndex < b.jobIndex;
        }
    };

    vector<int> active;
    for (long long t = 0; t < simLen; ++t){
        for (int ji : jobsAtTime[t]) active.push_back(ji);

        // Check misses for jobs whose deadline == t and still not finished
        vector<string> missedNames;
        for (int ji : active){
            Job& j = jobs[ji];
            if (j.deadline == t && j.remaining > 0 && !j.missed){
                j.missed = true;
                out.anyMiss = true;
                missedNames.push_back(tasks[j.taskIdx].name);
            }
        }
        if (!missedNames.empty()){
            sort(missedNames.begin(), missedNames.end());
            missedNames.erase(unique(missedNames.begin(), missedNames.end()), missedNames.end());
            if (track) out.misses[t] = missedNames;
        }

        if (!active.empty()){
            int best = active[0];
            for (size_t i = 1; i < active.size(); ++i){
                if (hp(active[i], best)) best = active[i];
            }
            Job& j = jobs[best];
            if (track) out.timeline[t] = tasks[j.taskIdx].name;
            if (j.remaining > 0) --j.remaining;
            if (j.remaining == 0){
                active.erase(remove(active.begin(), active.end(), best), active.end());
            }
        }
    }
    return out;
}

int main(int argc, char** argv){
    string inFile, algoStr, outFile;
    for (int i = 1; i < argc; ++i){
        string a = argv[i];
        if (a == "-i" && i + 1 < argc) inFile = argv[++i];
        else if (a == "-e" && i + 1 < argc) algoStr = argv[++i];
        else if (a == "-o" && i + 1 < argc) outFile = argv[++i];
    }
    if (inFile.empty() || algoStr.empty() || outFile.empty()){
        cerr << "Usage: sched -i <input> -e <rm|edf> -o <output>\n";
        return 1;
    }
    int algo;
    if (algoStr == "rm") algo = 0;
    else if (algoStr == "edf") algo = 1;
    else { cerr << "Unknown algorithm: " << algoStr << "\n"; return 1; }

    vector<Task> tasks;
    if (!parseInput(inFile, tasks)) return 1;
    int n = tasks.size();

    double U = 0.0;
    for (auto& t : tasks) U += (double)t.exec / (double)t.period;
    long long H = 1;
    for (auto& t : tasks) H = lcmll(H, t.period);

    bool allZeroPhase = true;
    for (auto& t : tasks) if (t.phase != 0){ allZeroPhase = false; break; }
    bool allImplicit = true;
    for (auto& t : tasks) if (t.deadline != t.period){ allImplicit = false; break; }

    bool schedOK = false;
    if (algo == 0){
        if (allZeroPhase){
            schedOK = rtaRM(tasks);
        } else {
            long long maxPhase = 0;
            for (auto& t : tasks) maxPhase = max(maxPhase, t.phase);
            long long simLen = maxPhase + 2 * H + 1;
            SimOutput so = simulate(tasks, algo, simLen, false);
            schedOK = !so.anyMiss;
        }
    } else {
        if (allZeroPhase){
            if (allImplicit){
                schedOK = (U <= 1.0 + 1e-9);
            } else {
                schedOK = (U <= 1.0 + 1e-9) && edfPDA(tasks);
            }
        } else {
            long long maxPhase = 0;
            for (auto& t : tasks) maxPhase = max(maxPhase, t.phase);
            long long simLen = maxPhase + 2 * H + 1;
            SimOutput so = simulate(tasks, algo, simLen, false);
            schedOK = !so.anyMiss;
        }
    }

    SimOutput disp = simulate(tasks, algo, H, true);

    ofstream fout(outFile);
    if (!fout){ cerr << "Cannot open " << outFile << "\n"; return 1; }

    ostringstream oss;
    oss << (algo == 0 ? "RM" : "EDF") << "\n";
    oss << (schedOK ? "SCHEDULABLE" : "NOT SCHEDULABLE") << "\n";
    oss << "U = " << fixed << setprecision(3) << U << "\n";
    if (algo == 0){
        double UB = (double)n * (pow(2.0, 1.0 / n) - 1.0);
        oss << "UB = " << fixed << setprecision(3) << UB << "\n";
    } else {
        oss << "UB = 1.0\n";
    }
    oss << "HYPERPERIOD = " << H << " \n";
    oss << "\n";

    for (long long t = 0; t < H; ++t){
        oss << t << " ";
        const string& tn = disp.timeline[t];
        if (!tn.empty()) oss << tn << " ";
        auto it = disp.misses.find(t);
        if (it != disp.misses.end()){
            for (auto& nm : it->second){
                if (!tn.empty()) oss << " "; // two spaces when task present
                oss << "DEADLINE_MISS(" << nm << ") ";
                // only add extra space before first miss; subsequent only once
                // Actually keep uniform: one "  DEADLINE_MISS(...)" per miss
            }
        }
        oss << "\n";
    }
    fout << oss.str();
    return 0;
}

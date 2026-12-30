"""
Run the experiment for one spec arm: generate N programs per model, then
build and run each on the evaluation suite.

    schedulebench run --spec v1                      # estimate
    schedulebench run --spec v1 --confirm            # run
    schedulebench run --spec v1 --confirm --only gpt6astra
    schedulebench score results/v1                     # tables

To score programs that already exist (written by an agent, a person, or
any other tool) instead of calling a model, name their directories:

    schedulebench run --program path/to/program --label my-agent

Phase 1, on the host: for every enabled model in models.json and every
sample, send the zero-shot prompt (prompt.py, built from
specs/<spec>/) and save prompt.txt, response.md, the extracted
files and meta.json under <out>/<model>__<spec>/sample_<k>/. API calls run
concurrently (--gen-workers); a failed call is recorded in meta.json and
retried on the next run. A saved response is reused, but only if it was
generated from the same prompt bytes.

Phase 2, by default in the pinned Linux container (docker/Dockerfile)
so the program meets the environment the prompt promises: build the
program (build.json records the toolchain), run it on every case of the
suite in parallel shards, compare with the expected files
(evaluate.py), and write metrics.csv. Each shard writes its own
CSV atomically, so an interrupted run resumes where it stopped. Output
traces are kept when they differ from the expected file (and for a fixed
1% of the rest). --host-build skips the container (debugging only).
"""

import argparse
import csv
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from schedulebench import evaluate, extract, paths, prompt as prompt_mod

IMAGE = "schedulebench"
DEFAULT_SAMPLES = 5
RETAIN_SEED = 20260819
RETAIN_PASS_RATE = 0.01
CSV_COLUMNS = ["label", "sample", "status", "shard", "taskset", "algo",
               "exit_code", "categories", "pass_raw", "pass_normalized",
               "trace_retained"]


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def workers():
    return min(14, os.cpu_count() or 4)


def load_models(path, only=None):
    """Enabled models, or exactly the ones named (enabled or not)."""
    with open(path) as f:
        models = json.load(f)["models"]
    if not only:
        return [m for m in models if m.get("enabled", True)]
    missing = set(only) - {m["label"] for m in models}
    if missing:
        raise SystemExit(f"unknown models: {sorted(missing)}")
    return [m for m in models if m["label"] in only]


# ---- phase 1: generation (host) ---------------------------------------------

def generate_sample(model, spec, n, out_root, prompt, adapters):
    """Obtain one program. Returns (sample_dir, meta)."""
    label = f"{model['label']}__{spec}"
    sample_dir = os.path.join(out_root, label, f"sample_{n}")
    os.makedirs(sample_dir, exist_ok=True)
    meta_path = os.path.join(sample_dir, "meta.json")
    if os.path.exists(meta_path):
        with open(meta_path) as f:
            meta = json.load(f)
        if meta.get("source") == "api":
            return sample_dir, meta

    psha = prompt_mod.sha256(prompt)
    base = {"label": label, "sample": n, "spec_version": spec,
            "model_id": model["model_id"], "provider": model["provider"],
            "max_tokens": model.get("max_tokens", 64000),
            "base_url": model.get("base_url"),
            "request": model.get("request", {}), "prompt_sha256": psha}
    saved = os.path.join(sample_dir, "response.md")
    saved_prompt = os.path.join(sample_dir, "prompt.txt")
    if os.path.exists(saved) and os.path.exists(saved_prompt):
        with open(saved_prompt, encoding="utf-8") as f:
            if prompt_mod.sha256(f.read()) != psha:
                raise SystemExit(f"{sample_dir}: response.md was generated "
                                 f"from a different prompt; move it away")
    prompt_mod.save(prompt, sample_dir)

    def done(meta):
        meta["timestamp"] = now()
        with open(meta_path, "w") as f:
            json.dump(meta, f, indent=2)
        return sample_dir, meta

    if os.path.exists(saved):
        with open(saved, encoding="utf-8", errors="replace") as f:
            text = f.read()
        api_meta = {"source": "reused saved response.md"}
    else:
        key_env = model.get("api_key_env")      # none for a local server
        key = os.environ.get(key_env, "") if key_env else ""
        if key_env and not key and model["provider"] != "mock":
            return done(base | {"source": "unavailable",
                                "reason": f"{key_env} not set"})
        adapter = adapters.build_adapter(
            model["provider"], model["model_id"], key, base["max_tokens"],
            model.get("base_url"), model.get("request"))
        t0 = time.time()
        try:
            text, api_meta = adapter.generate(prompt, [])
        except Exception as e:      # one failed call must not abort the run
            return done(base | {"source": "generation_failed",
                                "reason": f"{type(e).__name__}: {e}"[:500]})
        api_meta["seconds"] = round(time.time() - t0, 1)
        with open(saved, "w", encoding="utf-8", errors="replace") as f:
            f.write(text)
    files = extract.extract_files(text, os.path.join(sample_dir, "build"))
    return done(base | {"source": "api", "api_meta": api_meta,
                        "files": sorted(files)})


# ---- programs that already exist ---------------------------------------------

BINARY_MAGIC = (b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe",
                b"\xca\xfe\xba\xbe", b"MZ")
SKIP_SUFFIXES = (".o", ".obj", ".pyc", ".exe")


def program_sources(directory):
    """{relative name: bytes} of a program directory, without hidden files,
    object files and executables: every program is built from source here."""
    files = {}
    for base, dirs, names in os.walk(directory):
        dirs[:] = sorted(d for d in dirs
                         if not d.startswith(".") and d != "__pycache__")
        for name in sorted(names):
            path = os.path.join(base, name)
            if name.startswith(".") or name.endswith(SKIP_SUFFIXES):
                continue
            with open(path, "rb") as f:
                body = f.read()
            if not body.startswith(BINARY_MAGIC):
                files[os.path.relpath(path, directory).replace(os.sep, "/")] = body
    return files


def import_program(directory, label, spec, n, out_root):
    """Set up sample n of `label` from a program directory. Results of an
    earlier import are kept only if the sources are the same."""
    if not os.path.isdir(directory):
        raise SystemExit(f"{directory} is not a directory")
    files = program_sources(directory)
    if not files:
        raise SystemExit(f"{directory} holds no source files")
    h = hashlib.sha256()
    for name, body in sorted(files.items()):
        h.update(f"{name}\0{len(body)}\0".encode() + body)
    sha = h.hexdigest()
    sample_dir = os.path.join(out_root, f"{label}__{spec}", f"sample_{n}")
    meta_path = os.path.join(sample_dir, "meta.json")
    if os.path.exists(meta_path):
        with open(meta_path) as f:
            meta = json.load(f)
        if meta.get("source") != "program":
            raise SystemExit(f"{sample_dir} holds a generated program; "
                             f"choose another --label")
        if meta.get("program_sha256") == sha:
            return sample_dir, meta
        shutil.rmtree(sample_dir)
    for name, body in files.items():
        path = os.path.join(sample_dir, "build", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(body)
    meta = {"label": f"{label}__{spec}", "sample": n, "spec_version": spec,
            "source": "program", "program_sha256": sha,
            "files": sorted(files), "timestamp": now()}
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2)
    return sample_dir, meta


# ---- phase 2: build and evaluate (container) --------------------------------

def host_build(files, workdir):
    """extract.build, with the run command made absolute: programs are run
    from per-shard working directories."""
    record = extract.build(files, workdir)
    prefix = record["run_prefix"]
    if prefix and prefix[0] == "./sched":
        record["run_prefix"] = [os.path.join(workdir, "sched")]
    elif prefix and prefix[0] == "python3":
        record["run_prefix"] = [sys.executable] + [
            os.path.join(workdir, a) for a in prefix[1:]]
    return record


def shard_list(taskset_root):
    return sorted(d for d in os.listdir(taskset_root)
                  if os.path.isdir(os.path.join(taskset_root, d)))


def shard_cases(taskset_root, shard):
    """[(index, algo)] exactly as evaluate_all walks them."""
    folder = os.path.join(taskset_root, shard, "extended_tasksets")
    return [(index, algo) for index, _ in evaluate.find_inputs(folder)
            for algo in ("rm", "edf")
            if evaluate.find_expected(folder, algo, index)]


def write_shard_csv(sample_dir, shard, rows):
    """Atomic per-shard checkpoint: presence of the file = shard done."""
    shard_dir = os.path.join(sample_dir, "shards")
    os.makedirs(shard_dir, exist_ok=True)
    tmp = os.path.join(shard_dir, f"{shard}.csv.tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, os.path.join(shard_dir, f"{shard}.csv"))


def process_shard(job):
    """Run one shard for one sample; keep differing traces."""
    label, n, shard = job["label"], job["sample"], job["shard"]
    sample_dir, t0 = job["sample_dir"], time.time()
    wk = os.path.join(sample_dir, "eval", shard)
    os.makedirs(wk, exist_ok=True)
    ev_rows, _ = evaluate.evaluate_all(
        job["run_prefix"], wk, os.path.join(job["taskset_root"], shard))
    retain_dir = os.path.join(sample_dir, "retained_traces", shard)
    rows = []
    for r in ev_rows:
        row = {"label": label, "sample": n, "shard": shard,
               "taskset": r["taskset"], "algo": r["algo"],
               "exit_code": r["exit_code"],
               "categories": ";".join(r["categories"]),
               "pass_raw": r["pass_raw"],
               "pass_normalized": r["pass_normalized"],
               "trace_retained": False}
        trace = os.path.join(wk, r["output_file"]) if r["output_file"] else None
        ok_run = r["ran"] and r["exit_code"] == 0
        row["status"] = "ok" if ok_run and trace else "no_output"
        if trace and os.path.exists(trace):
            keep = (not r["pass_raw"] or random.Random(
                f"{RETAIN_SEED}:{label}:{n}:{r['algo']}:{r['taskset']}"
            ).random() < RETAIN_PASS_RATE)
            if keep:
                os.makedirs(retain_dir, exist_ok=True)
                shutil.move(trace, os.path.join(retain_dir,
                                                os.path.basename(trace)))
                row["trace_retained"] = True
        rows.append(row)
    shutil.rmtree(wk, ignore_errors=True)
    try:
        os.rmdir(os.path.dirname(wk))
    except OSError:
        pass
    write_shard_csv(sample_dir, shard, rows)
    return {"shard": shard, "rows": len(rows),
            "seconds": round(time.time() - t0, 1)}


def build_failed_shard(job):
    rows = [{"label": job["label"], "sample": job["sample"],
             "shard": job["shard"], "taskset": idx, "algo": algo,
             "status": "build_failed", "exit_code": "", "categories": "",
             "pass_raw": False, "pass_normalized": False,
             "trace_retained": False}
            for idx, algo in shard_cases(job["taskset_root"], job["shard"])]
    write_shard_csv(job["sample_dir"], job["shard"], rows)
    return {"shard": job["shard"], "rows": len(rows), "seconds": 0.0}


def merge_shards(sample_dir, shards):
    path = os.path.join(sample_dir, "metrics.csv")
    n = 0
    with open(path + ".tmp", "w", newline="", encoding="utf-8") as out:
        w = csv.DictWriter(out, fieldnames=CSV_COLUMNS)
        w.writeheader()
        for shard in shards:
            with open(os.path.join(sample_dir, "shards", f"{shard}.csv"),
                      encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    w.writerow(row)
                    n += 1
    os.replace(path + ".tmp", path)
    return n


def clean_build_dir(build_dir, sources):
    """Remove everything but the extracted sources, so a build made
    elsewhere (another OS, an earlier run) is never reused."""
    for name in os.listdir(build_dir):
        if name in sources or any(s.startswith(name + "/") for s in sources):
            continue
        path = os.path.join(build_dir, name)
        shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)


def refresh_extraction(sample_dir, meta):
    """Re-extract the program from the saved response with the current
    extractor. If the files differ from the ones on disk (an extractor
    fix), replace them and drop this sample's results so it is evaluated
    again; the API is not called."""
    import tempfile
    with open(os.path.join(sample_dir, "response.md"), encoding="utf-8",
              errors="replace") as f:
        text = f.read()
    files_dir = os.path.join(sample_dir, "build")
    with tempfile.TemporaryDirectory() as tmp:
        fresh = {n: open(p, encoding="utf-8").read()
                 for n, p in extract.extract_files(text, tmp).items()}

    def current(name):
        path = os.path.join(files_dir, name)
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    if (set(fresh) == set(meta.get("files", []))
            and all(current(n) == v for n, v in fresh.items())):
        return meta
    shutil.rmtree(files_dir, ignore_errors=True)
    for name, body in fresh.items():
        path = os.path.join(files_dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as f:
            f.write(body)
    for stale in ("shards", "retained_traces"):
        shutil.rmtree(os.path.join(sample_dir, stale), ignore_errors=True)
    for stale in ("metrics.csv", "build.json"):
        if os.path.exists(os.path.join(sample_dir, stale)):
            os.remove(os.path.join(sample_dir, stale))
    meta = meta | {"files": sorted(fresh), "re_extracted": now()}
    with open(os.path.join(sample_dir, "meta.json"), "w") as f:
        json.dump(meta, f, indent=2)
    print(f"  {meta['label']}/sample_{meta['sample']}: re-extracted with the "
          f"current extractor; evaluating again")
    return meta


def evaluate_sample(sample_dir, taskset_root):
    sample_dir = os.path.abspath(sample_dir)
    taskset_root = os.path.abspath(taskset_root)
    with open(os.path.join(sample_dir, "meta.json")) as f:
        meta = json.load(f)
    if meta["source"] == "api":
        meta = refresh_extraction(sample_dir, meta)
    label, n = meta["label"], meta["sample"]
    files_dir = os.path.join(sample_dir, "build")
    clean_build_dir(files_dir, meta.get("files", []))
    build_rec = host_build(
        {f: os.path.join(files_dir, f) for f in meta.get("files", [])},
        files_dir)
    build_rec["runner"] = os.environ.get("SCHED_RUNNER", "host")
    with open(os.path.join(sample_dir, "build.json"), "w") as f:
        json.dump({k: v for k, v in build_rec.items() if k != "run_prefix"},
                  f, indent=2)

    shards = shard_list(taskset_root)
    todo = [s for s in shards if not os.path.exists(
        os.path.join(sample_dir, "shards", f"{s}.csv"))]
    worker = process_shard if build_rec["compiled"] else build_failed_shard
    if not build_rec["compiled"]:
        print(f"  {label}/sample_{n}: BUILD FAILED")
    jobs = [{"label": label, "sample": n, "shard": s, "sample_dir": sample_dir,
             "taskset_root": taskset_root,
             "run_prefix": build_rec["run_prefix"]} for s in todo]
    t0 = time.time()
    if jobs:
        with ProcessPoolExecutor(max_workers=workers()) as ex:
            list(ex.map(worker, jobs))
    rows = merge_shards(sample_dir, shards)
    print(f"  {label}/sample_{n}: {rows} cases "
          f"({len(todo)} shards run, {time.time() - t0:.0f}s)")


def ensure_image(rebuild=False):
    """Build the toolchain image if missing (or asked); return its id."""
    if (not shutil.which("docker") or
            subprocess.run(["docker", "info"], capture_output=True).returncode):
        raise SystemExit("Docker is not running. Start it, or use --host-build "
                         "to run the programs directly on this machine")
    have = subprocess.run(["docker", "image", "inspect", IMAGE],
                          capture_output=True).returncode == 0
    if rebuild or not have:
        print(f"building image {IMAGE} ...")
        subprocess.run(["docker", "build", "-t", IMAGE, paths.DOCKER], check=True)
    return subprocess.run(["docker", "image", "inspect", "-f", "{{.Id}}",
                           IMAGE], capture_output=True, text=True,
                          check=True).stdout.strip()


def docker_evaluate(sample_dir, taskset_root, image_id):
    """evaluate_sample inside the container; the repository is mounted at
    /repo and the image supplies only the toolchain."""
    rel = {}
    for name, path in (("sample", sample_dir), ("tasksets", taskset_root)):
        path = os.path.abspath(path)
        if os.path.commonpath([path, paths.ROOT]) != paths.ROOT:
            raise SystemExit(f"{name} must be inside {paths.ROOT} in docker mode")
        rel[name] = os.path.relpath(path, paths.ROOT)
    cmd = ["docker", "run", "--rm", "-v", f"{paths.ROOT}:/repo", "-w", "/repo",
           "-e", "PYTHONPATH=/repo/src", "-e", "PYTHONDONTWRITEBYTECODE=1",
           "-e", "SCHED_RUNNER=docker", "-e", f"SCHED_IMAGE_ID={image_id}"]
    if hasattr(os, "getuid"):
        cmd += ["--user", f"{os.getuid()}:{os.getgid()}"]
    cmd += [IMAGE, "python3", "-m", "schedulebench", "run",
            "--evaluate-sample", rel["sample"], "--tasksets", rel["tasksets"]]
    if subprocess.run(cmd).returncode != 0:
        raise SystemExit(f"container evaluation failed for {sample_dir}")


# ---- driver -------------------------------------------------------------------


def default_out(spec, taskset_root):
    """results/<spec>, or <suite>_<spec> for another suite, so that
    results on different suites never share a directory."""
    if os.path.abspath(taskset_root) == paths.SUITE:
        return os.path.join(paths.RESULTS, spec)
    suite = os.path.basename(os.path.dirname(os.path.abspath(taskset_root)))
    return os.path.join(paths.RESULTS, f"{suite}_{spec}")


def record_suite(out_root, taskset_root):
    """Remember which suite a run used: score.py finds its manifest here."""
    os.makedirs(out_root, exist_ok=True)
    path = os.path.join(out_root, "run.json")
    suite = os.path.relpath(os.path.abspath(taskset_root), paths.ROOT)
    if os.path.exists(path):
        with open(path) as f:
            before = json.load(f)["tasksets"]
        if before != suite:
            raise SystemExit(f"{out_root} holds results on {before}; "
                             f"use another --out for {suite}")
    with open(path, "w") as f:
        json.dump({"tasksets": suite}, f)


def evaluate_samples(samples, taskset_root, image_id):
    for sample_dir, meta in samples:
        if meta["source"] not in ("api", "program"):
            continue
        if image_id is None:
            evaluate_sample(sample_dir, taskset_root)
        else:
            docker_evaluate(sample_dir, taskset_root, image_id)


def estimate(models, spec, taskset_root, samples, out_root, models_path):
    shards = shard_list(taskset_root)
    cases = sum(len(shard_cases(taskset_root, s)) for s in shards)
    print(f"spec {spec}: {len(models)} models x {samples} samples; "
          f"{cases} cases per program in {len(shards)} shards; out {out_root}")
    def key(m):
        env = m.get("api_key_env")
        if not env or m["provider"] == "mock":
            return "no key needed"
        return f"key {env}: {'yes' if os.environ.get(env) else 'MISSING'}"
    for m in models:
        print(f"  {m['label']:16s} {m['model_id']:24s} {key(m)}")
    chosen = {m["label"] for m in models}
    with open(models_path) as f:
        others = [m for m in json.load(f)["models"] if m["label"] not in chosen]
    for m in others:
        print(f"  {m['label']:16s} {m['model_id']:24s} not selected; "
              f"{key(m)}")
    print(f"evaluation: about {samples * len(models) * cases * 0.15 / workers() / 60:.0f} "
          f"min on {workers()} workers (0.05-0.3 s per case), plus API time.")
    print("Add --confirm to run.")


def main():
    sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--spec", help="spec arm: a directory under specs")
    ap.add_argument("--tasksets", default=paths.SUITE)
    ap.add_argument("--out", help="default: results/<spec>, or "
                    "<suite>_<spec> with another --tasksets")
    ap.add_argument("--program", nargs="+", metavar="DIR",
                    help="score these program directories; calls no model")
    ap.add_argument("--label", help="with --program: the name in the tables")
    ap.add_argument("--models", default=paths.MODELS)
    ap.add_argument("--only", nargs="*", help="model labels")
    ap.add_argument("--samples", type=int, default=DEFAULT_SAMPLES)
    ap.add_argument("--gen-workers", type=int, default=4,
                    help="concurrent API calls")
    ap.add_argument("--confirm", action="store_true")
    ap.add_argument("--host-build", action="store_true",
                    help="build and run on this machine (debugging only)")
    ap.add_argument("--rebuild-image", action="store_true")
    ap.add_argument("--evaluate-sample", metavar="SAMPLE_DIR",
                    help="internal: what the container runs")
    args = ap.parse_args()

    if args.evaluate_sample:
        evaluate_sample(args.evaluate_sample, args.tasksets)
        return
    if args.program:
        if not args.label or "/" in args.label or "__" in args.label:
            raise SystemExit("--program needs --label NAME (without / or __)")
        args.spec = args.spec or "v1"
    if not args.spec or not os.path.isdir(os.path.join(paths.SPECS, args.spec)):
        raise SystemExit("--spec must name a directory under specs")
    out_root = os.path.abspath(args.out or default_out(args.spec, args.tasksets))
    if not os.path.isdir(args.tasksets):
        raise SystemExit(f"{args.tasksets} not found; generate the suite "
                         f"with generate.py")
    if args.program:
        record_suite(out_root, args.tasksets)
        image_id = None if args.host_build else ensure_image(args.rebuild_image)
        evaluate_samples([import_program(p, args.label, args.spec, n, out_root)
                          for n, p in enumerate(args.program)],
                         args.tasksets, image_id)
        print(f"done. Score with: schedulebench score {out_root}")
        return
    models = load_models(args.models, args.only)
    if not models:
        raise SystemExit("no models selected")
    if not args.confirm:
        estimate(models, args.spec, args.tasksets, args.samples, out_root,
                 args.models)
        return

    from schedulebench.adapters import providers as adapters
    prompt = prompt_mod.build_prompt(os.path.join(paths.SPECS, args.spec))
    record_suite(out_root, args.tasksets)
    image_id = None if args.host_build else ensure_image(args.rebuild_image)

    jobs = [(m, n) for m in models for n in range(args.samples)]
    print(f"phase 1: generating {len(jobs)} programs "
          f"({args.gen_workers} concurrent calls)")
    with ThreadPoolExecutor(max_workers=args.gen_workers) as ex:
        generated = list(ex.map(lambda j: generate_sample(
            j[0], args.spec, j[1], out_root, prompt, adapters), jobs))
    for sample_dir, meta in generated:
        print(f"  {meta['label']}/sample_{meta['sample']}: {meta['source']}"
              + (f" ({meta['reason']})" if meta.get("reason") else ""))

    print("phase 2: build and evaluate")
    evaluate_samples(generated, args.tasksets, image_id)
    print(f"done. Score with: schedulebench score {out_root}")


if __name__ == "__main__":
    main()

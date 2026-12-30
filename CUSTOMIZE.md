# Using ScheduleBench for your own work

Each part can be replaced on its own: the [model](#your-own-model), the
[program](#your-own-program), the [task sets](#your-own-task-sets) and the
[specification](#your-own-specification).

## Your own model

Add an entry to `models.json`:

```json
{
  "label": "mymodel",
  "provider": "openai_compatible",
  "model_id": "my-org/my-model",
  "base_url": "http://localhost:8000/v1",
  "max_tokens": 64000,
  "request": {},
  "enabled": false
}
```

- `provider` is `anthropic`, `openai`, `google`, or `openai_compatible` for
  any server with that API (vLLM, Ollama, OpenRouter, Hugging Face). For
  another API, add a subclass to `src/schedulebench/adapters/providers.py`.
- If the server needs a key, add `"api_key_env": "NAME_OF_THE_VARIABLE"`
  and set that environment variable.
- `request` is merged into the request body, for settings such as
  temperature or reasoning effort.

```bash
schedulebench run --spec v1 --only mymodel --confirm
schedulebench score results/v1
```

The model appears in the same table as the five models of the paper. The
default is five samples (`--samples`). Failed calls are retried on the next
run.

To check the setup without a model, use the built-in stub, which scores 0:

```bash
schedulebench run --spec v1 --only mock --samples 1 --confirm --out results/check
```

## Your own program

A program is a directory with source code and a Makefile that builds
`./sched`, or a single C, C++ or Python file (`sched.py`). It is called as
`./sched -i <input> -e rm|edf -o <output>`; the
[specification](specs/v1/readme.md) gives the file formats.

```bash
schedulebench run --program path/to/program --label my-agent
schedulebench score results/v1
```

Give several directories to score several attempts together. The sources are
copied and built in the container.

## Your own task sets

Put one task set per `.txt` file, one task per line, as
`name, phase, period, wcet, deadline` in integers:

```
T1, 0, 10, 4, 5
T2, 0, 10, 4, 5
```

```bash
schedulebench build-suite path/to/my_tasksets --name mine
schedulebench run --spec v1 --tasksets tasksets/mine/suite --only mymodel --confirm
schedulebench score results/mine_v1
```

`build-suite` computes the correct decisions and the expected outputs. It
also reports how many task sets pass `U <= 1` but are unschedulable under
EDF: a suite with none cannot expose a program that relies on that test.

The oracle covers one preemptive processor, independent periodic tasks, any
release offsets, and deadlines no longer than periods. For other task
models, replace `src/schedulebench/oracle.py` and the expected outputs that
`reference_sched.py` defines.

## Your own specification

Create `specs/<name>/` with a `readme.md` and, if you like, example task
sets. Every file in the directory becomes part of the prompt. Then run with
`--spec <name>`.

Keep the command line and the output format of `v1`, since the scoring reads
them. If your specification says that RM breaks ties between equal periods
by input order, add its name to `FIXES_TIE_RULE` in
`src/schedulebench/score.py`. Otherwise, RM cases whose decision depends on
that order are left out of the rates.

To compare two specifications model by model:

```bash
schedulebench compare results/v1 results/v1p
```

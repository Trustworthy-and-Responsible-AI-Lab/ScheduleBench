# ScheduleBench: Evaluating LLM-Generated Real-Time Schedulers

[![Paper](https://img.shields.io/badge/Paper-GAIRS%20%40%20RTSS%202026-b31b1b)](#citation)
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](#license)

This is the code and data of the paper
**ScheduleBench: Evaluating LLM-Generated Real-Time Schedulers**
by Sanghyun Hong, Sibin Mohan and Thidapat Chantem
(GAIRS workshop at RTSS 2026).

ScheduleBench evaluates how well large language models write real-time
schedulers. A model reads a written specification and writes a program
that decides whether a task set is schedulable under rate-monotonic (RM)
or earliest-deadline-first (EDF) scheduling and prints the schedule. We
build the program, run it on 9,120 task sets, and score every decision
against an exact oracle that does not depend on the specification.

> [!NOTE]
> - **[CUSTOMIZE.md](CUSTOMIZE.md)**: evaluate your own model, program, task sets or specification.
> - **[FAQ.md](FAQ.md)**: how programs are scored, and how to read the results.

## Results

Unschedulable task sets that the generated programs call schedulable (%,
lower is better; RM and EDF together, over the programs that build):

| model | As-is (`v1`) | +Preconditions (`v1p`) | No tests (`v1n`) |
|---|---|---|---|
| Claude Opus 5.5 | 22.6 | 0.0 | 1.0 |
| GPT-6 Astra | 0.8 | 0.0 | 0.0 |
| Gemini 3.8 Flash | 31.8 | 0.0 | 1.6 |
| Kimi K3 | 35.0 | 0.0 | 4.4 |
| DeepSeek V4.1 Flash | 31.8 | 1.5 | 39.9 |

`v1` is a university course specification, unchanged. It gives
schedulability tests without saying when they are valid, and most
programs carry that omission into the code. `v1p` adds the missing
preconditions. `v1n` removes the tests.

## Installation

You need Python 3.10 or later and [Docker](https://docs.docker.com/get-docker/).

```bash
git clone https://github.com/Trustworthy-and-Responsible-AI-Lab/ScheduleBench
cd ScheduleBench
pip install -e .
schedulebench generate      # writes the task sets: about 10 s, 400 MB
```

## Evaluation

**A model.** Set the API key, then run and score. The models are listed in
[models.json](models.json); [add yours](CUSTOMIZE.md#your-own-model) there,
including models on a local vLLM or Ollama server.

```bash
export ANTHROPIC_API_KEY=...
schedulebench run --spec v1 --only opus55 --out results/my_run            # prints the plan
schedulebench run --spec v1 --only opus55 --out results/my_run --confirm  # calls the model
schedulebench score results/my_run
```

**A program you already have**, written by an agent, a person or any other
tool. It needs no API key. Here we score one of the released programs:

```bash
schedulebench run --program results/v1/opus55__v1/sample_1/build --label my-agent --out results/my_agent
schedulebench score results/my_agent
```

Programs are built and run in a pinned Linux container, in under a minute
each on a laptop. An interrupted run continues where it stopped.

> [!WARNING]
> Generated programs are untrusted code. Use the container; `--host-build` runs them directly on your machine.

## Reproducing the paper

`results/` holds all 75 responses, the programs and their scores. This
rebuilds the tables and figures without calling a model:

```bash
pip install -e '.[figures]'
schedulebench score results/v1          # also v1p, v1n
python scripts/paper_figures.py         # writes results/paper/
```

To also build and run the released programs again:

```bash
schedulebench run --spec v1 --confirm   # reuses the saved responses
schedulebench score results/v1
```

## Repository layout

```
src/schedulebench/   the benchmark: task-set generator, oracle, runner, scoring
specs/               the three versions of the specification
tasksets/            the design of the 9,120 task sets
results/             responses, programs and scores of the paper
models.json          the models
docker/              the container the programs run in
scripts/             the paper's figures and tables
tests/               python -m unittest discover -s tests
```

## AI use

We used a large language model (Anthropic Claude) as a writing assistant in
the paper and in this documentation. It also helped revise and debug our
experiment and analysis code. We designed the experiments and checked the
numbers and the claims in the paper against the raw experiment outputs. We
carefully reviewed and revised the text and take full responsibility for the
content.

## Citation

If you use ScheduleBench in your research, please cite our paper:

```bibtex
@inproceedings{hong2026schedulebench,
  title     = {{ScheduleBench}: Evaluating {LLM}-Generated Real-Time Schedulers},
  author    = {Hong, Sanghyun and Mohan, Sibin and Chantem, Thidapat},
  booktitle = {Workshop on Generative AI for Real-Time Scheduling Research (GAIRS), co-located with RTSS},
  year      = {2026}
}
```

## License

Copyright 2026 the ScheduleBench authors. This project is licensed under
the [Apache License 2.0](LICENSE).

The specification is an assignment from Sibin Mohan's course
[Design of Autonomous Systems](https://autonomy-course.github.io) at The
George Washington University.

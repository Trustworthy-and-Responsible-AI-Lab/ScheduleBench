"""Where the data lives: the root of the repository, unless
SCHEDULEBENCH_ROOT names another copy of it."""

import os

ROOT = os.path.abspath(os.environ.get("SCHEDULEBENCH_ROOT") or os.path.join(
    os.path.dirname(__file__), "..", ".."))
SPECS = os.path.join(ROOT, "specs")
TASKSETS = os.path.join(ROOT, "tasksets")
FACTORIAL = os.path.join(TASKSETS, "factorial")
SUITE = os.path.join(FACTORIAL, "suite")
RESULTS = os.path.join(ROOT, "results")
MODELS = os.path.join(ROOT, "models.json")
DOCKER = os.path.join(ROOT, "docker")

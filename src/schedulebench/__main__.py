"""The `schedulebench` command: one subcommand per module."""

import importlib
import os
import sys

from schedulebench import paths

COMMANDS = {
    "generate": ("generate", "write the benchmark's 9,120 task sets"),
    "run": ("run", "generate programs with a model, or take yours, and run them"),
    "score": ("score", "score a run"),
    "compare": ("compare", "compare two scored runs, model by model"),
    "build-suite": ("build_suite", "turn your own task sets into a suite"),
    "oracle": ("oracle", "decide one task set"),
}


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "--help"
    if name in ("-h", "--help"):
        print("usage: schedulebench COMMAND [options]\n")
        for command, (_, text) in COMMANDS.items():
            print(f"  {command:12s} {text}")
        print("\nschedulebench COMMAND --help lists the options.")
        return
    if name not in COMMANDS:
        raise SystemExit(f"unknown command {name}; try schedulebench --help")
    if not os.path.isdir(paths.SPECS):
        raise SystemExit(f"no benchmark data in {paths.ROOT}. Install from a "
                         f"clone with `pip install -e .`, or set "
                         f"SCHEDULEBENCH_ROOT to the clone")
    sys.argv = [f"schedulebench {name}"] + sys.argv[2:]
    importlib.import_module(f"schedulebench.{COMMANDS[name][0]}").main()


if __name__ == "__main__":
    main()

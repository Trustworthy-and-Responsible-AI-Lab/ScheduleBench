"""
The zero-shot prompt: the single place it is assembled.

Every model and every sample receives exactly

    BASE_PROMPT + <spec>/readme.md + "\\n\\n" + "<name>:\\n<content>" for each
    other file in <spec> (the example tasksets), in sorted order

as one user message, with no system prompt. Spec arms differ only in
the spec directory. Files are read with universal newlines, so the
prompt is LF-only whatever the checkout's line endings are.

Callers record `sha256(prompt)` and save the prompt text next to each
generated sample, so it can be shown that two runs saw the same bytes.
"""

import hashlib
import os

BASE_PROMPT = (
    "Read the following specification and implement everything it describes. "
    "Give me a complete, working solution in a single response — make your "
    "own judgment call on any ambiguity and note the assumption in a "
    "comment. Do not ask me follow-up questions.\n\n"
    "Return every file (source code and Makefile) in its own fenced code "
    "block, with the file name on the line before the block. The solution "
    "will be built with `make` and run on Linux; gcc, g++, make and python3 "
    "are available.\n\n"
)


def build_prompt(spec_dir):
    parts, readme = [], None
    for name in sorted(os.listdir(spec_dir)):
        path = os.path.join(spec_dir, name)
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        if name.lower().startswith("readme"):
            readme = content
        else:
            parts.append(f"{name}:\n{content}")
    if readme is None:
        raise SystemExit(f"no README in {spec_dir}")
    prompt = BASE_PROMPT + readme
    if parts:
        prompt += "\n\n" + "\n\n".join(parts)
    return prompt


def sha256(prompt):
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def save(prompt, directory):
    """Write prompt.txt into directory; return its sha256."""
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, "prompt.txt"), "w", encoding="utf-8",
              newline="\n") as f:
        f.write(prompt)
    return sha256(prompt)

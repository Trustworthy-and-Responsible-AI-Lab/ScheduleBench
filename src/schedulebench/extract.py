"""
Turn a model's free-form markdown response into actual files on disk, then
figure out how to build them.

This is the messiest part of the code by necessity: models return prose
plus fenced code blocks, and they don't agree on how to label which block
is which file, or whether repeated blocks with the same filename are
FRAGMENTS meant to be concatenated (e.g. ChatGPT's "Part 1/3, Part 2/3...")
or SEPARATE FULL DRAFTS where the model revised itself mid-response (seen
in an Opus trial: it second-guessed an assumption partway through and
rewrote the entire file two more times in the same response, each a
complete, self-contained program). Blindly concatenating the second case
produces duplicate struct/function/main definitions and a build failure
that has nothing to do with the model's actual scheduling logic.

Rule used here: only concatenate same-named blocks when the text
surrounding the block signals an intentional split (e.g. "Part 2",
"continuing", "continued", "remainder of the file"). Otherwise, later
blocks with the same name REPLACE earlier ones -- on the theory that if a
model produced multiple complete versions with no split signal, the last
one is its final answer, same way a person reading their own revised draft
would take the last version, not glue all drafts together.
"""

import os
import platform
import re
import subprocess
import sys

# fenced block (CommonMark): an opening line ```lang and a closing line
# holding only ```, each indented at most 3 spaces. A ``` inside a line
# of code (e.g. `// ```` in a comment showing sample output) does not
# close the block; it did in an earlier version and cut programs short.
FENCE = re.compile(r"^ {0,3}```([A-Za-z0-9_+-]*)[ \t]*\r?\n(.*?\r?\n)?"
                   r" {0,3}```[ \t]*$", re.DOTALL | re.MULTILINE)

# "Save this as sched.cpp", "File: Makefile", "**sched.py**", "### Makefile"
FILENAME_HINT = re.compile(
    r"(?:save\s+(?:the\s+following\s+)?(?:code\s+)?(?:as|to|in)\s+|"
    r"file\s*[:=]\s*|create\s+a\s+file\s+named\s+|^#{1,4}\s*|^\*\*)"
    r"[`'\"]?([\w.\-/]+\.\w+|Makefile)[`'\"]?",
    re.IGNORECASE | re.MULTILINE,
)

# a line holding only a file name, as the prompt asks for:
# "sched.c", "`Makefile`", "**sched.py**:"
FILENAME_LINE = re.compile(
    r"^[ \t]*[*_`'\"]*([\w.\-/]+\.\w+|Makefile)[*_`'\"]*:?[ \t]*$",
    re.MULTILINE,
)

# a make rule line: "target: deps" (not a ":=" assignment, not a comment)
MAKE_RULE = re.compile(r"^[^\s#][^:=\n]*:(?!=)", re.MULTILINE)

# signals that a same-named block is a FRAGMENT of a larger file, not a
# fresh complete draft -- only these license concatenation
CONTINUATION_HINT = re.compile(
    r"\bpart\s+\d+(\s*/\s*\d+)?\b|"
    r"\bcontinu(ing|ed|ation)\b|"
    r"\bremainder\b|"
    r"\bappend\s+this\b|"
    r"\bnext\s+(chunk|part|section)\b",
    re.IGNORECASE,
)

LANG_TO_EXT = {
    "cpp": ".cpp", "c++": ".cpp", "cxx": ".cpp",
    "c": ".c",
    "python": ".py", "py": ".py", "python3": ".py",
    "rust": ".rs", "go": ".go", "java": ".java",
    "makefile": "Makefile", "make": "Makefile",
}


def _guess_name(lang, body, hint):
    """Decide a filename for one code block."""
    if hint:
        return hint

    low = lang.lower()
    if low in ("makefile", "make"):
        return "Makefile"

    # A block that looks like make syntax even if unlabeled
    if re.search(r"^[A-Za-z0-9_.-]+:\s*$", body, re.MULTILINE) and "\t" in body:
        if not any(k in body for k in ("def ", "#include", "int main")):
            return "Makefile"

    # A script starting with a shebang is meant to BE the executable, so it
    # gets the bare name `sched` -- models that do this also write a
    # Makefile that chmods `sched`, and naming it sched.py would break
    # their build.
    if body.lstrip().startswith("#!"):
        return "sched"

    ext = LANG_TO_EXT.get(low)
    if ext == "Makefile":
        return "Makefile"
    if ext:
        return "sched" + ext

    # Unlabeled fence: sniff the contents
    if "#include" in body or "int main(" in body:
        return "sched.cpp"
    if "def main(" in body or "import " in body:
        return "sched.py"
    return None


ENTRY_POINT = re.compile(r"\bint\s+main\s*\(|__name__\s*==\s*['\"]__main__['\"]"
                         r"|\bfn\s+main\s*\(|\bfunc\s+main\s*\(|"
                         r"public\s+static\s+void\s+main\s*\(")


def _has_entry_point(body):
    return bool(ENTRY_POINT.search(body))


def _safe_name(name):
    """Relative path inside outdir, or None for anything that escapes it."""
    name = name.strip()
    while name.startswith("./"):
        name = name[2:]
    if not name or os.path.isabs(name) or ".." in name.split("/"):
        return None
    return name


def _hint_before(prose):
    """File name named in the prose just above a fence, if any. Only the
    prose since the previous fence is searched: a comment such as
    `# Makefile` INSIDE the previous code block must not name the next
    block (that would label an example-output block as the Makefile)."""
    window = prose[-300:]
    found = []
    for rx in (FILENAME_HINT, FILENAME_LINE):
        found += [(m.start(), m.group(1)) for m in rx.finditer(window)]
    if not found:
        return None
    return _safe_name(max(found)[1])


def extract_files(response_text, outdir):
    """
    Write every identifiable code block to outdir.
    Returns dict {filename: path}.

    Same-named blocks are CONCATENATED only when the text immediately
    preceding the block signals an intentional split (see
    CONTINUATION_HINT). Otherwise a later block with the same name
    REPLACES the earlier one, on the assumption that a model producing
    multiple complete drafts with no split signal is revising itself and
    the last draft is the one it means to stand behind.
    """
    os.makedirs(outdir, exist_ok=True)
    written = {}
    order = []

    prev_end = 0
    for m in FENCE.finditer(response_text):
        lang, body = m.group(1), m.group(2) or ""

        # look just above the fence, in prose only, for a filename hint /
        # continuation cue
        prose = response_text[prev_end:m.start()]
        prev_end = m.end()
        hint = _hint_before(prose)
        is_continuation = bool(CONTINUATION_HINT.search(prose[-300:]))

        name = _guess_name(lang, body, hint)
        if not name:
            continue
        if name == "Makefile" and not MAKE_RULE.search(body):
            continue    # labelled Makefile but holds no rule: not one

        if name in written:
            if is_continuation:
                written[name] += body
            elif _has_entry_point(written[name]) and not _has_entry_point(body):
                # a fragment (no entry point) after a complete program is
                # an excerpt being discussed, not a new draft: keep the
                # program (DeepSeek V4.1 Flash, v1p sample 2, ended its
                # response with a 12-line loop excerpt)
                continue
            else:
                # no split signal -> treat as a fresh complete draft,
                # replacing what came before rather than gluing them
                written[name] = body
        else:
            written[name] = body
            order.append(name)

    paths = {}
    for name in order:
        path = os.path.join(outdir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True) if os.path.dirname(path) else None
        # explicit UTF-8: model responses can contain characters outside
        # the Windows default codepage (cp1252), which crashed extraction
        with open(path, "w", newline="", encoding="utf-8") as f:
            f.write(written[name])
        paths[name] = path

    return paths


def toolchain():
    """First line of each tool's --version, plus the platform: recorded in
    every build record so a result can be tied to the compiler that built
    it."""
    out = {"platform": platform.platform(), "machine": platform.machine(),
           "python": sys.version.split()[0],
           "image_id": os.environ.get("SCHED_IMAGE_ID")}
    for tool in ("gcc", "g++", "make", "python3"):
        try:
            proc = subprocess.run([tool, "--version"], capture_output=True,
                                  text=True, timeout=10)
            text = (proc.stdout or proc.stderr).strip()
            out[tool] = text.splitlines()[0] if text else None
        except (OSError, subprocess.TimeoutExpired):
            out[tool] = None
    return out


def detect_build(files, workdir):
    """
    Work out how to produce a runnable `sched`.

    Returns (kind, command_list_or_None, run_prefix_list) where kind is one
    of: 'make', 'compile', 'script', 'none'.
    run_prefix is what to prepend to the CLI args when invoking it.
    """
    names = set(files)

    if names & {"Makefile", "makefile", "GNUmakefile"}:
        return "make", ["make"], ["./sched"]

    # a single C/C++ source
    src = next((n for n in names if n.endswith((".cpp", ".cc", ".cxx"))), None)
    if src:
        return ("compile",
                ["g++", "-std=c++17", "-O2", "-o", "sched", src, "-lm"],
                ["./sched"])

    src = next((n for n in names if n.endswith(".c")), None)
    if src:
        return ("compile",
                ["gcc", "-std=c11", "-O2", "-o", "sched", src, "-lm"],
                ["./sched"])

    # python script -- either 'sched' (shebang) or sched.py
    if "sched" in names:
        return "script", None, ["python3", "sched"]
    src = next((n for n in names if n.endswith(".py")), None)
    if src:
        return "script", None, ["python3", src]

    return "none", None, None


def build(files, workdir):
    """
    Attempt the build. Returns a dict recording exactly what happened --
    this is the 'did it even compile' check.
    """
    kind, cmd, run_prefix = detect_build(files, workdir)

    record = {
        "build_kind": kind,
        "build_command": " ".join(cmd) if cmd else None,
        "compiled": False,
        "stdout": "",
        "stderr": "",
        "run_prefix": run_prefix,
        "toolchain": toolchain(),
    }

    if kind == "none":
        record["stderr"] = "no recognizable source file in model response"
        return record

    if kind == "script":
        # nothing to compile; make sure it's executable
        target = os.path.join(workdir, run_prefix[-1])
        if os.path.exists(target):
            os.chmod(target, 0o755)
        record["compiled"] = True
        return record

    try:
        proc = subprocess.run(
            cmd, cwd=workdir, capture_output=True, text=True, timeout=180
        )
        record["stdout"] = proc.stdout[-4000:]
        record["stderr"] = proc.stderr[-4000:]
        record["compiled"] = (
            proc.returncode == 0
            and os.path.exists(os.path.join(workdir, "sched"))
        )
        if not record["compiled"] and proc.returncode == 0:
            record["stderr"] += "\n(build exited 0 but no ./sched produced)"
    except subprocess.TimeoutExpired:
        record["stderr"] = "build timed out after 180s"
    except FileNotFoundError as e:
        record["stderr"] = f"build tool missing: {e}"

    return record
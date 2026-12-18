# /// script
# requires-python = ">=3.11"
# ///
"""Runs Rootling's tour in each language and checks the output matches.

Usage, from anywhere in the repo, after building the libraries:

    temper build -b cpp -b csharp -b java -b js -b lua -b py -b rust
    uv run demos/run.py [LANGUAGE ...]

Each `demos/tour/<language>/` builds with that language's usual tools,
as demos/README.md shows, into a program named `jpath`. This builds it,
then runs it once for each command line in CASES, as a shell would in
that directory, and writes a transcript: each command line, what the
program printed to standard output and to standard error, and its exit
status. Every language's transcript must be exactly
`demos/tour/expected.txt`. Exits non-zero on any failure.

Each also builds `examples`, the site's section examples, and runs it
once; its output must be exactly `demos/tour/examples.txt`.
"""

import argparse
import difflib
import os
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOUR = ROOT / "demos" / "tour"

# Builds C#'s tour, or, given `examples`, its examples, a project of
# their own.
DOTNET_BUILD = ["dotnet", "build", "-v", "q", "--nologo", "-nodeReuse:false", "-p:UseSharedCompilation=false"]

# Node finds the generated packages' own imports beside them in the
# tour's node_modules, where `npm ci` links them, not where they are.
NODE = ["node", "--preserve-symlinks"]

# Per language, run in its directory: the commands that build the tour
# and the examples, the command that runs the tour, to which each case's
# arguments are added, and the command that runs the examples.
LANGUAGES = {
    "cpp": (
        [
            ["cmake", "-B", "build", "-DCMAKE_BUILD_TYPE=Release"],
            ["cmake", "--build", "build", "--target", "tour", "examples", "-j", "2"],
        ],
        ["build/tour"],
        ["build/examples"],
    ),
    # Building first keeps compiler warnings out of the tour's output. No
    # build servers, which would stay running after.
    "csharp": (
        [
            DOTNET_BUILD,
            [*DOTNET_BUILD, "examples"],
        ],
        ["dotnet", "run", "--no-build", "--"],
        ["dotnet", "run", "--no-build", "--project", "examples"],
    ),
    # installDist puts a launcher script in build/install, so each case
    # runs without Gradle.
    "java": (
        [["./gradlew", "-q", "--no-daemon", "installDist"]],
        ["build/install/tour/bin/tour"],
        ["java", "-Dstdout.encoding=UTF-8", "-cp", "build/install/tour/lib/*", "Examples"],
    ),
    # ci, not install: it re-copies the generated library after a rebuild.
    "js": ([["npm", "ci", "--silent", "--no-audit", "--no-fund"]], [*NODE, "tour.js"], [*NODE, "examples.js"]),
    "lua": (
        [],
        [os.environ.get("LUA", "lua"), "-l", "paths", "tour.lua"],
        [os.environ.get("LUA", "lua"), "-l", "paths", "examples.lua"],
    ),
    "py": (
        [["uv", "sync", "-q"]],
        ["uv", "run", "-q", "--no-sync", "tour.py"],
        ["uv", "run", "-q", "--no-sync", "examples.py"],
    ),
    # Both programs, as Cargo.toml names them.
    "rust": (
        [["cargo", "build", "-q", "--release"]],
        ["target/release/tour"],
        ["target/release/site_examples"],
    ),
}

# The command lines the tour runs, from the language's directory, as
# `jpath` would be run from a shell: its input from a file (`<`), from
# `echo` (`|`), or from the file `-f` names.
CASES = [
    "jpath '$.store.book[*].title' < ../store.json",
    "jpath '$..author' '$.store.book[1:3].title' '$.store.book[::-2].title' < ../store.json",
    "jpath -f ../store.json '$.store.bicycle' \"$.store['staff\\'s picks'][*]\" '$.store.toys'",
    "jpath '$..book[?@.price < 10].title' < ../store.json",
    "jpath '$..book[?@.category == \"fiction\" && @.price < 10].title'"
    " '$..book[?@.isbn || @.price > 20].author' < ../store.json",
    "jpath '$..book[?length(@.title) > 12].title' '$..book[?count(@.*) == 5].title' < ../store.json",
    "jpath '$..book[?match(@.isbn, \"978-0-14-.*\")].title' '$..book[?search(@.author, \"Mel|Hug\")].author'"
    " < ../store.json",
    "jpath --values '$.store.book[?@.price > 10].price' < ../store.json",
    "jpath --first '$..book[?@.category == \"poetry\"]' '$..book[?@.price > 100]' < ../store.json",
    "jpath '$.store.book[?@.price <]' '$..book[?length(@.*) > 1]' '$.store' < ../store.json",
    "echo '{\"store\": [1, 2' | jpath '$.store'",
    "jpath -f nope.json '$'",
    "jpath -x '$'",
    "jpath",
]


def run(args, dir, input=None):
    """Runs one command in `dir`, returning what it printed."""
    return subprocess.run(args, cwd=dir, input=input, capture_output=True, encoding="utf-8")


def build(language):
    """Builds the tour and the examples."""
    for args in LANGUAGES[language][0]:
        result = run(args, TOUR / language)
        if result.returncode != 0:
            raise RuntimeError(f"{' '.join(args)} failed:\n{result.stderr}{result.stdout}")


def split(line, dir):
    """A case's arguments after `jpath`, and its standard input."""
    words = shlex.split(line)
    input = ""
    if "|" in words:
        bar = words.index("|")
        assert words[0] == "echo" and bar == 2, line
        input = words[1] + "\n"
        words = words[bar + 1 :]
    if "<" in words:
        less = words.index("<")
        input = (dir / words[less + 1]).read_text(encoding="utf-8")
        words = words[:less]
    assert words[0] == "jpath", line
    return words[1:], input


def transcript(language):
    """Runs every case, returning the transcript."""
    dir = TOUR / language
    command = LANGUAGES[language][1]
    out = []
    for line in CASES:
        args, input = split(line, dir)
        result = run([*command, *args], dir, input)
        out.append(f"$ {line}\n")
        out.append(result.stdout)
        if result.stderr:
            out.append("(standard error)\n")
            out.append(result.stderr)
        out.append(f"(exit status {result.returncode})\n\n")
    return "".join(out).replace("\r\n", "\n")


def examples(language):
    """Runs the examples, returning what they print."""
    result = run(LANGUAGES[language][2], TOUR / language)
    if result.returncode != 0 or result.stderr:
        raise RuntimeError(f"The examples failed:\n{result.stderr}")
    return result.stdout.replace("\r\n", "\n")


def same(language, what, expected, actual, name):
    """Whether the output is as expected, showing how it differs if not."""
    if actual == expected:
        print(f"{language}: ok, {what}")
        return True
    print(f"{language}: output differs")
    sys.stdout.writelines(
        difflib.unified_diff(expected.splitlines(keepends=True), actual.splitlines(keepends=True), name, language)
    )
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("languages", nargs="*", metavar="LANGUAGE", help=", ".join(LANGUAGES))
    languages = parser.parse_args().languages or list(LANGUAGES)
    unknown = set(languages) - set(LANGUAGES)
    if unknown:
        parser.error(f"unknown: {', '.join(sorted(unknown))}")
    expected = (TOUR / "expected.txt").read_text(encoding="utf-8")
    expected_examples = (TOUR / "examples.txt").read_text(encoding="utf-8")
    failed = []
    for language in languages:
        try:
            build(language)
            ok = same(language, f"{len(CASES)} command lines match", expected, transcript(language), "expected.txt")
            ok = same(language, "the examples match", expected_examples, examples(language), "examples.txt") and ok
        except (RuntimeError, OSError) as error:
            print(f"{language}: error\n{error}")
            ok = False
        if not ok:
            failed.append(language)
    if failed:
        print(f"Failed: {' '.join(failed)}")
        sys.exit(1)


if __name__ == "__main__":
    main()

# /// script
# requires-python = ">=3.11"
# ///
"""Benchmarks Rootling against each language's usual JSONPath libraries.

Usage, from anywhere in the repo, after building the libraries:

    temper build -b cpp -b csharp -b java -b js -b lua -b py -b rust
    uv run scripts/bench.py [LANGUAGE ...] [--rounds N] [--quick]
    uv run scripts/bench.py --summary bench/results/DATE.json

Builds each `bench/<language>/` project and makes the documents. Then,
in each language, it runs every query once on every document with every
library and compares the values with Rootling's, runs the JSONPath
Compliance Test Suite with every library, and times every library, once
per round, on the queries it answered correctly. It writes
`bench/results/<date>.json` and a summary, `bench/results/<date>.md`. A
run of some languages replaces just those in the day's file. See
bench/README.md.
"""

import argparse
import contextlib
import datetime
import fcntl
import hashlib
import json
import math
import os
import platform
import re
import statistics
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench"
BUILD = BENCH / "build"
INPUTS = BUILD / "inputs"
RESULTS = BENCH / "results"
CTS = ROOT / "tests" / "cts" / "cts.json"

# Each language: its directory, build commands, worker command, and the
# libraries it compares, Rootling first. Workers take `check PLAN`,
# `time PLAN`, `cts PLAN`, or `mem LIBRARY TASK FILE QUERY`.
LANGUAGES = {
    "cpp": {
        "dir": "bench/cpp",
        "build": [
            ["cmake", "-B", "build", "-DCMAKE_BUILD_TYPE=Release"],
            ["cmake", "--build", "build", "--target", "bench", "-j", "2"],
        ],
        "run": ["./build/bench"],
        "libraries": ["rootling"],
    },
    "csharp": {
        "dir": "bench/csharp",
        # No build servers, which would stay running after.
        "build": [
            ["dotnet", "build", "-c", "Release", "-v", "q", "--nologo", "-nodeReuse:false",
             "-p:UseSharedCompilation=false"],
        ],
        "run": ["dotnet", "bin/Release/net6.0/Bench.dll"],
        "after": [["dotnet", "build-server", "shutdown"]],
        "libraries": ["rootling", "rootling-values", "JsonPath.Net"],
        "warmup_ms": 1000,
    },
    "java": {
        "dir": "bench/java",
        "build": [["./gradlew", "-q", "--no-daemon", "--max-workers=2", "installDist"]],
        "run": ["build/install/rootling-bench/bin/rootling-bench"],
        "libraries": ["rootling", "jayway"],
        "warmup_ms": 1000,
    },
    "js": {
        "dir": "bench/js",
        # ci, not install: it re-copies the generated library after a rebuild.
        "build": [["npm", "ci", "--silent", "--no-audit", "--no-fund"]],
        # The generated packages find each other in node_modules, where
        # `npm ci` links them.
        "run": ["node", "--preserve-symlinks", "--expose-gc", "bench.js"],
        "libraries": ["rootling", "rootling-values", "jsonpath-plus"],
        # No compiled query to time: it caches each path by its text.
        "no_compile": ["jsonpath-plus"],
        "warmup_ms": 1000,
    },
    "lua": {
        "dir": "bench/lua",
        "build": [],
        "run": [os.environ.get("LUA", "lua"), "bench.lua"],
        "libraries": ["rootling", "rootling-values"],
    },
    "py": {
        "dir": ".",
        "build": [["uv", "sync", "-q", "--group", "bench"]],
        "run": [".venv/bin/python", "bench/py/bench.py"],
        "libraries": ["rootling", "rootling-values", "python-jsonpath", "jsonpath-ng"],
    },
    "rust": {
        "dir": "bench/rust",
        "build": [["cargo", "build", "-q", "--release"]],
        "run": ["target/release/bench"],
        "libraries": ["rootling", "serde_json_path", "jsonpath-rust"],
    },
}

NAMES = {"cpp": "C++", "csharp": "C#", "java": "Java", "js": "JavaScript", "lua": "Lua", "py": "Python", "rust": "Rust"}

# The queries, each named for what it exercises. Filters are written
# `[?(...)]`, with parentheses RFC 9535 allows, since that's the older
# form most libraries know.
QUERIES = [
    ("name", "$.store.name"),
    ("index", "$.orders[3].items[0].sku"),
    ("wildcard", "$.products[*].price"),
    ("slice", "$.orders[10:40:3].id"),
    ("union", "$.customers[0,2,-1].email"),
    ("descendant", "$..sku"),
    ("descendant-all", "$..*"),
    ("filter-compare", "$.products[?(@.price < 20)].sku"),
    ("filter-and", "$.orders[?(@.paid == true && @.status == 'shipped')].id"),
    ("filter-or", "$.customers[?(@.referrer == null || @.tier == 'gold')].id"),
    ("filter-exists", "$.orders[?(@.notes)].id"),
    ("filter-root", "$.products[?(@.price > $.store.premium)].sku"),
    ("filter-nested", "$.orders[?(@.items[?(@.qty > 4)])].id"),
    ("descendant-filter", "$..items[?(@.qty >= 5)].sku"),
    ("length", "$.orders[?(length(@.items) > 3)].id"),
    ("count", "$.customers[?(count(@.tags[*]) == 0)].id"),
    ("match", "$.customers[?(match(@.address.zip, '1[0-9]{4}'))].id"),
    ("search", "$.products[?(search(@.title, 'Lamp'))].sku"),
    ("value", "$.orders[?(value(@..method) == 'express')].id"),
]

# The documents: a shop's customers, products, and orders, at three
# sizes, as (customers, products, orders).
DOCUMENTS = {
    "shop-small": (10, 15, 25),
    "shop-medium": (200, 300, 400),
    "shop-large": (2000, 3000, 4000),
}
LARGE = "shop-large"
# Peak memory: loading the largest document, and running this on it.
MEMORY_QUERY = "descendant-all"

TASKS = ["load", "compile", "query"]


# Documents.


class Random:
    """A small deterministic generator (PCG's LCG step), so the documents
    are the same everywhere, whatever Python's own random does."""

    def __init__(self, seed):
        self.state = seed

    def next(self):
        self.state = (self.state * 6364136223846793005 + 1442695040888963407) % 2**64
        return self.state >> 33

    def below(self, n):
        return self.next() % n

    def pick(self, items):
        return items[self.below(len(items))]

    def chance(self, percent):
        return self.below(100) < percent


FIRST = ["Ada", "Alan", "Barbara", "Claude", "Dennis", "Edsger", "Frances", "Grace", "Hedy", "Ivan", "Joan",
         "Ken", "Linus", "Margaret", "Niklaus", "Radia", "Shafi", "Tim", "Ursula", "Whitfield"]
LAST = ["Allen", "Babbage", "Cerf", "Dijkstra", "Engelbart", "Floyd", "Goldberg", "Hamilton", "Hopper", "Iverson",
        "Johnson", "Knuth", "Lamport", "Liskov", "Perlman", "Ritchie", "Sammet", "Thompson", "Wirth", "Zuse"]
CITIES = [("Berlin", "DE", "1"), ("Lyon", "FR", "6"), ("Porto", "PT", "4"), ("Turin", "IT", "1"),
          ("Leeds", "GB", "2"), ("Austin", "US", "7"), ("Osaka", "JP", "5"), ("Recife", "BR", "5")]
STREETS = ["Main St", "Elm Row", "Harbor Way", "Mill Lane", "Station Rd", "Park Ave", "Quarry Hill"]
TAGS = ["newsletter", "wholesale", "returning", "vip", "b2b", "gift"]
ADJECTIVES = ["Brass", "Oak", "Linen", "Copper", "Walnut", "Ceramic", "Steel", "Wool", "Glass", "Cork"]
NOUNS = ["Lamp", "Chair", "Mug", "Shelf", "Blanket", "Clock", "Vase", "Desk", "Basket", "Kettle", "Lampshade"]
CATEGORIES = ["home", "kitchen", "office", "garden", "lighting"]
STATUSES = ["pending", "paid", "shipped", "delivered", "cancelled"]
METHODS = ["standard", "express", "pickup"]


def address(random):
    city, country, zip_start = random.pick(CITIES)
    return {
        "street": f"{1 + random.below(200)} {random.pick(STREETS)}",
        "city": city,
        "zip": zip_start + "".join(str(random.below(10)) for _ in range(4)),
        "country": country,
    }


def shop(customers, products, orders):
    """A shop's data, the same for the same sizes."""
    random = Random(9535)
    people = []
    for i in range(customers):
        first, last = random.pick(FIRST), random.pick(LAST)
        people.append({
            "id": i + 1,
            "name": f"{first} {last}",
            "email": f"{first.lower()}.{last.lower()}{i + 1}@example.com",
            "tier": random.pick(["bronze", "bronze", "silver", "gold"]),
            "active": random.chance(80),
            "referrer": random.below(i) + 1 if i and random.chance(40) else None,
            "tags": [random.pick(TAGS) for _ in range(random.below(4))],
            "address": address(random),
        })
    catalog = []
    for i in range(products):
        catalog.append({
            "sku": f"P-{i + 1:05}",
            "title": f"{random.pick(ADJECTIVES)} {random.pick(NOUNS)}",
            "category": random.pick(CATEGORIES),
            "price": (99 + random.below(25000)) / 100,
            "stock": random.below(60),
            "ratings": [1 + random.below(5) for _ in range(random.below(6))],
            "dimensions": {"w": random.below(800) / 10, "h": random.below(800) / 10, "d": random.below(800) / 10},
        })
    placed = []
    for i in range(orders):
        items = []
        for _ in range(1 + random.below(6)):
            product = random.pick(catalog)
            items.append({"sku": product["sku"], "qty": 1 + random.below(6), "price": product["price"]})
        order = {
            "id": 100001 + i,
            "customer": 1 + random.below(customers),
            "status": random.pick(STATUSES),
            "paid": random.chance(70),
            "placed": f"2026-{1 + random.below(12):02}-{1 + random.below(28):02}",
            "total": round(sum(item["qty"] * item["price"] for item in items), 2),
            "items": items,
            "shipping": {"method": random.pick(METHODS), "address": address(random)},
        }
        # Some orders have notes, some of them null: present, so a filter
        # testing for notes selects them.
        if random.chance(30):
            order["notes"] = random.pick([None, "leave at the door", "gift wrap", "call first"])
        placed.append(order)
    return {
        "store": {"name": "Rootling Supply Co.", "currency": "EUR", "premium": 200, "open": True,
                  "address": address(random)},
        "customers": people,
        "products": catalog,
        "orders": placed,
    }


def make_inputs(quick):
    """Writes the documents, giving (name, path, bytes) for each."""
    INPUTS.mkdir(parents=True, exist_ok=True)
    inputs = []
    for name, sizes in DOCUMENTS.items():
        if quick and name == LARGE:
            continue
        path = INPUTS / f"{name}.json"
        text = json.dumps(shop(*sizes), ensure_ascii=False) + "\n"
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
        inputs.append((name, path, path.stat().st_size))
    return inputs


def make_cts():
    """Writes the compliance suite for the workers: for each case, its
    selector as a JSON string on one line, then its document (or null) on
    the next. Gives the cases."""
    cases = json.loads(CTS.read_text(encoding="utf-8"))["tests"]
    lines = []
    for case in cases:
        lines.append(json.dumps(case["selector"]))
        lines.append(json.dumps(case.get("document"), ensure_ascii=False, allow_nan=False))
    path = BUILD / "cts.txt"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path, cases


# Comparing values.


def canonical(value):
    """A value's JSON with keys sorted and integral numbers as integers,
    so 1 and 1.0 are equal, as in JSONPath."""
    def normal(v):
        if isinstance(v, float) and v.is_integer() and abs(v) < 2**63:
            return int(v)
        if isinstance(v, list):
            return [normal(x) for x in v]
        if isinstance(v, dict):
            return {k: normal(x) for k, x in v.items()}
        return v
    return json.dumps(normal(value), sort_keys=True, ensure_ascii=False)


def compare(values, expected):
    """`ok` if the values are the expected ones in order, `order` if in
    another order, else `wrong`."""
    got = [canonical(v) for v in values]
    want = [canonical(v) for v in expected]
    if got == want:
        return "ok"
    if sorted(got) == sorted(want):
        return "order"
    return "wrong"


CORRECT = ("ok", "order")


# Running workers.


@contextlib.contextmanager
def locked(lock):
    """Holds an exclusive flock on `lock`, if given, keeping other heavy jobs out."""
    if lock is None:
        yield
        return
    with open(lock, "a") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(file, fcntl.LOCK_UN)


def environment():
    env = dict(os.environ)
    env.setdefault("CARGO_BUILD_JOBS", "2")
    env["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
    env["DOTNET_NOLOGO"] = "1"
    # Plenty for the JVM's largest document and results, under the
    # container's limits.
    env.setdefault("JAVA_OPTS", "-Xmx1g -Dstdout.encoding=UTF-8")
    return env


def build(language, lock):
    config = LANGUAGES[language]
    for args in config["build"]:
        with locked(lock):
            result = subprocess.run(args, cwd=ROOT / config["dir"], capture_output=True, text=True, env=environment())
        if result.returncode != 0:
            raise RuntimeError(f"{' '.join(args)} failed:\n{result.stderr}{result.stdout}")
    after(language)


def after(language):
    for args in LANGUAGES[language].get("after", []):
        subprocess.run(args, cwd=ROOT / LANGUAGES[language]["dir"], capture_output=True, env=environment())


def first_error(err):
    messages = err.strip().splitlines() or ["(no message)"]
    error = next((m for m in messages if re.search(r"error|exception|panick|overflow", m, re.I)), messages[-1])
    return error.strip()[:300]


def run_jobs(language, mode, header, jobs, lock, timeout):
    """Runs a worker on the plan made from `header` and `jobs` (each a
    list of lines), giving one output line's fields per job, or the
    error for a job the worker died or hung on. A new worker goes on
    with the rest after such a job."""
    config = LANGUAGES[language]
    plan = BUILD / f"plan-{language}-{mode}.txt"
    results = []
    while len(results) < len(jobs):
        rest = jobs[len(results):]
        plan.write_text("".join(line + "\n" for line in header + [line for job in rest for line in job]),
                        encoding="utf-8")
        try:
            with locked(lock):
                result = subprocess.run(config["run"] + [mode, str(plan)], cwd=ROOT / config["dir"],
                                        capture_output=True, env=environment(), timeout=timeout)
            out, err, ok = result.stdout, result.stderr, result.returncode == 0
            hung = False
        except subprocess.TimeoutExpired as expired:
            out, err, ok, hung = expired.stdout or b"", expired.stderr or b"", False, True
        after(language)
        out = out.decode("utf-8", "replace")
        err = err.decode("utf-8", "replace")
        # Only whole lines count: a worker killed mid-line didn't finish its job.
        lines = out.split("\n")[:-1]
        for line in lines[: len(rest)]:
            results.append(line.split("\t"))
        if ok and len(results) == len(jobs):
            break
        if len(results) == len(jobs):
            break
        if ok:
            raise RuntimeError(f"{language} {mode} worker stopped early:\n{err[-2000:]}")
        error = f"timed out after {timeout} s" if hung else first_error(err)
        print(f"  {language} {mode} job {len(results) + 1}: failed: {error}", file=sys.stderr, flush=True)
        results.append(["error", error])
    return results


def libraries_of(language):
    return LANGUAGES[language]["libraries"]


def check_language(language, inputs, lock):
    """Runs every query once with every library on every document,
    giving each (library, query, document)'s status and, for Rootling,
    the number of values. Rootling's values are the expected ones."""
    jobs, keys = [], []
    for name, path, _ in inputs:
        for query, text in QUERIES:
            for library in libraries_of(language):
                jobs.append([f"{library}\t{query}\t{text}\t{path}"])
                keys.append((library, query, name))
    rows = run_jobs(language, "check", [], jobs, lock, timeout=600)
    found = {}
    for key, fields in zip(keys, rows):
        if fields[0] == "ok":
            try:
                found[key] = ("ok", json.loads(fields[1]))
            except (json.JSONDecodeError, IndexError) as error:
                found[key] = ("error", f"unreadable output: {error}")
        else:
            found[key] = ("error", fields[1] if len(fields) > 1 else "(no message)")
    checks, counts, errors = {}, {}, {}
    for (library, query, name), (status, value) in found.items():
        expected = found.get(("rootling", query, name))
        if status == "error":
            verdict = "error"
            errors.setdefault(library, {}).setdefault(query, value[:300])
        elif library == "rootling":
            verdict = "ok"
            counts.setdefault(query, {})[name] = len(value)
        elif expected is None or expected[0] != "ok":
            verdict = "unchecked"
        else:
            verdict = compare(value, expected[1])
            if verdict == "wrong":
                errors.setdefault(library, {}).setdefault(
                    query, f"{len(value)} values on {name}, not {len(expected[1])}")
        checks.setdefault(library, {}).setdefault(query, {})[name] = verdict
    # A digest of Rootling's values, to compare across languages.
    digests = {query: {name: hash_values(found[("rootling", query, name)][1])
                       for name, _, _ in inputs if found.get(("rootling", query, name), ("",))[0] == "ok"}
               for query, _ in QUERIES}
    return {"checks": checks, "counts": counts, "errors": errors, "rootling_digests": digests}


def hash_values(values):
    return hashlib.sha256("\n".join(sorted(canonical(v) for v in values)).encode()).hexdigest()[:16]


def cts_language(language, cases, lock):
    """Each library's results on the compliance suite: how many cases it
    passes, and which it fails."""
    out = {}
    for library in libraries_of(language):
        rows = run_cts(language, library, len(cases), lock)
        failed = []
        for case, fields in zip(cases, rows):
            if case.get("invalid_selector"):
                passed = fields[0] == "error" and not fields[1].startswith("crash")
            elif fields[0] != "ok":
                passed = False
            else:
                try:
                    values = json.loads(fields[1])
                except (json.JSONDecodeError, IndexError):
                    values = None
                alternatives = case["results"] if "results" in case else [case["result"]]
                passed = values is not None and any(compare(values, a) == "ok" for a in alternatives)
            if not passed:
                failed.append(case["name"])
        out[library] = {"passed": len(cases) - len(failed), "total": len(cases), "failed": failed}
    return out


def run_cts(language, library, total, lock):
    """Runs a worker over the suite from its first case not yet done,
    giving one line's fields per case, as run_jobs does."""
    config = LANGUAGES[language]
    results = []
    while len(results) < total:
        args = config["run"] + ["cts", library, str(BUILD / "cts.txt"), str(len(results))]
        try:
            with locked(lock):
                result = subprocess.run(args, cwd=ROOT / config["dir"], capture_output=True, env=environment(),
                                        timeout=300)
            out, err, ok, hung = result.stdout, result.stderr, result.returncode == 0, False
        except subprocess.TimeoutExpired as expired:
            out, err, ok, hung = expired.stdout or b"", expired.stderr or b"", False, True
        after(language)
        lines = out.decode("utf-8", "replace").split("\n")[:-1]
        for line in lines[: total - len(results)]:
            results.append(line.split("\t", 1))
        if len(results) >= total:
            break
        if ok:
            raise RuntimeError(f"{language} {library} cts worker stopped early:\n{err.decode()[-2000:]}")
        error = "timed out" if hung else first_error(err.decode("utf-8", "replace"))
        print(f"  {language} {library} cts case {len(results)}: crashed: {error}", file=sys.stderr, flush=True)
        results.append(["error", f"crash: {error}"])
    return results


def plan_jobs(language, inputs, checks):
    """Every timed job, as (library, task, query, document), libraries
    back to back. A library is timed only on what it got right: a query
    on a document where its values were right, and compiling a query it
    got right on every document."""
    jobs = []
    for name, _, _ in inputs:
        for library in libraries_of(language):
            jobs.append((library, "load", "-", name))
    for query, _ in QUERIES:
        for library in libraries_of(language):
            if library in LANGUAGES[language].get("no_compile", []):
                continue
            if all(checks[library][query].get(name) in CORRECT for name, _, _ in inputs):
                jobs.append((library, "compile", query, "-"))
    for name, _, _ in inputs:
        for query, _ in QUERIES:
            for library in libraries_of(language):
                if checks[library][query].get(name) in CORRECT:
                    jobs.append((library, "query", query, name))
    return jobs


def time_language(language, inputs, checks, settings, lock):
    """One round: every job in one worker process, back to back. A job
    that fails is recorded with its error, and a new worker goes on with
    the rest."""
    paths = {name: str(path) for name, path, _ in inputs}
    paths["-"] = "-"
    texts = dict(QUERIES)
    texts["-"] = "-"
    warmup = LANGUAGES[language].get("warmup_ms", settings["warmup_ms"])
    jobs = plan_jobs(language, inputs, checks)
    header = [f"{warmup} {settings['sample_ms']} {settings['samples']} {settings['budget_ms']}"]
    lines = [[f"{library}\t{task}\t{query}\t{texts[query]}\t{paths[name]}"] for library, task, query, name in jobs]
    rows = []
    for (library, task, query, name), fields in zip(jobs, run_jobs(language, "time", header, lines, lock, 900)):
        row = {"library": library, "task": task, "query": query, "input": name}
        if fields[0] == "error" or len(fields) != 3:
            row["error"] = fields[-1]
        else:
            inner, check, times = fields
            row.update(inner=int(inner), check=int(check),
                       seconds=[float(f"{float(t):.4g}") for t in times.split()])
        rows.append(row)
    return rows


# Runs a command and prints its peak resident memory in KiB, or -1 if it
# failed. The runner runs it, so the command is forked from this small
# process, not the runner, whose own memory would count until `exec`.
MEASURE = """import os, subprocess, sys
process = subprocess.Popen(sys.argv[1:], stdout=subprocess.DEVNULL)
_, status, usage = os.wait4(process.pid, 0)
print(usage.ru_maxrss if status == 0 else -1)
"""


def peak_memory(language, library, task, path, query, lock):
    """Peak resident memory, in KiB, of one worker doing one task once."""
    config = LANGUAGES[language]
    with locked(lock):
        result = subprocess.run(
            [sys.executable, "-I", "-c", MEASURE, *config["run"], "mem", library, task, str(path), query],
            cwd=ROOT / config["dir"],
            capture_output=True,
            text=True,
            env=environment(),
        )
    kib = int(result.stdout.strip() or -1)
    if kib < 0:
        raise RuntimeError(f"{language} {library} {task} failed: {result.stderr}")
    return kib


def dump(results):
    """JSON with each result row, and each list of numbers, on one line."""
    text = json.dumps(results, indent=1, ensure_ascii=False)
    text = re.sub(r"\[\s*([-+\d.e]+(?:,\s*[-+\d.e]+)*)\s*\]",
                  lambda m: "[" + ", ".join(re.split(r",\s*", m.group(1))) + "]", text)
    text = re.sub(r"\{\n\s*(\"library\"[^{}]*?)\n\s*\}",
                  lambda m: "{" + re.sub(r"\n\s*", " ", m.group(1)) + "}", text)
    return text + "\n"


def command_output(args, cwd=ROOT):
    try:
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=environment())
        return (result.stdout + result.stderr).strip().splitlines()[0]
    except (OSError, IndexError):
        return None


def machine():
    cpu = None
    with contextlib.suppress(OSError):
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    kernel = platform.release()
    where = "container" if Path("/.dockerenv").exists() else "WSL" if "microsoft" in kernel.lower() else "native"
    memory = None
    with contextlib.suppress(OSError):
        memory = round(int(Path("/proc/meminfo").read_text().split()[1]) / 1024 / 1024, 1)
    return {"cpu": cpu, "cores": os.cpu_count(), "memory_gib": memory, "kernel": kernel, "where": where}


def runtimes(languages):
    commands = {
        "cpp": ["c++", "--version"],
        "csharp": ["dotnet", "--version"],
        "java": ["java", "-version"],
        "js": ["node", "--version"],
        "lua": [LANGUAGES["lua"]["run"][0], "-v"],
        "py": [".venv/bin/python", "--version"],
        "rust": ["rustc", "--version"],
    }
    found = {language: command_output(commands[language]) for language in languages}
    found["temper"] = command_output([os.environ.get("TEMPER", "temper"), "version"])
    found["rootling"] = command_output(["git", "describe", "--always", "--dirty"])
    return found


def packages(languages):
    """Each other library's version, from its project's lockfile."""
    found = {}
    if "csharp" in languages:
        lock = json.loads((BENCH / "csharp" / "packages.lock.json").read_text())
        for framework in lock["dependencies"].values():
            if "JsonPath.Net" in framework:
                found["JsonPath.Net"] = framework["JsonPath.Net"]["resolved"]
    if "java" in languages:
        for line in (BENCH / "java" / "gradle.lockfile").read_text().splitlines():
            if line.startswith("com.jayway.jsonpath:json-path:"):
                found["jayway"] = line.split(":")[2].split("=")[0]
    if "js" in languages:
        lock = json.loads((BENCH / "js" / "package-lock.json").read_text())["packages"]
        found["jsonpath-plus"] = lock["node_modules/jsonpath-plus"]["version"]
    if "lua" in languages:
        # rootling-values parses with lua-cjson, installed, not locked.
        found["lua-cjson"] = command_output([LANGUAGES["lua"]["run"][0], "-e", "print(require('cjson')._VERSION)"])
    if "py" in languages:
        lock = tomllib.loads((ROOT / "uv.lock").read_text())
        for package in lock["package"]:
            if package["name"] in ("jsonpath-ng", "python-jsonpath"):
                found[package["name"]] = package["version"]
    if "rust" in languages:
        lock = tomllib.loads((BENCH / "rust" / "Cargo.lock").read_text())
        for package in lock["package"]:
            if package["name"] in ("serde_json_path", "jsonpath-rust"):
                found[package["name"]] = package["version"]
    return found


# Summaries.


def fmt_time(seconds):
    for unit, scale in (("s", 1), ("ms", 1e-3), ("µs", 1e-6)):
        if seconds >= scale:
            return f"{seconds / scale:.3g} {unit}"
    return f"{seconds / 1e-9:.3g} ns"


def fmt_ratio(ratio):
    return f"{ratio:.2g}" if ratio < 10 else f"{ratio:.0f}"


def gathered(entry):
    """Samples by (library, task, query, input), one list per round."""
    samples = {}
    for round_rows in entry["rounds"]:
        for row in round_rows:
            if "error" in row:
                continue
            samples.setdefault((row["library"], row["task"], row["query"], row["input"]), []).append(row["seconds"])
    return samples


def geomean(values):
    return math.exp(sum(math.log(v) for v in values) / len(values))


def ratio_rounds(samples, other, task, keys):
    """Per round, the geometric mean over `keys` (query, input) of
    Rootling's median over the other library's. Only keys both have."""
    keys = [k for k in keys if ("rootling", task, *k) in samples and (other, task, *k) in samples]
    if not keys:
        return None, 0
    rounds = min(min(len(samples[("rootling", task, *k)]), len(samples[(other, task, *k)])) for k in keys)
    per_round = []
    for r in range(rounds):
        per_round.append(geomean([statistics.median(samples[("rootling", task, *k)][r])
                                  / statistics.median(samples[(other, task, *k)][r]) for k in keys]))
    return per_round, len(keys)


def fmt_rounds(per_round):
    if not per_round:
        return ""
    return f"{fmt_ratio(statistics.median(per_round))} ({fmt_ratio(min(per_round))} to {fmt_ratio(max(per_round))})"


def correct_count(entry, library, names):
    checks = entry["checks"][library]
    return sum(all(checks[q].get(n) in CORRECT for n in names) for q, _ in QUERIES)


def headline(results):
    names = [name for name, _, _ in results["inputs"]]
    out = ["How many times longer Rootling takes than each language's usual JSONPath libraries, "
           "over the queries both answer correctly: per round, the geometric mean of the ratios of medians; "
           "the median round, and in brackets the lowest and highest. Under 1 means Rootling is faster.", ""]
    columns = [("query", n, f"query, {n}") for n in names] + [("compile", "-", "compile")]
    out.append("| Language | Against | Right | CTS | " + " | ".join(label for _, _, label in columns) + " |")
    out.append("|" + "---|" * (4 + len(columns)))
    for language in LANGUAGES:
        entry = results["languages"].get(language)
        if not entry:
            continue
        samples = gathered(entry)
        for library in libraries_of(language):
            cts = entry.get("cts", {}).get(library)
            cells = [NAMES[language], library, f"{correct_count(entry, library, names)} of {len(QUERIES)}",
                     f"{cts['passed']} of {cts['total']}" if cts else ""]
            if library != "rootling":
                for task, name, _ in columns:
                    keys = [(q, name) for q, _ in QUERIES]
                    per_round, n = ratio_rounds(samples, library, task, keys)
                    cells.append(fmt_rounds(per_round) + (f", {n} queries" if per_round else ""))
            else:
                cells += [""] * len(columns)
            out.append("| " + " | ".join(cells) + " |")
    out.append("")
    out.append("Right: queries whose values matched Rootling's on every document. "
               "CTS: cases of the JSONPath Compliance Test Suite passed.")
    out.append("")
    return out


MARKS = {"error": "✗", "wrong": "wrong", "unchecked": "?"}


def summary(results):
    out = [f"# Benchmarks, {results['date']}", ""]
    m = results["machine"]
    rounds = sorted({len(entry["rounds"]) for entry in results["languages"].values()})
    shown = " or ".join(str(n) for n in rounds)
    out.append(f"{m['cpu']}, {m['cores']} threads, {m['memory_gib']} GiB, in a {m['where']} "
               f"(Linux {m['kernel']}). {shown} rounds. Rootling {results['rootling']}, "
               f"Temper {results['temper']}.")
    out.append("")
    sizes = {name: size for name, size in results["inputs_sizes"].items()}
    names = [name for name, _, _ in results["inputs"]]
    out.append("Documents: " + ", ".join(f"{n} ({sizes[n] / 1000:.0f} KB)" for n in names) + ".")
    out.append("")
    out += headline(results)
    digests = {}
    for language, entry in results["languages"].items():
        for query, by_name in entry.get("rootling_digests", {}).items():
            for name, digest in by_name.items():
                digests.setdefault((query, name), set()).add(digest)
    disagree = sorted(k for k, v in digests.items() if len(v) > 1)
    if digests:
        out.append("Rootling's values agree in every language run." if not disagree else
                   "Rootling's values differ between languages on: "
                   + ", ".join(f"{q} ({n})" for q, n in disagree) + ".")
        out.append("")
    for language in LANGUAGES:
        entry = results["languages"].get(language)
        if not entry:
            continue
        libraries = libraries_of(language)
        others = libraries[1:]
        samples = gathered(entry)

        def median(key):
            return statistics.median(t for run in samples[key] for t in run)

        def spread(key):
            every = [t for run in samples[key] for t in run]
            return min(every), max(every)

        out.append(f"## {NAMES[language]}")
        out.append("")
        versions = ", ".join(f"{lib} {entry['packages'].get(lib, '?')}" for lib in others)
        out.append(f"{entry['runtime']}" + (f"; {versions}" if versions else "") + ".")
        out.append("")
        for name in names:
            out.append(f"Querying {name} ({sizes[name] / 1000:.0f} KB), compiled once. Rootling's median time "
                       "(fastest and slowest sample), and for each other library its time over Rootling's "
                       "and its own median, or why it wasn't timed.")
            out.append("")
            header = ["Query", "Values", "Rootling"] + others
            out.append("| " + " | ".join(header) + " |")
            out.append("|" + "---|" * len(header))
            for query, _ in QUERIES:
                key = ("rootling", "query", query, name)
                count = entry["counts"].get(query, {}).get(name, "")
                if key in samples:
                    low, high = spread(key)
                    cells = [query, str(count), f"{fmt_time(median(key))} ({fmt_time(low)} to {fmt_time(high)})"]
                else:
                    cells = [query, str(count), MARKS.get(entry["checks"]["rootling"][query].get(name), "")]
                for lib in others:
                    verdict = entry["checks"][lib][query].get(name)
                    other = (lib, "query", query, name)
                    if other in samples and key in samples:
                        per_round, _ = ratio_rounds(samples, lib, "query", [(query, name)])
                        cell = f"{fmt_ratio(1 / statistics.median(per_round))}×, {fmt_time(median(other))}"
                        cells.append(cell + (" (order)" if verdict == "order" else ""))
                    else:
                        cells.append(MARKS.get(verdict, verdict or ""))
                out.append("| " + " | ".join(cells) + " |")
            out.append("")
        out.append("Compiling each query, and loading each document (parsing its JSON: std/json for Rootling, "
                   "the library's usual parser for the others), medians.")
        out.append("")
        header = ["Task"] + libraries
        out.append("| " + " | ".join(header) + " |")
        out.append("|" + "---|" * len(header))
        for query, _ in QUERIES:
            cells = [f"compile {query}"]
            for lib in libraries:
                key = (lib, "compile", query, "-")
                cells.append(fmt_time(median(key)) if key in samples else "")
            out.append("| " + " | ".join(cells) + " |")
        for name in names:
            cells = [f"load {name}"]
            for lib in libraries:
                key = (lib, "load", "-", name)
                cells.append(fmt_time(median(key)) if key in samples else "")
            out.append("| " + " | ".join(cells) + " |")
        out.append("")
        if entry.get("errors"):
            out.append("Errors (✗ above) and wrong values, the first for each query:")
            out.append("")
            for lib, by_query in entry["errors"].items():
                for query, message in by_query.items():
                    out.append(f"- {lib}, {query}: `{message.replace('`', chr(39))}`")
            out.append("")
        failures = {}
        for round_rows in entry["rounds"]:
            for row in round_rows:
                if "error" in row:
                    failures.setdefault((row["library"], row["task"], row["query"], row["error"]), set()).add(
                        row["input"])
        if failures:
            out.append("Timing runs that failed:")
            out.append("")
            for (library, task, query, error), inputs in sorted(failures.items()):
                out.append(f"- {library} {task} {query} {', '.join(sorted(inputs))}: `{error}`")
            out.append("")
        if entry.get("cts"):
            out.append("JSONPath Compliance Test Suite: cases failed.")
            out.append("")
            for lib, cts in entry["cts"].items():
                shown = "; ".join(cts["failed"][:12]) + ("; …" if len(cts["failed"]) > 12 else "")
                out.append(f"- {lib}: {cts['total'] - cts['passed']} of {cts['total']}" + (f": {shown}" if shown else ""))
            out.append("")
        if entry.get("memory"):
            memory = entry["memory"]
            out.append(f"Peak memory loading {LARGE} ({sizes[LARGE] // 1000} KB), and loading it and running "
                       f"{MEMORY_QUERY} ({dict(QUERIES)[MEMORY_QUERY]}), above a worker that only reads it "
                       f"({memory['baseline_kib'] // 1024} MiB):")
            out.append("")
            out.append("| Library | load | load and query |")
            out.append("|---|---|---|")
            for lib in libraries:
                row = memory["libraries"].get(lib, {})
                cells = [f"{max(0, row[t] - memory['baseline_kib']) / 1024:.0f} MiB" if t in row else ""
                         for t in ("load", "query")]
                out.append(f"| {lib} | " + " | ".join(cells) + " |")
            out.append("")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("languages", nargs="*", metavar="LANGUAGE", help=", ".join(LANGUAGES))
    parser.add_argument("--rounds", type=int, default=3, help="whole runs of each language (default 3)")
    parser.add_argument("--samples", type=int, default=7, help="most timed samples per job (default 7)")
    parser.add_argument("--quick", action="store_true",
                        help="the small and medium documents and one short round, to check it all works")
    parser.add_argument("--no-build", action="store_true", help="skip building the bench projects")
    parser.add_argument("--no-memory", action="store_true", help="skip peak memory")
    parser.add_argument("--no-cts", action="store_true", help="skip the compliance suite")
    parser.add_argument("--check-only", action="store_true", help="check values and run the suite, but don't time")
    parser.add_argument("--add-rounds", action="store_true",
                        help="add the rounds to the day's file's for each language, keeping its suite and memory "
                             "results when skipped, so a long run can be split")
    parser.add_argument("--lock", help="a file to hold an exclusive flock on while building and timing")
    parser.add_argument("--out", help="results file (default bench/results/<date>.json)")
    parser.add_argument("--summary", metavar="RESULTS", help="print the summary of a results file and stop")
    args = parser.parse_args()
    if args.summary:
        path = Path(args.summary)
        text = summary(json.loads(path.read_text(encoding="utf-8")))
        print(text)
        return
    languages = args.languages or list(LANGUAGES)
    unknown = set(languages) - set(LANGUAGES)
    if unknown:
        parser.error(f"unknown: {', '.join(sorted(unknown))}")
    settings = {
        "warmup_ms": 300,
        "sample_ms": 100,
        "samples": args.samples,
        "budget_ms": 2000,
        "rounds": 0 if args.check_only else args.rounds,
    }
    if args.quick:
        settings.update(warmup_ms=50, sample_ms=20, samples=3, budget_ms=300, rounds=0 if args.check_only else 1)
    started = datetime.datetime.now(datetime.timezone.utc)
    date = started.date().isoformat()
    out_path = Path(args.out) if args.out else RESULTS / f"{date}.json"
    if out_path.exists():
        results = json.loads(out_path.read_text(encoding="utf-8"))
    else:
        results = {"date": date, "languages": {}}
    inputs = make_inputs(args.quick)
    cts_path, cases = make_cts()
    failed = []
    if not args.no_build:
        for language in list(languages):
            print(f"building {language}", file=sys.stderr, flush=True)
            try:
                build(language, args.lock)
            except (RuntimeError, OSError) as error:
                print(f"{language}: build failed\n{error}", file=sys.stderr)
                failed.append(language)
                languages.remove(language)
    entries = {}
    for language in list(languages):
        print(f"checking {language}", file=sys.stderr, flush=True)
        try:
            entries[language] = check_language(language, inputs, args.lock)
            if not args.no_cts:
                print(f"compliance suite: {language}", file=sys.stderr, flush=True)
                entries[language]["cts"] = cts_language(language, cases, args.lock)
        except (RuntimeError, OSError) as error:
            print(f"{language}: failed\n{error}", file=sys.stderr)
            failed.append(language)
            languages.remove(language)
    rounds = {language: [] for language in languages}
    for round in range(settings["rounds"]):
        for language in list(languages):
            print(f"round {round + 1}: {language}", file=sys.stderr, flush=True)
            try:
                rounds[language].append(
                    time_language(language, inputs, entries[language]["checks"], settings, args.lock))
            except (RuntimeError, OSError) as error:
                print(f"{language}: failed\n{error}", file=sys.stderr)
                failed.append(language)
                languages.remove(language)
    large = next((path for name, path, _ in inputs if name == LARGE), None)
    found_runtimes = runtimes(languages)
    found_packages = packages(languages)
    for language in languages:
        memory = None
        if large and not args.no_memory:
            print(f"memory: {language}", file=sys.stderr, flush=True)
            text = dict(QUERIES)[MEMORY_QUERY]
            try:
                memory = {
                    "baseline_kib": peak_memory(language, "none", "read", large, "-", args.lock),
                    "libraries": {
                        library: {task: peak_memory(language, library, task, large, text, args.lock)
                                  for task in ("load", "query")}
                        for library in libraries_of(language)
                    },
                }
            except (RuntimeError, OSError) as error:
                print(f"{language}: memory failed\n{error}", file=sys.stderr)
            after(language)
        previous = results["languages"].get(language, {}) if args.add_rounds else {}
        entry = {
            "runtime": found_runtimes[language],
            "packages": found_packages,
            **entries[language],
            "rounds": previous.get("rounds", []) + rounds[language],
            "memory": memory or previous.get("memory"),
        }
        if "cts" not in entry and "cts" in previous:
            entry["cts"] = previous["cts"]
        results["languages"][language] = entry
    results.update(
        date=date,
        started=started.isoformat(timespec="seconds"),
        finished=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        machine=machine(),
        settings=settings,
        temper=found_runtimes["temper"],
        rootling=found_runtimes["rootling"],
        queries=QUERIES,
        inputs=[(name, size, "document") for name, _, size in inputs],
        inputs_sizes={name: size for name, _, size in inputs},
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(dump(results), encoding="utf-8")
    text = summary(results)
    out_path.with_suffix(".md").write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"\nWrote {out_path.relative_to(ROOT) if out_path.is_relative_to(ROOT) else out_path}", file=sys.stderr)
    if failed:
        print(f"Failed: {' '.join(failed)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

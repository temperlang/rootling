"""Times JSONPath libraries in Python, for scripts/bench.py.

    .venv/bin/python bench/py/bench.py check PLAN
    .venv/bin/python bench/py/bench.py time PLAN
    .venv/bin/python bench/py/bench.py cts LIBRARY FILE SKIP
    .venv/bin/python bench/py/bench.py mem LIBRARY TASK FILE QUERY

See bench/README.md for the plans and what each task does.
"""

import gc
import json
import sys
import time

import jsonpath
import jsonpath_ng.ext
from rootling import JsonValueNavigator, JsonPath
from temper_std.json import JsonTextProducer, parse_json


def rootling_json(value):
    out = JsonTextProducer()
    value.produce(out)
    return out.to_json_string()


# Each library: load (JSON text to its document), compile (query text
# to a compiled query), run (compiled query and document to a list of
# values), and dump (a list of values to JSON text).
def rootling():
    return {
        "load": parse_json,
        "compile": JsonPath.compile,
        "run": lambda query, doc: query.values(doc),
        "dump": lambda values: "[" + ",".join(rootling_json(v) for v in values) + "]",
    }


def rootling_values():
    # Python's own values, as json.loads gives them, through the
    # connected navigator.
    navigator = JsonValueNavigator()
    return {
        "load": json.loads,
        "compile": JsonPath.compile,
        "run": lambda query, doc: query.values_in(doc, navigator),
        "dump": json.dumps,
    }


def python_jsonpath():
    # Its RFC 9535 mode; the default adds its own extensions.
    env = jsonpath.JSONPathEnvironment(strict=True)
    return {
        "load": json.loads,
        "compile": env.compile,
        "run": lambda query, doc: query.findall(doc),
        "dump": json.dumps,
    }


def jsonpath_ng_library():
    # The extended parser, which has filters.
    return {
        "load": json.loads,
        "compile": jsonpath_ng.ext.parse,
        "run": lambda query, doc: [match.value for match in query.find(doc)],
        "count": lambda query, doc: len(query.find(doc)),
        "dump": json.dumps,
    }


LIBRARIES = {"rootling": rootling, "rootling-values": rootling_values, "python-jsonpath": python_jsonpath, "jsonpath-ng": jsonpath_ng_library}


def read(path):
    with open(path, encoding="utf-8", newline="") as file:
        return file.read()


def one_line(error):
    try:
        text = str(error)
    except Exception:  # noqa: BLE001 - python-jsonpath's can fail on an empty query
        text = repr(error.args)
    return f"{type(error).__name__}: {text}".replace("\n", " ").replace("\t", " ")[:300]


def measure(op, warmup_ms, sample_ms, samples, budget_ms):
    """Per-op seconds for each sample, the ops per sample, and a checksum."""
    count = 0
    start = time.perf_counter()
    while True:
        check = op()
        count += 1
        elapsed = time.perf_counter() - start
        if elapsed * 1000 >= warmup_ms and count >= 2:
            break
    per_op = elapsed / count
    inner = max(1, round(sample_ms / 1000 / per_op))
    samples = max(3, min(samples, int(budget_ms / 1000 / (per_op * inner))))
    times = []
    for _ in range(samples):
        gc.collect()
        start = time.perf_counter()
        for _ in range(inner):
            op()
        times.append((time.perf_counter() - start) / inner)
    return times, inner, check


def main():
    mode = sys.argv[1]
    made, docs = {}, {}

    def library(name):
        if name not in made:
            made[name] = LIBRARIES[name]()
        return made[name]

    def doc(name, path):
        if (name, path) not in docs:
            docs[(name, path)] = library(name)["load"](read(path))
        return docs[(name, path)]

    if mode == "mem":
        name, task, path, query = sys.argv[2:6]
        if name == "none":
            print(len(read(path)))
            return
        lib = library(name)
        document = lib["load"](read(path))
        if task == "query":
            print(len(lib["run"](lib["compile"](query), document)))
        return
    if mode == "cts":
        name, path, skip = sys.argv[2], sys.argv[3], int(sys.argv[4])
        lib = library(name)
        lines = read(path).split("\n")
        for i in range(skip, len(lines) // 2):
            try:
                selector = json.loads(lines[2 * i])
                document = lib["load"](lines[2 * i + 1])
                values = lib["run"](lib["compile"](selector), document)
                print("ok", lib["dump"](values), sep="\t", flush=True)
            except Exception as error:  # noqa: BLE001 - any failure is the result
                print("error", one_line(error), sep="\t", flush=True)
        return
    with open(sys.argv[2], encoding="utf-8") as plan:
        lines = [line.split("\t") for line in plan.read().splitlines() if line]
    if mode == "check":
        for name, _, text, path in lines:
            try:
                lib = library(name)
                values = lib["run"](lib["compile"](text), doc(name, path))
                print("ok", lib["dump"](values), sep="\t", flush=True)
            except Exception as error:  # noqa: BLE001
                print("error", one_line(error), sep="\t", flush=True)
        return
    warmup_ms, sample_ms, samples, budget_ms = (int(x) for x in lines[0][0].split())
    for name, task, _, text, path in lines[1:]:
        lib = library(name)
        if task == "load":
            source = read(path)
            op = lambda: lib["load"](source) and 1  # noqa: E731
        elif task == "compile":
            op = lambda: lib["compile"](text) and 1  # noqa: E731
        else:
            query, document = lib["compile"](text), doc(name, path)
            count = lib.get("count") or (lambda q, d: len(lib["run"](q, d)))
            op = lambda: count(query, document)  # noqa: E731
        times, inner, check = measure(op, warmup_ms, sample_ms, samples, budget_ms)
        print(inner, check, " ".join(f"{t:.9g}" for t in times), sep="\t", flush=True)


if __name__ == "__main__":
    main()

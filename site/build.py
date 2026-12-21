# /// script
# requires-python = ">=3.11"
# ///
"""Builds Rootling's site into `site/build/`.

    npm ci --prefix site
    temper build -b js
    uv run site/build.py
    python3 -m http.server --bind 127.0.0.1 -d site/build

The page is static: everything on it is built into `index.html` here, and
its small script only switches the language tabs and runs the playground.
Type-checks those scripts with TypeScript first (`--no-check` skips that,
for a quick look).

Nothing Rootling gives on the page is typed by hand. The build runs it,
or takes it from what CI checks every language prints, so the page can't
say what Rootling doesn't do:

- The opening shows the `snippet: run` part of each language's tour in
  `demos/tour/`, and what the tour prints for one of its command lines,
  from `demos/tour/expected.txt`, which CI checks every language's tour
  prints. "Try it" shows each tour's `snippet: compile` part.
- The playground runs Rootling's JavaScript build in the page
  (`playground.js`). The build runs the same code in Node
  (`playground-node.mjs`) against the built `lib/`, for each command line
  in `demos/run.py`'s `CASES` that only runs queries, and fails unless
  what it gives, written as the tour writes it, is exactly that line's
  transcript in `expected.txt`. Its example queries must be among those,
  and what it shows before any edit is from that run.
- The sections on checking, paths, regular expressions, and numbers show
  each language's snippets from its examples, beside the tour
  (`examples.py` and the like), and what they print from
  `demos/tour/examples.txt`, which CI checks every language's examples
  print.
- The compliance counts come from the vendored suite and the skips in
  `scripts/cts_tests.py`, and how to build each language's tour from
  `demos/README.md`'s table.

A snippet is the lines between a comment `snippet: NAME` and a comment
`end snippet`, each alone on its line, dedented. The build fails if one
is missing, or if the page has a slot left unfilled.
"""

import difflib
import gzip
import hashlib
import html
import importlib.util
import json
import re
import shlex
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OUT = SITE / "build"
TOUR = ROOT / "demos" / "tour"
JS = ROOT / "temper.out" / "js"
REPO = "https://github.com/temperlang/rootling"

# Each language's tour, in the site's (alphabetical) order: name, id, its
# folder in demos/tour/, the tour, the examples, its line comment, and the
# file naming the generated library as a dependency.
LANGUAGES = [
    ("C++", "cpp", "cpp", "tour.cpp", "examples.cpp", "//", "CMakeLists.txt"),
    ("C#", "cs", "csharp", "Program.cs", "examples/Program.cs", "//", "Tour.csproj"),
    ("Java", "java", "java", "src/main/java/Tour.java", "src/main/java/Examples.java", "//", "build.gradle.kts"),
    ("JavaScript", "js", "js", "tour.js", "examples.js", "//", "package.json"),
    ("Lua", "lua", "lua", "tour.lua", "examples.lua", "--", "paths.lua"),
    ("Python", "py", "py", "tour.py", "examples.py", "#", "pyproject.toml"),
    ("Rust", "rs", "rust", "src/main.rs", "src/site_examples.rs", "//", "Cargo.toml"),
]
DEFAULT_LANGUAGE = "py"

# The tour's command line the opening shows.
HERO_RUN = "jpath '$..book[?@.price < 10].title' < ../store.json"

# The playground's example queries, each from a tour command line the
# build checks, and the query it starts with.
CHIPS = [
    ("names", "$.store.bicycle"),
    ("wildcard", "$.store.book[*].title"),
    ("slice", "$.store.book[1:3].title"),
    ("descendants", "$..author"),
    ("filter", "$..book[?@.price < 10].title"),
    ("length", "$..book[?length(@.title) > 12].title"),
    ("count", "$..book[?count(@.*) == 5].title"),
    ("match", '$..book[?match(@.isbn, "978-0-14-.*")].title'),
    ("search", '$..book[?search(@.author, "Mel|Hug")].author'),
]
PLAY_FIRST = "$..book[?@.price < 10].title"

# The sections showing the examples, in the order examples.txt prints
# them.
EXAMPLES = ["check", "paths", "regex", "numbers"]

# The library's entry points, by the import map's names, from which the
# build copies every module they import.
IMPORTS = {
    "rootling": "rootling/index.js",
    "@temperlang/core": "temper-core/index.js",
    "@temperlang/std/json": "std/json.js",
    "@temperlang/std/regex": "std/regex.js",
    "temper-regex-parser/iregexp": "temper-regex-parser/iregexp.js",
    "temper-regex-parser/shared": "temper-regex-parser/shared.js",
}
ENTRIES = ["rootling", "@temperlang/std/json"]


def esc(text):
    return html.escape(text, quote=True)


def rel(path):
    return path.relative_to(ROOT).as_posix()


def snippets(path, comment):
    """Every snippet in a file, by name: each of its blocks, dedented,
    joined by a blank line, in order."""
    found = {}
    name = None
    block = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text.startswith(f"{comment} snippet: "):
            if name is not None:
                raise SystemExit(f"{rel(path)}: snippet {text!r} starts inside snippet {name!r}.")
            name, block = text.removeprefix(f"{comment} snippet: "), []
        elif text == f"{comment} end snippet":
            if name is None:
                raise SystemExit(f"{rel(path)}: `{comment} end snippet` outside a snippet.")
            found.setdefault(name, []).append(textwrap.dedent("\n".join(block)).strip("\n"))
            name = None
        elif name is not None:
            block.append(line)
    if name is not None:
        raise SystemExit(f"{rel(path)}: snippet {name!r} has no `{comment} end snippet`.")
    # One blank line at most, where Python's style puts two.
    return {name: re.sub(r"\n{3,}", "\n\n", "\n\n".join(blocks)) + "\n" for name, blocks in found.items()}


def snippet(path, name, comment):
    found = snippets(path, comment)
    if name not in found:
        raise SystemExit(f"{rel(path)} needs a `{comment} snippet: {name}` block.")
    return found[name]


# A small highlighter, after the one on Argmas's site, run here so the
# page needs no script for it.
KEYWORDS = set(
    (
        "and as auto bool break case catch class const continue def do double else elif end except export "
        "false final fn for from function if import in include instanceof int let local match mut new None nil "
        "not null of or orelse panic private public return self static string struct switch then this throw true "
        "True False try type typename use using var void while Some Ok"
    ).split()
)


def highlight(source, comment):
    """Source as HTML, with comments, strings, numbers, keywords, and
    type-like names in spans."""
    comment_pattern = {"#": r"#[^\n]*", "--": r"--[^\n]*"}.get(comment, r"//[^\n]*|/\*[\s\S]*?\*/")
    token = re.compile(
        rf"({comment_pattern})|"
        r'("""[\s\S]*?"""|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|`(?:[^`\\]|\\.)*`)|'
        r"\b(\d+(?:\.\d+)?)\b|([A-Za-z_]\w*)"
    )
    out = []
    last = 0
    for m in token.finditer(source):
        out.append(esc(source[last : m.start()]))
        text, is_comment, is_string, is_number, word = m[0], m[1], m[2], m[3], m[4]
        if is_comment:
            cls = "comment"
        elif is_string:
            cls = "string"
        elif is_number:
            cls = "number"
        elif word in KEYWORDS:
            cls = "keyword"
        elif re.match(r"[A-Z][a-z]", word):
            cls = "type"
        else:
            cls = None
        out.append(f'<span class="tok-{cls}">{esc(text)}</span>' if cls else esc(text))
        last = m.end()
    out.append(esc(source[last:]))
    return "".join(out)


def code_block(source, comment, label):
    return f'<pre class="source" tabindex="0" aria-label="{esc(label)}"><code>{highlight(source, comment)}</code></pre>'


def term(line, stdout="", stderr="", status=None):
    """A terminal: the command line, what it printed, standard error in its
    own color, and the exit status."""
    out = [f'<span class="cmd"><span class="prompt" aria-hidden="true">$ </span>{esc(line)}</span>\n']
    out.append(esc(stdout))
    if stderr:
        out.append(f'<span class="stderr">{esc(stderr)}</span>')
    if status is not None:
        out.append(f'<span class="status status-{"ok" if status == 0 else "err"}">exit status {status}</span>')
    return f'<pre class="term" tabindex="0" aria-label="What {esc(line)} prints">{"".join(out)}</pre>'


def tabs(group, labels):
    out = ['<div class="tabs" role="tablist" aria-label="Language">']
    for name, id in labels:
        on = id == DEFAULT_LANGUAGE
        out.append(
            f'<button type="button" role="tab" id="tab-{group}-{id}" data-lang="{id}" aria-controls="panel-{group}-{id}" '
            f'aria-selected="{str(on).lower()}" tabindex="{0 if on else -1}">{esc(name)}</button>'
        )
    out.append("</div>")
    return "".join(out)


def panel(group, id, body):
    hidden = "" if id == DEFAULT_LANGUAGE else " hidden"
    return f'<div class="lang-panel" role="tabpanel" id="panel-{group}-{id}" aria-labelledby="tab-{group}-{id}"{hidden}>{body}</div>'


def lang_code(name, examples=False):
    """Tabs with each language's snippet `name`, from its tour or, with
    `examples`, its examples."""
    out = [tabs(name, [(n, id) for n, id, *_ in LANGUAGES])]
    for lang, id, folder, tour, example, comment, _ in LANGUAGES:
        program = example if examples else tour
        source = snippet(TOUR / folder / program, name, comment)
        link = f'<a href="{REPO}/blob/main/demos/tour/{folder}/{program}"><code>demos/tour/{folder}/{program}</code></a>'
        label = f"{lang}, from the {'examples' if examples else 'tour'}"
        out.append(panel(name, id, code_block(source, comment, label) + f'<p class="run">From {link}</p>'))
    return "".join(out)


# The tour's transcript, and the playground's runs checked against it.


def tour_module():
    spec = importlib.util.spec_from_file_location("tour_run", ROOT / "demos" / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def transcript_blocks():
    """expected.txt, by command line: what follows each `$ ` line, up to
    the next."""
    blocks = {}
    line = None
    for text in (TOUR / "expected.txt").read_text(encoding="utf-8").splitlines(keepends=True):
        if text.startswith("$ "):
            line = text[2:].rstrip("\n")
            blocks[line] = ""
        elif line is not None:
            blocks[line] += text
    return {line: block.rstrip("\n") + "\n" for line, block in blocks.items()}


def query_runs(module):
    """The tour's command lines that only run queries, with each one's
    queries and document: `jpath QUERY...`, its document from standard
    input or `-f`."""
    runs = []
    for line in module.CASES:
        args, input = module.split(line, TOUR / "js")
        if len(args) >= 2 and args[0] == "-f":
            file = TOUR / "js" / args[1]
            if not file.exists():
                continue
            input, args = file.read_text(encoding="utf-8"), args[2:]
        if args and not any(arg.startswith("-") for arg in args):
            runs.append({"line": line, "queries": args, "document": input})
    return runs


def run_playground(runs):
    """Runs the built page's playground code in Node, as the page does."""
    try:
        run = subprocess.run(
            ["node", str(SITE / "playground-node.mjs"), str(OUT)],
            input=json.dumps([{"document": r["document"], "queries": r["queries"]} for r in runs]),
            capture_output=True,
            encoding="utf-8",
        )
    except FileNotFoundError:
        raise SystemExit("The build needs Node (24 or later), to run the playground's code.")
    if run.returncode:
        raise SystemExit(f"The playground's code doesn't run as the page runs it:\n{run.stderr}")
    return json.loads(run.stdout)


def as_tour(found):
    """What the playground found for a run, written as the tour's `jpath`
    writes it in a transcript."""
    if "errors" in found:
        stderr = "".join(f"jpath: {e['message']}\n  {e['query']}\n  {' ' * e['offset']}^\n" for e in found["errors"])
        return f"(standard error)\n{stderr}(exit status 2)\n"
    if "problem" in found:
        return f"(standard error)\njpath: not JSON: {found['problem']}\n(exit status 1)\n"
    stdout = "".join(f"# {r['query']}\n" + "".join(f"{n['path']} = {n['json']}\n" for n in r["nodes"]) for r in found["results"])
    return f"{stdout}(exit status 0)\n"


def check_playground(runs, found, blocks):
    """Fails unless each run, as the tour writes it, is what every
    language's tour prints."""
    for run, result in zip(runs, found, strict=True):
        expected, actual = blocks[run["line"]], as_tour(result)
        if actual != expected:
            diff = difflib.unified_diff(
                expected.splitlines(keepends=True), actual.splitlines(keepends=True), "expected.txt", "the playground"
            )
            raise SystemExit(f"The playground gives otherwise for {run['line']}:\n{''.join(diff)}")


def hero_run(blocks):
    if HERO_RUN not in blocks:
        raise SystemExit(f"demos/run.py has no case {HERO_RUN!r}, which the opening shows.")
    block = blocks[HERO_RUN]
    m = re.fullmatch(r"([\s\S]*?)\(exit status (\d+)\)\n", block)
    if not m or "(standard error)" in block:
        raise SystemExit(f"The opening's run should print only to standard output:\n{block}")
    return term(HERO_RUN, m[1], status=int(m[2]))


def matches_html(result):
    """The playground's matches, as app.js shows them."""
    lines = "".join(
        f'<span class="path">{esc(n["path"])}</span> = <span class="value">{esc(n["json"])}</span>\n'
        for n in result["nodes"]
    )
    return (
        '<pre class="term matches" tabindex="0" aria-label="The matches, each with its normalized path">'
        f"{lines}</pre>"
    )


def play_parts(runs, found):
    """The playground before any edit: the example queries, the first one's
    matches in the tour's document, and that document."""
    checked = {}
    for run, result in zip(runs, found):
        for r in result.get("results", []):
            if run["document"] == (TOUR / "store.json").read_text(encoding="utf-8"):
                checked[r["query"]] = r
    for _, query in CHIPS:
        if query not in checked:
            raise SystemExit(f"The example query {query!r} isn't run on store.json by any of demos/run.py's CASES.")
    first = checked[PLAY_FIRST]
    chips = "".join(
        f'<li><button type="button" class="chip" data-query="{esc(query)}">'
        f'<span class="chip-kind">{esc(kind)}</span> {esc(query)}</button></li>'
        for kind, query in CHIPS
    )
    n = len(first["nodes"])
    return {
        "PLAY_QUERY": esc(PLAY_FIRST),
        "PLAY_CHIPS": chips,
        "PLAY_DOCUMENT": esc((TOUR / "store.json").read_text(encoding="utf-8")),
        "PLAY_COUNT": f"{n} {'node' if n == 1 else 'nodes'}",
        "PLAY_OUTPUT": matches_html(first),
    }


# The examples.


def examples_parts():
    """Each section's snippets, and what every language's examples print
    for them, from examples.txt, a blank line after each section's."""
    printed = (TOUR / "examples.txt").read_text(encoding="utf-8").rstrip("\n").split("\n\n")
    if len(printed) != len(EXAMPLES):
        raise SystemExit(f"demos/tour/examples.txt has {len(printed)} parts, not one each for {EXAMPLES}.")
    parts = {}
    for name, text in zip(EXAMPLES, printed):
        parts[f"{name.upper()}_CODE"] = lang_code(name, examples=True)
        parts[f"{name.upper()}_OUTPUT"] = (
            f'<pre class="output" tabindex="0" aria-label="What every language prints">{esc(text)}\n</pre>'
        )
    return parts


def compliance_parts():
    """The suite's counts: its cases, those skipped, and the rest, which
    must pass on every backend for CI to pass."""
    spec = importlib.util.spec_from_file_location("cts_tests", ROOT / "scripts" / "cts_tests.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cases = json.loads(module.SOURCE.read_text(encoding="utf-8"))["tests"]
    skipped = sum(1 for case in cases if any(picks(case) for picks in module.SKIPS.values()))
    return {"CTS_TOTAL": str(len(cases)), "CTS_SKIPPED": str(skipped), "CTS_PASSED": str(len(cases) - skipped)}


def md_table(text, heading):
    """The rows of the first Markdown table after a line starting with
    `heading`, as lists of cells, without the divider."""
    lines = text.splitlines()
    at = next((i for i, line in enumerate(lines) if line.startswith(heading)), None)
    if at is None:
        raise SystemExit(f"No table after {heading!r}.")
    start = next(i for i in range(at, len(lines)) if lines[i].startswith("|"))
    end = next((i for i in range(start, len(lines)) if not lines[i].startswith("|")), len(lines))
    rows = []
    for line in lines[start:end]:
        cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if not all(set(c) <= set("-: ") for c in cells):
            rows.append(cells)
    return rows


def start_html():
    """Getting started in each language: build the library, then depend on
    it the way its tour does."""
    readme = (ROOT / "demos" / "README.md").read_text(encoding="utf-8")
    rows = {row[0]: row for row in md_table(readme, "| Language |")[1:]}
    backends = {"cpp": "cpp", "cs": "csharp", "java": "java", "js": "js", "lua": "lua", "py": "py", "rs": "rust"}
    out = [tabs("start", [(n, id) for n, id, *_ in LANGUAGES])]
    for lang, id, folder, _, _, _, manifest in LANGUAGES:
        if lang not in rows:
            raise SystemExit(f"demos/README.md's table has no {lang}.")
        if not (TOUR / folder / manifest).exists():
            raise SystemExit(f"demos/tour/{folder}/{manifest} doesn't exist.")
        commands = rows[lang][2].strip("`")
        tour = f"{REPO}/tree/main/demos/tour/{folder}"
        body = (
            '<ol class="steps">'
            f"<li>Build the {esc(lang)} library, from a clone of Rootling: "
            f'<pre class="output cmdline" tabindex="0"><code>temper build -b {backends[id]}</code></pre>'
            f"It lands in <code>temper.out/{backends[id]}/</code>.</li>"
            f'<li>Depend on it by path, as <a href="{tour}/{manifest}"><code>demos/tour/{folder}/{manifest}</code></a> does.</li>'
            f'<li>Or run the tour, in <a href="{tour}"><code>demos/tour/{folder}</code></a>: '
            f'<pre class="output cmdline" tabindex="0"><code>{esc(commands)}</code></pre></li>'
            "</ol>"
        )
        out.append(panel("start", id, body))
    return "".join(out)


# Files.

# A module's static imports and exports from another module, and its
# imports for effect only, each a statement at the start of a line.
MODULE_REFS = re.compile(r'^(?:import|export)\b[^;"]*?\bfrom\s*"([^"]+)";|^import\s*"([^"]+)";', re.M)


def copy_library():
    """Copies the modules the page loads, from the import map's entries
    and everything they import, into `lib/`, without their source map
    comments, as the maps aren't copied. Fails on an import the map
    doesn't name."""
    todo = [JS / IMPORTS[name] for name in ENTRIES]
    seen = set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        text = path.read_text(encoding="utf-8")
        for m in MODULE_REFS.finditer(text):
            spec = m[1] or m[2]
            if spec.startswith("."):
                todo.append((path.parent / spec).resolve())
            elif spec in IMPORTS:
                todo.append(JS / IMPORTS[spec])
            else:
                raise SystemExit(f"{rel(path)} imports {spec}, which the page's import map doesn't name.")
        dest = OUT / "lib" / path.relative_to(JS)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(re.sub(r"\n//# sourceMappingURL=\S+\s*$", "\n", text), encoding="utf-8")
    return sorted(OUT / "lib" / path.relative_to(JS) for path in seen)


def check_import_map(page):
    """The page's import map must name the same files as IMPORTS."""
    m = re.search(r'<script type="importmap">([\s\S]*?)</script>', page)
    imports = json.loads(m[1])["imports"] if m else {}
    if imports != {name: f"./lib/{path}" for name, path in IMPORTS.items()}:
        raise SystemExit(f"index.html's import map isn't IMPORTS: {imports}")


def link_modules(name):
    """Gives each `./x.js` that a built module imports its file's hash, as
    the page's references get theirs."""
    path = OUT / name
    text = path.read_text(encoding="utf-8")

    def hashed(m):
        digest = hashlib.sha256((OUT / m[2]).read_bytes()).hexdigest()[:10]
        return f'{m[1]}"./{m[2]}?v={digest}";'

    path.write_text(re.sub(r'^(import .* from )"\./([\w-]+\.js)";$', hashed, text, flags=re.M), encoding="utf-8")


def sizes(files):
    data = b"".join(f.read_bytes() for f in files)
    return len(data), len(gzip.compress(data, 9))


def check_js():
    """Type-checks the page's scripts, as Argmas's site does."""
    tsc = SITE / "node_modules" / ".bin" / "tsc"
    if not tsc.exists():
        raise SystemExit("Install the site's tools first (npm ci --prefix site), or pass --no-check.")
    if subprocess.run(["npm", "run", "-s", "check"], cwd=SITE).returncode:
        raise SystemExit("The page's scripts don't type-check.")


def main():
    if not (JS / "rootling" / "rootling.internal.js").exists():
        raise SystemExit("Build the library first: temper build -b js")
    if "--no-check" not in sys.argv[1:]:
        check_js()

    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    # GitHub Pages serves files as they are, without Jekyll.
    (OUT / ".nojekyll").touch()
    for name in ["style.css", "app.js", "playground.js"]:
        shutil.copyfile(SITE / name, OUT / name)
    link_modules("app.js")

    page = (SITE / "index.html").read_text(encoding="utf-8")
    check_import_map(page)
    lib = copy_library()
    # The Node run reads the import map from the built page, so it goes
    # in first, as it is; the full page replaces it below.
    (OUT / "index.html").write_text(page, encoding="utf-8")

    blocks = transcript_blocks()
    runs = query_runs(tour_module())
    found = run_playground(runs)
    check_playground(runs, found, blocks)

    parts = {
        "HERO_CODE": lang_code("run"),
        "HERO_RUN": hero_run(blocks),
        **play_parts(runs, found),
        "COMPILE_CODE": lang_code("compile"),
        **examples_parts(),
        **compliance_parts(),
        "START": start_html(),
    }
    for key, value in parts.items():
        if f"<!--{key}-->" not in page:
            raise SystemExit(f"index.html has no <!--{key}-->.")
        page = page.replace(f"<!--{key}-->", value)
    left = re.findall(r"<!--[A-Z_]+-->", page)
    if left:
        raise SystemExit(f"Unfilled in index.html: {', '.join(left)}")
    # Each reference gets its file's hash, so browsers fetch changed files
    # instead of reusing cached ones.
    for ref in ["style.css", "app.js"]:
        digest = hashlib.sha256((OUT / ref).read_bytes()).hexdigest()[:10]
        page = page.replace(f'"{ref}"', f'"{ref}?v={digest}"')
    (OUT / "index.html").write_text(page, encoding="utf-8")

    print(f"The playground matches the tour's transcript for {len(runs)} of its command lines.")
    raw, gz = sizes([OUT / "index.html", OUT / "style.css", OUT / "app.js", OUT / "playground.js"])
    print(f"The page, with its style and scripts: {raw} bytes, {gz} gzipped")
    raw, gz = sizes(lib)
    print(f"Rootling, the regex parser, std/json, and Temper's JS runtime, loaded for the playground: {raw} bytes, {gz} gzipped")
    print(f"Built {rel(OUT)}")


if __name__ == "__main__":
    main()

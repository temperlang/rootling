//! Times JSONPath libraries in Rust, for scripts/bench.py.
//!
//!     target/release/bench check PLAN
//!     target/release/bench time PLAN
//!     target/release/bench cts LIBRARY FILE SKIP
//!     target/release/bench mem LIBRARY TASK FILE QUERY
//!
//! See ../README.md for the plans and what each task does.

use std::cell::RefCell;
use std::collections::HashMap;
use std::hint::black_box;
use std::io::Write;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::time::Instant;

use serde_json::Value;
use temper_std::json::{parse_json, JsonProducer, JsonSyntaxTree, JsonTextProducer};

/// A document, loaded by one library.
enum Doc {
    Rootling(JsonSyntaxTree),
    Serde(Value),
}

/// A compiled query of one library.
enum Query {
    Rootling(rootling::JsonPath),
    SerdeJsonPath(serde_json_path::JsonPath),
    /// With a context keeping the patterns `match` and `search` compile,
    /// as jsonpath-rust's documentation suggests for running a query many times.
    JsonpathRust(jsonpath_rust::parser::model::JpQuery, RefCell<jsonpath_rust::query::JsonPathEvalContext>),
}

fn load(library: &str, text: &str) -> Result<Doc, String> {
    match library {
        "rootling" => parse_json(text).map(Doc::Rootling).map_err(|e| e.problem().to_string()),
        _ => serde_json::from_str(text).map(Doc::Serde).map_err(|e| e.to_string()),
    }
}

fn compile(library: &str, text: &str) -> Result<Query, String> {
    match library {
        "rootling" => rootling::JsonPath::compile(text, None).map(Query::Rootling).map_err(|e| e.message().to_string()),
        "serde_json_path" => serde_json_path::JsonPath::parse(text).map(Query::SerdeJsonPath).map_err(|e| e.to_string()),
        "jsonpath-rust" => jsonpath_rust::parser::parse_json_path(text)
            .map(|query| Query::JsonpathRust(query, RefCell::new(jsonpath_rust::query::JsonPathEvalContext::with_regex_cache())))
            .map_err(|e| e.to_string()),
        _ => panic!("unknown library {library}"),
    }
}

fn rootling_json(value: &JsonSyntaxTree) -> String {
    let out = JsonTextProducer::new(None);
    value.produce(JsonProducer::new(out.clone()));
    out.to_json_string().unwrap().to_string()
}

/// Runs a query, giving how many values it selects, and their JSON if asked.
fn run(query: &Query, doc: &Doc, dump: bool) -> Result<(usize, String), String> {
    match (query, doc) {
        (Query::Rootling(query), Doc::Rootling(doc)) => {
            let values = query.values(doc.clone());
            let text = if dump {
                let parts: Vec<String> = values.iter().map(|v| rootling_json(&v)).collect();
                format!("[{}]", parts.join(","))
            } else {
                String::new()
            };
            Ok((values.len(), text))
        }
        (Query::SerdeJsonPath(query), Doc::Serde(doc)) => {
            let found = query.query(doc);
            if !dump {
                return Ok((found.len(), String::new()));
            }
            let values = found.all();
            Ok((values.len(), serde_json::to_string(&values).unwrap()))
        }
        (Query::JsonpathRust(query, context), Doc::Serde(doc)) => {
            let found = query.execute_with_context(doc, &mut context.borrow_mut()).map_err(|e| e.to_string())?;
            let text = if dump {
                let values: Vec<&Value> = found.iter().map(|r| r.clone().val()).collect();
                serde_json::to_string(&values).unwrap()
            } else {
                String::new()
            };
            Ok((found.len(), text))
        }
        _ => unreachable!("a query and document of different libraries"),
    }
}

/// Compiles and runs, giving the values' JSON, catching panics.
fn once(library: &str, text: &str, doc: &Doc) -> Result<String, String> {
    catch_unwind(AssertUnwindSafe(|| run(&compile(library, text)?, doc, true).map(|(_, json)| json)))
        .unwrap_or_else(|panic| {
            Err(format!(
                "panicked: {}",
                panic.downcast_ref::<String>().cloned().or(panic.downcast_ref::<&str>().map(|s| s.to_string())).unwrap_or_default()
            ))
        })
}

/// Loads a library's document once, giving its key in `docs`.
fn loaded(docs: &mut HashMap<(String, String), Doc>, library: &str, path: &str) -> (String, String) {
    let key = (library.to_string(), path.to_string());
    docs.entry(key.clone()).or_insert_with(|| load(library, &read(path)).expect("a document"));
    key
}

fn one_line(text: &str) -> String {
    text.replace(['\n', '\t'], " ").chars().take(300).collect()
}

fn read(path: &str) -> String {
    std::fs::read_to_string(path).expect("readable")
}

fn measure(op: &mut dyn FnMut() -> usize, warmup_ms: f64, sample_ms: f64, samples: usize, budget_ms: f64) -> (Vec<f64>, usize, usize) {
    let mut count = 0;
    let mut check;
    let start = Instant::now();
    let elapsed = loop {
        check = black_box(op());
        count += 1;
        let elapsed = start.elapsed().as_secs_f64();
        if elapsed * 1000.0 >= warmup_ms && count >= 2 {
            break elapsed;
        }
    };
    let per_op = elapsed / count as f64;
    let inner = ((sample_ms / 1000.0 / per_op).round() as usize).max(1);
    let samples = ((budget_ms / 1000.0 / (per_op * inner as f64)) as usize).min(samples).max(3);
    let mut times = Vec::with_capacity(samples);
    for _ in 0..samples {
        let begin = Instant::now();
        for _ in 0..inner {
            black_box(op());
        }
        times.push(begin.elapsed().as_secs_f64() / inner as f64);
    }
    (times, inner, check)
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    // Panics are caught and reported as results; keep their messages off stderr.
    std::panic::set_hook(Box::new(|_| {}));
    let mut out = std::io::stdout().lock();
    match args[1].as_str() {
        "mem" => {
            let (library, task, path, query) = (&args[2], &args[3], &args[4], &args[5]);
            let text = read(path);
            if library == "none" {
                println!("{}", text.len());
                return;
            }
            let doc = load(library, &text).expect("a document");
            if task == "query" {
                println!("{}", run(&compile(library, query).expect("a query"), &doc, false).expect("values").0);
            }
        }
        "cts" => {
            let (library, path, skip) = (&args[2], &args[3], args[4].parse::<usize>().unwrap());
            let text = read(path);
            let lines: Vec<&str> = text.split('\n').collect();
            for i in skip..lines.len() / 2 {
                let selector: String = serde_json::from_str(lines[2 * i]).expect("a selector");
                let result = load(library, lines[2 * i + 1]).and_then(|doc| once(library, &selector, &doc));
                match result {
                    Ok(json) => writeln!(out, "ok\t{json}"),
                    Err(error) => writeln!(out, "error\t{}", one_line(&error)),
                }
                .unwrap();
                out.flush().unwrap();
            }
        }
        mode => {
            let plan = read(&args[2]);
            let mut lines = plan.lines().filter(|line| !line.is_empty());
            let mut docs: HashMap<(String, String), Doc> = HashMap::new();
            if mode == "check" {
                for line in lines {
                    let f: Vec<&str> = line.split('\t').collect();
                    let key = loaded(&mut docs, f[0], f[3]);
                    match once(f[0], f[2], &docs[&key]) {
                        Ok(json) => writeln!(out, "ok\t{json}"),
                        Err(error) => writeln!(out, "error\t{}", one_line(&error)),
                    }
                    .unwrap();
                    out.flush().unwrap();
                }
                return;
            }
            let head: Vec<f64> = lines.next().unwrap().split(' ').map(|x| x.parse().unwrap()).collect();
            for line in lines {
                let f: Vec<&str> = line.split('\t').collect();
                let (library, task, text, path) = (f[0], f[1], f[3], f[4]);
                let (times, inner, check) = match task {
                    "load" => {
                        let source = read(path);
                        measure(&mut || load(library, &source).map(|_| 1).unwrap(), head[0], head[1], head[2] as usize, head[3])
                    }
                    "compile" => measure(&mut || compile(library, text).map(|_| 1).unwrap(), head[0], head[1], head[2] as usize, head[3]),
                    _ => {
                        let query = compile(library, text).unwrap();
                        let key = loaded(&mut docs, library, path);
                        let d = &docs[&key];
                        measure(&mut || run(&query, d, false).unwrap().0, head[0], head[1], head[2] as usize, head[3])
                    }
                };
                let shown: Vec<String> = times.iter().map(|t| format!("{t:.9e}")).collect();
                writeln!(out, "{inner}\t{check}\t{}", shown.join(" ")).unwrap();
                out.flush().unwrap();
            }
        }
    }
}

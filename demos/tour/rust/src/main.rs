//! A tour of Rootling, from Rust: `jpath`, a small `jq`-like command that
//! queries JSON with JSONPath.
//!
//! The same program exists for each language Rootling supports, and they
//! all print the same text for the same arguments. See demos/README.md for
//! how to run them.

use std::io::Read;
use std::process::ExitCode;

use rootling::JsonPath;
use temper_std::json::{parse_json, JsonProducer, JsonSyntaxTree, JsonTextProducer};

const USAGE: &str = "usage: jpath [--values | --first] [-f FILE] QUERY...\n";

/// A std/json tree as JSON text. Its text is always whole here, so it
/// can't fail.
fn json(value: &JsonSyntaxTree) -> String {
    let out = JsonTextProducer::new(None);
    value.produce(JsonProducer::new(out.clone()));
    out.to_json_string().unwrap().to_string()
}

fn main() -> ExitCode {
    // Options first or anywhere: a query always starts with `$`.
    let mut mode = "nodes".to_string();
    let mut file = None;
    let mut texts = Vec::new();
    let mut args = std::env::args().skip(1).peekable();
    while let Some(arg) = args.next() {
        if arg == "--values" || arg == "--first" {
            mode = arg[2..].to_string();
        } else if arg == "-f" && args.peek().is_some() {
            file = args.next();
        } else if arg.starts_with('-') {
            eprint!("jpath: unknown option {arg}\n{USAGE}");
            return ExitCode::from(2);
        } else {
            texts.push(arg);
        }
    }
    if texts.is_empty() {
        eprint!("{USAGE}");
        return ExitCode::from(2);
    }

    // snippet: compile
    // Compile every query first, so a mistake costs no output. Each error
    // says why and where, in code points from the query's start.
    let mut queries = Vec::new();
    let mut invalid = false;
    for text in &texts {
        match JsonPath::compile(text.as_str(), None) {
            Ok(query) => queries.push(query),
            Err(error) => {
                eprint!("jpath: {}\n  {text}\n  {}^\n", error.message(), " ".repeat(error.offset() as usize));
                invalid = true;
            }
        }
    }
    if invalid {
        return ExitCode::from(2);
    }
    // end snippet

    let source = match &file {
        Some(file) => std::fs::read_to_string(file),
        None => {
            let mut text = String::new();
            std::io::stdin().read_to_string(&mut text).map(|_| text)
        }
    };
    let Ok(source) = source else {
        eprintln!("jpath: can't read {}", file.unwrap_or_default());
        return ExitCode::from(1);
    };
    let document = match parse_json(source) {
        Ok(document) => document,
        Err(error) => {
            eprintln!("jpath: not JSON: {}", error.problem());
            return ExitCode::from(1);
        }
    };

    // snippet: run
    // Run each query on the document: every node with its normalized path,
    // only the values, or only the first node. Documents are passed by
    // value, as cheap clones of an Arc.
    for query in &queries {
        println!("# {}", query.text());
        if mode == "values" {
            for value in query.values(document.clone()).iter() {
                println!("{}", json(value));
            }
        } else if mode == "first" {
            if let Some(node) = query.nodes(document.clone()).first() {
                println!("{} = {}", node.path(), json(&node.value()));
            }
        } else {
            for node in query.nodes(document.clone()).iter() {
                println!("{} = {}", node.path(), json(&node.value()));
            }
        }
    }
    ExitCode::SUCCESS
    // end snippet
}

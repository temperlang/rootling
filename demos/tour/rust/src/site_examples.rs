//! The site's section examples, from Rust.
//!
//! Each `snippet:` block is shown on the site under its section, beside the
//! same example in every other language; demos/run.py runs this program in
//! each language and checks it prints demos/tour/examples.txt.

use rootling::{IndexElement, JsonPath, NameElement};
use temper_core::cast;
use temper_std::json::{parse_json, JsonProducer, JsonSyntaxTree, JsonTextProducer};

/// A std/json tree as JSON text.
fn json(value: &JsonSyntaxTree) -> String {
    let out = JsonTextProducer::new(None);
    value.produce(JsonProducer::new(out.clone()));
    out.to_json_string().unwrap().to_string()
}

/// Runs a query on a document, printing each node's path and value.
fn show(query: &str, document: &JsonSyntaxTree) {
    println!("{query}");
    for node in JsonPath::compile(query).unwrap().nodes(document.clone()).iter() {
        println!("  {} = {}", node.path(), json(&node.value()));
    }
}

fn main() {
    // snippet: check
    // Check queries people type, say in a settings form, before saving them.
    // Compiling is the check: a query that compiles is ready to run.
    for query in [
        "$.store.book[0].title",
        "$.store.book[01]",
        "$['store'",
        "$..book[?length(@.*) > 1]",
        "$..book[?match(@.title, 'M.*') == true]",
    ] {
        println!("{query}");
        match JsonPath::compile(query) {
            Ok(_) => println!("  ok"),
            Err(error) => println!("  error at {}: {}", error.offset(), error.message()),
        }
    }
    // end snippet
    println!();

    // snippet: paths
    // Each node knows its normalized path, as text or as names and indexes,
    // here made into a JSON Pointer (RFC 6901). `cast` tells which an
    // element is.
    let notes = parse_json(r#"{"it's": {"a/b": [10, 20]}, "~ok": true}"#).unwrap();
    for node in JsonPath::compile("$..*").unwrap().nodes(notes).iter() {
        let path = node.path();
        let mut pointer = String::new();
        for element in path.elements().iter() {
            if let Some(name) = cast::<NameElement>(element.clone()) {
                pointer += &format!("/{}", name.name().replace('~', "~0").replace('/', "~1"));
            } else if let Some(index) = cast::<IndexElement>(element.clone()) {
                pointer += &format!("/{}", index.index());
            }
        }
        println!("{path} {pointer}");
    }
    // end snippet
    println!();

    // snippet: regex
    // match() matches a whole string and search() any part, with I-Regexps
    // (RFC 9485), the same everywhere: `.` is any character but a line
    // break. A pattern that isn't an I-Regexp matches nothing.
    let titles = parse_json(r#"["Moby-Dick", "moby dick", "Dick Tracy", "Moby\nDick"]"#).unwrap();
    show("$[?match(@, '[Mm]oby.Dick')]", &titles);
    show("$[?search(@, 'Dick')]", &titles);
    show("$[?match(@, 'Dick')]", &titles);
    show("$[?search(@, 'Dick(')]", &titles);
    // end snippet
    println!();

    // snippet: numbers
    // Numbers compare by value, exactly, with no rounding through doubles.
    let numbers = parse_json("[1, 1.0, 100, 1e2, 9007199254740992, 9007199254740993]").unwrap();
    show("$[?@ == 1]", &numbers);
    show("$[?@ == 100]", &numbers);
    show("$[?@ == 9007199254740993]", &numbers);
    // end snippet
}

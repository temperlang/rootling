// The site's section examples, from C++.
//
// Each `snippet:` block is shown on the site under its section, beside the
// same example in every other language; demos/run.py runs this program in
// each language and checks it prints demos/tour/examples.txt.

#include <iostream>
#include <memory>
#include <string>
#include <vector>

#include "rootling/init.hpp"
#include "std/json.hpp"

using rootling::IndexElement;
using rootling::JsonPath;
using rootling::NameElement;
using temper_std::JsonSyntaxTree;
using temper_std::JsonTextProducer;
using temper_std::parseJson;

// A std/json tree as JSON text.
static std::string json(std::shared_ptr<JsonSyntaxTree> const & value) {
  auto out = JsonTextProducer::make();
  value->produce(out);
  return out->toJsonString().value().str();
}

// Runs a query on a document, printing each node's path and value.
static void show(std::string const & query, std::shared_ptr<JsonSyntaxTree> const & document) {
  std::cout << query << "\n";
  // Temper's lists are shared vectors, kept in a local while looping, or
  // they'd be freed first.
  auto nodes = JsonPath::compile(query).value()->nodes(document);
  for (auto const & node : *nodes) {
    std::cout << "  " << node->get_path()->toString().str() << " = " << json(node->get_value()) << "\n";
  }
}

// Replaces each `from` in `text` with `to`.
static std::string replaced(std::string text, std::string const & from, std::string const & to) {
  for (auto at = text.find(from); at != std::string::npos; at = text.find(from, at + to.size())) {
    text.replace(at, from.size(), to);
  }
  return text;
}

int main() {
  // snippet: check
  // Check queries people type, say in a settings form, before saving them.
  // Compiling is the check: a query that compiles is ready to run.
  for (std::string query : {
           "$.store.book[0].title",
           "$.store.book[01]",
           "$['store'",
           "$..book[?length(@.*) > 1]",
           "$..book[?match(@.title, 'M.*') == true]",
       }) {
    auto compiled = JsonPath::compile(query);
    std::cout << query << "\n";
    if (compiled.has_value()) {
      std::cout << "  ok\n";
    } else {
      auto error = compiled.error();
      std::cout << "  error at " << error->offset << ": " << error->message.str() << "\n";
    }
  }
  // end snippet
  std::cout << "\n";

  // snippet: paths
  // Each node knows its normalized path, as text or as names and indexes,
  // here made into a JSON Pointer (RFC 6901).
  auto notes = parseJson(R"({"it's": {"a/b": [10, 20]}, "~ok": true})").value();
  auto nodes = JsonPath::compile("$..*").value()->nodes(notes);
  for (auto const & node : *nodes) {
    auto path = node->get_path();
    std::string pointer;
    for (auto const & element : *path->elements) {
      if (auto name = std::dynamic_pointer_cast<NameElement>(element)) {
        pointer += "/" + replaced(replaced(name->name.str(), "~", "~0"), "/", "~1");
      } else if (auto index = std::dynamic_pointer_cast<IndexElement>(element)) {
        pointer += "/" + std::to_string(index->index);
      }
    }
    std::cout << path->toString().str() << " " << pointer << "\n";
  }
  // end snippet
  std::cout << "\n";

  // snippet: regex
  // match() matches a whole string and search() any part, with I-Regexps
  // (RFC 9485), the same everywhere: `.` is any character but a line
  // break. A pattern that isn't an I-Regexp matches nothing.
  auto titles = parseJson(R"(["Moby-Dick", "moby dick", "Dick Tracy", "Moby\nDick"])").value();
  show("$[?match(@, '[Mm]oby.Dick')]", titles);
  show("$[?search(@, 'Dick')]", titles);
  show("$[?match(@, 'Dick')]", titles);
  show("$[?search(@, 'Dick(')]", titles);
  // end snippet
  std::cout << "\n";

  // snippet: numbers
  // Numbers compare by value, exactly, with no rounding through doubles.
  auto numbers = parseJson("[1, 1.0, 100, 1e2, 9007199254740992, 9007199254740993]").value();
  show("$[?@ == 1]", numbers);
  show("$[?@ == 100]", numbers);
  show("$[?@ == 9007199254740993]", numbers);
  // end snippet
  return 0;
}

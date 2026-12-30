// A tour of Rootling, from C++: `jpath`, a small `jq`-like command that
// queries JSON with JSONPath.
//
// The same program exists for each language Rootling supports, and they all
// print the same text for the same arguments. See demos/README.md for how
// to run them.

#include <fstream>
#include <iostream>
#include <iterator>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include "rootling/init.hpp"
#include "std/json.hpp"

using rootling::JsonPath;
using temper::core::Str;
using temper_std::JsonSyntaxTree;
using temper_std::JsonTextProducer;

static char const usage[] = "usage: jpath [--values | --first] [-f FILE] QUERY...\n";

// A std/json tree as JSON text. Its text is always whole here, so value()
// can't fail.
static std::string json(std::shared_ptr<JsonSyntaxTree> const & value) {
  auto out = JsonTextProducer::make();
  value->produce(out);
  return out->toJsonString().value().str();
}

int main(int argc, char ** argv) {
  // Options first or anywhere: a query always starts with `$`.
  std::string mode = "nodes";
  std::string file;
  bool fromFile = false;
  std::vector<std::string> texts;
  for (int i = 1; i < argc; i += 1) {
    std::string arg = argv[i];
    if (arg == "--values" || arg == "--first") {
      mode = arg.substr(2);
    } else if (arg == "-f" && i + 1 < argc) {
      i += 1;
      file = argv[i];
      fromFile = true;
    } else if (arg.compare(0, 1, "-") == 0) {
      std::cerr << "jpath: unknown option " << arg << "\n" << usage;
      return 2;
    } else {
      texts.push_back(arg);
    }
  }
  if (texts.empty()) {
    std::cerr << usage;
    return 2;
  }

  // snippet: compile
  // Compile every query first, so a mistake costs no output. Each error
  // says why and where, in code points from the query's start. Temper's
  // errors come back in an Expected, the error or the value.
  std::vector<std::shared_ptr<JsonPath>> queries;
  bool invalid = false;
  for (auto const & text : texts) {
    auto compiled = JsonPath::compile(text);
    if (compiled.has_value()) {
      queries.push_back(compiled.value());
    } else {
      auto error = compiled.error();
      std::cerr << "jpath: " << error->message.str() << "\n  " << text << "\n  "
                << std::string(error->offset, ' ') << "^\n";
      invalid = true;
    }
  }
  if (invalid) {
    return 2;
  }
  // end snippet

  std::ostringstream source;
  if (fromFile) {
    std::ifstream in(file, std::ios::binary);
    if (!in) {
      std::cerr << "jpath: can't read " << file << "\n";
      return 1;
    }
    source << in.rdbuf();
  } else {
    source << std::cin.rdbuf();
  }
  auto parsed = temper_std::parseJson(source.str());
  if (!parsed.has_value()) {
    std::cerr << "jpath: not JSON: " << parsed.error()->problem.str() << "\n";
    return 1;
  }
  auto document = parsed.value();

  // snippet: run
  // Run each query on the document: every node with its normalized path,
  // only the values, or only the first node. Temper's lists are shared
  // vectors, kept in a local while looping, or they'd be freed first.
  for (auto const & query : queries) {
    std::cout << "# " << query->text.str() << "\n";
    if (mode == "values") {
      auto values = query->values(document);
      for (auto const & value : *values) {
        std::cout << json(value) << "\n";
      }
    } else if (mode == "first") {
      auto nodes = query->nodes(document);
      if (!nodes->empty()) {
        auto const & node = nodes->front();
        std::cout << node->get_path()->toString().str() << " = " << json(node->get_value()) << "\n";
      }
    } else {
      auto nodes = query->nodes(document);
      for (auto const & node : *nodes) {
        std::cout << node->get_path()->toString().str() << " = " << json(node->get_value()) << "\n";
      }
    }
  }
  return 0;
  // end snippet
}

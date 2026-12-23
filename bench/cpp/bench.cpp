// Times Rootling in C++, for scripts/bench.py. C++ has no usual JSONPath
// library here to compare with, so this gives Rootling's own times.
//
//     ./build/bench check PLAN
//     ./build/bench time PLAN
//     ./build/bench cts LIBRARY FILE SKIP
//     ./build/bench mem LIBRARY TASK FILE QUERY
//
// See ../README.md for the plans and what each task does.

#include <chrono>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <map>
#include <memory>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

#include "rootling/init.hpp"
#include "std/json.hpp"

using rootling::JsonPath;
using temper::core::Str;
using temper_std::JsonString;
using temper_std::JsonSyntaxTree;
using temper_std::JsonTextProducer;

using Doc = std::shared_ptr<JsonSyntaxTree>;
using Query = std::shared_ptr<JsonPath>;

static std::string read(std::string const &path) {
  std::ifstream file(path, std::ios::binary);
  std::stringstream text;
  text << file.rdbuf();
  return text.str();
}

static std::vector<std::string> split(std::string const &text, char sep) {
  std::vector<std::string> out;
  std::string::size_type start = 0;
  for (;;) {
    auto end = text.find(sep, start);
    out.push_back(text.substr(start, end == std::string::npos ? std::string::npos : end - start));
    if (end == std::string::npos) return out;
    start = end + 1;
  }
}

static std::string oneLine(std::string text) {
  for (auto &c : text) {
    if (c == '\n' || c == '\t') c = ' ';
  }
  return text.substr(0, 300);
}

// Each result is the value or an error's message.
static std::pair<Doc, std::string> load(Str const &text) {
  auto parsed = temper_std::parseJson(text);
  if (!parsed.has_value()) return {nullptr, parsed.error()->problem.str()};
  return {parsed.value(), ""};
}

static std::pair<Query, std::string> compile(Str const &text) {
  auto compiled = JsonPath::compile(text);
  if (!compiled.has_value()) return {nullptr, compiled.error()->message.str()};
  return {compiled.value(), ""};
}

static std::string toJson(Doc const &value) {
  auto out = JsonTextProducer::make();
  value->produce(out);
  return out->toJsonString().value().str();
}

static std::string once(Str const &text, Doc const &doc) {
  auto query = compile(text);
  if (!query.first) return "error\t" + oneLine(query.second);
  auto values = query.first->values(doc);
  std::string out = "ok\t[";
  bool first = true;
  for (auto const &value : *values) {
    if (!first) out += ",";
    first = false;
    out += toJson(value);
  }
  return out + "]";
}

template <class Op>
static void measure(Op op, double warmupMs, double sampleMs, int maxSamples, double budgetMs) {
  using Clock = std::chrono::steady_clock;
  auto seconds = [](Clock::duration d) { return std::chrono::duration<double>(d).count(); };
  long count = 0;
  long check = 0;
  auto start = Clock::now();
  double elapsed;
  for (;;) {
    check = op();
    count += 1;
    elapsed = seconds(Clock::now() - start);
    if (elapsed * 1000 >= warmupMs && count >= 2) break;
  }
  double perOp = elapsed / count;
  long inner = std::max(1L, std::lround(sampleMs / 1000 / perOp));
  int samples = std::max(3, std::min(maxSamples, int(budgetMs / 1000 / (perOp * inner))));
  std::cout << inner << "\t" << check << "\t";
  volatile long sink = 0;
  for (int s = 0; s < samples; s += 1) {
    auto begin = Clock::now();
    for (long i = 0; i < inner; i += 1) sink = sink + op();
    char buffer[32];
    std::snprintf(buffer, sizeof buffer, "%.9e", seconds(Clock::now() - begin) / inner);
    std::cout << (s ? " " : "") << buffer;
  }
  std::cout << std::endl;
}

int main(int argc, char **argv) {
  std::string mode = argv[1];
  if (mode == "mem") {
    std::string library = argv[2], task = argv[3];
    Str text = read(argv[4]);
    if (library == "none") {
      std::cout << text.size() << "\n";
      return 0;
    }
    auto doc = load(text).first;
    if (task == "query") std::cout << compile(Str(std::string(argv[5]))).first->values(doc)->size() << "\n";
    return 0;
  }
  if (mode == "cts") {
    auto lines = split(read(argv[3]), '\n');
    for (size_t i = std::stoul(argv[4]); i < lines.size() / 2; i += 1) {
      auto selector = std::dynamic_pointer_cast<JsonString>(load(Str(lines[2 * i])).first);
      auto doc = load(Str(lines[2 * i + 1]));
      if (!doc.first) {
        std::cout << "error\t" << oneLine(doc.second) << std::endl;
      } else {
        std::cout << once(selector->content, doc.first) << std::endl;
      }
    }
    return 0;
  }
  std::vector<std::vector<std::string>> jobs;
  for (auto const &line : split(read(argv[2]), '\n')) {
    if (!line.empty()) jobs.push_back(split(line, '\t'));
  }
  // Documents, loaded once.
  std::map<std::string, Doc> docs;
  auto doc = [&](std::string const &path) {
    auto found = docs.find(path);
    if (found != docs.end()) return found->second;
    return docs[path] = load(Str(read(path))).first;
  };
  if (mode == "check") {
    for (auto const &job : jobs) std::cout << once(Str(job[2]), doc(job[3])) << std::endl;
    return 0;
  }
  auto head = split(jobs[0][0], ' ');
  double warmupMs = std::stod(head[0]), sampleMs = std::stod(head[1]), budgetMs = std::stod(head[3]);
  int samples = std::stoi(head[2]);
  for (size_t j = 1; j < jobs.size(); j += 1) {
    auto const &job = jobs[j];
    std::string const &task = job[1];
    if (task == "load") {
      Str source = read(job[4]);
      measure([&] { return load(source).first ? 1L : 0L; }, warmupMs, sampleMs, samples, budgetMs);
    } else if (task == "compile") {
      Str text = job[3];
      measure([&] { return compile(text).first ? 1L : 0L; }, warmupMs, sampleMs, samples, budgetMs);
    } else {
      auto query = compile(Str(job[3])).first;
      auto document = doc(job[4]);
      measure([&] { return long(query->values(document)->size()); }, warmupMs, sampleMs, samples, budgetMs);
    }
  }
  return 0;
}

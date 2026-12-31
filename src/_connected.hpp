#pragma once

#include <string>
#include <rootling/init.hpp>

namespace rootling {
namespace _connected {

// C++ has no JsonValueNavigator yet: its JSON libraries aren't standard.
inline temper::core::Str valueNavigatorMissingIn() {
    return temper::core::Str(std::string("C++"));
}

// A Temper panic, saying why.
inline void panicWith(temper::core::Str const & message) {
    temper::core::panic(message.str());
}

} // namespace _connected
} // namespace rootling

//! Rootling's connected functions for Rust.

/// Rust has no JsonValueNavigator yet: its JSON crates aren't in std.
pub(crate) fn value_navigator_missing_in() -> std::sync::Arc<String> {
    std::sync::Arc::new("Rust".to_string())
}

/// A Temper panic, saying why.
pub(crate) fn panic_with(message: impl temper_core::ToArcString) {
    panic!("{}", message.to_arc_string());
}

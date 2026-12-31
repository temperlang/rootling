package rootling;

/** Rootling's connected functions for Java. */
final class RootlingConnected {
    private RootlingConnected() {}

    /** Java has no JsonValueNavigator yet: its JSON libraries aren't in the box. */
    static String valueNavigatorMissingIn() {
        return "Java";
    }

    /** A Temper panic, saying why. */
    static void panicWith(String message) {
        throw new AssertionError(message);
    }
}

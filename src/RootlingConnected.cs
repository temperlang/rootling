using System.Text.Json;

namespace Rootling
{
    /// Rootling's connected functions for C#.
    static class RootlingConnected
    {
        /// JSON text as System.Text.Json's own values, for tests. The
        /// document isn't disposed, so its buffers go to the collector,
        /// not back to their pool.
        internal static object JsonValueOf(string text)
        {
            return JsonDocument.Parse(text).RootElement;
        }
    }
}

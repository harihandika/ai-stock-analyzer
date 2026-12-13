/** Only same-origin relative paths are accepted, so ?next= cannot become an open redirect. */
export function safeNextPath(fallback = "/dashboard"): string {
  if (typeof window === "undefined") return fallback;
  const next = new URLSearchParams(window.location.search).get("next");
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.includes("\\"))
    return fallback;
  if (next.startsWith("/login") || next.startsWith("/register")) return fallback;
  return next;
}

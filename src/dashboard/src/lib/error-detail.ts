/**
 * D-02 (WR-06): Defensive coercion of an unknown response body to a
 * user-facing string. Guards against raw-string bodies, null/undefined,
 * and non-string `detail` fields — never throws on `body.detail` access.
 *
 * Lives in lib/ (Phase 268 IN-05) so hooks can import it without reaching into a page module.
 */
export function coerceErrorDetail(body: unknown): string {
  if (body && typeof body === "object" && typeof (body as {detail?: unknown}).detail === 'string') {
    return (body as { detail: string }).detail
  }
  return String(body ?? "Unknown error")
}

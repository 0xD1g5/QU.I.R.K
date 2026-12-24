/**
 * Pure helpers for the Executive page, extracted into a non-component module
 * so executive.tsx exports only its component (react-refresh/only-export-components)
 * while these stay independently unit-testable.
 */

/**
 * D-02 (WR-06): coerceErrorDetail moved to `@/lib/error-detail` (Phase 268 IN-05);
 * re-exported here so existing page imports keep working.
 */
export { coerceErrorDetail } from "@/lib/error-detail"

import { describe, it, expect } from "vitest"
import { coerceErrorDetail } from "@/lib/error-detail"
import { coerceErrorDetail as viaPage } from "@/pages/executive-utils"

// Phase 268 IN-05: the helper lives in lib/ and the page module still re-exports it.
describe("coerceErrorDetail location (IN-05)", () => {
  it("is the same function from lib and from executive-utils", () => {
    expect(viaPage).toBe(coerceErrorDetail)
  })
  it("returns a string detail and falls back for non-string bodies", () => {
    expect(coerceErrorDetail({ detail: "x" })).toBe("x")
    expect(coerceErrorDetail(null)).toBe("Unknown error")
  })
})

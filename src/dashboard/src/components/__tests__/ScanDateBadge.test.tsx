// Phase 184.3-06 (SCORE-03 SC-2) — the reproduction site.
//
// Roadmap's measured reproduction: a scan that ran at 11:12:58 EDT was rendering as
// "Last scan: Sep 4, 2026 3:13 PM" — the ECMAScript local-parse rule treats an offset-less
// ISO string ("2026-09-04T15:12:58") as UTC, then toLocaleTimeString formats THAT UTC instant
// in the browser's local zone, silently adding back the UTC offset a second time.
//
// The previous version of this file asserted label FORMAT only
// (`textContent.includes("Latest scan:")`) against a fixture that was ALREADY timezone-aware
// ("2026-08-02T14:56:00Z"), so the suite could never observe the skew — the "render tests
// assert presence, not appearance" failure this codebase has hit before. This file replaces
// that blind assertion with a TZ-pinned wall-clock proof.
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { ScanDateBadge } from "../ScanDateBadge"
import { TooltipProvider } from "@/components/ui/tooltip"

const mockUseScanList = vi.fn()

const mockUseSelectedScan = vi.fn()

vi.mock("@/hooks/useScanList", () => ({
  useScanList: () => mockUseScanList(),
}))

vi.mock("@/hooks/useSelectedScan", () => ({
  useSelectedScan: () => mockUseSelectedScan(),
}))

function renderBadge() {
  return render(
    <TooltipProvider>
      <ScanDateBadge />
    </TooltipProvider>,
  )
}

describe("ScanDateBadge — TAIL-01 persistent scan-date badge", () => {
  beforeEach(() => {
    mockUseSelectedScan.mockReturnValue({ selectedScanId: null, setSelectedScanId: () => {} })
    vi.stubEnv("TZ", "America/New_York")
  })

  afterEach(() => {
    vi.unstubAllEnvs()
  })

  it("renders nothing while loading (brief-flash prevention only)", () => {
    mockUseScanList.mockReturnValue({ sessions: [], loading: true, error: null })
    const { container } = renderBadge()
    expect(container).toBeEmptyDOMElement()
  })

  it("shows 'No scan yet' in a status region when there are zero sessions", () => {
    mockUseScanList.mockReturnValue({ sessions: [], loading: false, error: null })
    renderBadge()
    expect(screen.getByRole("status")).toBeInTheDocument()
    expect(screen.getAllByText("No scan yet").length).toBeGreaterThan(0)
  })

  it("renders the correct wall-clock time for an offset-bearing scanned_at (SC-2, D-10 fix)", () => {
    // Fixed API shape: an explicit +00:00 offset. 15:12:58 UTC == 11:12:58 AM EDT.
    mockUseScanList.mockReturnValue({
      sessions: [{ scan_id: "abc", scanned_at: "2026-09-04T15:12:58+00:00", total_endpoints: 5 }],
      loading: false,
      error: null,
    })
    renderBadge()
    expect(screen.getByRole("status")).toBeInTheDocument()
    const matches = screen.getAllByText((_, node) => {
      return !!node?.textContent?.includes("Latest scan:")
    })
    expect(matches.length).toBeGreaterThan(0)
    const text = matches[0].textContent ?? ""
    expect(text).toContain("Latest scan: ")
    expect(text).toContain("11:12")
    expect(text).toMatch(/AM/)
    expect(text).toContain("EDT")
    expect(text).not.toContain("3:12")
  })

  it("documents the pre-fix API shape: an offset-less scanned_at parses as UTC and renders 3:12 (historical bug reproduction)", () => {
    // This fixture is the OFFSET-LESS shape the API used to emit. Per the ECMAScript spec, a
    // date-time string with no offset/zone designator parses as UTC. Formatting that UTC
    // instant in America/New_York shifts it forward to 3:12 PM — this is the exact skew SC-2
    // exists to name. Fixing the API serialization boundary (plans 01-04) is what retires this
    // shape in production; this case exists so a future reader understands why the two
    // fixtures in this file differ, not because it is an inconsistency.
    mockUseScanList.mockReturnValue({
      sessions: [{ scan_id: "def", scanned_at: "2026-09-04T15:12:58", total_endpoints: 5 }],
      loading: false,
      error: null,
    })
    renderBadge()
    const matches = screen.getAllByText((_, node) => {
      return !!node?.textContent?.includes("Latest scan:")
    })
    expect(matches.length).toBeGreaterThan(0)
    const text = matches[0].textContent ?? ""
    expect(text).toContain("3:12")
  })

  // 237 D-17: the sidebar never names a running/incomplete scan as the last scan.
  it("labels the first complete session, skipping a newer running one", () => {
    mockUseScanList.mockReturnValue({
      sessions: [
        { scan_id: "run", scanned_at: "2026-09-05T15:12:58+00:00", total_endpoints: 5, status: "running" },
        { scan_id: "ok", scanned_at: "2026-09-04T15:12:58+00:00", total_endpoints: 5, status: "complete" },
      ],
      loading: false,
      error: null,
    })
    renderBadge()
    const text = screen.getAllByText((_, n) => !!n?.textContent?.includes("Latest scan:"))[0].textContent ?? ""
    expect(text).toContain("Sep 4")
    expect(text).not.toContain("Sep 5")
  })

  it("shows 'No scan yet' when no session is complete", () => {
    mockUseScanList.mockReturnValue({
      sessions: [
        { scan_id: "run", scanned_at: "2026-09-05T15:12:58+00:00", total_endpoints: 5, status: "running" },
        { scan_id: "inc", scanned_at: "2026-09-04T15:12:58+00:00", total_endpoints: 5, status: "incomplete" },
      ],
      loading: false,
      error: null,
    })
    renderBadge()
    expect(screen.getAllByText("No scan yet").length).toBeGreaterThan(0)
  })

  // Phase 269 D-12 / U-01
  const two = [
    { scan_id: "new", scanned_at: "2026-09-05T15:12:58+00:00", total_endpoints: 5, status: "complete" },
    { scan_id: "old", scanned_at: "2026-09-04T15:12:58+00:00", total_endpoints: 5, status: "complete" },
  ]

  it("names the selected older scan as 'Viewing scan' and not 'Latest scan'", () => {
    mockUseSelectedScan.mockReturnValue({ selectedScanId: "old", setSelectedScanId: () => {} })
    mockUseScanList.mockReturnValue({ sessions: two, loading: false, error: null })
    renderBadge()
    const text = screen.getAllByText((_, n) => !!n?.textContent?.includes("Viewing scan: "))[0].textContent ?? ""
    expect(text).toContain("Sep 4")
    expect(screen.queryByText(/Latest scan/)).toBeNull()
    expect(document.body.textContent).not.toContain("Last scan")
  })

  it("says the date is unavailable when the selected id is absent from the list", () => {
    mockUseSelectedScan.mockReturnValue({ selectedScanId: "gone", setSelectedScanId: () => {} })
    mockUseScanList.mockReturnValue({ sessions: two, loading: false, error: null })
    renderBadge()
    expect(screen.getAllByText("Viewing scan: date unavailable").length).toBeGreaterThan(0)
  })

  it("shows a destructive load error instead of 'No scan yet' when the list failed", () => {
    mockUseScanList.mockReturnValue({ sessions: [], loading: false, error: "API error: 500" })
    renderBadge()
    expect(screen.getByRole("status")).toBeInTheDocument()
    const el = screen.getAllByText("Scan list could not be loaded")[0]
    expect(el.className).toContain("text-destructive")
    expect(screen.queryByText("No scan yet")).toBeNull()
  })

  it("error takes precedence over a stale list", () => {
    // Review IN-04: the error leads (first line, destructive), and the retained list's date
    // stays as the second line instead of being hidden.
    mockUseScanList.mockReturnValue({ sessions: two, loading: false, error: "boom" })
    renderBadge()
    const err = screen.getAllByText("Scan list could not be loaded")[0]
    expect(err.className).toContain("text-destructive")
    const date = screen.getAllByText((_, n) => n?.tagName === "P" && !!n.textContent?.startsWith("Latest scan: "))[0]
    expect(date.textContent).toContain("Sep 5")
    expect(err.compareDocumentPosition(date) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it("IN-04: a failed refresh keeps the selected scan's retained date", () => {
    mockUseSelectedScan.mockReturnValue({ selectedScanId: "old", setSelectedScanId: () => {} })
    mockUseScanList.mockReturnValue({ sessions: two, loading: false, error: "boom" })
    renderBadge()
    expect(screen.getAllByText("Scan list could not be loaded").length).toBeGreaterThan(0)
    const text = screen.getAllByText((_, n) => n?.tagName === "P" && !!n.textContent?.startsWith("Viewing scan: "))[0].textContent ?? ""
    expect(text).toContain("Sep 4")
  })

  it("IN-04: a failed load with a retained list that has no complete scan never says No scan yet", () => {
    mockUseScanList.mockReturnValue({
      sessions: [{ scan_id: "run", scanned_at: "2026-09-05T15:12:58+00:00", total_endpoints: 5, status: "running" }],
      loading: false,
      error: "boom",
    })
    renderBadge()
    expect(screen.getAllByText("Scan list could not be loaded").length).toBeGreaterThan(0)
    expect(screen.queryByText("No scan yet")).toBeNull()
  })

  it("IN-04: no 'date unavailable' flash while the list refreshes to find the selected scan", () => {
    mockUseSelectedScan.mockReturnValue({ selectedScanId: "new-job", setSelectedScanId: () => {} })
    mockUseScanList.mockReturnValue({ sessions: two, loading: false, error: null, refreshing: true })
    renderBadge()
    expect(screen.getAllByText("Viewing scan: loading date").length).toBeGreaterThan(0)
    expect(screen.queryByText("Viewing scan: date unavailable")).toBeNull()
  })

  it("IN-04: the tooltip on a failed refresh carries the retry sentence and the retained date", async () => {
    mockUseScanList.mockReturnValue({ sessions: two, loading: false, error: "boom" })
    renderBadge()
    const trigger = document.querySelector(".lg\\:hidden.flex") as HTMLElement
    await userEvent.hover(trigger)
    const tip = (await screen.findAllByText(/^Scan list could not be loaded\. Open another page or reload to retry\. Latest scan: /))[0]
    expect(tip.textContent).toContain("Sep 5")
  })

  it("the collapsed tooltip carries the retry sentence on error", async () => {
    mockUseScanList.mockReturnValue({ sessions: [], loading: false, error: "boom" })
    renderBadge()
    const trigger = document.querySelector(".lg\\:hidden.flex") as HTMLElement
    expect(trigger).not.toBeNull()
    await userEvent.hover(trigger)
    expect(
      (await screen.findAllByText("Scan list could not be loaded. Open another page or reload to retry."))
        .length,
    ).toBeGreaterThan(0)
  })
})

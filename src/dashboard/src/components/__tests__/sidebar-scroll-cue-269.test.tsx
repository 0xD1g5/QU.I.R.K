// Phase 269 Plan 06 (D-21 / U-05): the sidebar nav stays the only scroller and gains a 24px
// aria-hidden, pointer-events-none bottom fade that shows only while more links are below.
import { describe, it, expect, vi } from "vitest"
import { act, fireEvent, render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { TooltipProvider } from "@/components/ui/tooltip"
import { Sidebar } from "@/components/sidebar"

vi.mock("@/context/auth-context", () => ({
  useAuth: () => ({ status: "authenticated", setToken: () => {}, logout: () => {} }),
}))
vi.mock("@/context/vertical-context", () => ({
  useVertical: () => ({ id: "general", label: "General", Icon: () => null, accentColor: "", navItem: null, PageComponent: null }),
}))
vi.mock("@/hooks/useScanList", () => ({
  useScanList: () => ({ sessions: [], loading: false, error: null }),
}))
vi.mock("@/hooks/useSelectedScan", () => ({
  useSelectedScan: () => ({ selectedScanId: null, setSelectedScanId: () => {} }),
}))

function renderSidebar() {
  render(
    <TooltipProvider>
      <MemoryRouter initialEntries={["/"]}>
        <Sidebar />
      </MemoryRouter>
    </TooltipProvider>,
  )
  const nav = screen.getByRole("navigation", { name: "Dashboard navigation" })
  const fade = nav.parentElement!.querySelector('[aria-hidden="true"].pointer-events-none') as HTMLElement
  return { nav, fade }
}

function setGeometry(nav: HTMLElement, g: { scrollHeight: number; clientHeight: number; scrollTop: number }) {
  for (const [k, v] of Object.entries(g)) {
    Object.defineProperty(nav, k, { configurable: true, writable: true, value: v })
  }
  act(() => {
    fireEvent.scroll(nav)
  })
}

describe("sidebar scroll cue (269-06, D-21 / U-05)", () => {
  it("renders an aria-hidden pointer-events-none fade next to the nav, hidden when nothing overflows", () => {
    const { nav, fade } = renderSidebar()
    expect(nav).toHaveAttribute("aria-label", "Dashboard navigation")
    expect(fade).not.toBeNull()
    expect(fade.className).toContain("pointer-events-none")
    expect(fade.className).toContain("h-6")
    expect(fade.style.opacity).toBe("0")
  })

  it("shows while links are below and hides again at the bottom", () => {
    const { nav, fade } = renderSidebar()
    setGeometry(nav, { scrollHeight: 900, clientHeight: 400, scrollTop: 0 })
    expect(fade.style.opacity).toBe("1")
    setGeometry(nav, { scrollHeight: 900, clientHeight: 400, scrollTop: 499 })
    expect(fade.style.opacity).toBe("0")
  })

  // Split on purpose: tailwind-jit-safety-guard (215-04) forbids an intact
  // arbitrary-value class literal in a __tests__ file.
  const MIN_TARGET_CLASS = "min-h-[" + "44px]"

  it("keeps the 44px minimum target height on every nav link", () => {
    const { nav } = renderSidebar()
    const links = nav.querySelectorAll("a")
    expect(links.length).toBeGreaterThan(0)
    for (const a of links) expect(a.className).toContain(MIN_TARGET_CLASS)
  })
})

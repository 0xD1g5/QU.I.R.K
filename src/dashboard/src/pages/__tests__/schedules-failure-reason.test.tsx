// Phase 260-11 (SECG-07 / D-15): the Schedules page shows why the last run failed.
//
// The scheduler records a scrubbed, capped `failure_reason` on every failed run
// (260-10) and GET /api/schedules carries it as `last_run_failure_reason`. This
// file proves the Last Run status badge surfaces it:
//   - a failed run with a reason: the badge is a keyboard-focusable tooltip
//     trigger, and the reason shows in the tooltip on focus;
//   - the reason is rendered as a React text node, never as HTML (T-260-28);
//   - a completed run: the plain badge, with no reason tooltip.
//
// Judged by vitest's EXIT CODE, not the pass-count line: vitest exits 1 on an
// unhandled error even when every test passes.
import { describe, it, expect, vi, beforeEach } from "vitest"
import { render, screen, fireEvent } from "@testing-library/react"
import { TooltipProvider } from "@/components/ui/tooltip"
import type { Schedule } from "@/hooks/useSchedules"
import { SchedulesPage } from "@/pages/schedules"

let mockSchedules: Schedule[] = []

vi.mock("@/hooks/useSchedules", () => ({
  useSchedules: () => ({
    data: { schedules: mockSchedules },
    loading: false,
    error: null,
    patchEnabled: vi.fn(),
    deleteSchedule: vi.fn(),
    refetch: vi.fn(),
  }),
}))

function makeSchedule(overrides: Partial<Schedule>): Schedule {
  return {
    id: 1,
    name: "weekly-prod",
    cron_expr: "0 2 * * 1",
    target: "prod.example.com",
    profile: "balanced",
    check_in: false,
    enabled: true,
    last_run_at: "2026-12-01T02:00:00+00:00",
    next_run_at: "2026-12-08T02:00:00+00:00",
    last_run_status: "completed",
    last_run_failure_reason: null,
    created_at: "2026-11-01T00:00:00+00:00",
    ...overrides,
  }
}

function renderPage() {
  return render(
    <TooltipProvider delayDuration={0}>
      <SchedulesPage />
    </TooltipProvider>,
  )
}

describe("Schedules page — last run failure reason (SECG-07)", () => {
  beforeEach(() => {
    mockSchedules = []
  })

  it("shows the failure reason for a failed schedule run", async () => {
    const reason = "config_unreadable: scan config could not be read"
    mockSchedules = [
      makeSchedule({ last_run_status: "failed", last_run_failure_reason: reason }),
    ]
    renderPage()

    const trigger = screen.getByRole("button", { name: /last run failed/i })
    expect(trigger).toHaveTextContent("failed")
    fireEvent.focus(trigger)

    const tooltip = await screen.findByRole("tooltip")
    expect(tooltip).toHaveTextContent(reason)
  })

  it("renders the failure reason as text, not markup", async () => {
    const reason = "dispatch_error: <img src=x onerror=alert(1)>"
    mockSchedules = [
      makeSchedule({ last_run_status: "failed", last_run_failure_reason: reason }),
    ]
    const { baseElement } = renderPage()

    const trigger = screen.getByRole("button", { name: /last run failed/i })
    fireEvent.focus(trigger)

    const tooltip = await screen.findByRole("tooltip")
    expect(tooltip.textContent).toBe(reason)
    expect(baseElement.querySelector("img")).toBeNull()
  })

  it("shows no reason tooltip for a completed run", () => {
    mockSchedules = [makeSchedule({ last_run_status: "completed" })]
    renderPage()

    expect(screen.getByText("completed")).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /last run failed/i })).toBeNull()
    fireEvent.focus(screen.getByText("completed"))
    expect(screen.queryByRole("tooltip")).toBeNull()
  })
})

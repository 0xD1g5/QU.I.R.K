import { Component, useEffect, type ReactNode } from "react"

/**
 * Phase 268 WR-01: a render-time exception inside /print would otherwise unmount the
 * tree before any effect commits, leaving `data-ready` unset so the PDF route times out
 * into DASHBOARD-012. The boundary swaps in PrintFailed, which publishes the terminal
 * state (D-06: status 0 = network or JS failure).
 *
 * Single-writer design: the boundary itself never touches the body. PrintFailed's one
 * effect writes both attributes and its cleanup removes them, exactly like PrintPage's
 * effect does, so the two never run at once (the failed tree is gone before it mounts).
 */
function PrintFailed() {
  useEffect(() => {
    document.body.setAttribute("data-ready", "error")
    document.body.setAttribute("data-error-status", "0")
    return () => {
      document.body.removeAttribute("data-ready")
      document.body.removeAttribute("data-error-status")
    }
  }, [])
  return (
    <div className="light quirk-print" style={{ padding: 40 }}>
      The report could not be rendered.
    </div>
  )
}

interface State {
  failed: boolean
}

export class PrintErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { failed: false }

  static getDerivedStateFromError(): State {
    return { failed: true }
  }

  componentDidCatch(error: unknown) {
    console.error("PrintPage render failed:", error)
  }

  render() {
    return this.state.failed ? <PrintFailed /> : this.props.children
  }
}

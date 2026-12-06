import type { ReactNode } from "react"
import { Card, CardContent } from "@/components/ui/card"

// 221 WR-02/WR-13: `emptyFor` is the fixture handler id whose EMPTY response this card proves
// (variant-guard.mjs emptyWitnessSelector). Opt-in per call site, never unconditional: a card
// rendered by an error branch carries no witness, and a card cannot witness an endpoint other
// than the one its caller names. variant-contract.test.ts enforces both at every call site.
// 251 UI-3: `tone="error"` is for error branches: role=alert and destructive text. The default
// render is unchanged.
export function EmptyStateCard({
  message,
  emptyFor,
  tone,
}: {
  message: ReactNode
  emptyFor?: string
  tone?: "error"
}) {
  const isError = tone === "error"
  return (
    <Card role={isError ? "alert" : "status"} data-a11y-empty={emptyFor}>
      <CardContent className="py-8">
        <p className={`${isError ? "text-destructive" : "text-muted-foreground"} text-sm`}>{message}</p>
      </CardContent>
    </Card>
  )
}

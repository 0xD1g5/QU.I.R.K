/**
 * Phase 268 D-09: the single writer of Compare's "provisional" copy.
 * Pure module (no components) so react-refresh stays happy.
 */
export type CompareSideStatus = "complete" | "running" | "incomplete"

export interface CompareProvisionalText {
  title: string
  body: string
  /** " before it stopped" (all non-complete sides incomplete) or " so far". */
  emptySuffix: string
}

const TITLE = "Comparison is provisional"
const TAIL_STOPPED =
  "The finding and endpoint lists below are provisional: they show only what was recorded before it stopped."
const TAIL_STOPPED_BOTH =
  "The finding and endpoint lists below are provisional: they show only what was recorded before each stopped."
const TAIL_SO_FAR =
  "The finding and endpoint lists below are provisional: they show only what has been recorded so far."

export function compareProvisionalText(
  statusA: CompareSideStatus,
  statusB: CompareSideStatus,
): CompareProvisionalText | null {
  if (statusA === "complete" && statusB === "complete") return null
  const anyRunning = statusA === "running" || statusB === "running"
  const emptySuffix = anyRunning ? " so far" : " before it stopped"
  const one = (side: "A" | "B", status: CompareSideStatus) =>
    status === "incomplete"
      ? `Scan ${side} is incomplete: it did not finish, so its score, subscores and counts are withheld. ${TAIL_STOPPED}`
      : `Scan ${side} is still running, so its score, subscores and counts are withheld. ${TAIL_SO_FAR}`

  let body: string
  if (statusA === "complete") body = one("B", statusB)
  else if (statusB === "complete") body = one("A", statusA)
  else if (statusA === "incomplete" && statusB === "incomplete") {
    body = `Scans A and B are incomplete: neither finished, so their scores, subscores and counts are withheld. ${TAIL_STOPPED_BOTH}`
  } else if (statusA === "running" && statusB === "running") {
    body = `Scans A and B are still running, so their scores, subscores and counts are withheld. ${TAIL_SO_FAR}`
  } else {
    const inc = statusA === "incomplete" ? "A" : "B"
    const run = inc === "A" ? "B" : "A"
    body = `Scan ${inc} is incomplete (it did not finish) and Scan ${run} is still running, so their scores, subscores and counts are withheld. ${TAIL_SO_FAR}`
  }
  return { title: TITLE, body, emptySuffix }
}

export type CompareEmptyList =
  | "added"
  | "removed"
  | "changed"
  | "only_in_a"
  | "only_in_b"

const EMPTY_STEM: Record<CompareEmptyList, string> = {
  added: "No added findings",
  removed: "No removed findings",
  changed: "No endpoint posture changes",
  only_in_a: "No endpoints only in Scan A",
  only_in_b: "No endpoints only in Scan B",
}

export function compareProvisionalEmpty(list: CompareEmptyList, emptySuffix: string): string {
  return `${EMPTY_STEM[list]} in what these scans recorded${emptySuffix}.`
}

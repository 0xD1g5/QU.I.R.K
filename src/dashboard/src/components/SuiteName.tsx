import { Fragment, type ReactNode } from "react"

/**
 * Phase 279 review fix D-36: a TLS cipher suite name as text with a line-break opportunity after each
 * underscore and nowhere else. Use it as the children of the cell:
 * `<TableCell className="font-mono min-w-40">{suiteNameBreaks(name)}</TableCell>`.
 *
 * The name stays whole text (`textContent` is the exact name, a copy-paste gives the exact name); the
 * <wbr> elements add no character. `break-all` was tried and rejected: it cuts a name in the middle of
 * a word (`TLS_RSA_WITH_AES_128_C` / `BC_SHA`) and lets the table shrink the column to one character.
 */
export function suiteNameBreaks(name: string): ReactNode {
  const parts = name.split("_")
  return parts.map((part, i) => (
    <Fragment key={i}>
      {i < parts.length - 1 ? `${part}_` : part}
      {i < parts.length - 1 && <wbr />}
    </Fragment>
  ))
}

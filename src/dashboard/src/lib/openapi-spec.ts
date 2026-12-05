/**
 * Phase 250 Plan 12 (PARITY-10; D-04, A-07): client-side helpers for the
 * OpenAPI Spec control. The 5 MiB cap mirrors the server's decoded cap
 * (250-05); the server stays the authority.
 */
export const OPENAPI_MAX_BYTES = 5 * 1024 * 1024

export type OpenApiMode = "none" | "upload" | "url"

export interface OpenApiState {
  mode: OpenApiMode
  file: File | null
  url: string
}

export const EMPTY_OPENAPI: OpenApiState = { mode: "none", file: null, url: "" }

export const OPENAPI_EXT_ERROR = "Choose a .json, .yaml or .yml file."
export const OPENAPI_SIZE_ERROR = "This file is larger than 5 MB. Choose a smaller spec."

/** Returns the UI-SPEC error copy for a file the client must block, else null. */
export function validateSpecFile(file: File | null): string | null {
  if (!file) return null
  if (!/\.(json|ya?ml)$/i.test(file.name)) return OPENAPI_EXT_ERROR
  if (file.size > OPENAPI_MAX_BYTES) return OPENAPI_SIZE_ERROR
  return null
}

/** Reads a File and resolves to its base64 content (no data: prefix). */
export function readFileBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(reader.error ?? new Error("Could not read the file."))
    reader.onload = () => {
      const result = String(reader.result ?? "")
      resolve(result.slice(result.indexOf(",") + 1))
    }
    reader.readAsDataURL(file)
  })
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

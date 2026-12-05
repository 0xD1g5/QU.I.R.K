// Phase 250 / PARITY-10: shared shape for the New Scan "Report details" form state.
export interface ReportDetailsValues {
  name: string
  reportOwner: string
  timezone: string
  crownJewels: string
}

export const EMPTY_REPORT_DETAILS: ReportDetailsValues = {
  name: "",
  reportOwner: "",
  timezone: "",
  crownJewels: "",
}

export type ReportDetailsErrors = Partial<Record<keyof ReportDetailsValues | "dataClassification", string>>

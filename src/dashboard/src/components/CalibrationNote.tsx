// Phase 258 CAL-01 / CAL-02 / D-03: the calibration a score was computed under.
//
// The API decides the wording. When the scan's calibration was not recorded it
// sends `calibration_note`, which is rendered verbatim (never rebuilt here from
// `calibration_profile`). When the calibration was recorded the note is null and
// the profile is named. An older server sends none of the three fields, and
// then nothing renders.

interface CalibrationNoteProps {
  profile?: string | null
  recorded?: boolean | null
  note?: string | null
  className?: string
}

export function CalibrationNote({ profile, recorded, note, className = "" }: CalibrationNoteProps) {
  if (note) {
    return (
      <span className={`calibration-note text-xs text-muted-foreground ${className}`} data-calibration-note="">
        {note}
      </span>
    )
  }
  if (recorded && profile) {
    return (
      <span className={`calibration-profile text-xs text-muted-foreground ${className}`}>
        Calibration: {profile}
      </span>
    )
  }
  return null
}

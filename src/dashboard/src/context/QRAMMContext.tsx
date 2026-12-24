import { createContext } from "react"

export interface AnswerState {
  answer_value: 1 | 2 | 3 | 4 | null
  suggested_answer: 1 | 2 | 3 | 4 | null
  confirmed_at: string | null   // ISO8601
  evidence_note: string
}

export interface OrgProfile {
  industry: string
  org_size: string
  geographic_scope: string
  data_sensitivity: string
  regulatory_obligations: string[]
  multiplier: number
}

export interface ScoreResult {
  // Phase 234 D-14: null when no dimension is assessed.
  overall: number | null
  maturity: string
  dimensions: Record<string, { score: number; weighted: number }>
  profile_multiplier: number
  // Phase 234 D-15/D-23: absent on a score saved before Phase 234 (D-25 legacy).
  answered_by_dimension?: Record<string, number>
  // Phase 257 D-26: {dimension: {str(question_number): answer_value}}; absent on a score saved before 257.
  answers_by_dimension?: Record<string, Record<string, number>>
  assessed_dimensions?: string[]
  dimensions_assessed?: number
  dimensions_total?: number
}

interface QRAMMContextValue {
  sessionId: number | null
  setSessionId: (id: number | null) => void
  answers: Map<number, AnswerState>
  setAnswer: (questionNumber: number, state: Partial<AnswerState>) => void
  resetAnswers: (next: Map<number, AnswerState>) => void
  profile: OrgProfile | null
  setProfile: (p: OrgProfile | null) => void
  scoreResult: ScoreResult | null
  setScoreResult: (r: ScoreResult | null) => void
  // Phase 269 D-19: saved-score hydration. Applies `score` only if no score is
  // set and no operator calculation happened since `startedGeneration` was read.
  // Optional so hand-built test context values need not supply them.
  hydrateSavedScore?: (score: ScoreResult, startedGeneration: number) => void
  getCalcGeneration?: () => number
  confirmAnswer: (questionNumber: number, value: 1 | 2 | 3 | 4) => void
  clearPendingDebounces: () => void
}

export const QRAMMContext = createContext<QRAMMContextValue>({
  sessionId: null,
  setSessionId: () => {},
  answers: new Map(),
  setAnswer: () => {},
  resetAnswers: () => {},
  profile: null,
  setProfile: () => {},
  scoreResult: null,
  setScoreResult: () => {},
  hydrateSavedScore: () => {},
  getCalcGeneration: () => 0,
  confirmAnswer: () => {},
  clearPendingDebounces: () => {},
})

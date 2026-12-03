export type Grade = string | number
export type Grades = Record<string, Grade>
export interface Inputs { grades: Grades; bonuses: Grades; recoveries: Grades }
export interface Assignment { id: string; name: string; maximum: number | null; grade: number | null; due: string | null; omitted?: boolean }
export interface Calc {
  partial: Grade | null; projected: Grade | null; accumulated: Grade | null
  min: Grade; max: Grade; status: string; impacts?: Grades
  reverse?: { needed: Grade | null; possible: boolean }
}
export interface RuleNode {
  id: string; name: string; weight: Grade; maximum?: Grade; canvas_id?: string | null
  children?: RuleNode[]; bonus_limit?: Grade | null; cap?: Grade | null
  recovery?: 'replace' | 'best' | 'average' | null
  decimals?: number | null; rounding?: 'half_up' | 'down' | 'up' | null
}
export interface Rules {
  root: RuleNode; passing?: Grade | null; pending?: string[]
  conditions?: { text: string; node?: string | null; minimum?: Grade | null }[]
  evidence?: { rule: string; location: string; excerpt: string }[]
}
export interface Version { at: string; rules: Rules; source: string; analyzed_at?: string; status: string }
export interface Scenario { id: string; name: string; inputs: Inputs; at: string }
export interface Course {
  id: string; name: string; demo: boolean; calc: Calc | null; projected: Grade | null
  pending: number; assignments: Assignment[]; has_rules: boolean; attention: boolean
}
export interface Detail extends Course {
  official: Grades; manual: Grades; versions: Version[]; scenarios: Scenario[]
  documents: { id: string; name: string; kind: string; date?: string }[]
  issues: Record<string, string>; candidate: Rules | null; outcomes: (string | null)[]
  groups: { id: number; name: string; weight?: number }[]; modules: string[]
}
export interface Analysis { id: string; source: string; rules: Rules | null; previous: Rules | null; pending: string[]; at: string }
export interface Settings {
  name: string; url: string; expiry: string; provider: 'gemini' | 'openai'; model: string
  expiration: string; canvas_configured: boolean; ai_configured: boolean; connections: Record<string, string>
}
export interface Sync { at: string; count: number; warnings: number }
export const empty = (): Inputs => ({ grades: {}, bonuses: {}, recoveries: {} })
export const nodes = (node: RuleNode): RuleNode[] => [node, ...(node.children ?? []).flatMap(nodes)]
export const pretty = (value: unknown) => JSON.stringify(value, null, 2)
export const grade = (value: Grade | null | undefined) => value == null ? '—' : Number(value).toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 2 })
export const day = (value: string | null | undefined) => value ? new Date(value.length === 10 ? value + 'T12:00:00' : value).toLocaleDateString('pt-BR', { day: '2-digit', month: 'short' }) : 'Sem data'
export const timestamp = (value: string) => new Date(value).toLocaleString('pt-BR')
export const message = (error: unknown) => error instanceof Error ? error.message : String(error)

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const form = body instanceof FormData
  const response = await fetch('/api' + path, {
    method, headers: body !== undefined && !form ? { 'Content-Type': 'application/json' } : undefined,
    body: body === undefined ? undefined : form ? body : JSON.stringify(body),
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : 'O serviço local está indisponível.')
  return data as T
}

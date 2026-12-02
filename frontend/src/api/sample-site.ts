import { request } from './client'

export type SampleSite = {
  id: number
  site_code: string
  name: string
  old_area: string
  section: string
  habitat_survey_id: number
  habitat_area: string
  status: string
  note: string
}

export type SwitchState = {
  status: string
  failed: boolean
  migration_service: string
  emergency_old_entrance: boolean
  history: { at: string; event: string }[]
}

export type SampleForm = {
  id: number
  form_code: string
  entrance: string
  applicant: string
  old_area: string
  section: string
  site_code: string
  habitat_area: string
  form_status: string
  observed_count: number | null
  credential_code: string | null
  result_confirmed_at: string | null
  received_by: Record<string, unknown>[]
}

export type SiteCredential = {
  id: number
  credential_code: string
  site_code: string
  holder: string
  status: string
  is_current: boolean
  verified: boolean
  note: string
}

export type SiteWork = {
  site: SampleSite
  effective_credential: SiteCredential | null
  can_continue: { holder: string | null; credential_code: string | null; action: string }[]
  has_execution: boolean
  forms: SampleForm[]
  forms_without_valid_credential: SampleForm[]
  next_steps: Record<string, string>[]
  conflicts: SiteCredential[]
}

export type LegacyCensus = {
  items: Record<string, unknown>[]
  total: number
  total_individuals: number
  auto_assigned_to_sites: boolean
  sites_by_old_area: Record<string, string[]>
  site_totals: Record<string, number>
  note: string
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  const payload = await response.json()
  if (!response.ok) {
    const detail = payload?.detail
    throw new Error(typeof detail === 'string' ? detail : '样区接口返回异常')
  }
  return payload as T
}

function post<T>(path: string, body: Record<string, unknown> = {}): Promise<T> {
  return json<T>(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function getSites(): Promise<{ items: SampleSite[] }> {
  return json('/api/sample/sample-sites')
}

export function getSwitch(): Promise<{ status: SwitchState }> {
  return json('/api/sample/site-switch')
}

export function getForms(): Promise<{ items: SampleForm[] }> {
  return json('/api/sample/sample-forms')
}

export function getCredentials(): Promise<{ items: SiteCredential[] }> {
  return json('/api/sample/site-credentials')
}

export function getSiteWork(siteCode: string): Promise<SiteWork> {
  return json(`/api/sample/sample-sites/${siteCode}/work`)
}

export function getLegacyCensus(): Promise<LegacyCensus> {
  return json('/api/sample/legacy-census')
}

export function migrateLegacy(): Promise<Record<string, unknown>> {
  return post('/api/sample/legacy-census/migrate')
}

export function failSwitch(reason = '演练：迁移服务停摆'): Promise<Record<string, unknown>> {
  return post('/api/sample/site-switch/fail', { reason })
}

export function resumeSwitch(): Promise<Record<string, unknown>> {
  return post('/api/sample/site-switch/resume')
}

export function restoreEntrance(): Promise<Record<string, unknown>> {
  return post('/api/sample/site-switch/restore-entrance')
}

export function checkpointSwitch(): Promise<Record<string, unknown>> {
  return post('/api/sample/site-switch/checkpoint')
}

export function resetSites(variant: string): Promise<Record<string, unknown>> {
  return post('/api/sample/site-switch/reset', { variant })
}

export function legacySamplingReceipt(
  formCode: string, applicant: string, observedCount: number, section = '北段',
): Promise<Record<string, unknown>> {
  return post('/api/sample/sample-forms', {
    entrance: 'old',
    applicant,
    legacy_form_code: formCode,
    emergency: 'sampling_receipt',
    observed_count: observedCount,
    section,
  })
}

export function legacyReservation(
  formCode: string, applicant: string,
): Promise<Record<string, unknown>> {
  return post('/api/sample/sample-forms', {
    entrance: 'old',
    applicant,
    legacy_form_code: formCode,
    emergency: 'reservation',
  })
}

export function submitCredential(
  siteCode: string, holder: string, habitatSurveyId: number, continuationOf: string,
): Promise<Record<string, unknown>> {
  return post('/api/sample/site-credentials', {
    site_code: siteCode,
    holder,
    habitat_survey_id: habitatSurveyId,
    continuation_of_form: continuationOf,
  })
}

export function settleCredential(code: string): Promise<Record<string, unknown>> {
  return post(`/api/sample/site-credentials/${code}/settle`, {})
}

export function confirmForm(formCode: string): Promise<Record<string, unknown>> {
  return post(`/api/sample/sample-forms/${formCode}/confirm`)
}

export function executeSite(
  siteCode: string, holder: string, observedCount: number,
): Promise<Record<string, unknown>> {
  return post(`/api/sample/sample-sites/${siteCode}/execute`, {
    holder,
    observed_count: observedCount,
  })
}

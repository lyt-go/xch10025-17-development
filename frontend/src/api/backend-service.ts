import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  Correction,
  CorrectionTrace,
  EntryRow,
  OverviewResult,
  PageResult,
  RegionalComparison,
  WeeklyPackage,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function getEntry(key: string, id: number): Promise<EntryRow> {
  const response = await request(`/api/${key}/${id}`)
  if (!response.ok) throw new Error('记录读取失败')
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ── 周度复算 / 普查更正 / 区域比较 ─────────────────────────────────────────

async function readAction<T = ActionResult>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error((data as { detail?: string }).detail || `接口返回 ${response.status}`)
  }
  return data as T
}

export function registerWeeklyBatch(values: Record<string, string | number>): Promise<ActionResult> {
  return readAction('/api/weekly/batches', {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
}

export function listCorrections(censusId: number, week?: string): Promise<CorrectionTrace> {
  const query = week ? `?week=${encodeURIComponent(week)}` : ''
  return readAction(`/api/population_census/${censusId}/corrections${query}`)
}

export function createCorrection(
  censusId: number,
  values: Record<string, string | number>,
): Promise<ActionResult> {
  return readAction(`/api/population_census/${censusId}/corrections`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
}

export function reviewCorrection(
  correctionId: number,
  approve: boolean,
  body: { 核准人?: string; 核准时间?: string; note?: string } = {},
): Promise<ActionResult & { entry?: Correction }> {
  return readAction(`/api/census_correction/${correctionId}/${approve ? 'approve' : 'reject'}`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function listWeeklyPackages(analysisId: number): Promise<{ items: WeeklyPackage[]; total: number }> {
  return readAction(`/api/data_analysis/${analysisId}/weekly-packages`)
}

export function createWeeklyPackage(
  analysisId: number,
  values: {
    统计周: string
    census_ids?: number[]
    办理人?: string
    包编号?: string
    备注说明?: string
  },
): Promise<ActionResult & { entry?: WeeklyPackage }> {
  return readAction(`/api/data_analysis/${analysisId}/weekly-packages`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
}

export function handbackPackage(packageId: number, operator?: string): Promise<ActionResult & { entry?: WeeklyPackage }> {
  return readAction(`/api/weekly/packages/${packageId}/handback`, {
    method: 'POST',
    body: JSON.stringify({ 办理人: operator || '' }),
  })
}

export function listComparisons(analysisId: number): Promise<{ items: RegionalComparison[]; total: number }> {
  return readAction(`/api/data_analysis/${analysisId}/regional-comparisons`)
}

export function listAllComparisons(): Promise<{ items: RegionalComparison[]; total: number }> {
  return readAction('/api/weekly/comparisons')
}

export function getComparison(comparisonId: number): Promise<RegionalComparison> {
  return readAction(`/api/weekly/comparisons/${comparisonId}`)
}

export function submitComparison(
  analysisId: number,
  body: {
    package_id?: number
    census_ids?: number[]
    统计周?: string
    mode: 'submit' | 'postpone'
    reason?: string
    提交人?: string
  },
): Promise<ActionResult & { entry?: RegionalComparison }> {
  return readAction(`/api/data_analysis/${analysisId}/regional-comparisons`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export async function downloadAdoptedBatches(packageId: number): Promise<void> {
  const response = await request(`/api/weekly/packages/${packageId}/adopted-batches/export`)
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new Error((data as { detail?: string }).detail || '采用批次导出失败')
  }
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `adopted-census-batches-${packageId}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export function bootstrapDemo(approveEastCorrection = false): Promise<ActionResult & { entry?: Record<string, unknown> }> {
  return readAction('/api/weekly/bootstrap-demo', {
    method: 'POST',
    body: JSON.stringify({ approve_east_correction: approveEastCorrection }),
  })
}

/** 拉取全部普查记录（供复算包选择实际批次）。 */
export async function listAllCensus(): Promise<EntryRow[]> {
  const result = await listEntries('population_census', {})
  return result.items
}

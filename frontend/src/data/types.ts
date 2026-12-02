/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean | unknown
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
  detail?: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 普查更正单（census_correction 集合）。 */
export type Correction = EntryRow & {
  关联普查单id: number
  普查区域: string
  更正范围: string
  原读数: number
  更正读数: number
  有效时间: string
  状态: string
  status: string
  登记人: string
  登记时间: string
  核准人?: string
  核准时间?: string
  核准备注?: string
}

/** 单个普查批次在某统计周的有效读数解析结果。 */
export type BatchSnapshot = {
  census_id: number
  区域: string
  目标物种: string
  普查状态: string
  原确认读数: number
  采用读数: number
  采用版本: '原确认' | '已核准更正' | string
  更正单id: number | null
  更正读数: number | null
  更正范围: string
  有效时间: string
  核准人: string
  核准时间: string
  待核准更正: CorrectionBrief[]
  已驳回更正: CorrectionBrief[]
  全部更正?: CorrectionBrief[]
}

export type CorrectionBrief = {
  id: number
  更正范围: string
  原读数: number | null
  更正读数: number | null
  有效时间: string
  状态: string
  登记人: string
  登记时间: string
  核准人: string
  核准时间: string
  对本周有效?: boolean
}

/** 周度分析复算包（weekly_package 集合）。 */
export type WeeklyPackage = EntryRow & {
  包编号: string
  统计周: string
  原分析id: number | null
  原分析主题: string
  办理人: string
  包状态: string
  覆盖区域: string
  区域合计: string
  合计数量: number
  可提交比较: boolean
  复算结论: string
  复算见证编号: string
  回交时间: string
  batch_refs: number[]
  adopted_batches: BatchSnapshot[]
  witnesses: Witness[]
  region_totals: Record<string, number>
}

export type Witness = {
  编号: string
  时间: string
  办理人: string
  统计周: string
  输入指纹: string
  批次见证: Array<{
    census_id: number
    区域: string
    采用版本: string
    采用读数: number
    更正单id: number | null
    核准时间: string
  }>
  区域合计: Record<string, number>
  合计数量: number
  结论: string
}

/** 区域比较（regional_comparison 集合，正式发出后不可变）。 */
export type RegionalComparison = EntryRow & {
  比较编号: string
  统计周: string
  原分析id: number
  原分析主题: string
  覆盖区域: string
  区域合计: string
  合计数量: number
  东区处置: string
  提交人: string
  提交时间: string
  状态: '已发出' | '已暂缓' | string
  status: string
  来源回交包id: number | string
  复算见证编号: string
  暂缓原因: string
  续办入口: string
  mode?: 'submit' | 'postpone'
  region_totals: Record<string, number>
  coverage_regions: string[]
  input_snapshot?: Array<{
    batch_snapshot: BatchSnapshot
    普查单原件: EntryRow | null
    相关更正单: Correction[]
  }>
  input_fingerprint?: string
  immutable?: boolean
  resume?: { route: string; package_id: number | null; label: string }
}

export type CorrectionTrace = {
  found: boolean
  week: string
  census: EntryRow
  original: {
    普查单id: number
    普查区域: string
    目击数量: number
    状态: string
    普查日期: string
  }
  corrections: Correction[]
  effective: BatchSnapshot
}

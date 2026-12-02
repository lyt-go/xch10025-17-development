<template>
  <article v-if="pkg" class="package-result" :data-testid="`package-result-${pkg.id}`">
    <div class="result-head">
      <div>
        <h4>回交结果 · {{ pkg.包编号 }}</h4>
        <p class="result-meta">
          统计周 {{ pkg.统计周 }} · 办理人 {{ pkg.办理人 || '—' }} · 回交时间 {{ pkg.回交时间 || '尚未回交' }}
        </p>
      </div>
      <div class="result-actions">
        <button v-if="showHandback" class="btn primary" :data-testid="`handback-package-${pkg.id}`"
                type="button" :disabled="busy" @click="emit('handback', pkg)">
          {{ pkg.包状态 === '已回交' ? '重新复算并回交' : '办理回交（出具复算见证）' }}
        </button>
        <button class="btn" :data-testid="`export-adopted-${pkg.id}`" type="button"
                :disabled="!pkg.adopted_batches?.length || exporting" @click="exportCsv">
          {{ exporting ? '导出中…' : '导出真正采用的普查批次' }}
        </button>
      </div>
    </div>

    <p v-if="exportError" class="error-text" role="alert">{{ exportError }}</p>

    <!-- 是否已经形成可提交的区域比较 -->
    <div class="readiness-banner" :class="readinessClass" :data-testid="`readiness-${pkg.id}`"
         :data-ready="String(canSubmit)">
      <template v-if="pkg.adopted_batches?.length">
        <strong>{{ readinessTitle }}</strong>
        <span>{{ readinessDetail }}</span>
      </template>
      <span v-else>复算包已创建但尚未办理回交：点击「办理回交」后生成复算结论与本期复算见证。</span>
    </div>

    <div class="table-scroll">
      <table class="data-table adopted-table">
        <thead>
          <tr>
            <th>区域</th><th>普查批次单</th><th>原确认读数</th><th>实际采用版本</th>
            <th>采用读数</th><th>更正核准信息</th><th>版本追溯</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="b in pkg.adopted_batches" :key="b.census_id"
              :data-testid="`adopted-row-${b.census_id}`" :data-version="b.采用版本">
            <td><strong>{{ b.区域 }}</strong></td>
            <td>普查单 #{{ b.census_id }}<br /><span class="muted">{{ b.普查状态 }}</span></td>
            <td>{{ b.原确认读数 }} 只</td>
            <td>
              <span class="version-tag" :class="b.采用版本 === '原确认' ? 'version-origin' : 'version-corrected'">
                {{ b.采用版本 }}
              </span>
            </td>
            <td><strong class="adopted-count">{{ b.采用读数 }} 只</strong></td>
            <td class="correction-cell">
              <template v-if="b.采用版本 === '已核准更正'">
                更正单 #{{ b.更正单id }} → {{ b.更正读数 }} 只<br />
                <span class="muted">真正核准时间：{{ b.核准时间 || '—' }}（{{ b.核准人 || '—' }}）</span>
              </template>
              <template v-else-if="b.待核准更正?.length">
                <span class="warn-text">待核准更正 #{{ b.待核准更正[0].id }} 拟改 {{ b.待核准更正[0].更正读数 }} 只，未生效</span>
              </template>
              <template v-else>无更正，采用原确认</template>
            </td>
            <td>
              <button class="link" :data-testid="`view-version-${b.census_id}`" type="button"
                      @click="emit('open-census', b.census_id)">
                打开实际采用版本
              </button>
            </td>
          </tr>
        </tbody>
        <tfoot>
          <tr class="total-row">
            <td colspan="4">合计（每个实际批次只计一次）</td>
            <td><strong>{{ pkg.合计数量 }} 只</strong></td>
            <td colspan="2">{{ pkg.区域合计 }}</td>
          </tr>
        </tfoot>
      </table>
    </div>

    <div v-if="pkg.复算结论" class="conclusion-box" data-testid="recompute-conclusion">
      <h5>复算结论（可带回研究员）</h5>
      <p>{{ pkg.复算结论 }}</p>
    </div>

    <div v-if="pkg.witnesses?.length" class="witness-box" :data-testid="`witness-${pkg.id}`">
      <h5>本期复算见证</h5>
      <div v-for="w in [...pkg.witnesses].reverse().slice(0, 3)" :key="w.编号" class="witness-card">
        <div class="witness-line">
          <span class="witness-id">🧾 {{ w.编号 }}</span>
          <span>{{ w.时间 }}</span>
          <span>办理人：{{ w.办理人 }}</span>
          <span>输入指纹：<code>{{ w.输入指纹 }}</code></span>
        </div>
        <p class="witness-conclusion">{{ w.结论 }}</p>
      </div>
    </div>
  </article>

  <p v-else class="empty-state">暂无复算包结果。</p>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

import { downloadAdoptedBatches } from '@/api/backend-service'
import type { WeeklyPackage } from '@/data/types'

const props = withDefaults(defineProps<{
  pkg: WeeklyPackage | null
  busy?: boolean
  showHandback?: boolean
}>(), { busy: false, showHandback: true })

const emit = defineEmits<{
  (e: 'handback', pkg: WeeklyPackage): void
  (e: 'open-census', censusId: number): void
}>()

const exporting = ref(false)
const exportError = ref('')

const regions = computed<string[]>(() => {
  const text = props.pkg?.覆盖区域 ?? ''
  return text ? text.split('、').map((r) => r.trim()).filter(Boolean) : []
})
const hasEast = computed(() => regions.value.some((r) => r.includes('东')))
const hasNorthSouth = computed(() => ['北区', '南区'].every((r) => regions.value.includes(r)))
const canSubmit = computed(() => Boolean(props.pkg?.adopted_batches?.length))

const readinessClass = computed(() => {
  if (!canSubmit.value) return 'banner-pending'
  if (hasEast.value && hasNorthSouth.value) return 'banner-ready'
  if (hasNorthSouth.value) return 'banner-partial'
  return 'banner-pending'
})

const readinessTitle = computed(() => {
  if (!canSubmit.value) return '尚未复算'
  if (hasEast.value && hasNorthSouth.value) return '已形成可提交的三区区域比较'
  if (hasNorthSouth.value) return '仅形成两区比较（不能自称覆盖三区）'
  return '批次覆盖不足'
})

const readinessDetail = computed(() => {
  const p = props.pkg
  if (!p) return ''
  if (hasEast.value && hasNorthSouth.value) {
    return `覆盖${p.覆盖区域}，合计 ${p.合计数量} 只；东区版本见下表，提交时将冻结当期有效输入。`
  }
  if (hasNorthSouth.value) {
    return `当前只有北、南原包批次，合计 ${p.合计数量} 只；东区补报/勘误处置完成后才可扩展为三区比较。`
  }
  return `当前覆盖：${p.覆盖区域 || '—'}，合计 ${p.合计数量} 只。`
})

async function exportCsv() {
  if (!props.pkg) return
  exporting.value = true
  exportError.value = ''
  try {
    await downloadAdoptedBatches(props.pkg.id)
  } catch (e) {
    exportError.value = e instanceof Error ? e.message : '导出失败'
  } finally {
    exporting.value = false
  }
}
</script>

<style scoped>
.package-result { border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; background: #fff; }
.result-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.result-head h4 { margin: 0 0 4px; font-size: 15px; }
.result-meta { margin: 0; font-size: 12px; color: var(--muted); }
.result-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.readiness-banner { margin: 12px 0; padding: 10px 14px; border-radius: 8px; font-size: 13px; display: flex; flex-direction: column; gap: 2px; }
.banner-ready { background: #dcfce7; border: 1px solid #86efac; color: #14532d; }
.banner-partial { background: #fef3c7; border: 1px solid #fcd34d; color: #78350f; }
.banner-pending { background: #f1f5f9; border: 1px solid #cbd5e1; color: #334155; }
.readiness-banner strong { font-size: 14px; }
.adopted-table { margin-bottom: 12px; }
.muted { color: var(--muted); font-size: 11px; }
.warn-text { color: #b45309; font-size: 12px; }
.adopted-count { color: #166534; font-size: 15px; }
.correction-cell { font-size: 12px; line-height: 1.6; min-width: 200px; }
.total-row td { background: #f8fafc; font-size: 13px; }
.version-tag { font-size: 12px; padding: 2px 8px; border-radius: 10px; font-weight: 600; white-space: nowrap; }
.version-origin { background: #dcfce7; color: #166534; }
.version-corrected { background: #dbeafe; color: #1d4ed8; }
.conclusion-box, .witness-box { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-top: 10px; }
.conclusion-box h5, .witness-box h5 { margin: 0 0 6px; font-size: 13px; color: #175849; }
.conclusion-box p { margin: 0; font-size: 13px; line-height: 1.7; }
.witness-card { background: #fff; border: 1px dashed #cbd5e1; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; }
.witness-line { display: flex; gap: 14px; flex-wrap: wrap; font-size: 12px; color: #475569; align-items: center; }
.witness-id { font-weight: 700; color: #175849; }
.witness-line code { background: #f1f5f9; padding: 1px 6px; border-radius: 4px; }
.witness-conclusion { margin: 6px 0 0; font-size: 12px; color: #334155; line-height: 1.6; }
.link { border: none; background: none; color: var(--brand); cursor: pointer; padding: 0; font-size: 12px; }
.link:hover { text-decoration: underline; }
.btn { border: 1px solid var(--border); background: #fff; border-radius: 6px; padding: 6px 12px; cursor: pointer; font-size: 13px; }
.btn.primary { background: var(--brand); border-color: var(--brand); color: #fff; }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.error-text { color: #b42318; font-size: 12px; }
.empty-state { text-align: center; color: var(--muted); padding: 24px; }
</style>

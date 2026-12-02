<template>
  <div v-if="censusId !== null" class="modal-backdrop" data-testid="census-correction-drawer" @click.self="emit('close')">
    <div class="modal drawer-modal" role="dialog" aria-label="普查更正与版本追溯">
      <header class="drawer-head">
        <div>
          <h3>种群普查 · 原确认单 #{{ censusId }} 的更正与版本</h3>
          <p class="drawer-sub">
            更正只追加版本，不擦除原确认数值；只有「已核准」且对有效时间所在周生效的更正才会被分析采用。
          </p>
        </div>
        <button class="btn" data-testid="close-correction-drawer" type="button" @click="emit('close')">关闭</button>
      </header>

      <p v-if="error" class="error-text" role="alert">{{ error }}</p>
      <p v-if="loading" class="loading-text">正在读取原确认与更正记录…</p>

      <template v-else-if="trace">
        <!-- 原确认：数值永久保留 -->
        <article class="origin-card" data-testid="original-confirmation">
          <div class="card-title">
            <span class="version-tag version-origin">原确认</span>
            <strong>{{ trace.original.普查区域 }} · {{ trace.census['目标物种'] || '—' }}</strong>
            <span class="status-badge" :class="`status-${String(trace.original.状态).replace(/\s/g, '-')}`">{{ trace.original.状态 }}</span>
          </div>
          <dl class="kv-grid">
            <div><dt>原确认目击数量</dt><dd class="count-old">{{ trace.original.目击数量 }} 只</dd></div>
            <div><dt>普查日期</dt><dd>{{ trace.original.普查日期 || '—' }}</dd></div>
            <div><dt>普查人</dt><dd>{{ String(trace.census['普查人'] ?? '—') }}</dd></div>
            <div><dt>统计周</dt><dd>{{ trace.week }}</dd></div>
          </dl>
          <p class="preserve-note">🔒 原确认数值 {{ trace.original.目击数量 }} 只永久保留，任何校订都不会改写它。</p>
        </article>

        <!-- 当前有效版本结论 -->
        <article class="effective-card" :data-testid="`effective-version-${trace.effective.采用版本 === '原确认' ? 'origin' : 'correction'}`">
          <span class="version-tag" :class="trace.effective.采用版本 === '原确认' ? 'version-origin' : 'version-corrected'">
            当期采用：{{ trace.effective.采用版本 }}
          </span>
          <strong class="effective-count">{{ trace.effective.采用读数 }} 只</strong>
          <span v-if="trace.effective.采用版本 === '已核准更正'" class="effective-meta">
            替代读数来自更正单 #{{ trace.effective.更正单id }}，核准时间 {{ trace.effective.核准时间 || '未知' }}
          </span>
          <span v-else-if="trace.effective.待核准更正.length" class="effective-meta warn">
            有 {{ trace.effective.待核准更正.length }} 条更正待核准（
            {{ trace.effective.待核准更正.map((c) => `${c.更正读数}只`).join('、') }}），当前仍用原确认读数
          </span>
        </article>

        <!-- 更正历史：同一区域可查到替代读数与真正批准时间 -->
        <section class="correction-list">
          <h4>更正单历史（{{ trace.corrections.length }}）</h4>
          <p v-if="!trace.corrections.length" class="empty-state">暂无更正登记。</p>
          <article v-for="c in [...trace.corrections].sort((a, b) => Number(b.id) - Number(a.id))"
                   :key="c.id" class="correction-card" :data-testid="`correction-card-${c.id}`">
            <div class="card-title">
              <span class="correction-id">更正单 #{{ c.id }}</span>
              <span class="status-badge" :class="correctionStatusClass(c.status)">{{ c.status }}</span>
            </div>
            <p class="scope-line"><label>更正范围：</label>{{ c.更正范围 || '—' }}</p>
            <div class="reading-flow">
              <span class="reading-old">原读数 {{ c.原读数 ?? trace.original.目击数量 }} 只</span>
              <span class="arrow">→</span>
              <span class="reading-new">替代读数 {{ c.更正读数 }} 只</span>
              <span class="effective-time">有效时间：{{ c.有效时间 }}</span>
            </div>
            <dl class="kv-grid compact">
              <div><dt>登记人</dt><dd>{{ c.登记人 || '—' }}</dd></div>
              <div><dt>登记时间</dt><dd>{{ c.登记时间 || '—' }}</dd></div>
              <div><dt>核准人</dt><dd>{{ c.核准人 || c.审核人 || '—' }}</dd></div>
              <div><dt>真正核准时间</dt><dd>{{ c.核准时间 || c.审核时间 || '尚未批准' }}</dd></div>
            </dl>
            <p v-if="c.核准备注" class="remark-line">审核备注：{{ c.核准备注 }}</p>
            <div v-if="c.status === '待核准'" class="review-actions">
              <input v-model="reviewer" class="reviewer-input" data-testid="correction-reviewer"
                     placeholder="核准人（默认审核负责人）" />
              <button class="btn primary" :data-testid="`approve-correction-${c.id}`" type="button"
                      :disabled="busyId === c.id" @click="review(c, true)">
                {{ busyId === c.id ? '处理中…' : '核准（替换原读数）' }}
              </button>
              <button class="btn danger" :data-testid="`reject-correction-${c.id}`" type="button"
                      :disabled="busyId === c.id" @click="review(c, false)">驳回</button>
            </div>
          </article>
        </section>

        <!-- 登记新更正 -->
        <section class="register-block">
          <h4>在原确认单 #{{ censusId }} 上登记一条更正</h4>
          <form class="correction-form" data-testid="correction-form" @submit.prevent="submitCorrection">
            <label class="form-field">
              <span>更正范围 <em>*</em></span>
              <input v-model="form.scope" data-testid="correction-scope"
                     :placeholder="`例如：${trace.original.普查区域} ${trace.week} 周度读数 8只→9只`" required />
            </label>
            <label class="form-field narrow">
              <span>更正后读数（只）<em>*</em></span>
              <input v-model.number="form.count" type="number" min="0" data-testid="correction-count"
                     placeholder="9" required />
            </label>
            <label class="form-field narrow">
              <span>有效时间 <em>*</em></span>
              <input v-model="form.effective" data-testid="correction-effective"
                     :placeholder="currentWeekLabel" required />
            </label>
            <label class="form-field">
              <span>更正原因</span>
              <input v-model="form.reason" data-testid="correction-reason" placeholder="例如：晚到勘误，漏计1只" />
            </label>
            <label class="form-field narrow">
              <span>登记人</span>
              <input v-model="form.registrar" data-testid="correction-registrar" placeholder="东区普查员" />
            </label>
            <div class="form-actions">
              <button class="btn primary" data-testid="submit-correction" type="submit" :disabled="submitting">
                {{ submitting ? '提交中…' : '提交更正登记（待核准）' }}
              </button>
              <span v-if="formError" class="error-text">{{ formError }}</span>
            </div>
          </form>
        </section>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

import { createCorrection, listCorrections, reviewCorrection } from '@/api/backend-service'
import type { Correction, CorrectionTrace } from '@/data/types'

const props = defineProps<{ censusId: number | null; week?: string }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'updated'): void }>()

const trace = ref<CorrectionTrace | null>(null)
const loading = ref(false)
const error = ref('')
const submitting = ref(false)
const formError = ref('')
const busyId = ref<number | null>(null)
const reviewer = ref('审核负责人')

function currentWeekLabel(): string {
  const now = new Date()
  const utc = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()))
  const dayNum = utc.getUTCDay() || 7
  utc.setUTCDate(utc.getUTCDate() + 4 - dayNum)
  const yearStart = new Date(Date.UTC(utc.getUTCFullYear(), 0, 1))
  const week = Math.ceil(((utc.getTime() - yearStart.getTime()) / 86_400_000 + 1) / 7)
  return `${utc.getUTCFullYear()}-W${String(week).padStart(2, '0')}`
}

const form = ref({
  scope: '',
  count: 9 as number | undefined,
  effective: currentWeekLabel(),
  reason: '',
  registrar: '东区普查员',
})

function correctionStatusClass(status: string): string {
  if (status === '已核准') return 'status-confirmed'
  if (status === '已驳回') return 'status-rejected'
  return 'status-pending'
}

async function reload() {
  if (props.censusId === null) return
  loading.value = true
  error.value = ''
  try {
    trace.value = await listCorrections(props.censusId, props.week)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '更正记录读取失败'
  } finally {
    loading.value = false
  }
}

async function submitCorrection() {
  if (props.censusId === null) return
  formError.value = ''
  if (!form.value.scope.trim() || !form.value.effective.trim() || form.value.count === undefined) {
    formError.value = '请填写更正范围、更正后读数和有效时间'
    return
  }
  submitting.value = true
  try {
    const result = await createCorrection(props.censusId, {
      统计周: props.week || form.value.effective,
      更正范围: form.value.scope.trim(),
      原读数: trace.value?.original.目击数量 ?? 0,
      更正读数: form.value.count,
      有效时间: form.value.effective.trim(),
      更正原因: form.value.reason.trim(),
      登记人: form.value.registrar.trim() || '普查员',
    })
    if (!result.ok) throw new Error(result.message)
    form.value.scope = ''
    form.value.reason = ''
    await reload()
    emit('updated')
  } catch (e) {
    formError.value = e instanceof Error ? e.message : '更正登记失败'
  } finally {
    submitting.value = false
  }
}

async function review(c: Correction, approve: boolean) {
  busyId.value = c.id
  error.value = ''
  try {
    const result = await reviewCorrection(c.id, approve, { 核准人: reviewer.value.trim() || '审核负责人' })
    if (!result.ok) throw new Error(result.message)
    await reload()
    emit('updated')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '审核操作失败'
  } finally {
    busyId.value = null
  }
}

watch(() => props.censusId, () => {
  trace.value = null
  error.value = ''
  void reload()
}, { immediate: true })
</script>

<style scoped>
.drawer-modal { width: min(860px, 100%); }
.drawer-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; margin-bottom: 12px; }
.drawer-head h3 { margin: 0 0 4px; }
.drawer-sub { margin: 0; color: var(--muted); font-size: 12px; max-width: 620px; }
.loading-text { color: var(--muted); }
.origin-card, .effective-card, .correction-card, .register-block {
  border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; background: #fff;
}
.origin-card { background: #f8fafc; }
.effective-card { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; background: #f0fdf4; border-color: #bbf7d0; }
.effective-card:has(.version-corrected) { background: #eff6ff; border-color: #bfdbfe; }
.card-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }
.version-tag { font-size: 12px; padding: 2px 8px; border-radius: 10px; font-weight: 600; }
.version-origin { background: #dcfce7; color: #166534; }
.version-corrected { background: #dbeafe; color: #1d4ed8; }
.effective-count { font-size: 22px; color: #166534; }
.effective-card:has(.version-corrected) .effective-count { color: #1d4ed8; }
.effective-meta { font-size: 12px; color: #475569; }
.effective-meta.warn { color: #b45309; }
.kv-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 0; }
.kv-grid.compact { grid-template-columns: repeat(4, 1fr); }
.kv-grid dt { font-size: 11px; color: var(--muted); margin-bottom: 2px; }
.kv-grid dd { margin: 0; font-size: 13px; font-weight: 500; }
.count-old { color: #166534; font-size: 15px; }
.preserve-note { margin: 8px 0 0; font-size: 12px; color: #166534; }
.correction-list h4, .register-block h4 { margin: 4px 0 8px; font-size: 14px; }
.correction-card { background: #fff; }
.correction-id { font-weight: 600; color: #175849; font-size: 13px; }
.scope-line { margin: 4px 0 8px; font-size: 13px; }
.scope-line label { color: var(--muted); }
.reading-flow { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; font-size: 13px; }
.reading-old { padding: 2px 8px; background: #f1f5f9; border-radius: 6px; color: #475569; }
.reading-new { padding: 2px 8px; background: #dbeafe; border-radius: 6px; color: #1d4ed8; font-weight: 600; }
.arrow { color: #94a3b8; }
.effective-time { color: var(--muted); font-size: 12px; }
.remark-line { font-size: 12px; color: #475569; margin: 6px 0 0; }
.review-actions { display: flex; gap: 8px; align-items: center; margin-top: 10px; flex-wrap: wrap; }
.reviewer-input { padding: 6px 8px; border: 1px solid var(--border); border-radius: 6px; font-size: 12px; width: 150px; }
.btn.danger { color: #b42318; border-color: #fecaca; }
.correction-form { display: grid; grid-template-columns: 2fr 1fr 1fr; gap: 10px; }
.form-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.form-field.narrow { }
.form-field em { color: #b42318; font-style: normal; }
.form-field input { padding: 8px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; }
.form-actions { grid-column: 1 / -1; display: flex; align-items: center; gap: 12px; }
.status-badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 12px; font-weight: 500; }
.status-pending { background: #fef3c7; color: #92400e; }
.status-confirmed { background: #dcfce7; color: #166534; }
.status-rejected { background: #fee2e2; color: #991b1b; }
@media (max-width: 720px) {
  .kv-grid, .kv-grid.compact, .correction-form { grid-template-columns: 1fr 1fr; }
}
</style>

<template>
  <section class="weekly-panel" data-testid="weekly-panel">
    <div v-if="message" class="panel-message" :class="messageKind" data-testid="panel-message">{{ message }}</div>
    <p v-if="loadError" class="error-text" role="alert">{{ loadError }}</p>

    <!-- 1. 归集实际普查批次 -->
    <div class="panel-block">
      <h4>① 归集本周实际普查批次（每个批次只计一次）</h4>
      <div class="week-row">
        <label class="week-field">
          <span>统计周</span>
          <input v-model="week" data-testid="week-input" placeholder="2026-W49" />
        </label>
        <span class="hint-text">批次按普查确认单去重；更正只是同一批次的版本替换。</span>
      </div>

      <form class="quick-batch" data-testid="quick-batch-form" @submit.prevent="quickRegister">
        <strong>普查员补报区域批次：</strong>
        <input v-model="quick.region" data-testid="quick-region" placeholder="区域，如 东区" />
        <input v-model.number="quick.count" type="number" min="0" data-testid="quick-count" placeholder="数量 8" />
        <input v-model="quick.person" data-testid="quick-person" placeholder="普查人" />
        <button class="btn" data-testid="quick-register-batch" type="submit" :disabled="quickBusy">
          {{ quickBusy ? '登记中…' : '登记并纳入' }}
        </button>
      </form>

      <div class="census-picker">
        <label v-for="c in censusRows" :key="c.id" class="census-option"
               :class="{ checked: selectedCensus.includes(Number(c.id)) }">
          <input type="checkbox" :data-testid="`census-pick-${c.id}`"
                 :value="Number(c.id)" v-model="selectedCensus" />
          <span class="census-label">#{{ c.id }} {{ c['普查区域'] }} · {{ c['目击数量'] }}只 · {{ c.status }}</span>
        </label>
        <p v-if="!censusRows.length" class="empty-state">种群普查中还没有批次，可先用上方表单登记。</p>
      </div>

      <div class="block-actions">
        <button class="btn primary" data-testid="create-package" type="button"
                :disabled="creating || !selectedCensus.length" @click="createPackage">
          {{ creating ? '创建中…' : `创建周度分析复算包（已选 ${selectedCensus.length} 个批次）` }}
        </button>
      </div>
    </div>

    <!-- 2. 选择复算包 / 回交结果 -->
    <div class="panel-block">
      <h4>② 周度复算包与回交见证</h4>
      <div v-if="packages.length" class="package-tabs">
        <button v-for="p in packages" :key="p.id" type="button"
                class="package-tab" :class="{ active: selectedPackageId === p.id }"
                :data-testid="`package-tab-${p.id}`" @click="selectPackage(p.id)">
          <span class="tab-code">{{ p.包编号 }}</span>
          <span class="tab-status" :class="p.包状态 === '已回交' ? 'tab-done' : 'tab-wait'">{{ p.包状态 }}</span>
          <span v-if="p.合计数量" class="tab-total">{{ p.覆盖区域 }} {{ p.合计数量 }}只</span>
        </button>
      </div>
      <p v-else class="empty-state">该原分析下还没有复算包，请先在上方勾选普查批次并创建。</p>

      <PackageResultCard
        :pkg="selectedPackage"
        :busy="handing"
        @handback="onHandback"
        @open-census="openCorrection"
      />
    </div>

    <!-- 3. 从原分析实际点提交区域比较 -->
    <div class="panel-block">
      <h4>③ 从原分析提交区域比较</h4>
      <p class="rule-hint">
        提交时服务端按当前有效版本重新解析：待核准的 9 只更正不会替换仍有效的原确认 8 只；
        正式发出的比较冻结全部原输入，事后核准更正只产生新比较，不改写已发出的 38/30。
      </p>
      <div class="submit-row">
        <button class="btn primary" data-testid="submit-comparison" type="button"
                :disabled="submitting || !selectedPackage" @click="submit('submit')">
          {{ submitting ? '提交中…' : '提交区域比较（只用当时有效读数）' }}
        </button>
        <button class="btn" data-testid="toggle-postpone" type="button"
                :disabled="submitting || !selectedPackage" @click="showPostpone = !showPostpone">
          暂缓本次三区比较
        </button>
      </div>
      <div v-if="showPostpone" class="postpone-box">
        <label class="postpone-label">
          <span>东区待核原因（必填，说明为何暂缓）</span>
          <textarea v-model="postponeReason" rows="3" data-testid="postpone-reason"
                    placeholder="例如：东区9只勘误审核尚未受理完，待核准后再提交三区比较"></textarea>
        </label>
        <div class="block-actions">
          <button class="btn primary" data-testid="confirm-postpone" type="button"
                  :disabled="submitting || !postponeReason.trim()" @click="submit('postpone')">
            登记暂缓并保留续办入口
          </button>
          <span class="hint-text">暂缓记录会指向当前原回交包，复核完成后可一键从原回交续办。</span>
        </div>
      </div>
    </div>

    <!-- 4. 本分析的比较历史 -->
    <div class="panel-block">
      <h4>④ 本原分析的区域比较记录（含不可变原输入）</h4>
      <p v-if="!comparisons.length" class="empty-state">尚未提交区域比较。</p>
      <div v-for="c in comparisons" :key="c.id" class="comparison-card"
           :data-testid="`comparison-card-${c.id}`" :data-status="c.status">
        <div class="cmp-head">
          <strong>{{ c.比较编号 }}</strong>
          <span class="status-badge" :class="c.status === '已发出' ? 'status-issued' : 'status-hold'">{{ c.status }}</span>
          <span class="cmp-time">{{ c.提交时间 }}</span>
        </div>
        <div class="cmp-totals">
          <span class="cmp-scope">{{ c.覆盖区域 }}</span>
          <strong class="cmp-total">{{ c.合计数量 }} 只</strong>
          <span class="cmp-regions">{{ c.区域合计 }}</span>
        </div>
        <p class="cmp-east">{{ c.东区处置 }}</p>
        <p v-if="c.status === '已暂缓'" class="cmp-reason" data-testid="postpone-reason-shown">
          暂缓原因：{{ c.暂缓原因 }}
        </p>
        <div class="cmp-actions">
          <button class="link" :data-testid="`view-snapshot-${c.id}`" type="button" @click="snapshot = c">
            查看保存的原输入与采用版本
          </button>
          <button v-if="c.status === '已暂缓' && c.来源回交包id !== ''" class="link resume-link"
                  :data-testid="`resume-comparison-${c.id}`" type="button"
                  @click="resumeFrom(c)">
            从原回交续办（回交包 #{{ c.来源回交包id }}）
          </button>
        </div>
      </div>
    </div>

    <!-- 原输入快照弹窗 -->
    <div v-if="snapshot" class="modal-backdrop" data-testid="snapshot-modal" @click.self="snapshot = null">
      <div class="modal snapshot-modal">
        <header class="drawer-head">
          <div>
            <h3>{{ snapshot.比较编号 }} 的原输入快照（{{ snapshot.status }} · {{ snapshot.合计数量 }}只）</h3>
            <p class="drawer-sub">{{ snapshot.覆盖区域 }}｜{{ snapshot.区域合计 }}｜指纹 {{ snapshot.input_fingerprint || '—' }}</p>
          </div>
          <button class="btn" data-testid="close-snapshot" type="button" @click="snapshot = null">关闭</button>
        </header>
        <div v-for="item in snapshot.input_snapshot || []" :key="item.batch_snapshot.census_id" class="snap-item">
          <div class="card-title">
            <span class="version-tag"
                  :class="item.batch_snapshot.采用版本 === '原确认' ? 'version-origin' : 'version-corrected'">
              {{ item.batch_snapshot.采用版本 }}
            </span>
            <strong>{{ item.batch_snapshot.区域 }} #{{ item.batch_snapshot.census_id }}</strong>
            <strong>{{ item.batch_snapshot.采用读数 }} 只</strong>
          </div>
          <dl class="kv-grid compact">
            <div><dt>原确认读数</dt><dd>{{ item.batch_snapshot.原确认读数 }} 只</dd></div>
            <div><dt>更正单</dt><dd>{{ item.batch_snapshot.更正单id ? `#${item.batch_snapshot.更正单id}（${item.batch_snapshot.更正读数}只）` : '无' }}</dd></div>
            <div><dt>核准时间</dt><dd>{{ item.batch_snapshot.核准时间 || '—' }}</dd></div>
            <div><dt>普查单状态</dt><dd>{{ item.batch_snapshot.普查状态 }}</dd></div>
          </dl>
          <ul v-if="item.batch_snapshot.待核准更正?.length" class="pending-list">
            <li v-for="p in item.batch_snapshot.待核准更正" :key="p.id">
              当时未采用：更正单 #{{ p.id }} 拟改 {{ p.更正读数 }} 只（{{ p.状态 }}，有效时间 {{ p.有效时间 }}）
            </li>
          </ul>
        </div>
        <p v-if="!snapshot.input_snapshot?.length" class="empty-state">该暂缓记录尚未冻结输入快照。</p>
      </div>
    </div>

    <!-- 普查更正追溯抽屉 -->
    <CensusCorrectionDrawer :census-id="correctionCensusId" :week="week"
                            @close="correctionCensusId = null" @updated="reloadCensus" />
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import CensusCorrectionDrawer from '@/components/CensusCorrectionDrawer.vue'
import PackageResultCard from '@/components/PackageResultCard.vue'
import {
  createWeeklyPackage,
  handbackPackage,
  listAllCensus,
  listComparisons,
  listWeeklyPackages,
  registerWeeklyBatch,
  submitComparison,
} from '@/api/backend-service'
import type { EntryRow, RegionalComparison, WeeklyPackage } from '@/data/types'

const props = defineProps<{ analysisId: number; focusPackageId?: number | null }>()

function currentWeek(): string {
  const now = new Date()
  const utc = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()))
  const dayNum = utc.getUTCDay() || 7
  utc.setUTCDate(utc.getUTCDate() + 4 - dayNum)
  const yearStart = new Date(Date.UTC(utc.getUTCFullYear(), 0, 1))
  const week = Math.ceil(((utc.getTime() - yearStart.getTime()) / 86_400_000 + 1) / 7)
  return `${utc.getUTCFullYear()}-W${String(week).padStart(2, '0')}`
}

const week = ref(currentWeek())
const censusRows = ref<EntryRow[]>([])
const selectedCensus = ref<number[]>([])
const packages = ref<WeeklyPackage[]>([])
const comparisons = ref<RegionalComparison[]>([])
const selectedPackageId = ref<number | null>(null)
const creating = ref(false)
const handing = ref(false)
const submitting = ref(false)
const quickBusy = ref(false)
const showPostpone = ref(false)
const postponeReason = ref('')
const message = ref('')
const messageKind = ref<'ok' | 'err'>('ok')
const loadError = ref('')
const snapshot = ref<RegionalComparison | null>(null)
const correctionCensusId = ref<number | null>(null)

const quick = ref({ region: '', count: undefined as number | undefined, person: '东区普查员' })

const selectedPackage = computed<WeeklyPackage | null>(
  () => packages.value.find((p) => p.id === selectedPackageId.value) ?? null,
)

function flash(text: string, kind: 'ok' | 'err' = 'ok') {
  message.value = text
  messageKind.value = kind
  window.setTimeout(() => {
    if (message.value === text) message.value = ''
  }, 6000)
}

async function reloadCensus() {
  try {
    censusRows.value = await listAllCensus()
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : '普查批次读取失败'
  }
}

async function reloadAll(preferPackageId?: number | null) {
  loadError.value = ''
  try {
    const [pkgRes, cmpRes] = await Promise.all([
      listWeeklyPackages(props.analysisId),
      listComparisons(props.analysisId),
      reloadCensus(),
    ])
    packages.value = pkgRes.items
    comparisons.value = cmpRes.items
    const preferred = preferPackageId ?? props.focusPackageId
    if (preferred && packages.value.some((p) => p.id === preferred)) {
      selectedPackageId.value = preferred
    } else if (selectedPackageId.value === null || !packages.value.some((p) => p.id === selectedPackageId.value)) {
      selectedPackageId.value = packages.value.length ? packages.value[packages.value.length - 1].id : null
    }
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : '周度复算数据读取失败'
  }
}

function selectPackage(id: number) {
  selectedPackageId.value = id
}

async function quickRegister() {
  if (!quick.value.region.trim() || quick.value.count === undefined) {
    flash('请填写区域和数量', 'err')
    return
  }
  quickBusy.value = true
  try {
    const result = await registerWeeklyBatch({
      统计周: week.value,
      区域: quick.value.region.trim(),
      数量: quick.value.count,
      普查人: quick.value.person.trim() || '周度普查员',
    })
    if (!result.ok) throw new Error(result.message)
    const id = Number((result.entry as EntryRow | undefined)?.id)
    await reloadCensus()
    if (id && !selectedCensus.value.includes(id)) selectedCensus.value.push(id)
    quick.value.region = ''
    quick.value.count = undefined
    flash(result.message)
  } catch (e) {
    flash(e instanceof Error ? e.message : '批次登记失败', 'err')
  } finally {
    quickBusy.value = false
  }
}

async function createPackage() {
  if (!selectedCensus.value.length) return
  creating.value = true
  try {
    const result = await createWeeklyPackage(props.analysisId, {
      统计周: week.value,
      census_ids: [...selectedCensus.value],
      办理人: '王国栋',
    })
    if (!result.ok) throw new Error(result.message)
    const id = Number(result.entry?.id)
    flash(result.message)
    await reloadAll(id)
  } catch (e) {
    flash(e instanceof Error ? e.message : '复算包创建失败', 'err')
  } finally {
    creating.value = false
  }
}

async function onHandback(pkg: WeeklyPackage) {
  handing.value = true
  try {
    const result = await handbackPackage(pkg.id, '王国栋')
    if (!result.ok) throw new Error(result.message)
    flash(result.message)
    await reloadAll(pkg.id)
  } catch (e) {
    flash(e instanceof Error ? e.message : '回交办理失败', 'err')
  } finally {
    handing.value = false
  }
}

async function submit(mode: 'submit' | 'postpone') {
  if (!selectedPackage.value) return
  if (mode === 'postpone' && !postponeReason.value.trim()) {
    flash('请先填写东区待核原因', 'err')
    return
  }
  submitting.value = true
  try {
    const result = await submitComparison(props.analysisId, {
      package_id: selectedPackage.value.id,
      统计周: week.value,
      mode,
      reason: postponeReason.value.trim(),
      提交人: '王国栋',
    })
    if (!result.ok) throw new Error(result.message)
    flash(result.message)
    postponeReason.value = ''
    showPostpone.value = false
    await reloadAll()
  } catch (e) {
    flash(e instanceof Error ? e.message : '区域比较提交失败', 'err')
  } finally {
    submitting.value = false
  }
}

function resumeFrom(c: RegionalComparison) {
  const pid = Number(c.来源回交包id)
  if (Number.isFinite(pid) && pid > 0) {
    selectedPackageId.value = pid
    flash(`已从原回交包 #${pid} 续办：复核核准后可重新回交并提交新比较`)
  }
}

function openCorrection(censusId: number) {
  correctionCensusId.value = censusId
}

watch(() => props.analysisId, () => {
  selectedPackageId.value = null
  comparisons.value = []
  packages.value = []
  void reloadAll()
}, { immediate: true })

watch(() => props.focusPackageId, (pid) => {
  if (pid && packages.value.some((p) => p.id === pid)) selectedPackageId.value = pid
})
</script>

<style scoped>
.weekly-panel { display: flex; flex-direction: column; gap: 14px; }
.panel-message { padding: 8px 12px; border-radius: 8px; font-size: 13px; }
.panel-message.ok { background: #dcfce7; color: #14532d; border: 1px solid #86efac; }
.panel-message.err { background: #fee2e2; color: #991b1b; border: 1px solid #fecaca; }
.panel-block { border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; background: #fbfdff; }
.panel-block h4 { margin: 0 0 10px; font-size: 14px; color: #175849; }
.week-row { display: flex; align-items: flex-end; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
.week-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.week-field input { padding: 7px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; width: 140px; }
.hint-text { font-size: 12px; color: var(--muted); }
.quick-batch { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 10px; background: #f8fafc; border: 1px dashed #cbd5e1; border-radius: 8px; margin-bottom: 10px; font-size: 13px; }
.quick-batch input { padding: 7px 9px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; width: 150px; }
.quick-batch input[data-testid="quick-count"] { width: 90px; }
.census-picker { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 6px; max-height: 180px; overflow: auto; border: 1px solid var(--border); border-radius: 8px; padding: 8px; background: #fff; margin-bottom: 10px; }
.census-option { display: flex; gap: 8px; align-items: center; font-size: 12px; padding: 5px 8px; border-radius: 6px; cursor: pointer; }
.census-option.checked { background: #e6ede7; }
.census-label { color: #1f2937; }
.block-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.package-tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.package-tab { display: flex; flex-direction: column; gap: 2px; align-items: flex-start; border: 1px solid var(--border); background: #fff; border-radius: 8px; padding: 7px 12px; cursor: pointer; font-size: 12px; }
.package-tab.active { border-color: var(--brand); box-shadow: 0 0 0 2px rgb(31 111 235 / 15%); }
.tab-code { font-weight: 600; color: #175849; }
.tab-status { font-size: 11px; }
.tab-done { color: #166534; }
.tab-wait { color: #92400e; }
.tab-total { color: var(--muted); }
.rule-hint { font-size: 12px; color: #475569; background: #f1f5f9; border-radius: 8px; padding: 8px 10px; line-height: 1.7; }
.submit-row { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 10px; }
.postpone-box { margin-top: 12px; padding: 12px; background: #fffbeb; border: 1px solid #fcd34d; border-radius: 8px; }
.postpone-label { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: #92400e; margin-bottom: 10px; }
.postpone-label textarea { border: 1px solid var(--border); border-radius: 6px; padding: 8px; font-size: 13px; font-family: inherit; resize: vertical; }
.comparison-card { border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; margin-bottom: 10px; background: #fff; }
.comparison-card[data-status='已暂缓'] { border-color: #fcd34d; background: #fffdf5; }
.cmp-head { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-bottom: 6px; }
.cmp-time { font-size: 11px; color: var(--muted); margin-left: auto; }
.cmp-totals { display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; }
.cmp-scope { font-size: 13px; color: #175849; font-weight: 600; }
.cmp-total { font-size: 20px; color: #1d4ed8; }
.cmp-regions { font-size: 12px; color: var(--muted); }
.cmp-east { font-size: 12px; color: #334155; line-height: 1.7; margin: 6px 0; }
.cmp-reason { font-size: 12px; color: #92400e; background: #fef3c7; border-radius: 6px; padding: 6px 8px; margin: 6px 0; }
.cmp-actions { display: flex; gap: 14px; flex-wrap: wrap; }
.link { border: none; background: none; color: var(--brand); cursor: pointer; padding: 0; font-size: 12px; }
.link:hover { text-decoration: underline; }
.resume-link { color: #166534; font-weight: 600; }
.status-badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 12px; font-weight: 500; }
.status-issued { background: #dcfce7; color: #166534; }
.status-hold { background: #fef3c7; color: #92400e; }
.snapshot-modal { width: min(760px, 100%); }
.drawer-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; margin-bottom: 12px; }
.drawer-head h3 { margin: 0 0 4px; font-size: 15px; }
.drawer-sub { margin: 0; color: var(--muted); font-size: 12px; }
.snap-item { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; background: #f8fafc; }
.card-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }
.version-tag { font-size: 12px; padding: 2px 8px; border-radius: 10px; font-weight: 600; }
.version-origin { background: #dcfce7; color: #166534; }
.version-corrected { background: #dbeafe; color: #1d4ed8; }
.kv-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin: 0; }
.kv-grid dt { font-size: 11px; color: var(--muted); margin-bottom: 2px; }
.kv-grid dd { margin: 0; font-size: 12px; font-weight: 500; }
.pending-list { margin: 8px 0 0; padding-left: 18px; font-size: 12px; color: #b45309; }
.btn { border: 1px solid var(--border); background: #fff; border-radius: 6px; padding: 6px 12px; cursor: pointer; font-size: 13px; }
.btn.primary { background: var(--brand); border-color: var(--brand); color: #fff; }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.error-text { color: #b42318; font-size: 12px; }
.empty-state { text-align: center; color: var(--muted); padding: 16px; font-size: 13px; }
.modal-backdrop { position: fixed; inset: 0; background: rgb(15 23 42 / 35%); display: grid; place-items: center; padding: 20px; z-index: 40; }
.modal { width: min(560px, 100%); max-height: 90vh; overflow: auto; background: #fff; border-radius: 12px; padding: 20px; box-shadow: 0 20px 50px rgb(15 23 42 / 20%); }
</style>

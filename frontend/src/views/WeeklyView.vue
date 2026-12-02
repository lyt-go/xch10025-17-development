<template>
  <section class="page weekly-page" data-testid="weekly-view">
    <header class="page-head">
      <div>
        <h2>周度分析复算包</h2>
        <p class="page-desc">
          归集同一统计周各区域真正采用的普查批次，办理回交并出具本期复算见证；
          区域比较从原数据分析记录的实际点提交，已发出的比较冻结原输入、不可改写。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="bootstrap-demo-pending" type="button" :disabled="booting"
                @click="bootstrap(false)">载入演练场景（东区9待核准）</button>
        <button class="btn primary" data-testid="bootstrap-demo-approved" type="button" :disabled="booting"
                @click="bootstrap(true)">载入并核准东区9（→39）</button>
        <button class="btn" data-testid="weekly-refresh" type="button" @click="reload">刷新</button>
      </div>
    </header>

    <p v-if="message" class="panel-message" :class="messageKind" data-testid="weekly-message">{{ message }}</p>
    <p v-if="error" class="error-text" role="alert">{{ error }}</p>

    <div class="stat-row">
      <article class="stat-card"><span class="stat-label">周度复算包</span><strong class="stat-value">{{ packages.length }}</strong></article>
      <article class="stat-card"><span class="stat-label">已发出区域比较</span>
        <strong class="stat-value">{{ comparisons.filter((c) => c.status === '已发出' || c['状态'] === '已发出').length }}</strong></article>
      <article class="stat-card"><span class="stat-label">暂缓待续办</span>
        <strong class="stat-value">{{ comparisons.filter((c) => (c.status || c['状态']) === '已暂缓').length }}</strong></article>
      <article class="stat-card"><span class="stat-label">普查更正单</span><strong class="stat-value">{{ correctionsCount }}</strong></article>
    </div>

    <h3 class="section-title">回交结果（复算包）</h3>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>包编号</th><th>统计周</th><th>原分析</th><th>状态</th><th>覆盖区域</th>
            <th>合计</th><th>复算见证</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in packages" :key="p.id" :data-testid="`weekly-package-row-${p.id}`">
            <td><strong>{{ p.包编号 }}</strong></td>
            <td>{{ p.统计周 }}</td>
            <td>
              <RouterLink :to="`/data_analysis?focus=${p.原分析id}`" class="link-tag">
                #{{ p.原分析id }} {{ p.原分析主题 || '原分析' }}
              </RouterLink>
            </td>
            <td><span class="status-badge" :class="p.包状态 === '已回交' ? 'status-ok' : 'status-wait'">{{ p.包状态 }}</span></td>
            <td>{{ p.覆盖区域 || '—' }}</td>
            <td><strong>{{ p.合计数量 || 0 }} 只</strong></td>
            <td>{{ p.复算见证编号 || '—' }}</td>
            <td class="row-actions">
              <button class="link" :data-testid="`view-package-${p.id}`" type="button" @click="openPackage(p)">
                查看回交结果
              </button>
              <RouterLink v-if="p.原分析id" class="link" :to="`/data_analysis?focus=${p.原分析id}&package=${p.id}`">
                返回原分析详情
              </RouterLink>
            </td>
          </tr>
          <tr v-if="!packages.length">
            <td colspan="8" class="empty-state">暂无周度复算包，可在「数据分析」详情中创建，或先载入演练场景。</td>
          </tr>
        </tbody>
      </table>
    </div>

    <h3 class="section-title">已提交的区域比较</h3>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr><th>比较编号</th><th>统计周</th><th>原分析</th><th>状态</th><th>覆盖区域</th><th>合计</th><th>东区处置</th><th>提交时间</th></tr>
        </thead>
        <tbody>
          <tr v-for="c in comparisons" :key="c.id" :data-testid="`weekly-comparison-row-${c.id}`">
            <td><strong>{{ c.比较编号 }}</strong></td>
            <td>{{ c.统计周 }}</td>
            <td><RouterLink class="link-tag" :to="`/data_analysis?focus=${c.原分析id}`">#{{ c.原分析id }}</RouterLink></td>
            <td><span class="status-badge" :class="(c.status || c['状态']) === '已发出' ? 'status-ok' : 'status-wait'">{{ c.status || c['状态'] }}</span></td>
            <td>{{ c.覆盖区域 }}</td>
            <td><strong>{{ c.合计数量 }} 只</strong></td>
            <td class="east-cell">{{ c.东区处置 }}</td>
            <td>{{ c.提交时间 }}</td>
          </tr>
          <tr v-if="!comparisons.length">
            <td colspan="8" class="empty-state">暂无区域比较。</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 回交结果弹窗：负责人据此判断是否已形成可提交比较，并可返回原分析详情 -->
    <div v-if="activePackage" class="modal-backdrop" data-testid="weekly-package-modal" @click.self="closePackage">
      <div class="modal package-modal">
        <header class="modal-head">
          <h3>回交结果 · {{ activePackage.包编号 }}</h3>
          <button class="btn" data-testid="close-package-modal" type="button" @click="closePackage">关闭</button>
        </header>
        <PackageResultCard :pkg="activePackage" :busy="handing" @handback="rehandback"
                           @open-census="openCorrection" />
        <div class="modal-foot">
          <RouterLink v-if="activePackage.原分析id" class="btn primary"
                      :data-testid="`back-to-analysis-${activePackage.id}`"
                      :to="`/data_analysis?focus=${activePackage.原分析id}&package=${activePackage.id}`">
            返回原分析详情页，核对已采用范围与东区处置 →
          </RouterLink>
        </div>
      </div>
    </div>

    <CensusCorrectionDrawer :census-id="correctionCensusId" @close="correctionCensusId = null" />
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import CensusCorrectionDrawer from '@/components/CensusCorrectionDrawer.vue'
import PackageResultCard from '@/components/PackageResultCard.vue'
import {
  bootstrapDemo,
  handbackPackage,
  listAllComparisons,
  listEntries,
} from '@/api/backend-service'
import type { EntryRow, RegionalComparison, WeeklyPackage } from '@/data/types'

const packages = ref<WeeklyPackage[]>([])
const comparisons = ref<RegionalComparison[]>([])
const correctionsCount = ref(0)
const activePackageId = ref<number | null>(null)
const activePackage = ref<WeeklyPackage | null>(null)
const correctionCensusId = ref<number | null>(null)
const booting = ref(false)
const handing = ref(false)
const message = ref('')
const messageKind = ref<'ok' | 'err'>('ok')
const error = ref('')

function flash(text: string, kind: 'ok' | 'err' = 'ok') {
  message.value = text
  messageKind.value = kind
}

async function reload() {
  error.value = ''
  try {
    const [pkgPage, cmpRes, corrPage] = await Promise.all([
      listEntries('weekly_package', {}),
      listAllComparisons(),
      listEntries('census_correction', {}),
    ])
    packages.value = (pkgPage.items as EntryRow[]).map((r) => r as unknown as WeeklyPackage)
    packages.value.sort((a, b) => Number(b.id) - Number(a.id))
    comparisons.value = cmpRes.items.sort((a, b) => Number(b.id) - Number(a.id))
    correctionsCount.value = corrPage.total
    if (activePackageId.value !== null) {
      activePackage.value = packages.value.find((p) => p.id === activePackageId.value) ?? null
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : '周度复算数据读取失败'
  }
}

function openPackage(p: WeeklyPackage) {
  activePackageId.value = p.id
  activePackage.value = p
}

function closePackage() {
  activePackageId.value = null
  activePackage.value = null
}

async function rehandback(p: WeeklyPackage) {
  handing.value = true
  try {
    const result = await handbackPackage(p.id, '研究负责人')
    if (!result.ok) throw new Error(result.message)
    flash(result.message)
    await reload()
  } catch (e) {
    flash(e instanceof Error ? e.message : '回交办理失败', 'err')
  } finally {
    handing.value = false
  }
}

function openCorrection(censusId: number) {
  correctionCensusId.value = censusId
}

async function bootstrap(approve: boolean) {
  booting.value = true
  try {
    const result = await bootstrapDemo(approve)
    if (!result.ok) throw new Error(result.message)
    const s = result.entry as Record<string, unknown> | undefined
    flash(`演练场景已就绪：${result.message}；当前复算包合计 ${s?.current_package_total ?? '—'} 只，东区更正状态 ${s?.east_correction_status ?? '—'}`)
    await reload()
    const pid = Number(s?.current_package_id)
    const pkg = packages.value.find((p) => p.id === pid)
    if (pkg) openPackage(pkg)
  } catch (e) {
    flash(e instanceof Error ? e.message : '演练场景载入失败', 'err')
  } finally {
    booting.value = false
  }
}

onMounted(reload)
</script>

<style scoped>
.section-title { font-size: 15px; margin: 18px 0 8px; color: #175849; }
.page-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.panel-message { padding: 8px 12px; border-radius: 8px; font-size: 13px; margin-bottom: 10px; }
.panel-message.ok { background: #dcfce7; color: #14532d; border: 1px solid #86efac; }
.panel-message.err { background: #fee2e2; color: #991b1b; border: 1px solid #fecaca; }
.link-tag { background: #e6ede7; padding: 2px 8px; border-radius: 4px; color: #175849; text-decoration: none; font-size: 12px; }
.link-tag:hover { background: #dce9cc; }
.link { border: none; background: none; color: var(--brand); cursor: pointer; padding: 0; font-size: 12px; text-decoration: none; }
.link:hover { text-decoration: underline; }
.row-actions { display: flex; gap: 10px; align-items: center; white-space: nowrap; }
.east-cell { font-size: 12px; max-width: 320px; color: #475569; line-height: 1.6; }
.status-badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 12px; font-weight: 500; }
.status-ok { background: #dcfce7; color: #166534; }
.status-wait { background: #fef3c7; color: #92400e; }
.package-modal { width: min(1080px, 100%); }
.modal-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.modal-head h3 { margin: 0; }
.modal-foot { display: flex; justify-content: flex-end; margin-top: 14px; }
.btn { border: 1px solid var(--border); background: #fff; border-radius: 6px; padding: 6px 12px; cursor: pointer; font-size: 13px; text-decoration: none; display: inline-block; }
.btn.primary { background: var(--brand); border-color: var(--brand); color: #fff; }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.error-text { color: #b42318; font-size: 13px; }
.empty-state { text-align: center; color: var(--muted); }
.modal-backdrop { position: fixed; inset: 0; background: rgb(15 23 42 / 35%); display: grid; place-items: center; padding: 20px; z-index: 40; }
.modal { width: min(560px, 100%); max-height: 92vh; overflow: auto; background: #fff; border-radius: 12px; padding: 20px; box-shadow: 0 20px 50px rgb(15 23 42 / 20%); }
</style>

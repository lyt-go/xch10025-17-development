<template>
  <div v-if="analysisId !== null" class="modal-backdrop" data-testid="analysis-detail-drawer" @click.self="emit('close')">
    <div class="modal detail-modal" role="dialog" aria-label="原分析详情与周度复算">
      <header class="detail-head">
        <div class="detail-title">
          <span class="detail-kicker">数据分析 · 原分析详情</span>
          <h3>{{ analysis?.['分析主题'] || `分析记录 #${analysisId}` }}</h3>
          <p class="detail-meta">
            #{{ analysisId }} · 状态 {{ analysis?.status || '—' }} · 分析人 {{ analysis?.['分析人'] || '—' }}
            · 分析日期 {{ analysis?.['分析日期'] || '—' }}
          </p>
        </div>
        <button class="btn" data-testid="close-analysis-detail" type="button" @click="emit('close')">返回列表</button>
      </header>

      <div v-if="loadError" class="error-text" role="alert">{{ loadError }}</div>

      <!-- 已经采用的范围与东区处置速览 -->
      <section v-if="analysis" class="scope-strip" data-testid="adopted-scope-strip">
        <div><span>数据来源</span><strong>{{ analysis['数据来源'] || '—' }}</strong></div>
        <div><span>分析方法</span><strong>{{ analysis['分析方法'] || '—' }}</strong></div>
        <div class="scope-wide">
          <span>备注中的既有引用</span>
          <strong>{{ analysis['备注说明'] || '—' }}</strong>
        </div>
      </section>

      <WeeklyRecomputePanel :analysis-id="analysisId" :focus-package-id="focusPackageId" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

import WeeklyRecomputePanel from '@/components/WeeklyRecomputePanel.vue'
import { getEntry } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ analysisId: number | null; focusPackageId?: number | null }>()
const emit = defineEmits<{ (e: 'close'): void }>()

const analysis = ref<EntryRow | null>(null)
const loadError = ref('')

async function load() {
  if (props.analysisId === null) return
  loadError.value = ''
  try {
    analysis.value = await getEntry('data_analysis', props.analysisId)
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : '原分析详情读取失败'
  }
}

watch(() => props.analysisId, () => {
  analysis.value = null
  void load()
}, { immediate: true })
</script>

<style scoped>
.detail-modal { width: min(1080px, 100%); }
.detail-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; margin-bottom: 12px; }
.detail-kicker { font-size: 12px; color: #175849; font-weight: 600; }
.detail-title h3 { margin: 4px 0; font-size: 17px; }
.detail-meta { margin: 0; font-size: 12px; color: var(--muted); }
.scope-strip { display: grid; grid-template-columns: 1fr 1fr 2fr; gap: 10px; margin-bottom: 14px; }
.scope-strip > div { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; display: flex; flex-direction: column; gap: 3px; }
.scope-strip span { font-size: 11px; color: var(--muted); }
.scope-strip strong { font-size: 12px; font-weight: 600; line-height: 1.6; }
.btn { border: 1px solid var(--border); background: #fff; border-radius: 6px; padding: 6px 12px; cursor: pointer; font-size: 13px; white-space: nowrap; }
.error-text { color: #b42318; font-size: 13px; margin-bottom: 8px; }
.modal-backdrop { position: fixed; inset: 0; background: rgb(15 23 42 / 35%); display: grid; place-items: center; padding: 20px; z-index: 30; }
.modal { width: min(560px, 100%); max-height: 92vh; overflow: auto; background: #fff; border-radius: 12px; padding: 20px; box-shadow: 0 20px 50px rgb(15 23 42 / 20%); }
@media (max-width: 820px) { .scope-strip { grid-template-columns: 1fr; } }
</style>

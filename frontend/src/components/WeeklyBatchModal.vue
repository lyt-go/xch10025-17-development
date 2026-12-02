<template>
  <div v-if="open" class="modal-backdrop" data-testid="weekly-batch-modal" @click.self="emit('close')">
    <form class="modal" @submit.prevent="submit">
      <h3>登记周度区域普查批次（直接形成已确认单）</h3>
      <p class="modal-hint">
        用于同一统计周内北区/南区/东区等区域数量补报；批次会完整落在种群普查模块，
        之后可在该确认单上登记更正范围与有效时间。
      </p>
      <label class="create-field">
        <span>统计周</span>
        <input v-model="form.统计周" data-testid="batch-week" :placeholder="currentWeek" />
      </label>
      <label class="create-field">
        <span>普查区域 *</span>
        <input v-model="form.区域" data-testid="batch-region" placeholder="如：北区 / 南区 / 东区" required />
      </label>
      <label class="create-field">
        <span>目击数量（只）*</span>
        <input v-model.number="form.数量" type="number" min="0" data-testid="batch-count" placeholder="如：18 / 12 / 8" required />
      </label>
      <label class="create-field">
        <span>普查人</span>
        <input v-model="form.普查人" data-testid="batch-person" placeholder="如：东区普查员" />
      </label>
      <label class="create-field">
        <span>备注</span>
        <input v-model="form.备注" data-testid="batch-remark" placeholder="批次说明（可选）" />
      </label>
      <p v-if="error" class="error-text" role="alert">{{ error }}</p>
      <div class="page-actions">
        <button class="btn" type="button" @click="emit('close')">取消</button>
        <button class="btn primary" data-testid="submit-weekly-batch" type="submit" :disabled="submitting">
          {{ submitting ? '提交中…' : '确认登记批次' }}
        </button>
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

import { registerWeeklyBatch } from '@/api/backend-service'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'created'): void }>()

function currentWeekLabel(): string {
  const now = new Date()
  const utc = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()))
  const dayNum = utc.getUTCDay() || 7
  utc.setUTCDate(utc.getUTCDate() + 4 - dayNum)
  const yearStart = new Date(Date.UTC(utc.getUTCFullYear(), 0, 1))
  const week = Math.ceil(((utc.getTime() - yearStart.getTime()) / 86_400_000 + 1) / 7)
  return `${utc.getUTCFullYear()}-W${String(week).padStart(2, '0')}`
}

const currentWeek = currentWeekLabel()
const submitting = ref(false)
const error = ref('')
const form = ref({ 统计周: currentWeek, 区域: '', 数量: undefined as number | undefined, 普查人: '', 备注: '' })

async function submit() {
  error.value = ''
  if (!form.value.区域.trim() || form.value.数量 === undefined) {
    error.value = '请填写普查区域和数量'
    return
  }
  submitting.value = true
  try {
    const result = await registerWeeklyBatch({
      统计周: form.value.统计周.trim() || currentWeek,
      区域: form.value.区域.trim(),
      数量: form.value.数量,
      普查人: form.value.普查人.trim() || '周度普查员',
      备注: form.value.备注.trim(),
    })
    if (!result.ok) throw new Error(result.message)
    form.value = { 统计周: currentWeek, 区域: '', 数量: undefined, 普查人: '', 备注: '' }
    emit('created')
    emit('close')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '批次登记失败'
  } finally {
    submitting.value = false
  }
}

// 保持 props 引用（模板使用 open）。
void props
</script>

<style scoped>
.modal-hint { font-size: 12px; color: var(--muted); line-height: 1.7; margin: 0 0 12px; }
.create-field { display: block; margin-bottom: 10px; }
.create-field span { display: block; color: var(--muted); font-size: 12px; margin-bottom: 4px; }
.create-field input { width: 100%; box-sizing: border-box; border: 1px solid var(--border); border-radius: 6px; padding: 8px; }
.page-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px; }
.btn { border: 1px solid var(--border); background: #fff; border-radius: 6px; padding: 6px 12px; cursor: pointer; font-size: 13px; }
.btn.primary { background: var(--brand); border-color: var(--brand); color: #fff; }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }
.error-text { color: #b42318; font-size: 12px; }
</style>

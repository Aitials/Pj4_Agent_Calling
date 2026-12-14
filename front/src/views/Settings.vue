<script setup>
import { onMounted, ref } from 'vue'
import { Message } from '@arco-design/web-vue'
import { fetchWaitingTimeout, saveWaitingTimeout } from '../api/settings'

const waitingTimeout = ref(30)
const savedTimeout = ref(30)
const loading = ref(false)
const saving = ref(false)

async function load() {
  loading.value = true
  try {
    const data = await fetchWaitingTimeout()
    const value = Number(data.task_waiting_timeout || 0)
    waitingTimeout.value = value || 30
    savedTimeout.value = waitingTimeout.value
  } catch (err) {
    Message.error(err.message || '通话设置加载失败')
  } finally {
    loading.value = false
  }
}

async function onWaitingChange(value) {
  const next = Number(value || 0)
  if (!next) {
    waitingTimeout.value = savedTimeout.value
    return
  }
  if (next < 1 || next > 60) {
    Message.warning('AI等待客户时长取值范围为 1~60 秒')
    waitingTimeout.value = savedTimeout.value
    return
  }
  if (next === savedTimeout.value) return

  saving.value = true
  try {
    const data = await saveWaitingTimeout(next)
    savedTimeout.value = Number(data.task_waiting_timeout || next)
    waitingTimeout.value = savedTimeout.value
    Message.success(data.message || '设置成功')
  } catch (err) {
    Message.error(err.message || '保存失败')
    waitingTimeout.value = savedTimeout.value
  } finally {
    saving.value = false
  }
}

// 输入框被清空或失焦时回填上一次保存的值，避免出现空白
function onBlur() {
  const current = Number(waitingTimeout.value || 0)
  if (!current || current < 1 || current > 60) {
    waitingTimeout.value = savedTimeout.value
  }
}

onMounted(load)
</script>

<template>
  <div class="settings-page">
    <div class="card">
      <div class="block-title">通话设置</div>

      <div class="setting-row">
        <span class="setting-label">AI等待客户时长</span>
        <a-input-number
          v-model="waitingTimeout"
          class="timeout-input"
          :min="1"
          :max="60"
          :precision="0"
          :disabled="loading || saving"
          @change="onWaitingChange"
          @blur="onBlur"
        />
        <span class="unit">秒</span>
        <a-spin v-if="saving" :size="14" />
      </div>

      <div class="setting-tip">
        AI等待时长是指 AI 外呼客户时，客户手机响铃超过该时长仍不接起，AI
        就挂断电话。该字段可自行调整，取值范围为 1~60 秒，修改后立即生效。
      </div>
    </div>
  </div>
</template>

<style scoped>
.settings-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.settings-page .card {
  padding: 16px;
  border-radius: 6px;
}

.block-title {
  margin-bottom: 16px;
  color: var(--text-1);
  font-size: 14px;
  font-weight: 700;
}

.setting-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.setting-label {
  color: var(--text-1);
  font-size: 14px;
}

.timeout-input {
  width: 120px;
}

.unit {
  color: var(--text-1);
  font-size: 14px;
}

.setting-tip {
  margin-top: 12px;
  color: #8c93a2;
  font-size: 12px;
  line-height: 20px;
}
</style>

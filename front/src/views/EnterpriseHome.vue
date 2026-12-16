<script setup>
import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { fetchEnterpriseCredentials, saveEnterpriseCredentials } from '../api/enterprise'

const CHANNELS = [
  {
    key: 'feishu',
    name: '飞书',
    fields: [
      { key: 'FEISHU_APP_ID', label: 'App ID', required: true },
      { key: 'FEISHU_APP_SECRET', label: 'App Secret', required: true }
    ]
  },
  {
    key: 'wecom',
    name: '企业微信',
    fields: [
      { key: 'WECHAT_BOT_ID', label: 'Bot ID', required: true },
      { key: 'WECHAT_BOT_SECRET', label: 'Bot Secret', required: true },
      { key: 'WECHAT_CORP_ID', label: 'Corp ID' },
      { key: 'WECHAT_AGENT_ID', label: 'Agent ID' },
      { key: 'WECHAT_AGENT_SECRET', label: 'Agent Secret' }
    ]
  },
  {
    key: 'dingtalk',
    name: '钉钉',
    fields: [
      { key: 'DINGTALK_CLIENT_ID', label: 'Client ID', required: true },
      { key: 'DINGTALK_CLIENT_SECRET', label: 'Client Secret', required: true },
      { key: 'DINGTALK_ROBOT_CODE', label: 'Robot Code', required: true },
      { key: 'DINGTALK_CORP_ID', label: 'Corp ID' },
      { key: 'DINGTALK_AGENT_ID', label: 'Agent ID' },
      { key: 'DINGTALK_CARD_TEMPLATE_FORM', label: '卡片模板 ID' }
    ]
  }
]

const keyToChannel = {}
const values = reactive({})
CHANNELS.forEach((channel) => {
  channel.fields.forEach((field) => {
    values[field.key] = ''
    keyToChannel[field.key] = channel.key
  })
})

const loading = ref(true)
const loaded = ref(false)
const saveState = reactive({})
const saveError = reactive({})
const timers = {}
const seqs = {}

function isConfigured(channel) {
  return channel.fields
    .filter((field) => field.required)
    .every((field) => (values[field.key] || '').trim() !== '')
}

async function load() {
  loading.value = true
  try {
    const data = await fetchEnterpriseCredentials()
    const remote = data.values || {}
    Object.keys(values).forEach((key) => {
      values[key] = remote[key] || ''
    })
    loaded.value = true
  } catch (err) {
    loaded.value = true
    saveError.__load = err.message || '凭证加载失败'
  } finally {
    loading.value = false
  }
}

async function persist(channelKey) {
  const channel = CHANNELS.find((item) => item.key === channelKey)
  const payload = {}
  channel.fields.forEach((field) => {
    payload[field.key] = values[field.key] || ''
  })
  const seq = (seqs[channelKey] || 0) + 1
  seqs[channelKey] = seq
  saveState[channelKey] = 'saving'
  saveError[channelKey] = ''
  try {
    await saveEnterpriseCredentials(payload)
    if (seqs[channelKey] === seq) saveState[channelKey] = 'saved'
  } catch (err) {
    if (seqs[channelKey] === seq) {
      saveState[channelKey] = 'error'
      saveError[channelKey] = err.message || '保存失败'
    }
  }
}

function scheduleSave(channelKey) {
  saveState[channelKey] = 'pending'
  clearTimeout(timers[channelKey])
  timers[channelKey] = setTimeout(() => {
    delete timers[channelKey]
    persist(channelKey)
  }, 800)
}

function flushSave(channelKey) {
  if (!timers[channelKey]) return
  clearTimeout(timers[channelKey])
  delete timers[channelKey]
  persist(channelKey)
}

watch(
  values,
  (next, prev) => {
    if (!loaded.value) return
    const changed = new Set()
    Object.keys(keyToChannel).forEach((key) => {
      if ((next[key] || '') !== (prev[key] || '')) changed.add(keyToChannel[key])
    })
    changed.forEach(scheduleSave)
  },
  { flush: 'sync' }
)

onMounted(load)
onBeforeUnmount(() => {
  Object.keys(timers).forEach((key) => clearTimeout(timers[key]))
})
</script>

<template>
  <div class="enterprise-info">
    <!-- 企业概览大卡 -->
    <div class="card overview">
      <div class="card-head">
        <h3>派易科技</h3>
      </div>
      <div class="balance-row">
        <span class="balance-label">账户余额</span>
        <span class="balance-value">¥ 0.00 元</span>
      </div>
    </div>

    <!-- 三渠道凭证卡片 -->
    <div class="credential-grid">
      <div v-for="channel in CHANNELS" :key="channel.key" class="card credential-card">
        <div class="channel-head">
          <h3>{{ channel.name }}</h3>
          <span class="channel-status" :class="isConfigured(channel) ? 'ok' : 'bad'">
            <span class="status-dot"></span>
            {{ isConfigured(channel) ? '已配置' : '未配置' }}
          </span>
        </div>

        <div class="field-list">
          <label v-for="field in channel.fields" :key="field.key" class="field-row">
            <span class="field-label">
              {{ field.label }}<span v-if="field.required" class="required">*</span>
            </span>
            <a-input
              v-model="values[field.key]"
              class="field-input"
              :placeholder="`请输入 ${field.key}`"
              :disabled="loading"
              allow-clear
              @blur="flushSave(channel.key)"
            />
          </label>
        </div>

        <div class="card-foot">
          <span v-if="saveState[channel.key] === 'saving' || saveState[channel.key] === 'pending'" class="foot-text">
            保存中…
          </span>
          <span v-else-if="saveState[channel.key] === 'saved'" class="foot-text ok">
            已保存，重启渠道进程后生效
          </span>
          <span v-else-if="saveState[channel.key] === 'error'" class="foot-text bad">
            {{ saveError[channel.key] || '保存失败' }}
          </span>
          <span v-else-if="saveError.__load" class="foot-text bad">{{ saveError.__load }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.enterprise-info {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.balance-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-top: 4px;
}

.balance-label {
  color: var(--text-3);
  font-size: 13px;
}

.balance-value {
  font-size: 22px;
  font-weight: 600;
  color: var(--text-1);
  letter-spacing: 0.5px;
}

.credential-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 16px;
  align-items: start;
}

.credential-card {
  padding: 16px;
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.channel-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.channel-head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--text-1);
}

.channel-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  line-height: 20px;
}

.channel-status.ok {
  color: #00b42a;
}

.channel-status.bad {
  color: #f53f3f;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: currentColor;
}

.field-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.field-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.field-label {
  width: 108px;
  flex: none;
  color: var(--text-2);
  font-size: 13px;
  line-height: 32px;
}

.required {
  color: #f53f3f;
  margin-left: 2px;
}

.field-input {
  flex: 1;
  min-width: 0;
}

.card-foot {
  min-height: 18px;
  font-size: 12px;
  line-height: 18px;
}

.foot-text {
  color: var(--text-3);
}

.foot-text.ok {
  color: #00b42a;
}

.foot-text.bad {
  color: #f53f3f;
}
</style>

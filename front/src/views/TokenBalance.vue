<script setup>
import { computed, onMounted, ref } from 'vue'
import { Message } from '@arco-design/web-vue'
import {
  fetchModelConfig,
  fetchTokenBalance,
  saveModelConfig
} from '../api/tokenBalance'

const data = ref(null)
const loading = ref(false)
const error = ref('')
const restartRequired = ref(false)

const money = (value) => Number(value || 0).toFixed(2)
const symbol = (currency) => (currency === 'USD' ? '$' : '¥')

async function load(refresh = false) {
  loading.value = true
  error.value = ''
  try {
    data.value = await fetchTokenBalance(refresh)
  } catch (err) {
    error.value = err.message || '余额查询失败'
  } finally {
    loading.value = false
  }
}

onMounted(() => load())

const active = computed(() => (data.value?.providers || []).find((item) => item.active) || null)
const inactive = computed(() => (data.value?.providers || []).filter((item) => !item.active))
const primary = computed(() => {
  const list = active.value?.balances || []
  return list.find((item) => item.currency === 'CNY') || list[0] || null
})

function hasMetric(key) {
  return primary.value && primary.value[key] !== null && primary.value[key] !== undefined
}

const statusMeta = computed(() => {
  if (!active.value) {
    return {
      label: '未识别',
      color: 'gray',
      hint: '当前模型没有匹配到已知平台，可以在“切换模型”里配置正确的 Base URL 与模型名。'
    }
  }
  const status = active.value.status
  if (status === 'unconfigured') {
    return {
      label: '未配置',
      color: 'gray',
      hint: '请在“切换模型”里填写 API Key，保存后重启聊天进程。'
    }
  }
  if (status === 'invalid_key') {
    return {
      label: 'Key 无效',
      color: 'red',
      hint: '平台返回鉴权失败，请确认 API Key 与当前 Base URL 是否匹配。'
    }
  }
  if (status === 'error') {
    return { label: '查询失败', color: 'orange', hint: active.value.error || '平台请求失败，请稍后重试。' }
  }
  if (status === 'empty') {
    return { label: '暂无数据', color: 'gray', hint: '平台未返回余额信息。' }
  }
  if (status === 'unsupported') {
    return {
      label: '接口不可用',
      color: 'orange',
      hint: '该平台未开放余额接口，可前往控制台查看余额。'
    }
  }
  if (active.value.is_available === false) {
    return { label: '余额不足', color: 'orange', hint: '当前账户余额不足，API 调用可能失败。' }
  }
  return { label: '正常', color: 'green', hint: '' }
})

const alertType = computed(() => {
  if (statusMeta.value.color === 'red') return 'error'
  if (statusMeta.value.color === 'orange') return 'warning'
  return 'info'
})

const configVisible = ref(false)
const config = ref({ base_url: '', model: '', key_masked: '', provider: '' })
const form = ref({ base_url: '', model: '', api_key: '' })
const saving = ref(false)

async function openConfig() {
  configVisible.value = true
  try {
    config.value = await fetchModelConfig()
    form.value = {
      base_url: config.value.base_url || '',
      model: config.value.model || '',
      api_key: ''
    }
  } catch (err) {
    error.value = err.message || '模型配置读取失败'
  }
}

async function submitConfig() {
  saving.value = true
  try {
    const result = await saveModelConfig(form.value)
    Message.success(result.message || '配置已保存')
    restartRequired.value = true
    configVisible.value = false
    await load(true)
  } catch (err) {
    Message.error(err.message || '配置保存失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="token-page">
    <a-alert v-if="error" type="error" closable class="page-alert" @close="error = ''">
      {{ error }}
    </a-alert>
    <a-alert v-if="restartRequired" type="warning" closable class="page-alert" @close="restartRequired = false">
      配置已保存。余额查询已生效；聊天模型需要重启 API 与飞书/企微/钉钉进程后生效。
    </a-alert>

    <a-spin :loading="loading" class="token-spin">
      <template v-if="active">
        <div class="card active-card">
          <div class="active-head">
            <div class="provider-info">
              <div class="provider-head">
                <h3>{{ active.name }}</h3>
                <a-tag :color="statusMeta.color" size="small">{{ statusMeta.label }}</a-tag>
                <span class="active-badge">当前使用</span>
              </div>
              <div class="model-line">模型：{{ data?.model || '-' }}</div>
            </div>
            <div class="action-stack">
              <a-button size="large" long @click="openConfig">切换模型</a-button>
              <a-button type="primary" size="large" long @click="load(true)">刷新</a-button>
            </div>
          </div>

          <div class="active-body">
            <div class="balance-main">
              <div class="balance-label">可用余额</div>
              <div class="balance-value">
                <span class="currency">{{ primary ? symbol(primary.currency) : '' }}</span>
                <span class="number">{{ primary ? money(primary.total) : '--' }}</span>
                <span class="unit">{{ primary?.currency || '' }}</span>
              </div>
              <div class="balance-sub">
                Key {{ active.key_masked || '未配置' }} · 更新于 {{ active.updated_at || '-' }}
              </div>
            </div>

            <div class="metric-grid">
              <div class="metric">
                <span>赠送余额</span>
                <b>{{ primary ? symbol(primary.currency) + money(primary.granted) : '--' }}</b>
              </div>
              <div class="metric">
                <span>充值余额</span>
                <b>{{ primary ? symbol(primary.currency) + money(primary.topped_up) : '--' }}</b>
              </div>
              <div v-if="hasMetric('spend')" class="metric">
                <span>累计消耗</span>
                <b>{{ symbol(primary.currency) + money(primary.spend) }}</b>
              </div>
              <div v-if="hasMetric('frozen')" class="metric">
                <span>冻结金额</span>
                <b>{{ symbol(primary.currency) + money(primary.frozen) }}</b>
              </div>
            </div>
          </div>

          <a-alert v-if="statusMeta.hint" :type="alertType" class="active-alert">
            {{ statusMeta.hint }}
          </a-alert>
        </div>
      </template>

      <div v-else class="card unknown-card">
        <div class="card-head">
          <h3>未识别当前模型平台</h3>
          <a-button size="small" @click="openConfig">切换模型</a-button>
        </div>
        <p class="muted">
          模型：{{ data?.model || '未配置' }} · Base URL：{{ data?.base_url || '未配置' }}
        </p>
        <p class="muted">{{ statusMeta.hint }}</p>
      </div>

      <template v-if="inactive.length">
        <div class="section-title">其他平台</div>
        <div class="inactive-grid">
          <a
            v-for="item in inactive"
            :key="item.provider_id"
            class="card platform-card"
            :href="item.console_url"
            target="_blank"
            rel="noopener noreferrer"
          >
            <div class="platform-head">
              <h4>{{ item.name }}</h4>
              <a-tag size="small">未使用</a-tag>
            </div>
            <p class="muted">
              {{ item.balance_supported ? '支持余额查询，切换为当前模型后可展示余额' : '该平台未开放余额接口' }}
            </p>
            <span class="link">前往 API 控制台 →</span>
          </a>
        </div>
      </template>
    </a-spin>

    <a-modal v-model:visible="configVisible" title="切换模型" :footer="false" width="540px">
      <div class="config-form">
        <div class="form-item">
          <label>Base URL</label>
          <a-input v-model="form.base_url" placeholder="https://api.deepseek.com" allow-clear />
        </div>
        <div class="form-item">
          <label>模型名</label>
          <a-input v-model="form.model" placeholder="deepseek-chat / glm-4.7" allow-clear />
        </div>
        <div class="form-item">
          <label>API Key</label>
          <a-input-password
            v-model="form.api_key"
            :placeholder="`留空表示不修改（当前 ${config.key_masked || '未配置'}）`"
            allow-clear
          />
        </div>
        <a-alert type="warning" class="config-tip">
          保存后余额查询立即生效；聊天模型需要重启 API 与飞书/企微/钉钉进程后生效。
        </a-alert>
        <div class="form-footer">
          <a-button @click="configVisible = false">取消</a-button>
          <a-button type="primary" :loading="saving" @click="submitConfig">保存</a-button>
        </div>
      </div>
    </a-modal>
  </div>
</template>

<style scoped>
.token-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.token-spin {
  display: block;
}

.page-alert {
  margin-bottom: 0;
}

.token-page .card {
  border-radius: 12px;
}

.active-card {
  padding: 24px;
  border: 1px solid #e8f3ff;
  background: linear-gradient(180deg, #f7faff 0%, #ffffff 58%);
}

.active-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  flex-wrap: wrap;
}

.provider-info {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.provider-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.provider-head h3 {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
}

.model-line {
  color: var(--text-3);
  font-size: 12px;
}

.active-badge {
  padding: 2px 8px;
  border-radius: 4px;
  background: #e8f3ff;
  color: var(--primary);
  font-size: 12px;
}

.action-stack {
  display: flex;
  flex-direction: column;
  gap: 15px;
  width: 136px;
  flex: none;
}

.action-stack :deep(.arco-btn) {
  height: 48px;
  border-radius: 8px;
  font-size: 15px;
}

.active-body {
  display: flex;
  align-items: center;
  gap: 48px;
  padding: 26px 0 10px;
  flex-wrap: wrap;
}

.balance-main {
  flex: none;
  min-width: 220px;
}

.balance-label {
  color: var(--text-3);
  font-size: 12px;
}

.balance-value {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin: 10px 0 8px;
  color: var(--text-1);
}

.balance-value .currency {
  font-size: 20px;
  color: var(--text-2);
}

.balance-value .number {
  font-size: 42px;
  font-weight: 600;
  line-height: 1;
}

.balance-value .unit {
  font-size: 13px;
  color: var(--text-3);
}

.balance-sub {
  color: var(--text-3);
  font-size: 12px;
}

.metric-grid {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: 16px 0;
  min-width: 0;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 0 24px;
  border-left: 1px solid var(--border-light);
}

.metric:first-child {
  border-left: none;
  padding-left: 0;
}

.metric span {
  color: var(--text-3);
  font-size: 12px;
}

.metric b {
  color: var(--text-1);
  font-size: 18px;
  font-weight: 600;
}

.active-alert {
  margin-top: 12px;
}

.unknown-card .card-head h3 {
  margin: 0;
  font-size: 16px;
}

.section-title {
  margin: 8px 0 0;
  color: var(--text-2);
  font-size: 14px;
  font-weight: 500;
  line-height: 20px;
}

.inactive-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 16px;
}

.platform-card {
  display: block;
  color: inherit;
  text-decoration: none;
  border: 1px solid var(--border);
  transition: border-color 0.15s ease, box-shadow 0.15s ease, transform 0.15s ease;
}

.platform-card:hover {
  border-color: var(--primary);
  box-shadow: 0 4px 16px rgba(22, 93, 255, 0.08);
  transform: translateY(-1px);
}

.platform-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.platform-head h4 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}

.platform-card .muted {
  margin: 0 0 14px;
  line-height: 1.6;
}

.platform-card .link {
  font-size: 12px;
}

.config-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.form-item {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.form-item label {
  color: var(--text-2);
  font-size: 13px;
}

.config-tip {
  margin-top: 4px;
}

.form-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 4px;
}

@media (max-width: 900px) {
  .active-body {
    flex-direction: column;
    align-items: flex-start;
  }

  .metric-grid {
    grid-template-columns: repeat(2, minmax(120px, 1fr));
    width: 100%;
  }

  .metric {
    padding: 0 16px;
  }
}
</style>

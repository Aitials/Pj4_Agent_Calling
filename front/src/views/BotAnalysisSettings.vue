<script setup>
import { onMounted, ref } from 'vue'
import { Message } from '@arco-design/web-vue'
import {
  fetchBotAnalysisRules,
  resetBotAnalysisRule,
  saveBotAnalysisRule
} from '../api/botAnalysis'

const items = ref([])
const loading = ref(false)
const actionBotId = ref(null)

function levelOptions(item) {
  return (item.intent_levels || []).map((level) => ({
    label: `${level.name}（code ${level.code}）`,
    value: level.code
  }))
}

function selectAll(item) {
  item.allowed_intent_codes = (item.intent_levels || []).map((level) => level.code)
}

function clearAll(item) {
  item.allowed_intent_codes = []
}

async function load() {
  loading.value = true
  try {
    const data = await fetchBotAnalysisRules()
    items.value = (data?.items || []).map((item) => ({
      ...item,
      allowed_intent_codes: [...(item.allowed_intent_codes || [])],
      min_duration_seconds: item.min_duration_seconds || 0
    }))
  } catch (err) {
    Message.error(err.message || 'BOT 分析设置加载失败')
  } finally {
    loading.value = false
  }
}

async function onSave(item) {
  const duration = Number(item.min_duration_seconds || 0)
  if (!Number.isFinite(duration) || duration < 0 || !Number.isInteger(duration)) {
    Message.warning('最短通话时长必须是非负整数（秒）')
    return
  }
  actionBotId.value = item.bot_id
  try {
    await saveBotAnalysisRule(item.bot_id, {
      bot_id: item.bot_id,
      bot_name: item.bot_name,
      intent_level_tag_id: item.intent_level_tag_id,
      allowed_intent_codes: [...(item.allowed_intent_codes || [])],
      min_duration_seconds: duration
    })
    Message.success('保存成功，后续入库通话立即生效')
    await load()
  } catch (err) {
    Message.error(err.message || '保存失败')
  } finally {
    actionBotId.value = null
  }
}

async function onReset(item) {
  actionBotId.value = item.bot_id
  try {
    await resetBotAnalysisRule(item.bot_id)
    Message.success('已清除配置，该 BOT 恢复默认兜底逻辑')
    await load()
  } catch (err) {
    Message.error(err.message || '清除失败')
  } finally {
    actionBotId.value = null
  }
}

onMounted(load)
</script>

<template>
  <div class="bot-analysis-page">
    <div class="card intro-card">
      <div class="block-title">BOT AI 分析准入设置</div>
      <div class="intro-text">
        按一知话术 BOT 分别设置哪些通话可以进入 AI 分析队列。配置存在时，需同时满足：
        <b>通话时长 ≥ 最短通话时长</b> 且 <b>一知意向等级在勾选的允许列表中</b>，才会进入 AI 分析并参与后续派单。
      </div>
      <ul class="intro-list">
        <li>最短通话时长单位为秒，填 0 或留空表示不限时长；</li>
        <li>允许等级一个都不勾选时，表示不做意向限制，只按时长筛选；</li>
        <li>未配置的 BOT、或通话的一知意向为空/未知时，走原兜底逻辑：有 ASR 转写且对话轮次大于 0、未阻断、主体已关联即进入 AI 分析；</li>
        <li>未通过准入的通话只保存到通话记录留档，不进入 AI 分析队列、不派单，后续调低门槛也不会自动补分析。</li>
      </ul>
    </div>

    <a-spin v-if="loading && !items.length" class="loading-block" />

    <div v-else-if="!items.length" class="card empty-card">暂无可配置的 BOT（未查询到外呼任务关联的话术 BOT）</div>

    <div v-for="item in items" :key="item.bot_id" class="card bot-card">
      <div class="bot-head">
        <div class="bot-title">
          <span class="bot-name">{{ item.bot_name }}</span>
          <span class="bot-id">BOT ID: {{ item.bot_id }}</span>
          <a-tag v-if="item.configured" color="arcoblue" size="small">已配置</a-tag>
          <a-tag v-else size="small">未配置 · 默认兜底</a-tag>
        </div>
        <span v-if="item.updated_at" class="updated-at">最近保存：{{ item.updated_at }}</span>
      </div>

      <div class="rule-row">
        <span class="rule-label">最短通话时长</span>
        <a-input-number
          v-model="item.min_duration_seconds"
          :min="0"
          :precision="0"
          size="small"
          class="duration-input"
          placeholder="0 表示不限"
          :disabled="actionBotId === item.bot_id"
        />
        <span class="rule-unit">秒</span>
        <span class="rule-tip">0 或留空 = 不限时长</span>
      </div>

      <div class="rule-row rule-row-levels">
        <span class="rule-label">允许进入 AI 分析的一知意向等级</span>
        <div class="levels-box">
          <template v-if="(item.intent_levels || []).length">
            <div class="levels-actions">
              <a-link @click="selectAll(item)">全选</a-link>
              <a-link @click="clearAll(item)">清空</a-link>
              <span class="rule-tip">一个都不勾选 = 不限等级，只看时长</span>
            </div>
            <a-checkbox-group
              v-model="item.allowed_intent_codes"
              :options="levelOptions(item)"
              :disabled="actionBotId === item.bot_id"
            />
          </template>
          <template v-else>
            <span class="rule-tip">
              暂未获取到该 BOT 对应的一知意向等级；不勾选等级即只按时长筛选。
            </span>
          </template>
        </div>
      </div>

      <div class="bot-actions">
        <a-button
          type="primary"
          size="small"
          :loading="actionBotId === item.bot_id"
          @click="onSave(item)"
        >
          保存设置
        </a-button>
        <a-popconfirm
          v-if="item.configured"
          content="清除后该 BOT 将恢复默认兜底逻辑（不限制时长与等级，全部进入 AI 分析），确认清除？"
          @ok="onReset(item)"
        >
          <a-button size="small" status="danger" :disabled="actionBotId === item.bot_id">
            清除配置
          </a-button>
        </a-popconfirm>
      </div>
    </div>
  </div>
</template>

<style scoped>
.bot-analysis-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}

.bot-analysis-page .card {
  padding: 16px;
  border-radius: 6px;
}

.block-title {
  margin-bottom: 10px;
  color: var(--text-1);
  font-size: 15px;
  font-weight: 700;
}

.intro-text {
  color: var(--text-2);
  font-size: 13px;
  line-height: 1.7;
}

.intro-list {
  margin: 8px 0 0;
  padding-left: 18px;
  color: var(--text-3);
  font-size: 12px;
  line-height: 1.8;
}

.loading-block {
  display: flex;
  justify-content: center;
  padding: 40px 0;
}

.empty-card {
  color: var(--text-3);
  text-align: center;
  padding: 40px 0;
}

.bot-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.bot-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.bot-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.bot-name {
  color: var(--text-1);
  font-size: 14px;
  font-weight: 600;
}

.bot-id {
  color: var(--text-3);
  font-size: 12px;
}

.updated-at {
  color: var(--text-3);
  font-size: 12px;
}

.rule-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.rule-row-levels {
  align-items: flex-start;
}

.rule-label {
  flex: none;
  min-width: 210px;
  color: var(--text-2);
  font-size: 13px;
}

.duration-input {
  width: 120px;
}

.rule-unit {
  color: var(--text-2);
  font-size: 13px;
}

.rule-tip {
  color: var(--text-3);
  font-size: 12px;
}

.levels-box {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  flex: 1;
}

.levels-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
}

.bot-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: 4px;
  border-top: 1px dashed var(--border);
}
</style>

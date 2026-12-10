<script setup>
import { computed, onMounted, ref } from 'vue'
import { IconSearch } from '@arco-design/web-vue/es/icon'
import EmptyBlock from '../components/EmptyBlock.vue'
import {
  fetchSubjectAnalyses,
  fetchSubjectCalls,
  fetchSubjectDetail,
  fetchSubjects
} from '../api/subjects'

const INTENT = {
  HIGH: { label: '高意向', color: 'red' },
  MEDIUM: { label: '中意向', color: 'orange' },
  LOW: { label: '低意向', color: 'arcoblue' },
  INVALID: { label: '无效', color: 'gray' }
}
const CALL_STATUS = {
  ANSWERED: { label: '已接通', color: 'green' },
  NO_ANSWER: { label: '未接听', color: 'orange' },
  REJECTED: { label: '拒接', color: 'red' },
  INVALID: { label: '无效', color: 'gray' },
  FAILED: { label: '失败', color: 'red' },
  UNKNOWN: { label: '未知', color: 'gray' }
}
const PHONE_TYPE = { MOBILE: '手机', LANDLINE: '固话' }
const PHONE_SOURCE = {
  VALID_CELL_PHONES: '有效手机号',
  MORE_PHONE: '更多电话',
  MANUAL: '人工补录',
  UNKNOWN: '来源不明',
  QICHACHA: '企查查'
}
const BLOCK_REASON = {
  EMPTY_NUMBER: '空号',
  REJECTED: '拒接',
  NOT_OWNER: '非本人',
  DO_NOT_DISTURB: '勿扰',
  BLACKLIST_SUBJECT: '主体黑名单',
  BLACKLIST_PHONE: '号码黑名单'
}

const keyword = ref('')
const items = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(10)
const listLoading = ref(false)
const listError = ref('')

const selectedKey = ref('')
const detail = ref(null)
const detailLoading = ref(false)
const detailError = ref('')
const activeTab = ref('profile')

const calls = ref([])
const callsTotal = ref(0)
const callsPage = ref(1)
const callsSize = ref(10)
const callsLoading = ref(false)
const callsError = ref('')
const callsLoaded = ref(false)

const analyses = ref([])
const analysesTotal = ref(0)
const analysesPage = ref(1)
const analysesSize = ref(10)
const analysesLoading = ref(false)
const analysesError = ref('')
const analysesLoaded = ref(false)
const latestOnly = ref(false)

const selectedItem = computed(
  () => items.value.find((item) => item.subject_key === selectedKey.value) || null
)

const subject = computed(() => detail.value?.subject || {})
const attributes = computed(() => detail.value?.profile_attributes || [])
const contacts = computed(() => detail.value?.contacts || [])
const stats = computed(() => detail.value?.call_statistics || {})

const version = computed(
  () => subject.value.version || selectedItem.value?.version || '-'
)
const isBlack = computed(
  () => Number(subject.value.is_blacklist || selectedItem.value?.is_blacklist || 0) === 1
)
const subjectBlockReason = computed(() => {
  const reason = subject.value.block_reason
  return reason ? BLOCK_REASON[reason] || reason : '-'
})

const contactColumns = [
  { title: '号码', dataIndex: 'phone', width: 120 },
  { title: '类型', slotName: 'phone_type', width: 70 },
  { title: '来源', slotName: 'phone_source', width: 100 },
  { title: '联系人', dataIndex: 'contact_name', width: 90, ellipsis: true },
  { title: '主号码', slotName: 'primary', width: 76 },
  { title: '黑名单', slotName: 'blacklist', width: 96 },
  { title: '外呼次数', dataIndex: 'call_times', width: 86, align: 'right' },
  { title: '最近通话', slotName: 'last_call_at', width: 146 }
]

const callColumns = [
  { title: '通话时间', slotName: 'call_time', width: 150 },
  { title: '状态', slotName: 'status', width: 90 },
  { title: '时长', slotName: 'duration', width: 70 },
  { title: '一知意向', dataIndex: 'supplier_level', width: 110, ellipsis: true },
  { title: '轮次', dataIndex: 'chat_round', width: 60 },
  { title: '客户末句', dataIndex: 'last_message', ellipsis: true, tooltip: true },
  { title: 'AI 分析', slotName: 'analysis', width: 90 }
]

function fmtTime(value) {
  if (!value) return '-'
  return String(value).replace('T', ' ').slice(0, 19)
}

function fmtCount(value) {
  const n = Number(value || 0)
  return Number.isFinite(n) ? String(Math.round(n)) : '0'
}

function fmtValue(value) {
  if (value === null || value === undefined || value === '') return '-'
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function intentLabel(level) {
  return INTENT[level]?.label || '未评定'
}

function intentColor(level) {
  return INTENT[level]?.color || 'gray'
}

function statusMeta(status) {
  return CALL_STATUS[status] || { label: status || '未知', color: 'gray' }
}

function formatPhoneSource(source) {
  if (!source) return '-'
  return PHONE_SOURCE[source] || source
}

function formatBlockReason(reason) {
  if (!reason) return '-'
  return BLOCK_REASON[reason] || reason
}

function primaryPhone(item) {
  const list = item?.contacts || []
  const primary = list.find((contact) => Number(contact.is_primary) === 1)
  return (primary || list[0] || {}).phone || ''
}

async function loadList() {
  listLoading.value = true
  listError.value = ''
  try {
    const data = await fetchSubjects({
      keyword: keyword.value.trim(),
      page: page.value,
      size: size.value
    })
    items.value = data.items || []
    total.value = Number(data.total || 0)
    page.value = Number(data.page || page.value)
    if (!items.value.some((item) => item.subject_key === selectedKey.value)) {
      if (items.value.length) {
        selectSubject(items.value[0].subject_key)
      } else {
        selectedKey.value = ''
        detail.value = null
      }
    }
  } catch (err) {
    listError.value = err.message || '客户档案列表获取失败'
    items.value = []
    total.value = 0
  } finally {
    listLoading.value = false
  }
}

function resetDetailState() {
  detail.value = null
  detailError.value = ''
  calls.value = []
  callsTotal.value = 0
  callsPage.value = 1
  callsLoaded.value = false
  callsError.value = ''
  analyses.value = []
  analysesTotal.value = 0
  analysesPage.value = 1
  analysesLoaded.value = false
  analysesError.value = ''
}

function selectSubject(key) {
  if (!key || key === selectedKey.value) return
  selectedKey.value = key
  resetDetailState()
  loadDetail()
  if (activeTab.value === 'calls') loadCalls()
  if (activeTab.value === 'analyses') loadAnalyses()
}

async function loadDetail() {
  if (!selectedKey.value) return
  detailLoading.value = true
  detailError.value = ''
  try {
    detail.value = await fetchSubjectDetail(selectedKey.value)
  } catch (err) {
    detail.value = null
    detailError.value = err.message || '客户档案详情获取失败'
  } finally {
    detailLoading.value = false
  }
}

async function loadCalls() {
  if (!selectedKey.value) return
  callsLoading.value = true
  callsError.value = ''
  try {
    const data = await fetchSubjectCalls(selectedKey.value, {
      page: callsPage.value,
      size: callsSize.value
    })
    calls.value = data.items || []
    callsTotal.value = Number(data.total || 0)
    callsPage.value = Number(data.page || callsPage.value)
    callsLoaded.value = true
  } catch (err) {
    callsError.value = err.message || '通话历史获取失败'
    calls.value = []
    callsTotal.value = 0
  } finally {
    callsLoading.value = false
  }
}

async function loadAnalyses() {
  if (!selectedKey.value) return
  analysesLoading.value = true
  analysesError.value = ''
  try {
    const data = await fetchSubjectAnalyses(selectedKey.value, {
      page: analysesPage.value,
      size: analysesSize.value,
      latestOnly: latestOnly.value ? 1 : 0
    })
    analyses.value = data.items || []
    analysesTotal.value = Number(data.total || 0)
    analysesPage.value = Number(data.page || analysesPage.value)
    analysesLoaded.value = true
  } catch (err) {
    analysesError.value = err.message || 'AI 分析记录获取失败'
    analyses.value = []
    analysesTotal.value = 0
  } finally {
    analysesLoading.value = false
  }
}

function onTabChange(key) {
  if (key === 'calls' && !callsLoaded.value) loadCalls()
  if (key === 'analyses' && !analysesLoaded.value) loadAnalyses()
}

function search() {
  page.value = 1
  loadList()
}

function resetSearch() {
  keyword.value = ''
  page.value = 1
  loadList()
}

function onPageChange(current) {
  page.value = current
  loadList()
}

function onCallsPageChange(current) {
  callsPage.value = current
  loadCalls()
}

function onAnalysesPageChange(current) {
  analysesPage.value = current
  loadAnalyses()
}

function onLatestChange() {
  analysesPage.value = 1
  loadAnalyses()
}

onMounted(loadList)
</script>

<template>
  <div class="customer-page">
    <section class="card list-panel">
      <div class="list-head">
        <h3>客户档案</h3>
        <span class="list-count">共 {{ total }} 个</span>
      </div>

      <div class="list-search-row">
        <a-input
          v-model="keyword"
          size="small"
          allow-clear
          placeholder="搜索客户名称 / 联系人 / 号码"
          class="list-search"
          @press-enter="search"
        >
          <template #prefix><IconSearch /></template>
        </a-input>
        <div class="list-search-actions">
          <a-button type="primary" size="small" @click="search">查询</a-button>
          <a-button size="small" @click="resetSearch">重置</a-button>
        </div>
      </div>

      <a-alert v-if="listError" type="error" closable class="list-alert" @close="listError = ''">
        {{ listError }}
      </a-alert>

      <a-spin :loading="listLoading" class="list-spin">
        <div v-if="items.length" class="subject-list">
          <div
            v-for="item in items"
            :key="item.subject_key"
            class="subject-item"
            :class="{ active: item.subject_key === selectedKey }"
            @click="selectSubject(item.subject_key)"
          >
            <div class="subject-top">
              <span class="subject-name" :title="item.subject_name">
                {{ item.subject_name || '-' }}
              </span>
              <a-tag v-if="Number(item.is_blacklist)" color="red" size="small">黑名单</a-tag>
            </div>
            <div class="subject-meta">
              <span>{{ primaryPhone(item) || '无号码' }}</span>
              <span class="dot">·</span>
              <span>外呼 {{ fmtCount(item.call_times) }} 次</span>
            </div>
            <div class="subject-tags">
              <a-tag :color="intentColor(item.last_intent_level)" size="small">
                {{ intentLabel(item.last_intent_level) }}
              </a-tag>
              <a-tag color="gray" size="small">{{ item.version || '-' }}</a-tag>
            </div>
          </div>
        </div>
        <div v-else class="list-empty">
          <EmptyBlock />
          <span>暂无客户档案</span>
        </div>
      </a-spin>

      <div class="list-footer">
        <a-pagination
          :total="total"
          :current="page"
          :page-size="size"
          size="small"
          simple
          @change="onPageChange"
        />
      </div>
    </section>

    <section class="card detail-panel">
      <div v-if="!selectedKey" class="detail-empty">
        <EmptyBlock />
        <span>请选择左侧客户查看档案</span>
      </div>

      <template v-else>
        <div class="detail-head">
          <div class="detail-title">
            <h3>{{ subject.subject_name || selectedItem?.subject_name || '-' }}</h3>
            <a-tag color="arcoblue" size="small">{{ version }}</a-tag>
            <a-tag v-if="isBlack" color="red" size="small">黑名单</a-tag>
          </div>
          <div v-if="detail" class="detail-sub">
            累计外呼 {{ fmtCount(stats.call_times) }} 次 · 历史最高
            {{ intentLabel(stats.best_intent_level) }} · 最近
            {{ intentLabel(stats.last_intent_level) }}
          </div>
        </div>

        <a-alert
          v-if="detailError"
          type="error"
          closable
          class="detail-alert"
          @close="detailError = ''"
        >
          {{ detailError }}
        </a-alert>

        <a-spin :loading="detailLoading" class="detail-spin">
          <a-tabs
            v-model:active-key="activeTab"
            class="detail-tabs"
            @change="onTabChange"
          >
            <a-tab-pane key="profile" title="档案信息">
              <div class="tab-body">
                <div class="section">
                  <h4>基本信息</h4>
                  <div class="info-grid">
                    <div class="info-item">
                      <span class="info-label">主体名称</span>
                      <span class="info-value">{{ subject.subject_name || '-' }}</span>
                    </div>
                    <div class="info-item">
                      <span class="info-label">档案版本</span>
                      <span class="info-value">{{ version }}</span>
                    </div>
                    <div class="info-item">
                      <span class="info-label">外部标识</span>
                      <span class="info-value">{{ subject.external_id || '-' }}</span>
                    </div>
                    <div class="info-item">
                      <span class="info-label">黑名单</span>
                      <span class="info-value">{{ isBlack ? '是' : '否' }}</span>
                    </div>
                    <div class="info-item">
                      <span class="info-label">黑名单原因</span>
                      <span class="info-value">{{ isBlack ? subjectBlockReason : '-' }}</span>
                    </div>
                    <div class="info-item">
                      <span class="info-label">创建时间</span>
                      <span class="info-value">{{ fmtTime(subject.created_at) }}</span>
                    </div>
                    <div class="info-item">
                      <span class="info-label">更新时间</span>
                      <span class="info-value">{{ fmtTime(subject.updated_at) }}</span>
                    </div>
                    <div class="info-item">
                      <span class="info-label">备注</span>
                      <span class="info-value">{{ subject.note || '-' }}</span>
                    </div>
                  </div>
                </div>

                <div class="section">
                  <h4>扩展档案</h4>
                  <div v-if="attributes.length" class="attr-grid">
                    <div v-for="attr in attributes" :key="attr.key" class="attr-item">
                      <div class="attr-name">{{ attr.name }}</div>
                      <div class="attr-value">{{ fmtValue(attr.value) }}</div>
                      <div v-if="attr.description" class="attr-desc">{{ attr.description }}</div>
                    </div>
                  </div>
                  <EmptyBlock v-else />
                </div>

                <div class="section">
                  <h4>联系方式</h4>
                  <a-table
                    v-if="contacts.length"
                    :columns="contactColumns"
                    :data="contacts"
                    :pagination="false"
                    row-key="phone"
                    size="small"
                    :scroll="{ x: 780 }"
                    class="inner-table"
                  >
                    <template #phone_type="{ record }">
                      {{ PHONE_TYPE[record.phone_type] || record.phone_type || '-' }}
                    </template>
                    <template #phone_source="{ record }">
                      {{ formatPhoneSource(record.phone_source) }}
                    </template>
                    <template #primary="{ record }">
                      <a-tag v-if="Number(record.is_primary)" color="green" size="small">
                        主号码
                      </a-tag>
                      <span v-else>-</span>
                    </template>
                    <template #blacklist="{ record }">
                      <a-tag v-if="Number(record.is_blacklist)" color="red" size="small">
                        {{ formatBlockReason(record.phone_block_reason || record.block_reason) }}
                      </a-tag>
                      <span v-else>-</span>
                    </template>
                    <template #last_call_at="{ record }">
                      {{ fmtTime(record.last_call_at) }}
                    </template>
                  </a-table>
                  <EmptyBlock v-else />
                </div>

                <div class="section">
                  <h4>通话统计</h4>
                  <div class="stat-grid">
                    <div class="stat-item">
                      <div class="stat-label">累计外呼</div>
                      <div class="stat-value">
                        {{ fmtCount(stats.call_times) }}<span>次</span>
                      </div>
                    </div>
                    <div class="stat-item">
                      <div class="stat-label">历史最高意向</div>
                      <div class="stat-value sm">
                        {{ intentLabel(stats.best_intent_level) }}
                      </div>
                    </div>
                    <div class="stat-item">
                      <div class="stat-label">最近意向</div>
                      <div class="stat-value sm">
                        {{ intentLabel(stats.last_intent_level) }}
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </a-tab-pane>

            <a-tab-pane key="calls" title="通话历史">
              <div class="tab-body">
                <a-alert
                  v-if="callsError"
                  type="error"
                  closable
                  class="list-alert"
                  @close="callsError = ''"
                >
                  {{ callsError }}
                </a-alert>
                <a-table
                  v-if="calls.length || callsLoading"
                  :columns="callColumns"
                  :data="calls"
                  :loading="callsLoading"
                  :pagination="false"
                  row-key="record_id"
                  size="small"
                  :scroll="{ x: 860 }"
                  class="inner-table"
                >
                  <template #call_time="{ record }">
                    {{ fmtTime(record.call_time) }}
                  </template>
                  <template #status="{ record }">
                    <a-tag :color="statusMeta(record.call_status).color" size="small">
                      {{ statusMeta(record.call_status).label }}
                    </a-tag>
                  </template>
                  <template #duration="{ record }">
                    {{ record.duration == null ? '-' : `${record.duration}s` }}
                  </template>
                  <template #analysis="{ record }">
                    <a-tag v-if="Number(record.has_analysis)" color="arcoblue" size="small">
                      已分析
                    </a-tag>
                    <span v-else class="muted">未分析</span>
                  </template>
                  <template #empty><EmptyBlock /></template>
                </a-table>
                <EmptyBlock v-else />
                <div v-if="callsTotal" class="tab-footer">
                  <a-pagination
                    :total="callsTotal"
                    :current="callsPage"
                    :page-size="callsSize"
                    size="small"
                    show-total
                    @change="onCallsPageChange"
                  />
                </div>
              </div>
            </a-tab-pane>

            <a-tab-pane key="analyses" title="AI 分析">
              <div class="tab-body">
                <div class="analysis-bar">
                  <span class="muted">仅看每条通话的最新版本</span>
                  <a-switch v-model="latestOnly" size="small" @change="onLatestChange" />
                </div>
                <a-alert
                  v-if="analysesError"
                  type="error"
                  closable
                  class="list-alert"
                  @close="analysesError = ''"
                >
                  {{ analysesError }}
                </a-alert>

                <a-spin :loading="analysesLoading">
                  <div v-if="analyses.length" class="analysis-list">
                    <div v-for="row in analyses" :key="row.id" class="analysis-item">
                      <div class="analysis-head">
                        <a-tag :color="intentColor(row.intent_level)" size="small">
                          {{ intentLabel(row.intent_level) }}
                        </a-tag>
                        <span class="analysis-meta">v{{ row.version }}</span>
                        <span class="analysis-meta">分析于 {{ fmtTime(row.analyzed_at) }}</span>
                        <span v-if="row.call_time" class="analysis-meta">
                          通话 {{ fmtTime(row.call_time) }}
                        </span>
                        <a-tag v-if="row.blocked" color="red" size="small">
                          建议阻断{{ row.block_reason ? `：${row.block_reason}` : '' }}
                        </a-tag>
                      </div>
                      <div class="analysis-grid">
                        <div><span>客户需求</span>{{ row.demand || '未提及' }}</div>
                        <div><span>客户异议</span>{{ row.objection || '未提及' }}</div>
                        <div><span>跟进建议</span>{{ row.suggestion || '未提及' }}</div>
                        <div><span>建议联系</span>{{ row.best_follow_at || '未提及' }}</div>
                      </div>
                      <div v-if="row.reason" class="analysis-line">
                        <span>判定理由</span>{{ row.reason }}
                      </div>
                      <div v-if="row.quote" class="analysis-quote">“{{ row.quote }}”</div>
                      <div v-if="row.next_action" class="analysis-line">
                        <span>下一步</span>{{ row.next_action }}
                      </div>
                    </div>
                  </div>
                  <EmptyBlock v-else />
                </a-spin>

                <div v-if="analysesTotal" class="tab-footer">
                  <a-pagination
                    :total="analysesTotal"
                    :current="analysesPage"
                    :page-size="analysesSize"
                    size="small"
                    show-total
                    @change="onAnalysesPageChange"
                  />
                </div>
              </div>
            </a-tab-pane>
          </a-tabs>
        </a-spin>
      </template>
    </section>
  </div>
</template>

<style scoped>
.customer-page {
  display: flex;
  gap: 16px;
  height: calc(100vh - var(--header-height) - 32px);
  min-height: 560px;
}

.list-panel {
  width: 380px;
  flex: 0 0 380px;
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 16px;
}

.detail-panel {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 16px 20px;
  overflow-y: auto;
}

.list-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 12px;
}

.list-head h3,
.detail-title h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--text-1);
}

.list-count {
  color: var(--text-3);
  font-size: 12px;
}

.list-search-row {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 12px;
}

.list-search {
  width: 100%;
}

.list-search-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.list-alert {
  margin-bottom: 10px;
}

.list-spin {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.list-spin :deep(.arco-spin-children) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.subject-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding-right: 4px;
}

.subject-item {
  padding: 10px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius);
  margin-bottom: 8px;
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}

.subject-item:hover {
  background: #f7f8fa;
}

.subject-item.active {
  background: var(--primary-light);
  border-color: #bedaff;
}

.subject-top {
  display: flex;
  align-items: center;
  gap: 8px;
}

.subject-name {
  flex: 1;
  min-width: 0;
  color: var(--text-1);
  font-size: 14px;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.subject-meta {
  margin-top: 6px;
  color: var(--text-3);
  font-size: 12px;
}

.subject-meta .dot {
  margin: 0 6px;
}

.subject-tags {
  display: flex;
  gap: 6px;
  margin-top: 8px;
}

.list-empty {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  color: var(--text-3);
  font-size: 12px;
}

.list-footer {
  flex: none;
  display: flex;
  justify-content: flex-end;
  padding-top: 12px;
}

.detail-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: var(--text-3);
  font-size: 13px;
}

.detail-head {
  flex: none;
  position: sticky;
  top: 0;
  z-index: 2;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border-light);
  margin-bottom: 8px;
  background: var(--bg-surface);
}

.detail-title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.detail-sub {
  margin-top: 6px;
  color: var(--text-3);
  font-size: 12px;
}

.detail-alert {
  margin-bottom: 8px;
}

.detail-spin {
  display: block;
}

.detail-tabs :deep(.arco-tabs-pane) {
  padding-right: 4px;
}

.tab-body {
  padding-top: 4px;
}

.section {
  margin-bottom: 22px;
}

.section h4 {
  margin: 0 0 12px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-1);
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px 24px;
}

.info-item {
  display: flex;
  gap: 12px;
  font-size: 13px;
  line-height: 1.6;
}

.info-label {
  flex: none;
  width: 76px;
  color: var(--text-3);
}

.info-value {
  flex: 1;
  min-width: 0;
  color: var(--text-1);
  word-break: break-all;
}

.attr-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 10px;
}

.attr-item {
  padding: 10px 12px;
  border-radius: var(--radius);
  background: #fafbfc;
}

.attr-name {
  color: var(--text-3);
  font-size: 12px;
}

.attr-value {
  margin-top: 4px;
  color: var(--text-1);
  font-size: 13px;
  word-break: break-all;
}

.attr-desc {
  margin-top: 4px;
  color: var(--text-4);
  font-size: 12px;
}

.inner-table :deep(.arco-table-th) {
  background: #f7f8fa;
  color: var(--text-2);
  font-size: 12px;
  font-weight: 500;
}

.inner-table :deep(.arco-table-td) {
  font-size: 12px;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 12px;
}

.stat-item {
  padding: 14px 16px;
  border-radius: var(--radius);
  background: #fafbfc;
}

.stat-label {
  color: var(--text-3);
  font-size: 12px;
}

.stat-value {
  margin-top: 8px;
  color: var(--text-1);
  font-size: 24px;
  font-weight: 600;
  line-height: 1;
}

.stat-value.sm {
  font-size: 16px;
}

.stat-value span {
  margin-left: 4px;
  font-size: 12px;
  font-weight: 400;
  color: var(--text-2);
}

.tab-footer {
  display: flex;
  justify-content: flex-end;
  padding-top: 12px;
}

.analysis-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}

.analysis-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.analysis-item {
  padding: 14px 16px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius);
}

.analysis-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 10px;
}

.analysis-meta {
  color: var(--text-3);
  font-size: 12px;
}

.analysis-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 8px 20px;
  font-size: 13px;
  color: var(--text-1);
  line-height: 1.6;
}

.analysis-grid span,
.analysis-line span {
  display: inline-block;
  min-width: 64px;
  margin-right: 8px;
  color: var(--text-3);
  font-size: 12px;
}

.analysis-line {
  margin-top: 8px;
  color: var(--text-1);
  font-size: 13px;
  line-height: 1.6;
}

.analysis-quote {
  margin-top: 8px;
  padding: 8px 12px;
  border-left: 2px solid var(--primary);
  background: #f7f8fa;
  color: var(--text-2);
  font-size: 12px;
  line-height: 1.6;
}

.muted {
  color: var(--text-3);
  font-size: 12px;
}

@media (max-width: 1200px) {
  .list-panel {
    width: 330px;
    flex-basis: 330px;
  }
}

@media (max-width: 900px) {
  .customer-page {
    height: auto;
    flex-direction: column;
  }

  .list-panel {
    width: 100%;
    flex-basis: auto;
    max-height: 420px;
  }

  .detail-panel {
    min-height: 520px;
  }

  .info-grid,
  .attr-grid,
  .analysis-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .stat-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { IconSearch } from '@arco-design/web-vue/es/icon'
import EmptyBlock from '../components/EmptyBlock.vue'
import {
  fetchAiReport,
  fetchCallDetail,
  fetchCallHistory
} from '../api/callHistory'

const CALL_STATUS = {
  ANSWERED: { label: '已接通', color: 'green' },
  NO_ANSWER: { label: '未接听', color: 'orange' },
  REJECTED: { label: '拒接', color: 'red' },
  INVALID: { label: '无效', color: 'gray' },
  FAILED: { label: '失败', color: 'red' },
  UNKNOWN: { label: '未知', color: 'gray' }
}
const STATUS_OPTIONS = [
  { value: '', label: '全部状态' },
  { value: 'ANSWERED', label: '已接通' },
  { value: 'NO_ANSWER', label: '未接听' },
  { value: 'REJECTED', label: '拒接' },
  { value: 'INVALID', label: '无效' },
  { value: 'FAILED', label: '失败' },
  { value: 'UNKNOWN', label: '未知' }
]
const INTENT = {
  HIGH: { label: '高意向', color: 'red' },
  MEDIUM: { label: '中意向', color: 'orange' },
  LOW: { label: '低意向', color: 'arcoblue' },
  INVALID: { label: '无效', color: 'gray' }
}
const LINK_STATUS = {
  LINKED: '已关联主体',
  PENDING: '待关联',
  UNLINKED: '未关联'
}
const HANGUP = {
  REMOTE_HANGUP: '客户挂断',
  INITIAL_HANGUP: '首句挂断',
  CS_HANGUP: '坐席挂断',
  OTHER_HANGUP: '其他'
}

const filters = reactive({
  recordId: '',
  phone: '',
  customerName: '',
  localJobNo: '',
  callStatus: '',
  supplierLevel: '',
  timeRange: [],
  minDuration: null,
  maxDuration: null
})

const rows = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(20)
const loading = ref(false)
const error = ref('')

const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref(null)

const aiVisible = ref(false)
const aiLoading = ref(false)
const aiRecordId = ref('')
const aiVersion = ref(null)
const aiData = ref(null)

const columns = [
  { title: '通话记录ID', dataIndex: 'record_id', width: 150 },
  { title: '客户名称', dataIndex: 'customer_name', width: 100, ellipsis: true },
  { title: '客户号码', dataIndex: 'customer_phone', width: 130 },
  { title: '任务编号', dataIndex: 'local_job_no', width: 120 },
  { title: '通话状态', slotName: 'status', width: 96 },
  { title: '时长', slotName: 'duration', width: 76, align: 'right' },
  { title: '轮次', dataIndex: 'chat_round', width: 64, align: 'right' },
  { title: '通话时间', slotName: 'call_time', width: 160 },
  { title: '初筛意向', slotName: 'supplier_level', width: 120, ellipsis: true },
  { title: '通话详情', slotName: 'detail', width: 90 },
  { title: 'AI 分析报告', slotName: 'ai', width: 180 }
]

const aiVersions = computed(() => aiData.value?.versions || [])
const aiCurrent = computed(() => aiData.value?.current || null)
const aiVersionOptions = computed(() =>
  aiVersions.value.map((item) => ({
    value: item.version,
    label: `v${item.version}`
  }))
)
const aiNeeds = computed(() => asList(aiCurrent.value?.customer_needs))
const aiConcerns = computed(() => asList(aiCurrent.value?.concerns))
const aiObjections = computed(() => asList(aiCurrent.value?.objections))
const aiEvidence = computed(() => asList(aiCurrent.value?.intent_evidence))
const aiValuePoints = computed(() => asList(aiCurrent.value?.value_points))
const aiHandling = computed(() => asList(aiCurrent.value?.objection_handling))

function asList(value) {
  if (Array.isArray(value)) return value.filter((item) => item !== null && item !== '')
  if (typeof value === 'string' && value.trim()) {
    try {
      const parsed = JSON.parse(value)
      return Array.isArray(parsed) ? parsed : []
    } catch {
      return []
    }
  }
  return []
}

function fmtTime(value) {
  if (!value) return '-'
  return String(value).replace('T', ' ').slice(0, 19)
}

function statusMeta(status) {
  return CALL_STATUS[status] || { label: status || '未知', color: 'gray' }
}

function intentLabel(level) {
  return INTENT[level]?.label || '未评定'
}

function intentColor(level) {
  return INTENT[level]?.color || 'gray'
}

function consistencyMeta(value) {
  if (value === 1) return { label: '与一知一致', color: 'green' }
  if (value === 0) return { label: '与一知不一致', color: 'orange' }
  return { label: '无法比较', color: 'gray' }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await fetchCallHistory({
      recordId: filters.recordId.trim(),
      phone: filters.phone.trim(),
      customerName: filters.customerName.trim(),
      localJobNo: filters.localJobNo.trim(),
      callStatus: filters.callStatus,
      supplierLevel: filters.supplierLevel.trim(),
      startTime: filters.timeRange?.[0] || '',
      endTime: filters.timeRange?.[1] || '',
      minDuration: filters.minDuration,
      maxDuration: filters.maxDuration,
      page: page.value,
      size: size.value
    })
    rows.value = data.items || []
    total.value = Number(data.total || 0)
    page.value = Number(data.page || page.value)
  } catch (err) {
    error.value = err.message || '通话记录获取失败'
    rows.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  load()
}

function reset() {
  filters.recordId = ''
  filters.phone = ''
  filters.customerName = ''
  filters.localJobNo = ''
  filters.callStatus = ''
  filters.supplierLevel = ''
  filters.timeRange = []
  filters.minDuration = null
  filters.maxDuration = null
  search()
}

function onPageChange(current) {
  page.value = current
  load()
}

async function openDetail(record) {
  detailVisible.value = true
  detail.value = null
  detailLoading.value = true
  try {
    detail.value = await fetchCallDetail(record.record_id)
  } catch (err) {
    detail.value = null
    error.value = err.message || '通话详情获取失败'
  } finally {
    detailLoading.value = false
  }
}

async function loadAiReport(version = '') {
  aiLoading.value = true
  try {
    const data = await fetchAiReport(aiRecordId.value, version)
    aiData.value = data
    if (data.current) aiVersion.value = data.current.version
  } catch (err) {
    aiData.value = null
    error.value = err.message || 'AI 分析报告获取失败'
  } finally {
    aiLoading.value = false
  }
}

function openAi(record) {
  aiVisible.value = true
  aiRecordId.value = record.record_id
  aiVersion.value = null
  aiData.value = null
  loadAiReport()
}

function onAiVersionChange(value) {
  loadAiReport(value)
}

onMounted(load)
</script>

<template>
  <div class="history-page">
    <div class="card">
      <div class="card-head">
        <h3>联系历史</h3>
        <span class="muted">数据来源：本地通话记录</span>
      </div>

      <div class="filter-grid">
        <div class="filter-item">
          <span class="filter-label">通话记录ID</span>
          <a-input v-model="filters.recordId" size="small" allow-clear placeholder="精确匹配" />
        </div>
        <div class="filter-item">
          <span class="filter-label">客户号码</span>
          <a-input v-model="filters.phone" size="small" allow-clear placeholder="精确匹配" />
        </div>
        <div class="filter-item">
          <span class="filter-label">客户名称</span>
          <a-input v-model="filters.customerName" size="small" allow-clear placeholder="模糊匹配" />
        </div>
        <div class="filter-item">
          <span class="filter-label">任务编号</span>
          <a-input v-model="filters.localJobNo" size="small" allow-clear placeholder="精确匹配" />
        </div>
        <div class="filter-item">
          <span class="filter-label">通话状态</span>
          <a-select v-model="filters.callStatus" :options="STATUS_OPTIONS" size="small" />
        </div>
        <div class="filter-item">
          <span class="filter-label">初筛意向</span>
          <a-input v-model="filters.supplierLevel" size="small" allow-clear placeholder="模糊匹配" />
        </div>
        <div class="filter-item">
          <span class="filter-label">通话时间</span>
          <a-range-picker
            v-model="filters.timeRange"
            value-format="YYYY-MM-DD"
            format="YYYY-MM-DD"
            size="small"
            class="filter-range"
          />
        </div>
        <div class="filter-item">
          <span class="filter-label">通话时长</span>
          <a-input-number
            v-model="filters.minDuration"
            :min="0"
            size="small"
            placeholder="最小"
            class="duration-input"
          />
          <span class="range-split">-</span>
          <a-input-number
            v-model="filters.maxDuration"
            :min="0"
            size="small"
            placeholder="最大"
            class="duration-input"
          />
        </div>
        <div class="filter-actions">
          <a-button size="small" @click="reset">重置</a-button>
          <a-button type="primary" size="small" @click="search">
            <template #icon><IconSearch /></template>
            查询
          </a-button>
        </div>
      </div>

      <a-alert v-if="error" type="error" closable class="hint" @close="error = ''">
        {{ error }}
      </a-alert>

      <a-table
        :columns="columns"
        :data="rows"
        :loading="loading"
        :pagination="false"
        row-key="record_id"
        size="small"
        :scroll="{ x: 1360 }"
        class="history-table"
      >
        <template #status="{ record }">
          <a-tag :color="statusMeta(record.call_status).color" size="small">
            {{ statusMeta(record.call_status).label }}
          </a-tag>
        </template>
        <template #duration="{ record }">
          {{ record.duration == null ? '-' : `${record.duration}s` }}
        </template>
        <template #call_time="{ record }">
          {{ fmtTime(record.call_time) }}
        </template>
        <template #supplier_level="{ record }">
          <span>{{ record.supplier_level || '-' }}</span>
        </template>
        <template #detail="{ record }">
          <a-button type="text" size="small" @click="openDetail(record)">通话详情</a-button>
        </template>
        <template #ai="{ record }">
          <a-tag :color="Number(record.has_analysis) ? 'green' : 'gray'" size="small">
            {{ Number(record.has_analysis) ? '已分析' : '未分析' }}
          </a-tag>
          <a-button type="text" size="small" @click="openAi(record)">AI 分析报告</a-button>
        </template>
        <template #empty><EmptyBlock /></template>
      </a-table>

      <div class="table-footer">
        <a-pagination
          :total="total"
          :current="page"
          :page-size="size"
          size="small"
          show-total
          @change="onPageChange"
        />
      </div>
    </div>

    <a-drawer v-model:visible="detailVisible" title="通话详情" :width="720" :footer="false">
      <a-spin :loading="detailLoading" class="drawer-spin">
        <template v-if="detail">
          <div class="detail-head">
            <div class="detail-title">
              <b>{{ detail.record_id }}</b>
              <a-tag :color="statusMeta(detail.call_status).color" size="small">
                {{ statusMeta(detail.call_status).label }}
              </a-tag>
            </div>
            <div class="muted">{{ fmtTime(detail.call_time) }}</div>
          </div>

          <div class="info-grid">
            <div class="info-item"><span>客户名称</span>{{ detail.customer_name || '-' }}</div>
            <div class="info-item"><span>客户号码</span>{{ detail.customer_phone || '-' }}</div>
            <div class="info-item"><span>任务编号</span>{{ detail.local_job_no || '-' }}</div>
            <div class="info-item">
              <span>一知意向</span>{{ detail.supplier_level || '-' }}
            </div>
            <div class="info-item">
              <span>意向标签</span>
              {{ detail.intent_level_tag_id || '-' }} / {{ detail.intent_level_code ?? '-' }}
            </div>
            <div class="info-item">
              <span>挂断方</span>{{ HANGUP[detail.hangup_by] || detail.hangup_by || '-' }}
            </div>
            <div class="info-item"><span>通话轮次</span>{{ detail.chat_round ?? '-' }}</div>
            <div class="info-item">
              <span>振铃时长</span>{{ detail.ring_duration == null ? '-' : `${detail.ring_duration}s` }}
            </div>
            <div class="info-item">
              <span>主体关联</span>{{ LINK_STATUS[detail.subject_link_status] || detail.subject_link_status || '-' }}
            </div>
            <div class="info-item">
              <span>录音</span>
              <a v-if="detail.record_url" :href="detail.record_url" target="_blank">打开录音</a>
              <template v-else>-</template>
            </div>
            <div class="info-item">
              <span>判定依据</span>{{ detail.analysis_basis || '-' }}
            </div>
            <div class="info-item">
              <span>客户关注点</span>{{ detail.customer_concern || '-' }}
            </div>
          </div>

          <div class="section">
            <h4>ASR 转写</h4>
            <pre v-if="detail.asr_transcript" class="transcript">{{ detail.asr_transcript }}</pre>
            <EmptyBlock v-else />
          </div>
        </template>
        <EmptyBlock v-else-if="!detailLoading" />
      </a-spin>
    </a-drawer>

    <a-drawer v-model:visible="aiVisible" title="AI 分析报告" :width="680" :footer="false">
      <a-spin :loading="aiLoading" class="drawer-spin">
        <div class="ai-head">
          <b>{{ aiRecordId }}</b>
          <a-select
            v-if="aiVersionOptions.length > 1"
            v-model="aiVersion"
            :options="aiVersionOptions"
            size="small"
            class="version-select"
            @change="onAiVersionChange"
          />
          <span v-if="aiCurrent" class="muted">分析于 {{ fmtTime(aiCurrent.analyzed_at) }}</span>
        </div>

        <template v-if="aiCurrent">
          <div class="ai-tags">
            <a-tag :color="intentColor(aiCurrent.intent_level)" size="small">
              {{ intentLabel(aiCurrent.intent_level) }}
            </a-tag>
            <a-tag :color="consistencyMeta(aiCurrent.level_consistent).color" size="small">
              {{ consistencyMeta(aiCurrent.level_consistent).label }}
            </a-tag>
            <a-tag v-if="Number(aiCurrent.blocked)" color="red" size="small">
              建议阻断{{ aiCurrent.block_reason ? `：${aiCurrent.block_reason}` : '' }}
            </a-tag>
          </div>

          <div class="section">
            <h4>判定理由</h4>
            <p>{{ aiCurrent.reason || '未提及' }}</p>
            <blockquote v-if="aiCurrent.quote" class="quote">“{{ aiCurrent.quote }}”</blockquote>
          </div>

          <div class="info-grid">
            <div class="info-item"><span>客户需求</span>{{ aiCurrent.demand || '未提及' }}</div>
            <div class="info-item"><span>预算</span>{{ aiCurrent.budget || '未提及' }}</div>
            <div class="info-item"><span>客户异议</span>{{ aiCurrent.objection || '未提及' }}</div>
            <div class="info-item"><span>建议联系</span>{{ aiCurrent.best_follow_at || '未提及' }}</div>
          </div>

          <div v-if="aiNeeds.length" class="section">
            <h4>需求标签</h4>
            <div class="tag-list">
              <a-tag v-for="item in aiNeeds" :key="item" size="small">{{ item }}</a-tag>
            </div>
          </div>
          <div v-if="aiConcerns.length" class="section">
            <h4>关注点</h4>
            <div class="tag-list">
              <a-tag v-for="item in aiConcerns" :key="item" color="orange" size="small">
                {{ item }}
              </a-tag>
            </div>
          </div>
          <div v-if="aiObjections.length" class="section">
            <h4>异议</h4>
            <div class="tag-list">
              <a-tag v-for="item in aiObjections" :key="item" color="red" size="small">
                {{ item }}
              </a-tag>
            </div>
          </div>
          <div v-if="aiEvidence.length" class="section">
            <h4>意向依据</h4>
            <ul class="plain-list">
              <li v-for="item in aiEvidence" :key="item">{{ item }}</li>
            </ul>
          </div>

          <div class="section">
            <h4>跟进建议</h4>
            <p>{{ aiCurrent.suggestion || '未提及' }}</p>
          </div>

          <div class="section">
            <h4>销售话术</h4>
            <div class="talk-block">
              <div class="talk-label">开场</div>
              <p>{{ aiCurrent.opening || '未提及' }}</p>
            </div>
            <div v-if="aiValuePoints.length" class="talk-block">
              <div class="talk-label">价值点</div>
              <ul class="plain-list">
                <li v-for="item in aiValuePoints" :key="item">{{ item }}</li>
              </ul>
            </div>
            <div v-if="aiHandling.length" class="talk-block">
              <div class="talk-label">异议处理</div>
              <ul class="plain-list">
                <li v-for="item in aiHandling" :key="item">{{ item }}</li>
              </ul>
            </div>
            <div class="talk-block">
              <div class="talk-label">下一步</div>
              <p>{{ aiCurrent.next_action || '未提及' }}</p>
            </div>
          </div>

          <div class="ai-foot muted">
            模型：{{ aiCurrent.model || '-' }} · 版本 v{{ aiCurrent.version }}
          </div>
        </template>
        <div v-else-if="!aiLoading" class="ai-empty">
          <EmptyBlock />
          <span>该通话暂无 AI 分析结果</span>
        </div>
      </a-spin>
    </a-drawer>
  </div>
</template>

<style scoped>
.history-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.filter-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px 16px;
  padding-bottom: 14px;
  margin-bottom: 12px;
  border-bottom: 1px solid var(--border-light);
}

.filter-item {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.filter-label {
  flex: none;
  color: var(--text-2);
  font-size: 12px;
  white-space: nowrap;
}

.filter-item :deep(.arco-input-wrapper),
.filter-item :deep(.arco-select) {
  flex: 1;
  min-width: 0;
}

.filter-range {
  flex: 1;
  min-width: 0;
}

.duration-input {
  flex: 1;
  min-width: 0;
}

.range-split {
  color: var(--text-4);
  font-size: 12px;
}

.filter-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}

.hint {
  margin-bottom: 12px;
}

.history-table :deep(.arco-table-th) {
  background: #f7f8fa;
  color: var(--text-2);
  font-size: 12px;
  font-weight: 500;
}

.history-table :deep(.arco-table-td) {
  font-size: 12px;
}

.table-footer {
  display: flex;
  justify-content: flex-end;
  padding-top: 12px;
}

.drawer-spin {
  display: block;
  min-height: 120px;
}

.detail-head,
.ai-head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding-bottom: 12px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--border-light);
}

.detail-title {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--text-1);
  font-size: 14px;
}

.version-select {
  width: 90px;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px 24px;
  margin-bottom: 16px;
}

.info-item {
  display: flex;
  gap: 10px;
  color: var(--text-1);
  font-size: 13px;
  line-height: 1.6;
  word-break: break-all;
}

.info-item span {
  flex: none;
  width: 72px;
  color: var(--text-3);
  font-size: 12px;
}

.section {
  margin-bottom: 18px;
}

.section h4 {
  margin: 0 0 8px;
  color: var(--text-1);
  font-size: 13px;
  font-weight: 600;
}

.section p {
  margin: 0;
  color: var(--text-1);
  font-size: 13px;
  line-height: 1.7;
}

.transcript {
  max-height: 420px;
  overflow-y: auto;
  margin: 0;
  padding: 12px 14px;
  border-radius: var(--radius);
  background: #fafbfc;
  color: var(--text-2);
  font-family: inherit;
  font-size: 12px;
  line-height: 1.8;
  white-space: pre-wrap;
  word-break: break-word;
}

.ai-tags {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 16px;
}

.quote {
  margin: 10px 0 0;
  padding: 8px 12px;
  border-left: 2px solid var(--primary);
  background: #f7f8fa;
  color: var(--text-2);
  font-size: 12px;
  line-height: 1.6;
}

.tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.plain-list {
  margin: 0;
  padding-left: 18px;
  color: var(--text-1);
  font-size: 13px;
  line-height: 1.8;
}

.talk-block {
  padding: 10px 12px;
  margin-bottom: 10px;
  border-radius: var(--radius);
  background: #fafbfc;
}

.talk-label {
  margin-bottom: 4px;
  color: var(--text-3);
  font-size: 12px;
}

.talk-block p {
  margin: 0;
  color: var(--text-1);
  font-size: 13px;
  line-height: 1.7;
}

.ai-foot {
  padding-top: 10px;
  border-top: 1px solid var(--border-light);
}

.ai-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 40px 0;
  color: var(--text-3);
  font-size: 13px;
}

@media (max-width: 1280px) {
  .filter-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 900px) {
  .filter-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .filter-actions {
    justify-content: flex-start;
  }
}
</style>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { IconSettings } from '@arco-design/web-vue/es/icon'
import CallStatsCharts from '../components/CallStatsCharts.vue'
import { fetchCallStatsOptions, fetchCallStatsSummary } from '../api/callStats'

const pad = (n) => String(n).padStart(2, '0')
const fmtDate = (value) => `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`
const addDays = (value, days) => {
  const next = new Date(value)
  next.setDate(next.getDate() + days)
  return next
}

const today = new Date()
const activeTab = ref('summary')
const view = ref('date')
const dimension = ref('customer')
const quickDays = ref(7)
const dateRange = ref([fmtDate(addDays(today, -6)), fmtDate(today)])
const taskId = ref('')
const planId = ref('')

const tasks = ref([])
const plans = ref([])
const rows = ref([])
const total = ref(null)
const totalCount = ref(0)
const page = ref(1)
const size = ref(20)
const loading = ref(false)
const error = ref('')

const unit = computed(() => (dimension.value === 'customer' ? '位' : '通'))

const taskOptions = computed(() => [
  { value: '', label: '全部任务' },
  ...tasks.value.map((item) => ({ value: item.id, label: item.name }))
])

const planOptions = computed(() => [
  { value: '', label: '全部计划' },
  ...plans.value.map((item) => ({ value: item.id, label: item.name }))
])

const BASE_METRICS = [
  { key: 'outbound_total', label: '外呼总量', kind: 'count' },
  { key: 'answered_total', label: '接听总量', kind: 'count' },
  { key: 'answer_rate', label: '总接听率', kind: 'rate' },
  { key: 'filtered_total', label: '过滤总量(去重已呼)', kind: 'count' },
  { key: 'filter_rate', label: '过滤比例', kind: 'rate' },
  { key: 'total_duration', label: '总通话时长', kind: 'duration' },
  { key: 'avg_duration', label: '平均通话时长', kind: 'duration' },
  { key: 'hangup_total', label: '挂机总量', kind: 'count' },
  { key: 'hangup_rate', label: '总挂机率', kind: 'rate' },
  { key: 'valid_number_total', label: '有效号码量', kind: 'count' },
  { key: 'valid_number_rate', label: '有效号码占比', kind: 'rate' }
]

const INTENT_METRICS = [
  { key: 'ab_total', label: 'A/B类总量', kind: 'count' },
  { key: 'ab_rate', label: 'A/B类占比', kind: 'rate' },
  { key: 'd_total', label: 'D类总量', kind: 'count' },
  { key: 'd_rate', label: 'D类占比', kind: 'rate' }
]

const SMS_METRICS = [
  { key: 'sms_sent_total', label: '短信发送成功总量', kind: 'count' },
  { key: 'sms_sent_rate', label: '短信发送成功率', kind: 'rate' },
  { key: 'sms_received_total', label: '短信接收成功总量', kind: 'count' },
  { key: 'sms_received_rate', label: '短信接收成功率', kind: 'rate' }
]

// 与一知页面一致：按任务带 A/B、D 类与短信；按话术只带 A/B、D 类，且不含过滤比例
const metrics = computed(() => {
  if (view.value === 'task') return [...BASE_METRICS, ...INTENT_METRICS, ...SMS_METRICS]
  if (view.value === 'script') {
    return [...BASE_METRICS.filter((item) => item.key !== 'filter_rate'), ...INTENT_METRICS]
  }
  return [...BASE_METRICS, ...SMS_METRICS]
})

function metricTitle(item) {
  if (item.key === 'valid_number_total') return `${item.label}（通）`
  if (item.kind === 'count') return `${item.label}（${unit.value}）`
  if (item.kind === 'rate') return `${item.label}（%）`
  return `${item.label}（s）`
}

const columns = computed(() => {
  const head = []
  if (view.value === 'date') {
    head.push({ title: '日期', dataIndex: 'label', width: 120, fixed: 'left' })
  } else if (view.value === 'task') {
    head.push(
      { title: '任务名', dataIndex: 'task_name', width: 180, fixed: 'left', ellipsis: true },
      { title: '任务ID', dataIndex: 'task_id', width: 110, fixed: 'left' },
      { title: '话术名', dataIndex: 'dialog_flow_name', width: 180, fixed: 'left', ellipsis: true }
    )
  } else {
    head.push({ title: '话术名', dataIndex: 'label', width: 220, fixed: 'left', ellipsis: true })
  }

  const body = metrics.value.map((item) => ({
    title: metricTitle(item),
    dataIndex: item.key,
    width: item.kind === 'duration' ? 130 : item.kind === 'rate' ? 115 : 125,
    align: 'right'
  }))
  return [...head, ...body]
})

const scrollX = computed(() => columns.value.reduce((sum, item) => sum + (item.width || 120), 0))

const summaryRows = computed(() => {
  if (!total.value) return []
  const row = { ...total.value }
  if (view.value === 'task') {
    row.task_name = '总计'
  } else {
    row.label = '总计'
  }
  return [row]
})

function summaryProvider() {
  return summaryRows.value
}

const pagination = computed(() => ({
  current: page.value,
  pageSize: size.value,
  total: totalCount.value,
  showTotal: true,
  showPageSize: true,
  pageSizeOptions: [20, 50, 100]
}))

async function loadOptions() {
  try {
    const data = await fetchCallStatsOptions()
    tasks.value = data.tasks || []
    plans.value = data.plans || []
  } catch {
    tasks.value = []
    plans.value = []
  }
}

async function load() {
  if (!Array.isArray(dateRange.value) || dateRange.value.length !== 2) return
  loading.value = true
  error.value = ''
  try {
    const data = await fetchCallStatsSummary({
      view: view.value,
      dimension: dimension.value,
      startDate: dateRange.value[0],
      endDate: dateRange.value[1],
      taskId: taskId.value,
      planId: planId.value,
      page: page.value,
      size: size.value
    })
    rows.value = data.rows || []
    total.value = data.total || null
    totalCount.value = Number(data.total_count || 0)
    page.value = Number(data.page || page.value)
  } catch (err) {
    error.value = err.message || '通话统计数据获取失败'
    rows.value = []
    total.value = null
    totalCount.value = 0
  } finally {
    loading.value = false
  }
}

function reload() {
  page.value = 1
  load()
}

function onViewChange(value) {
  view.value = value
  reload()
}

function onDimensionChange(value) {
  dimension.value = value
  load()
}

function setQuick(days) {
  quickDays.value = days
  dateRange.value = [fmtDate(addDays(new Date(), -(days - 1))), fmtDate(new Date())]
  reload()
}

function onDateChange() {
  quickDays.value = 0
  reload()
}

function onFilterChange() {
  reload()
}

function onPageChange(current) {
  page.value = current
  load()
}

function onPageSizeChange(currentSize) {
  size.value = currentSize
  page.value = 1
  load()
}

function reset() {
  view.value = 'date'
  dimension.value = 'customer'
  taskId.value = ''
  planId.value = ''
  quickDays.value = 7
  dateRange.value = [fmtDate(addDays(new Date(), -6)), fmtDate(new Date())]
  reload()
}

function csvCell(value) {
  const text = value === null || value === undefined ? '' : String(value)
  return `"${text.replace(/"/g, '""')}"`
}

function exportCsv() {
  if (!rows.value.length) return
  const cols = columns.value.map((item) => ({
    title: item.title,
    key: item.dataIndex
  }))
  const lines = [cols.map((item) => csvCell(item.title)).join(',')]
  rows.value.forEach((row) => {
    lines.push(cols.map((item) => csvCell(row[item.key])).join(','))
  })
  if (total.value) {
    lines.push(
      cols
        .map((item) => {
          const value = total.value[item.key]
          if (value !== undefined && value !== null && value !== '') return csvCell(value)
          return csvCell(item.key === 'label' || item.key === 'task_name' ? '总计' : '')
        })
        .join(',')
    )
  }
  const blob = new Blob([`\uFEFF${lines.join('\n')}`], {
    type: 'text/csv;charset=utf-8;'
  })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `通话统计_${dateRange.value[0]}_${dateRange.value[1]}.csv`
  link.click()
  URL.revokeObjectURL(url)
}

onMounted(() => {
  loadOptions()
  load()
})
</script>

<template>
  <div class="stats-page">
    <div class="card">
      <a-tabs v-model:active-key="activeTab" class="stats-tabs">
        <a-tab-pane key="summary" title="通话情况汇总">
          <div class="view-bar">
            <a-radio-group
              :model-value="view"
              type="button"
              size="small"
              @change="onViewChange"
            >
              <a-radio value="date">按日期查看</a-radio>
              <a-radio value="task">按任务查看</a-radio>
              <a-radio value="script">按话术查看</a-radio>
            </a-radio-group>

            <a-radio-group
              :model-value="dimension"
              type="button"
              size="small"
              @change="onDimensionChange"
            >
              <a-radio value="customer">客户维度</a-radio>
              <a-radio value="call">通话维度</a-radio>
            </a-radio-group>
          </div>

          <div class="filter-bar">
            <div class="filter-item">
              <span class="filter-label">任务名</span>
              <a-select
                v-model="taskId"
                :options="taskOptions"
                size="small"
                allow-search
                class="filter-select"
                @change="onFilterChange"
              />
            </div>

            <a-radio-group
              :model-value="quickDays"
              type="button"
              size="small"
              @change="setQuick"
            >
              <a-radio :value="7">近7天</a-radio>
              <a-radio :value="15">近15天</a-radio>
              <a-radio :value="30">近30天</a-radio>
            </a-radio-group>

            <div class="filter-item">
              <span class="filter-label">外呼日期</span>
              <a-range-picker
                v-model="dateRange"
                value-format="YYYY-MM-DD"
                format="YYYY-MM-DD"
                size="small"
                class="date-range"
                @change="onDateChange"
              />
            </div>

            <div class="filter-item">
              <span class="filter-label">外呼计划</span>
              <a-select
                v-model="planId"
                :options="planOptions"
                size="small"
                allow-search
                placeholder="请输入计划名称"
                class="filter-select plan-select"
                @change="onFilterChange"
              />
            </div>

            <div class="filter-actions">
              <a-button size="small" @click="reset">重置</a-button>
              <a-button type="primary" size="small" @click="load">查询</a-button>
              <a-button type="primary" size="small" @click="exportCsv">导出</a-button>
              <a-tooltip content="列设置（后续实现）">
                <a-button size="small" class="gear-button">
                  <template #icon><IconSettings /></template>
                </a-button>
              </a-tooltip>
            </div>
          </div>

          <a-alert v-if="error" type="error" closable class="page-alert" @close="error = ''">
            {{ error }}
          </a-alert>

          <a-table
            :columns="columns"
            :data="rows"
            :loading="loading"
            :pagination="view === 'date' ? false : pagination"
            :summary="summaryProvider"
            :scroll="{ x: scrollX, y: 520 }"
            :stripe="true"
            row-key="key"
            class="stats-table"
            @page-change="onPageChange"
            @page-size-change="onPageSizeChange"
          />
        </a-tab-pane>

        <a-tab-pane key="data" title="通话数据统计">
          <div class="view-bar">
            <a-radio-group
              :model-value="dimension"
              type="button"
              size="small"
              @change="onDimensionChange"
            >
              <a-radio value="customer">客户维度</a-radio>
              <a-radio value="call">通话维度</a-radio>
            </a-radio-group>
          </div>

          <div class="filter-bar">
            <div class="filter-item">
              <span class="filter-label">任务名</span>
              <a-select
                v-model="taskId"
                :options="taskOptions"
                size="small"
                allow-search
                class="filter-select"
                @change="onFilterChange"
              />
            </div>

            <a-radio-group
              :model-value="quickDays"
              type="button"
              size="small"
              @change="setQuick"
            >
              <a-radio :value="7">近7天</a-radio>
              <a-radio :value="15">近15天</a-radio>
              <a-radio :value="30">近30天</a-radio>
            </a-radio-group>

            <div class="filter-item">
              <span class="filter-label">外呼日期</span>
              <a-range-picker
                v-model="dateRange"
                value-format="YYYY-MM-DD"
                format="YYYY-MM-DD"
                size="small"
                class="date-range"
                @change="onDateChange"
              />
            </div>

            <div class="filter-item">
              <span class="filter-label">外呼计划</span>
              <a-select
                v-model="planId"
                :options="planOptions"
                size="small"
                allow-search
                placeholder="请输入计划名称"
                class="filter-select plan-select"
                @change="onFilterChange"
              />
            </div>

            <div class="filter-actions">
              <a-button size="small" @click="reset">重置</a-button>
            </div>
          </div>

          <CallStatsCharts
            :dimension="dimension"
            :start-date="dateRange[0]"
            :end-date="dateRange[1]"
            :task-id="taskId"
            :plan-id="planId"
          />
        </a-tab-pane>
      </a-tabs>
    </div>
  </div>
</template>

<style scoped>
.stats-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.stats-page .card {
  padding: 16px;
  border-radius: 6px;
}

.stats-tabs :deep(.arco-tabs-content) {
  padding-top: 6px;
}

.view-bar {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.filter-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding-bottom: 16px;
  margin-bottom: 12px;
  border-bottom: 1px solid var(--border-light);
}

.filter-item {
  display: flex;
  align-items: center;
  gap: 8px;
}

.filter-label {
  color: var(--text-2);
  font-size: 14px;
  white-space: nowrap;
}

/* 分段按钮：灰底 2px 内边距，单项 28px，选中白底蓝字 */
.view-bar :deep(.arco-radio-group-button) {
  display: inline-flex;
  align-items: center;
  height: 32px;
  padding: 2px;
  border: none;
  border-radius: 2px;
  background: #f1f1f1;
}

.view-bar :deep(.arco-radio-group-button .arco-radio-button) {
  height: 28px;
  line-height: 28px;
  padding: 0 24px;
  margin: 0;
  border: none;
  border-radius: 2px;
  background: transparent;
  color: var(--text-1);
  font-size: 14px;
  font-weight: 400;
}

.view-bar :deep(.arco-radio-group-button .arco-radio-button::before) {
  display: none;
}

.view-bar :deep(.arco-radio-group-button .arco-radio-button.arco-radio-checked) {
  background: #fff;
  color: #1d6cff;
}

/* 快捷时间：独立按钮，选中浅蓝底+蓝边框 */
.filter-bar :deep(.arco-radio-group-button) {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  border: none;
  background: transparent;
}

.filter-bar :deep(.arco-radio-group-button .arco-radio-button) {
  height: 32px;
  line-height: 30px;
  min-width: 90px;
  padding: 0 22px;
  border: 1px solid var(--border);
  border-radius: 2px;
  background: #fff;
  color: var(--text-1);
  font-size: 14px;
  text-align: center;
}

.filter-bar :deep(.arco-radio-group-button .arco-radio-button::before) {
  display: none;
}

.filter-bar :deep(.arco-radio-group-button .arco-radio-button.arco-radio-checked) {
  border-color: #1378f0;
  background: #edf4fd;
  color: #0074ff;
  font-weight: 500;
}

/* 筛选区按钮统一 32px 高 */
.filter-actions :deep(.arco-btn) {
  height: 32px;
  padding: 0 16px;
  border-radius: 2px;
  font-size: 14px;
}

.filter-select {
  width: 190px;
}

.plan-select {
  width: 210px;
}

.date-range {
  width: 240px;
}

.filter-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.gear-button {
  padding: 0 10px;
}

.page-alert {
  margin-bottom: 12px;
}

.stats-table :deep(.arco-table-cell) {
  padding: 0;
  line-height: 20px;
}

.stats-table :deep(.arco-table-th) {
  height: 50px;
  padding: 0 10px;
  background: rgba(239, 243, 250, 0.6);
  color: #575d6c;
  font-size: 12px;
  font-weight: 700;
}

.stats-table :deep(.arco-table-td) {
  height: 52px;
  padding: 0 10px;
  color: #2e3846;
  font-size: 14px;
}

.stats-table :deep(.arco-table-tr-summary .arco-table-td) {
  background: #f7f8fa;
  font-weight: 600;
}

@media (max-width: 1200px) {
  .filter-actions {
    margin-left: 0;
  }
}
</style>

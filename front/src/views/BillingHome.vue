<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { IconSearch } from '@arco-design/web-vue/es/icon'
import EChart from '../components/EChart.vue'
import EmptyBlock from '../components/EmptyBlock.vue'
import {
  fetchBillingDetails,
  fetchBillingFare,
  fetchBillingOptions,
  fetchBillingOverview,
  fetchBillingSms
} from '../api/billing'

const pad = (n) => String(n).padStart(2, '0')
const fmt = (date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
const addDays = (date, days) => {
  const next = new Date(date)
  next.setDate(next.getDate() + days)
  return next
}
const money = (value) => Number(value || 0).toFixed(2)

const today = new Date()
const range = ref([fmt(addDays(today, -30)), fmt(today)])
const tab = ref('cost')
const dim = ref('line')
const metric = ref(0)
const callType = ref('')
const accountId = ref('')
const taskId = ref('')
const timeType = ref('day')

const options = ref({ lines: [], tasks: [] })
const overview = ref({ chart: [], charts: {}, rows: [], total: 0, summaries: {} })
const loading = ref(false)
const error = ref('')

const metrics = [
  { value: 0, label: '接听数', key: 'answered' },
  { value: 1, label: '通话计费时长', key: 'duration' },
  { value: 2, label: '费用消耗', key: 'cost' }
]

const metricUnit = computed(
  () => ({ 0: '接听数（通）', 1: '通话计费时长（分钟）', 2: '费用（元）' }[metric.value])
)
const metricKey = computed(() => metrics[metric.value].key)

const filters = computed(() => ({
  dim: dim.value,
  type: 0,
  start: range.value?.[0] || '',
  end: range.value?.[1] || '',
  taskId: taskId.value,
  userId: accountId.value
}))

async function loadOverview() {
  if (!range.value || range.value.length !== 2) return
  loading.value = true
  error.value = ''
  try {
    overview.value = await fetchBillingOverview(filters.value)
  } catch (err) {
    error.value = err.message || '计费数据获取失败'
  } finally {
    loading.value = false
  }
}

async function loadOptions() {
  try {
    options.value = await fetchBillingOptions()
  } catch {
    options.value = { lines: [], tasks: [] }
  }
}

watch([range, dim, taskId], loadOverview)

onMounted(() => {
  loadOptions()
  loadOverview()
})

function switchTab(name) {
  tab.value = name
  if (name === 'detail' && !detailRows.value.length) loadDetails(1)
  if (name === 'sms' && !smsRows.value.length) loadSms()
}

const chartOption = computed(() => {
  const rows = overview.value.charts?.[metricKey.value] || []
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 62, right: 28, top: 28, bottom: 56 },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: rows.map((row) => (row.date || '').slice(5)),
      axisLine: { lineStyle: { color: '#E5E6EB' } },
      axisTick: { show: false },
      axisLabel: { color: '#86909C', fontSize: 11 }
    },
    yAxis: {
      type: 'value',
      name: metricUnit.value,
      nameTextStyle: { color: '#86909C', fontSize: 11, align: 'left' },
      axisLabel: { color: '#86909C', fontSize: 11 },
      splitLine: { lineStyle: { type: 'dashed', color: '#F2F3F5' } }
    },
    series: [
      {
        type: 'line',
        smooth: true,
        showSymbol: false,
        symbol: 'circle',
        symbolSize: 6,
        lineStyle: { width: 2, color: '#165DFF' },
        itemStyle: { color: '#165DFF' },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: 'rgba(22,93,255,0.24)' },
              { offset: 1, color: 'rgba(22,93,255,0.02)' }
            ]
          }
        },
        data: rows.map((row) => Number(row.value || 0))
      }
    ]
  }
})

const lineColumns = [
  { title: '时间', dataIndex: 'date', width: 120 },
  { title: '线路', dataIndex: 'line', ellipsis: true },
  { title: '类型', dataIndex: 'type', width: 110 },
  { title: '接听数（通）', dataIndex: 'answered', width: 120, align: 'right' },
  { title: '线路单价（元/分钟）', dataIndex: 'line_price', width: 160, align: 'right' },
  { title: '拨打计费单价（元/通）', dataIndex: 'bill_price', width: 170, align: 'right' },
  { title: '拨打计费通数（通）', dataIndex: 'bill_count', width: 150, align: 'right' },
  { title: '通话计费时长（分钟）', dataIndex: 'duration', width: 170, align: 'right' },
  { title: '费用消耗（元）', dataIndex: 'cost', width: 140, align: 'right' }
]

const taskColumns = [
  { title: '时间', dataIndex: 'date', width: 140 },
  { title: '任务名', dataIndex: 'task', ellipsis: true },
  { title: '接听数（通）', dataIndex: 'answered', width: 140, align: 'right' },
  { title: '通话计费时长（分钟）', dataIndex: 'duration', width: 190, align: 'right' },
  { title: '费用消耗（元）', dataIndex: 'cost', width: 160, align: 'right' }
]

const costColumns = computed(() => (dim.value === 'task' ? taskColumns : lineColumns))
const costRowKey = (row) => `${row.date}-${row.line || row.task || ''}-${row.type || ''}`

/* 话单详情 */
const detailRows = ref([])
const detailTotal = ref(0)
const detailPage = ref(1)
const detailPageSize = ref(20)
const detailLoading = ref(false)
const detailPhone = ref('')
const detailTaskId = ref('')
const detailModel = ref('ALL')

const detailColumns = [
  { title: '通话记录id', dataIndex: 'record_id', width: 170 },
  { title: '客户名称', dataIndex: 'customer', width: 140, ellipsis: true },
  { title: '联系电话', dataIndex: 'phone', width: 140 },
  { title: '任务名称', dataIndex: 'task', width: 160, ellipsis: true },
  { title: '通话时间', dataIndex: 'call_time', width: 170 },
  { title: '线路名', dataIndex: 'line', width: 150, ellipsis: true },
  { title: '通话状态', dataIndex: 'status', width: 100 },
  { title: '通话时长(秒)', dataIndex: 'chat_duration', width: 110, align: 'right' },
  { title: '振铃时长(秒)', dataIndex: 'ring_duration', width: 110, align: 'right' },
  { title: '通话计费时长(分钟)', dataIndex: 'bill_duration', width: 160, align: 'right' },
  { title: '费用消耗(元)', dataIndex: 'cost', width: 120, align: 'right' }
]

async function loadDetails(page = detailPage.value) {
  detailLoading.value = true
  error.value = ''
  try {
    const data = await fetchBillingDetails({
      page,
      pageSize: detailPageSize.value,
      begin: range.value?.[0] || '',
      end: range.value?.[1] || '',
      phone: detailPhone.value,
      taskId: detailTaskId.value,
      userId: accountId.value,
      model: detailModel.value
    })
    detailRows.value = data.rows || []
    detailTotal.value = data.total || 0
    detailPage.value = page
  } catch (err) {
    error.value = err.message || '话单详情获取失败'
  } finally {
    detailLoading.value = false
  }
}

function resetDetail() {
  detailPhone.value = ''
  detailTaskId.value = ''
  detailModel.value = 'ALL'
  loadDetails(1)
}

function onPageChange(page) {
  loadDetails(page)
}

/* 短信费用 */
const smsRows = ref([])
const smsLoading = ref(false)

const smsColumns = [
  { title: '日期', dataIndex: 'date', width: 140 },
  { title: '有效计费数（条）', dataIndex: 'bill_count', width: 160, align: 'right' },
  { title: '退费条数（条）', dataIndex: 'refund_count', width: 150, align: 'right' },
  { title: '短信费用（元）', dataIndex: 'cost', width: 160, align: 'right' },
  { title: '短信退费（元）', dataIndex: 'refund', width: 160, align: 'right' }
]

async function loadSms() {
  smsLoading.value = true
  try {
    const data = await fetchBillingSms({
      start: range.value?.[0] || '',
      end: range.value?.[1] || '',
      taskIds: taskId.value
    })
    smsRows.value = data.rows || []
  } catch (err) {
    error.value = err.message || '短信费用获取失败'
  } finally {
    smsLoading.value = false
  }
}

const smsChartOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 62, right: 28, top: 28, bottom: 56 },
  xAxis: {
    type: 'category',
    boundaryGap: false,
    data: smsRows.value.map((row) => (row.date || '').slice(5)),
    axisLine: { lineStyle: { color: '#E5E6EB' } },
    axisTick: { show: false },
    axisLabel: { color: '#86909C', fontSize: 11 }
  },
  yAxis: {
    type: 'value',
    name: '费用（元）',
    nameTextStyle: { color: '#86909C', fontSize: 11, align: 'left' },
    axisLabel: { color: '#86909C', fontSize: 11 },
    splitLine: { lineStyle: { type: 'dashed', color: '#F2F3F5' } }
  },
  series: [
    {
      type: 'line',
      smooth: true,
      showSymbol: false,
      lineStyle: { width: 2, color: '#165DFF' },
      itemStyle: { color: '#165DFF' },
      areaStyle: { color: 'rgba(22,93,255,0.12)' },
      data: smsRows.value.map((row) => Number(row.cost || 0))
    }
  ]
}))

/* 线路余量 */
const fareVisible = ref(false)
const fare = ref({ lines: [], message_balance: 0, total: 0 })
const fareLoading = ref(false)
const fareColumns = [
  { title: '线路', dataIndex: 'line', ellipsis: true },
  { title: '余额（元）', dataIndex: 'balance', width: 160, align: 'right' }
]

async function openFare() {
  fareVisible.value = true
  if (fare.value.lines.length) return
  fareLoading.value = true
  try {
    fare.value = await fetchBillingFare()
  } catch (err) {
    error.value = err.message || '线路余量获取失败'
  } finally {
    fareLoading.value = false
  }
}
</script>

<template>
  <div class="billing">
    <a-alert v-if="error" type="error" closable class="page-alert" @close="error = ''">
      {{ error }}
    </a-alert>

    <div class="card filter-card">
      <div class="page-tabs">
        <a class="page-tab" :class="{ active: tab === 'cost' }" @click="switchTab('cost')">
          通话费用
        </a>
        <a class="page-tab" :class="{ active: tab === 'detail' }" @click="switchTab('detail')">
          话单详情
        </a>
        <a class="page-tab" :class="{ active: tab === 'sms' }" @click="switchTab('sms')">
          短信费用
        </a>
      </div>

      <div v-if="tab === 'cost'" class="filters">
        <a-radio-group v-model="dim" type="button" size="small">
          <a-radio value="line">线路维度</a-radio>
          <a-radio value="task">任务维度</a-radio>
        </a-radio-group>
        <div class="f-account">
          <a-select v-model="accountId" size="small" placeholder="全部账号">
            <a-option value="">全部账号</a-option>
          </a-select>
        </div>
        <div class="f-task">
          <a-select v-model="taskId" size="small" allow-search placeholder="全部任务">
            <a-option value="">全部任务</a-option>
            <a-option v-for="item in options.tasks" :key="item.id" :value="String(item.id)">
              {{ item.name }}
            </a-option>
          </a-select>
        </div>
        <div class="f-type">
          <a-select v-model="callType" size="small">
            <a-option value="">全部类型</a-option>
            <a-option value="0">AI外呼</a-option>
          </a-select>
        </div>
        <div class="f-dim">
          <a-select v-model="timeType" size="small">
            <a-option value="day">按日汇总</a-option>
            <a-option value="month">按月汇总</a-option>
          </a-select>
        </div>
        <a-range-picker
          v-model="range"
          value-format="YYYY-MM-DD"
          format="YYYY-MM-DD"
          size="small"
          class="f-range"
        />
        <a-button size="small" @click="loadOverview">
          <template #icon><IconSearch /></template>
        </a-button>
      </div>

      <div v-else-if="tab === 'detail'" class="filters">
        <a-input v-model="detailPhone" size="small" placeholder="电话号码" allow-clear class="f-phone" />
        <div class="f-account">
          <a-select v-model="accountId" size="small" placeholder="全部账号">
            <a-option value="">全部账号</a-option>
          </a-select>
        </div>
        <div class="f-task">
          <a-select v-model="detailTaskId" size="small" allow-search placeholder="全部任务">
            <a-option value="">全部任务</a-option>
            <a-option v-for="item in options.tasks" :key="item.id" :value="String(item.id)">
              {{ item.name }}
            </a-option>
          </a-select>
        </div>
        <div class="f-dim">
          <a-select v-model="detailModel" size="small">
            <a-option value="ALL">全部模式</a-option>
            <a-option value="AI">AI外呼</a-option>
            <a-option value="MANUAL">人工外呼</a-option>
          </a-select>
        </div>
        <a-button type="primary" size="small" @click="loadDetails(1)">查询</a-button>
        <a-button size="small" @click="resetDetail">重置</a-button>
      </div>
    </div>

    <template v-if="tab === 'cost'">
      <a-spin :loading="loading" class="billing-spin">
        <div class="card">
          <div class="card-head">
            <h3>概览数据</h3>
            <a class="balance-link" @click="openFare">线路余量</a>
          </div>
          <div class="metric-tabs">
            <a
              v-for="item in metrics"
              :key="item.value"
              class="metric-tab"
              :class="{ active: metric === item.value }"
              @click="metric = item.value"
            >
              {{ item.label }}
            </a>
          </div>
          <EChart :option="chartOption" :height="320" />
        </div>

        <div class="card">
          <div class="card-head">
            <h3>通话费用</h3>
            <a-button type="primary" size="small" disabled title="导出功能待接入">导出</a-button>
          </div>
          <a-table
            :columns="costColumns"
            :data="overview.rows"
            :pagination="false"
            :bordered="false"
            :row-key="costRowKey"
          >
            <template #empty><EmptyBlock /></template>
          </a-table>
        </div>
      </a-spin>
    </template>

    <template v-else-if="tab === 'detail'">
      <div class="card">
        <div class="card-head">
          <h3>话单详情</h3>
          <a-button type="primary" size="small" disabled title="导出功能待接入">导出</a-button>
        </div>
        <a-table
          :columns="detailColumns"
          :data="detailRows"
          :loading="detailLoading"
          :pagination="false"
          :bordered="false"
          :scroll="{ x: 1600 }"
          row-key="record_id"
        >
          <template #empty><EmptyBlock /></template>
        </a-table>
        <div class="table-footer">
          <a-pagination
            :total="detailTotal"
            :page-size="detailPageSize"
            :current="detailPage"
            show-total
            show-page-size
            show-jumper
            size="small"
            @change="onPageChange"
          />
        </div>
      </div>
    </template>

    <template v-else>
      <a-spin :loading="smsLoading" class="billing-spin">
        <div class="card">
          <div class="card-head">
            <h3>短信费用</h3>
          </div>
          <EChart v-if="smsRows.length" :option="smsChartOption" :height="300" />
          <EmptyBlock v-else />
        </div>
        <div class="card">
          <div class="card-head">
            <h3>费用明细</h3>
          </div>
          <a-table
            :columns="smsColumns"
            :data="smsRows"
            :pagination="false"
            :bordered="false"
            row-key="date"
          >
            <template #empty><EmptyBlock /></template>
          </a-table>
        </div>
      </a-spin>
    </template>

    <a-modal v-model:visible="fareVisible" title="线路余量" :footer="false" width="560px">
      <a-spin :loading="fareLoading">
        <div class="fare-summary">
          短信余额：<b>{{ money(fare.message_balance) }}</b> 元
        </div>
        <a-table
          :columns="fareColumns"
          :data="fare.lines"
          :pagination="false"
          :bordered="false"
          size="small"
          row-key="line"
        >
          <template #empty><EmptyBlock /></template>
        </a-table>
      </a-spin>
    </a-modal>
  </div>
</template>

<style scoped>
.billing {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.billing-spin {
  display: block;
}

.page-alert {
  margin-bottom: 0;
}

.filter-card {
  padding-bottom: 16px;
}

.page-tabs {
  display: flex;
  align-items: center;
  gap: 28px;
  border-bottom: 1px solid var(--border);
  margin: -4px 0 16px;
}

.page-tab {
  position: relative;
  padding: 10px 0;
  color: var(--text-2);
  font-size: 14px;
  cursor: pointer;
}

.page-tab.active {
  color: var(--primary);
  font-weight: 500;
}

.page-tab.active::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  background: var(--primary);
}

.filters {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.f-account {
  width: 140px;
}

.f-task {
  width: 200px;
}

.f-type {
  width: 130px;
}

.f-dim {
  width: 120px;
}

.f-range {
  width: 240px;
}

.f-phone {
  width: 180px;
}

.billing :deep(.arco-select) {
  width: 100%;
}

.card-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.balance-link {
  font-size: 12px;
}

.metric-tabs {
  display: flex;
  align-items: center;
  gap: 28px;
  border-bottom: 1px solid var(--border-light);
  margin-bottom: 8px;
}

.metric-tab {
  position: relative;
  padding: 8px 0;
  color: var(--text-2);
  font-size: 13px;
  cursor: pointer;
}

.metric-tab.active {
  color: var(--primary);
  font-weight: 500;
}

.metric-tab.active::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  background: var(--primary);
}

.table-footer {
  display: flex;
  justify-content: flex-end;
  padding-top: 12px;
}

.fare-summary {
  margin-bottom: 12px;
  color: var(--text-2);
  font-size: 13px;
}

.fare-summary b {
  color: var(--text-1);
}

:deep(.arco-table-th) {
  background: #f7f8fa;
  color: var(--text-2);
  font-size: 12px;
  font-weight: 500;
}

:deep(.arco-table-td) {
  font-size: 12px;
}
</style>

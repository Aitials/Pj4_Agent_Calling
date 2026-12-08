<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Message } from '@arco-design/web-vue'
import EChart from '../components/EChart.vue'
import EmptyBlock from '../components/EmptyBlock.vue'
import CallTaskForm from '../components/CallTaskForm.vue'
import {
  fetchCallTask,
  fetchCallTaskCalled,
  fetchCallTaskFiltered,
  fetchCallTaskLogs,
  fetchCallTaskOptions,
  fetchCallTaskSms,
  fetchCallTaskUncalled,
  fetchCallTasks,
  pauseCallTask,
  startCallTask
} from '../api/callTasks'

const tasks = ref([])
const total = ref(0)
const listPage = ref(1)
const listPageSize = ref(30)
const keyword = ref('')
const statusFilter = ref('ALL')
const listLoading = ref(false)
const listError = ref('')

const selectedId = ref(null)
const detail = ref(null)
const detailLoading = ref(false)
const detailError = ref('')
const activeTab = ref('overview')
const actionLoading = ref(false)

const formVisible = ref(false)
const formMode = ref('create')
const editingTask = ref(null)
const options = ref({ dialog_bots: [], lines: [], days: [] })

const now = new Date()
const todayText = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`

const compactStatusOptions = [
  { value: 'ALL', label: '全部任务' },
  { value: 'NOT_STARTED', label: '未开始' },
  { value: 'RUNNING', label: '进行中' },
  { value: 'PAUSED', label: '已暂停' },
  { value: 'COMPLETED', label: '已完成' },
  { value: 'TERMINATE', label: '已终止' }
]

const DIAL_COLORS = ['#165DFF', '#00B42A', '#FF7D00', '#F53F3F', '#722ED1', '#14C9C9', '#FFC72E', '#86909C']

const tabs = [
  { key: 'overview', title: '运行概况' },
  { key: 'uncalled', title: '未呼客户' },
  { key: 'called', title: '已呼客户' },
  { key: 'filtered', title: '过滤客户' },
  { key: 'sms', title: '短信明细' },
  { key: 'detail', title: '任务详情' },
  { key: 'logs', title: '操作日志' }
]

const DATA_TABS = ['uncalled', 'called', 'filtered', 'sms', 'logs']
const tableLoaders = {
  uncalled: fetchCallTaskUncalled,
  called: fetchCallTaskCalled,
  filtered: fetchCallTaskFiltered,
  sms: fetchCallTaskSms,
  logs: fetchCallTaskLogs
}

const UNCALLED_STATUS_LABELS = {
  NOT_STARTED: '未开始',
  CALLING: '呼叫中',
  CALLED: '已呼叫',
  FILTERED: '已过滤',
  FAILED: '呼叫失败'
}

const LOG_TYPE_LABELS = {
  ROBOTCALLJOB_CREATE: '新建任务',
  ROBOTCALLJOB_MODIFY: '编辑任务',
  ROBOTCALLJOB_START: '开始任务',
  ROBOTCALLJOB_PAUSE: '暂停任务',
  ROBOTCALLJOB_ADD_ONE: '导入客户',
  ROBOTCALLJOB_RESUME: '恢复任务',
  ROBOTCALLJOB_DELETE: '删除任务'
}

function newTableState() {
  return { items: [], total: 0, page: 1, pageSize: 20, loading: false, error: '' }
}

const tableState = reactive({
  uncalled: newTableState(),
  called: newTableState(),
  filtered: newTableState(),
  sms: newTableState(),
  logs: newTableState()
})

const tableColumns = {
  uncalled: [
    { title: '客户名', dataIndex: 'customer_name', width: 140, ellipsis: true, tooltip: true },
    { title: '性别', dataIndex: 'gender', width: 70 },
    { title: '联系电话', dataIndex: 'phone', width: 140 },
    { title: '号码归属地', dataIndex: 'location', width: 120, ellipsis: true },
    { title: '来源平台', dataIndex: 'source', width: 140, ellipsis: true, tooltip: true },
    { title: '首次导入', dataIndex: 'first_import', width: 170 },
    { title: '最新导入', dataIndex: 'last_import', width: 170 },
    { title: '执行状态', dataIndex: 'status_label', width: 100 }
  ],
  called: [
    { title: '通话记录id', dataIndex: 'id', width: 150, ellipsis: true },
    { title: '客户名', dataIndex: 'customer_name', width: 120, ellipsis: true },
    { title: '性别', dataIndex: 'gender', width: 70 },
    { title: '联系电话', dataIndex: 'phone', width: 140 },
    { title: '号码归属地', dataIndex: 'location', width: 120, ellipsis: true },
    { title: '客户意向', dataIndex: 'intent', width: 150, ellipsis: true, tooltip: true },
    { title: '通话状态', dataIndex: 'call_status_label', width: 100 },
    { title: '通话时长(秒)', dataIndex: 'chat_duration', width: 110 },
    { title: '呼叫时间', dataIndex: 'create_time', width: 170 }
  ],
  filtered: [
    { title: '客户名', dataIndex: 'customer_name', width: 140, ellipsis: true },
    { title: '性别', dataIndex: 'gender', width: 70 },
    { title: '联系电话', dataIndex: 'phone', width: 140 },
    { title: '号码归属地', dataIndex: 'location', width: 120, ellipsis: true },
    { title: '来源平台', dataIndex: 'source', width: 140, ellipsis: true, tooltip: true },
    { title: '呼叫次数', dataIndex: 'call_count', width: 100 },
    { title: '过滤原因', dataIndex: 'filter_reason', width: 160, ellipsis: true, tooltip: true },
    { title: '过滤时间', dataIndex: 'filter_time', width: 170 }
  ],
  sms: [
    { title: '通话记录id', dataIndex: 'call_record_id', width: 150, ellipsis: true },
    { title: '客户名', dataIndex: 'customer_name', width: 140, ellipsis: true },
    { title: '联系电话', dataIndex: 'phone', width: 140 },
    { title: '发送状态', dataIndex: 'send_status', width: 110 },
    { title: '接收状态', dataIndex: 'receive_status', width: 110 },
    { title: '短信模板', dataIndex: 'template', width: 200, ellipsis: true, tooltip: true },
    { title: '发送时间', dataIndex: 'send_time', width: 170 }
  ],
  logs: [
    { title: '操作类型', dataIndex: 'type_label', width: 130 },
    { title: '操作内容', dataIndex: 'operation_content', ellipsis: true, tooltip: true },
    { title: '执行者', dataIndex: 'operator', width: 160 },
    { title: '执行时间', dataIndex: 'time', width: 170 }
  ]
}

const linesText = computed(() => {
  const lines = detail.value?.lines || []
  return lines.map((item) => item.phone || item.name || item.id).filter(Boolean).join('、') || '-'
})

function metric(value) {
  if (value === undefined || value === null || value === '') return '-'
  return value
}

const kpiCards = computed(() => {
  const task = detail.value
  if (!task) return []
  const stats = task.stats || {}
  const progress = task.progress || {}
  return [
    { label: '导入客户数', value: metric(progress.total) },
    { label: '外呼客户数', value: metric(stats.called_customers) },
    { label: '过滤客户数', value: metric(progress.filtered) },
    { label: '总接听率', value: metric(stats.answer_rate), unit: '%' },
    { label: '挂机率', value: metric(stats.hangup_rate), unit: '%' },
    { label: '平均通话时长', value: metric(stats.avg_duration), unit: '秒' },
    { label: 'AI同意加微信类客户', value: metric(stats.intent_a_rate), unit: '%' },
    { label: 'B意向一级类客户占比', value: metric(stats.intent_b_rate), unit: '%' },
    { label: 'AI同意加微信B意向类', value: metric(stats.intent_ab_rate), unit: '%' },
    { label: '被动加微', value: metric(stats.passive_add_wechat) },
    { label: '短链点击数', value: metric(stats.link_click_count) }
  ]
})

const intentRows = computed(() => detail.value?.intents || [])
const dialRows = computed(() => detail.value?.dial_result || [])
const concernRows = computed(() => detail.value?.customer_concern || [])
const maxConcern = computed(() => Math.max(1, ...concernRows.value.map((item) => item.count)))

const progressRows = computed(() => {
  const progress = detail.value?.progress || {}
  const totalCount = progress.total || 0
  return [
    { name: '总任务', value: totalCount, percent: totalCount ? 100 : 0 },
    {
      name: '已完成',
      value: progress.completed || 0,
      percent: totalCount ? Math.round(((progress.completed || 0) / totalCount) * 100) : 0
    },
    {
      name: '已过滤',
      value: progress.filtered || 0,
      percent: totalCount ? Math.round(((progress.filtered || 0) / totalCount) * 100) : 0
    }
  ]
})

const intentOption = computed(() => ({
  color: DIAL_COLORS,
  tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
  legend: {
    bottom: 0,
    left: 'center',
    icon: 'circle',
    itemWidth: 8,
    itemHeight: 8,
    textStyle: { fontSize: 12, color: '#4E5969' }
  },
  series: [
    {
      type: 'pie',
      radius: ['46%', '68%'],
      center: ['50%', '44%'],
      avoidLabelOverlap: true,
      label: { show: false },
      itemStyle: { borderColor: '#fff', borderWidth: 2 },
      data: intentRows.value.map((row) => ({ name: row.name, value: row.count }))
    }
  ]
}))

const dialOption = computed(() => ({
  color: DIAL_COLORS,
  tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
  legend: {
    bottom: 0,
    left: 'center',
    icon: 'circle',
    itemWidth: 8,
    itemHeight: 8,
    textStyle: { fontSize: 12, color: '#4E5969' }
  },
  series: [
    {
      type: 'pie',
      radius: ['46%', '68%'],
      center: ['50%', '44%'],
      avoidLabelOverlap: true,
      label: { show: false },
      itemStyle: { borderColor: '#fff', borderWidth: 2 },
      data: dialRows.value.map((row) => ({ name: row.name, value: row.count }))
    }
  ]
}))

function barWidth(value, max) {
  return `${Math.max(4, Math.round((value / max) * 100))}%`
}

function statusColor(value) {
  if (['IN_PROCESS', 'IN_PROGRESS', 'IN_QUEUE', 'RUNNABLE'].includes(value)) return 'green'
  if (['NOT_STARTED', 'NOT_GENERATED'].includes(value)) return 'blue'
  if (['USER_PAUSE', 'SYSTEM_SUSPENDED', 'PAUSED', 'MAINTAIN', 'WAITING_FOR_REDIAL'].includes(value)) return 'orange'
  if (['TERMINATE', 'EXPIRED'].includes(value)) return 'red'
  return 'gray'
}

async function loadOptions() {
  try {
    options.value = await fetchCallTaskOptions()
  } catch {
    // 表单选项失败不阻断列表与详情
  }
}

function resetTables() {
  Object.values(tableState).forEach((state) => {
    state.items = []
    state.total = 0
    state.page = 1
    state.error = ''
  })
}

async function loadTable(key, { refresh = false } = {}) {
  const state = tableState[key]
  const loader = tableLoaders[key]
  if (!state || !loader || !selectedId.value) return
  state.loading = true
  state.error = ''
  try {
    const data = await loader(selectedId.value, {
      page: state.page,
      page_size: state.pageSize,
      refresh
    })
    let items = data.items || []
    if (key === 'uncalled') {
      items = items.map((item) => ({
        ...item,
        status_label: UNCALLED_STATUS_LABELS[item.status] || item.status || '-'
      }))
    }
    if (key === 'logs') {
      items = items.map((item) => ({
        ...item,
        type_label: LOG_TYPE_LABELS[item.operation_type] || item.operation_type || '-'
      }))
    }
    state.items = items
    state.total = data.total || 0
  } catch (err) {
    state.error = err.message || '数据加载失败'
    state.items = []
    state.total = 0
  } finally {
    state.loading = false
  }
}

function onTabChange(key) {
  activeTab.value = key
  if (DATA_TABS.includes(key)) loadTable(key)
}

function onTablePageChange(key, page) {
  if (!tableState[key]) return
  tableState[key].page = page
  loadTable(key)
}

async function selectTask(taskId) {
  selectedId.value = taskId
  detailLoading.value = true
  detailError.value = ''
  activeTab.value = 'overview'
  resetTables()
  try {
    const data = await fetchCallTask(taskId)
    detail.value = data.task
  } catch (err) {
    detailError.value = err.message || '任务详情加载失败'
    detail.value = null
  } finally {
    detailLoading.value = false
  }
}

async function loadTasks({ refresh = false, keepSelection = false } = {}) {
  listLoading.value = true
  listError.value = ''
  try {
    const data = await fetchCallTasks({
      page: listPage.value,
      page_size: listPageSize.value,
      keyword: keyword.value,
      status: statusFilter.value,
      order_type: 'CREATE_TIME',
      refresh
    })
    tasks.value = data.items || []
    total.value = data.total || 0

    if (!keepSelection || !tasks.value.some((item) => item.id === selectedId.value)) {
      if (tasks.value.length) {
        await selectTask(tasks.value[0].id)
      } else {
        selectedId.value = null
        detail.value = null
      }
    }
  } catch (err) {
    listError.value = err.message || '任务列表加载失败'
    tasks.value = []
  } finally {
    listLoading.value = false
  }
}

function reloadTasks() {
  listPage.value = 1
  loadTasks()
}

function onListPageChange(value) {
  listPage.value = value
  loadTasks()
}

async function refreshDetail() {
  if (!selectedId.value) return
  detailLoading.value = true
  try {
    const data = await fetchCallTask(selectedId.value, true)
    detail.value = data.task
  } catch {
    // 详情刷新失败保留旧数据
  } finally {
    detailLoading.value = false
  }
}

function openEdit() {
  if (!detail.value) return
  editingTask.value = detail.value
  formMode.value = 'edit'
  formVisible.value = true
}

async function afterAction() {
  await refreshDetail()
  await loadTasks({ refresh: true, keepSelection: true })
  if (DATA_TABS.includes(activeTab.value)) {
    await loadTable(activeTab.value, { refresh: true })
  }
}

async function doStart() {
  if (!detail.value) return
  actionLoading.value = true
  try {
    const result = await startCallTask(detail.value.id)
    Message.success(result.message || '启动指令已提交')
    await afterAction()
  } catch (err) {
    Message.error(err.message || '启动失败')
  } finally {
    actionLoading.value = false
  }
}

async function doPause() {
  if (!detail.value) return
  actionLoading.value = true
  try {
    const result = await pauseCallTask(detail.value.id)
    Message.success(result.message || '暂停指令已提交')
    await afterAction()
  } catch (err) {
    Message.error(err.message || '暂停失败')
  } finally {
    actionLoading.value = false
  }
}

async function onSaved() {
  await afterAction()
}

onMounted(() => {
  loadOptions()
  loadTasks()
})
</script>

<template>
  <div class="call-task-page">
    <div class="call-task-body">
      <aside class="task-list-panel card">
        <div class="list-head">
          <span>任务列表</span>
          <span class="muted">{{ total }}</span>
        </div>

        <div class="list-filters">
          <a-input-search
            v-model="keyword"
            size="small"
            placeholder="搜索任务名称"
            allow-clear
            @search="reloadTasks"
            @press-enter="reloadTasks"
          />
          <a-select
            v-model="statusFilter"
            size="small"
            :options="compactStatusOptions"
            @change="reloadTasks"
          />
        </div>

        <a-alert v-if="listError" type="error" class="list-alert">{{ listError }}</a-alert>

        <div class="task-list">
          <a-spin :loading="listLoading" class="list-spin">
            <div
              v-for="task in tasks"
              :key="task.id"
              class="task-item"
              :class="{ active: task.id === selectedId }"
              @click="selectTask(task.id)"
            >
              <div class="task-item-top">
                <span class="task-item-name">{{ task.name }}</span>
                <a-tag :color="statusColor(task.status)" size="small">
                  {{ task.status_label }}
                </a-tag>
              </div>
              <div class="task-item-meta">
                <span v-if="task.progress_text">进度 {{ task.progress_text }}</span>
                <span>{{ task.creator || '-' }}</span>
                <span>{{ task.create_time || '-' }}</span>
              </div>
            </div>
            <EmptyBlock v-if="!listLoading && !tasks.length" />
          </a-spin>
        </div>

        <div class="list-pager">
          <a-pagination
            simple
            size="small"
            :current="listPage"
            :page-size="listPageSize"
            :total="total"
            @change="onListPageChange"
          />
        </div>
      </aside>

      <section class="task-detail-panel card">
        <div v-if="detailLoading" class="detail-loading">
          <a-spin :loading="true" />
        </div>

        <div v-else-if="detailError" class="detail-loading">
          <a-alert type="error">{{ detailError }}</a-alert>
        </div>

        <div v-else-if="!detail" class="detail-loading">
          <EmptyBlock />
          <p class="muted">请选择左侧任务查看详情</p>
        </div>

        <template v-else>
          <div class="detail-head">
            <div class="head-main">
              <div class="title-row">
                <h2>{{ detail.name }}</h2>
                <a-tag :color="statusColor(detail.status)" size="small">
                  {{ detail.status_label }}
                </a-tag>
              </div>
              <div class="meta-row">
                <span>话术：{{ detail.dialog_flow_name || '-' }}</span>
                <span>线路：{{ linesText }}</span>
                <span>时段：{{ detail.daily_start || '-' }} - {{ detail.daily_end || '-' }}</span>
                <span>启动方式：{{ detail.mode === 'AUTO' ? '自动' : '手动' }}</span>
              </div>
            </div>
            <div class="head-actions">
              <a-button size="small" @click="openEdit">编辑任务</a-button>
              <a-popconfirm
                v-if="detail.can_start"
                content="确认启动该任务？"
                ok-text="启动"
                cancel-text="取消"
                @ok="doStart"
              >
                <a-button type="primary" size="small" :loading="actionLoading">开始任务</a-button>
              </a-popconfirm>
              <a-popconfirm
                v-if="detail.can_pause"
                content="确认暂停该任务？"
                ok-text="暂停"
                cancel-text="取消"
                @ok="doPause"
              >
                <a-button status="warning" size="small" :loading="actionLoading">暂停任务</a-button>
              </a-popconfirm>
            </div>
          </div>

          <a-tabs v-model:active-key="activeTab" class="detail-tabs" @change="onTabChange">
            <a-tab-pane v-for="tab in tabs" :key="tab.key" :title="tab.title">
              <template v-if="tab.key === 'overview'">
                <div class="kpi-grid">
                  <div v-for="card in kpiCards" :key="card.label" class="kpi-card">
                    <span class="kpi-label">{{ card.label }}</span>
                    <div class="kpi-main">
                      <b class="kpi-value">{{ card.value }}</b>
                      <span v-if="card.unit" class="kpi-unit">{{ card.unit }}</span>
                    </div>
                  </div>
                </div>

                <div class="two-col">
                  <div class="panel">
                    <div class="section-head">
                      <h4>客户意向分布</h4>
                      <span class="muted">共 {{ detail.stats?.intent_total || 0 }} 个意向客户</span>
                    </div>
                    <EChart v-if="intentRows.length" :option="intentOption" :height="260" />
                    <EmptyBlock v-else />
                  </div>

                  <div class="panel">
                    <div class="section-head">
                      <h4>拨打状态</h4>
                    </div>
                    <EChart v-if="dialRows.length" :option="dialOption" :height="260" />
                    <EmptyBlock v-else />
                  </div>
                </div>

                <div class="two-col">
                  <div class="panel">
                    <div class="section-head">
                      <h4>项目推进状态</h4>
                    </div>
                    <div class="bar-list">
                      <div v-for="row in progressRows" :key="row.name" class="bar-row">
                        <span class="bar-name">{{ row.name }}</span>
                        <div class="bar-track">
                          <div class="bar-fill" :style="{ width: `${row.percent}%` }"></div>
                        </div>
                        <span class="bar-value">{{ row.value }}</span>
                      </div>
                    </div>
                  </div>

                  <div class="panel">
                    <div class="section-head">
                      <h4>客户关注点</h4>
                    </div>
                    <div v-if="concernRows.length" class="bar-list">
                      <div v-for="row in concernRows" :key="row.name" class="bar-row">
                        <span class="bar-name">{{ row.name }}</span>
                        <div class="bar-track">
                          <div class="bar-fill" :style="{ width: barWidth(row.count, maxConcern) }"></div>
                        </div>
                        <span class="bar-value">{{ row.count }}</span>
                      </div>
                    </div>
                    <EmptyBlock v-else />
                  </div>
                </div>

                <div class="overview-footer">
                  <span class="muted">数据日期：{{ detail.stats?.last_call_date || todayText }}</span>
                </div>
              </template>

              <template v-else-if="tab.key === 'detail'">
                <div class="detail-fields">
                  <div
                    v-for="field in detail.detail_fields"
                    :key="field.label"
                    class="field-row"
                  >
                    <span class="field-label">{{ field.label }}</span>
                    <span class="field-value">{{ field.value }}</span>
                  </div>
                </div>
              </template>

              <template v-else>
                <div class="table-panel">
                  <div class="table-head">
                    <span class="muted">共 {{ tableState[tab.key].total }} 条</span>
                    <a-button
                      size="mini"
                      :loading="tableState[tab.key].loading"
                      @click="loadTable(tab.key, { refresh: true })"
                    >
                      刷新
                    </a-button>
                  </div>

                  <a-alert v-if="tableState[tab.key].error" type="error" class="table-alert">
                    {{ tableState[tab.key].error }}
                  </a-alert>

                  <a-table
                    :columns="tableColumns[tab.key]"
                    :data="tableState[tab.key].items"
                    :loading="tableState[tab.key].loading"
                    :pagination="false"
                    :bordered="{ cell: true }"
                    size="small"
                  >
                    <template #empty>
                      <EmptyBlock />
                    </template>
                  </a-table>

                  <div class="table-pager">
                    <a-pagination
                      v-if="tableState[tab.key].total > tableState[tab.key].pageSize"
                      :current="tableState[tab.key].page"
                      :page-size="tableState[tab.key].pageSize"
                      :total="tableState[tab.key].total"
                      size="small"
                      show-total
                      @change="(page) => onTablePageChange(tab.key, page)"
                    />
                  </div>
                </div>
              </template>
            </a-tab-pane>
          </a-tabs>
        </template>
      </section>
    </div>

    <CallTaskForm
      v-model:visible="formVisible"
      :mode="formMode"
      :task="editingTask"
      :options="options"
      @saved="onSaved"
    />
  </div>
</template>

<style scoped>
.call-task-page {
  height: calc(100vh - 96px);
  min-height: 620px;
}

.call-task-body {
  display: flex;
  gap: 16px;
  height: 100%;
  min-height: 0;
}

.task-list-panel {
  width: 280px;
  flex: none;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px 12px;
  min-height: 0;
  overflow: hidden;
}

.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-1);
}

.list-filters {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.list-alert {
  padding: 6px 10px;
}

.task-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  margin: 0 -4px;
  padding: 0 4px;
}

.list-spin {
  display: block;
  min-height: 120px;
}

.task-item {
  padding: 10px;
  border-radius: 6px;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.task-item:hover {
  background: #f7f8fa;
}

.task-item.active {
  background: var(--primary-light);
}

.task-item-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.task-item-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text-1);
  font-size: 13px;
}

.task-item.active .task-item-name {
  color: var(--primary);
  font-weight: 500;
}

.task-item-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  margin-top: 4px;
  color: var(--text-3);
  font-size: 11px;
}

.list-pager {
  flex: none;
  display: flex;
  justify-content: center;
  padding-top: 4px;
  border-top: 1px solid var(--border-light);
}

.task-detail-panel {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  padding: 20px 24px;
}

.detail-loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 320px;
}

.detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--border-light);
}

.head-main {
  min-width: 0;
}

.title-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.title-row h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  color: var(--text-1);
}

.meta-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 18px;
  margin-top: 8px;
  color: var(--text-3);
  font-size: 12px;
}

.head-actions {
  flex: none;
  display: flex;
  gap: 8px;
}

.detail-tabs {
  margin-top: 4px;
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  padding-top: 16px;
}

.kpi-card {
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
}

.kpi-label {
  display: block;
  margin-bottom: 8px;
  color: var(--text-3);
  font-size: 12px;
}

.kpi-main {
  display: flex;
  align-items: baseline;
  gap: 4px;
}

.kpi-value {
  color: var(--text-1);
  font-size: 24px;
  font-weight: 600;
  line-height: 1;
}

.kpi-unit {
  color: var(--text-3);
  font-size: 12px;
}

.panel {
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
}

.two-col {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  margin-top: 16px;
}

.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.section-head h4 {
  margin: 0;
  color: var(--text-1);
  font-size: 14px;
  font-weight: 600;
}

.bar-list {
  display: flex;
  flex-direction: column;
}

.bar-row {
  display: grid;
  grid-template-columns: 96px 1fr 48px;
  align-items: center;
  gap: 10px;
  padding: 7px 0;
  color: var(--text-2);
  font-size: 12px;
}

.bar-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bar-track {
  height: 8px;
  border-radius: 4px;
  background: #f2f3f5;
  overflow: hidden;
}

.bar-fill {
  height: 100%;
  border-radius: 4px;
  background: var(--primary);
  transition: width 0.3s ease;
}

.bar-value {
  text-align: right;
  color: var(--text-1);
  font-weight: 500;
}

.overview-footer {
  display: flex;
  justify-content: flex-end;
  padding-top: 16px;
}

.detail-fields {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px 40px;
  padding-top: 20px;
}

.field-row {
  display: flex;
  gap: 12px;
  padding: 10px 0;
  border-bottom: 1px solid var(--border-light);
  font-size: 13px;
}

.field-label {
  flex: none;
  width: 110px;
  color: var(--text-3);
}

.field-value {
  flex: 1;
  min-width: 0;
  color: var(--text-1);
  word-break: break-all;
}

.table-panel {
  padding-top: 12px;
}

.table-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.table-alert {
  margin-bottom: 10px;
}

.table-pager {
  display: flex;
  justify-content: flex-end;
  padding-top: 12px;
}

@media (max-width: 1100px) {
  .call-task-page {
    height: auto;
  }

  .call-task-body {
    flex-direction: column;
    height: auto;
  }

  .task-list-panel {
    width: 100%;
    max-height: 360px;
  }

  .task-detail-panel {
    overflow: visible;
  }

  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .two-col {
    grid-template-columns: 1fr;
  }

  .detail-fields {
    grid-template-columns: 1fr;
  }
}
</style>

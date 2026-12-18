<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { Message } from '@arco-design/web-vue'
import EChart from '../components/EChart.vue'
import EmptyBlock from '../components/EmptyBlock.vue'
import CallTaskForm from '../components/CallTaskForm.vue'
import {
  callTaskImportTemplateUrl,
  cancelCallTaskImport,
  confirmCallTaskImport,
  fetchCallTask,
  fetchCallTaskCalled,
  fetchCallTaskFilterOptions,
  fetchCallTaskFiltered,
  fetchCallTaskImport,
  fetchCallTaskLogs,
  fetchCallTaskOptions,
  fetchCallTaskSms,
  fetchCallTaskUncalled,
  fetchCallTasks,
  pauseCallTask,
  startCallTask,
  uploadCallTaskList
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

const importVisible = ref(false)
const callDetailVisible = ref(false)
const callDetailRow = ref(null)

function openCallDetail(record) {
  callDetailRow.value = record || null
  callDetailVisible.value = true
}

const importUploading = ref(false)
const importLoading = ref(false)
const importToken = ref('')
const importState = ref(null)
const importFileInput = ref(null)
const importTaskId = ref(null)
let importPollTimer = null
let importRefreshed = false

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

const IMPORT_ENDED_STATUSES = ['COMPLETED', 'TERMINATE', 'ARCHIVED', 'EXPIRED']
const IMPORT_STATUS_META = {
  PARSING: { label: '解析中', color: 'arcoblue' },
  WAITING_CONFIRM: { label: '待确认', color: 'orange' },
  SUBMITTING: { label: '提交中', color: 'arcoblue' },
  DONE: { label: '已完成', color: 'green' },
  FAILED: { label: '失败', color: 'red' }
}

const canImport = computed(
  () => !!detail.value && !IMPORT_ENDED_STATUSES.includes(detail.value.status)
)

const importPercent = computed(() => {
  const state = importState.value
  if (!state) return 0
  if (state.status === 'DONE') return 1
  if (state.status === 'SUBMITTING') {
    const total = Number(state.batches_total || 0)
    return total ? Math.min(1, Number(state.batches_done || 0) / total) : 0
  }
  if (state.status === 'PARSING') {
    const total = Number(state.progress?.total || 0)
    if (!total) return 0
    return Math.min(1, Number(state.progress?.processed || 0) / total)
  }
  return 0
})

const importStatItems = computed(() => {
  const counts = importState.value?.counts || {}
  return [
    { label: '总行数', value: counts.total_rows || 0 },
    { label: '匹配成功', value: counts.matched || 0 },
    { label: '已提交一知', value: counts.submitted || 0 },
    { label: '未入库', value: counts.unmatched || 0 },
    { label: '号码无效', value: counts.invalid || 0 },
    { label: '文件内重复', value: counts.duplicate || 0 },
    { label: '黑名单命中', value: counts.blocked || 0 },
    { label: '多档案待定', value: counts.multi || 0 }
  ]
})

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
  ROBOTCALLJOB_CREATE: '创建任务',
  ROBOTCALLJOB_UPDATE: '编辑任务',
  ROBOTCALLJOB_START: '开始任务',
  ROBOTCALLJOB_PAUSE: '暂停任务',
  ROBOTCALLJOB_TERMINATE: '终止任务',
  ROBOTCALLJOB_DEl_TASK: '删除未呼客户',
  ROBOTCALLJOB_IMPORT: '批量导入客户',
  ROBOTCALLJOB_ADD_ONE: '单个导入客户',
  WECHAT_VARIABLE_VALUE_REPLACE: '批量替换微信变量',
  ROBOTCALLJOB_DYNAMIC_ROBOT: '动态调整任务坐席数',
  CALLOUTJOB_RESEND_SMS: '补发短信'
}

const CALLED_SEARCH_TYPES = [
  { value: 'phone', label: '电话号码' },
  { value: 'record_id', label: '通话记录ID' },
  { value: 'customer_name', label: '客户名' }
]

const CALLED_STATUS_OPTIONS = [
  { value: 'ANSWERED', label: '已接听' },
  { value: 'CALL_LOSS', label: '多并发呼损' },
  { value: 'TRANSFER_ARTIFICIAL', label: '转人工呼损' },
  { value: 'NO_ANSWER', label: '无应答' },
  { value: 'BUSY', label: '忙线中' },
  { value: 'REFUSED', label: '拒接' },
  { value: 'POWER_OFF', label: '关机' },
  { value: 'OUT_OF_SERVICE', label: '停机' },
  { value: 'VACANT_NUMBER', label: '空号' },
  { value: 'CAN_NOT_CONNECT', label: '无法接通' },
  { value: 'EXTENSION_NUMBER', label: '分机号错误' },
  { value: 'FROM_PHONE_ERROR', label: '主叫欠费' },
  { value: 'SYSTEM_ERROR', label: '外呼失败' },
  { value: 'CALL_LIMIT', label: '呼叫受限' },
  { value: 'LINE_INTERCEPT', label: '线路拦截' }
]

const PHONE_NAME_SEARCH_TYPES = [
  { value: 'phone', label: '电话号码' },
  { value: 'customer_name', label: '客户名' }
]

const SMS_SEARCH_TYPES = [
  { value: 'phone', label: '联系电话' },
  { value: 'record_id', label: '通话记录ID' }
]

const CALLED_KEYWORD_PLACEHOLDERS = {
  phone: '请输入电话号码',
  record_id: '请输入通话记录ID',
  customer_name: '请输入客户名'
}

const UNCALLED_KEYWORD_PLACEHOLDERS = {
  phone: '请输入电话号码',
  customer_name: '请输入客户名'
}

const SMS_KEYWORD_PLACEHOLDERS = {
  phone: '请输入联系电话',
  record_id: '请输入通话记录ID'
}

function newCalledFilters() {
  return {
    searchType: 'phone',
    keyword: '',
    resultStatuses: [],
    intentLevelCodes: [],
    customerConcern: [],
    redialTimes: null,
    importRange: [],
    callTimeRange: [],
    chatDurationMin: null,
    chatDurationMax: null,
    chatRoundMin: null,
    chatRoundMax: null,
    callCountMin: null,
    callCountMax: null,
    lastCallRecord: true,
    realIntent: false
  }
}

function newUncalledFilters() {
  return {
    searchType: 'phone',
    keyword: '',
    taskStatus: '',
    importRange: [],
    lastImportRange: [],
    addWechatAccountIds: []
  }
}

function newFilteredFilters() {
  return {
    searchType: 'phone',
    keyword: '',
    filterTypeList: [],
    creationRange: [],
    excludeCalled: true,
    lastFilter: true,
    calledMin: null,
    calledMax: null
  }
}

function newSmsFilters() {
  return {
    searchType: 'phone',
    keyword: '',
    smsTemplateId: null,
    sendStatus: '',
    reportStatus: '',
    sendRange: []
  }
}

function newLogsFilters() {
  return {
    operationType: '',
    createUserId: null,
    dateRange: []
  }
}

function newFilterOptions() {
  return {
    uncalled_statuses: [],
    filter_reasons: [],
    sms_send_statuses: [],
    sms_report_statuses: [],
    operation_types: [],
    log_users: [],
    sms_templates: [],
    add_wechat_accounts: [],
    redial_limit: 0,
    customer_concerns: []
  }
}

const calledFilters = reactive(newCalledFilters())
const uncalledFilters = reactive(newUncalledFilters())
const filteredFilters = reactive(newFilteredFilters())
const smsFilters = reactive(newSmsFilters())
const logsFilters = reactive(newLogsFilters())
const filterOptions = ref(newFilterOptions())
const calledAdvancedOpen = ref(false)
let calledFilterTimer = null
let tableFilterTimer = null

const calledKeywordPlaceholder = computed(
  () => CALLED_KEYWORD_PLACEHOLDERS[calledFilters.searchType] || '请输入关键词'
)
const uncalledKeywordPlaceholder = computed(
  () => UNCALLED_KEYWORD_PLACEHOLDERS[uncalledFilters.searchType] || '请输入关键词'
)
const filteredKeywordPlaceholder = computed(
  () => UNCALLED_KEYWORD_PLACEHOLDERS[filteredFilters.searchType] || '请输入关键词'
)
const smsKeywordPlaceholder = computed(
  () => SMS_KEYWORD_PLACEHOLDERS[smsFilters.searchType] || '请输入关键词'
)

const intentLevelOptions = computed(() =>
  (detail.value?.intent_options || []).map((item) => ({
    value: item.code,
    label: item.name
  }))
)

const customerConcernOptions = computed(() => filterOptions.value.customer_concerns || [])
const uncalledStatusOptions = computed(() => filterOptions.value.uncalled_statuses || [])
const filterReasonOptions = computed(() => filterOptions.value.filter_reasons || [])
const smsSendStatusOptions = computed(() => filterOptions.value.sms_send_statuses || [])
const smsReportStatusOptions = computed(() => filterOptions.value.sms_report_statuses || [])
const smsTemplateOptions = computed(() => filterOptions.value.sms_templates || [])
const operationTypeOptions = computed(() => filterOptions.value.operation_types || [])
const logUserOptions = computed(() => filterOptions.value.log_users || [])
const addWechatAccountOptions = computed(() => filterOptions.value.add_wechat_accounts || [])
const redialTimesOptions = computed(() => {
  const limit = Number(filterOptions.value.redial_limit || 0)
  const list = []
  for (let i = 0; i <= limit; i += 1) {
    list.push({ value: i, label: `${i}次` })
  }
  return list
})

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
    { title: '来源平台', dataIndex: 'source', width: 140, ellipsis: true, tooltip: true },
    { title: '自定义变量', dataIndex: 'custom_vars', width: 180, ellipsis: true, tooltip: true },
    { title: '动态变量', dataIndex: 'dynamic_vars', width: 180, ellipsis: true, tooltip: true },
    { title: '任务名称', dataIndex: 'job_name', width: 160, ellipsis: true, tooltip: true },
    { title: 'BOT名称', dataIndex: 'bot_name', width: 200, ellipsis: true, tooltip: true },
    { title: '首次导入', dataIndex: 'first_import', width: 170 },
    { title: '通话时长(秒)', dataIndex: 'chat_duration', width: 110 },
    { title: '对话轮次', dataIndex: 'chat_round', width: 90 },
    { title: '通话状态', dataIndex: 'call_status_label', width: 110 },
    { title: '呼叫时间', dataIndex: 'create_time', width: 170 },
    { title: '自动重拨次数', dataIndex: 'redial_times', width: 110 },
    { title: '呼叫次数', dataIndex: 'call_count', width: 90 },
    { title: '主叫号码', dataIndex: 'caller_number', width: 160, ellipsis: true },
    { title: '客户意向', dataIndex: 'intent', width: 140, ellipsis: true, tooltip: true },
    { title: 'AI分类', dataIndex: 'ai_category', width: 140, ellipsis: true, tooltip: true },
    { title: '通话详情', dataIndex: 'call_detail', slotName: 'callDetail', width: 100 }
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
    { label: '总外呼数', value: metric(stats.call_total) },
    { label: '过滤客户数', value: metric(progress.filtered), tag: '去重' },
    { label: '过滤比例', value: metric(stats.filtered_rate), unit: '%' },
    { label: '总接听率', value: metric(stats.answer_rate), unit: '%' },
    { label: '接听客户数', value: metric(stats.answered_customers) },
    { label: '挂机率', value: metric(stats.hangup_rate), unit: '%' },
    { label: '挂机客户数', value: metric(stats.hangup_count) },
    { label: '平均通话时长', value: metric(stats.avg_duration), unit: '秒' },
    { label: 'A(同意加微信)类客户占比', value: metric(stats.intent_a_rate), unit: '%' },
    { label: 'A(同意加微信)类客户数', value: metric(stats.intent_a_count) },
    { label: 'B(意向一般)类客户占比', value: metric(stats.intent_b_rate), unit: '%' },
    { label: 'B(意向一般)类客户数', value: metric(stats.intent_b_count) },
    { label: 'A,B类客户占比', value: metric(stats.intent_ab_rate), unit: '%' },
    { label: 'A,B类客户数', value: metric(stats.intent_ab_count) },
    { divider: '配置' },
    { label: '被动加微', value: metric(stats.passive_add_wechat) },
    { label: '接通转化率', value: metric(stats.conversion_rate_wc), unit: '%' },
    { label: '短链点击数', value: metric(stats.link_click_count) },
    { label: '短链点击率', value: metric(stats.link_click_rate), unit: '%' }
  ]
})

const intentRows = computed(() => detail.value?.intents || [])
const dialStatusRows = computed(() => detail.value?.stats?.dial_status || [])
const concernRows = computed(() => detail.value?.customer_concern || [])
const maxConcern = computed(() => Math.max(1, ...concernRows.value.map((item) => item.count)))

const smsRows = computed(() => {
  const sms = detail.value?.stats?.sms || {}
  return [
    { name: '发送成功', count: sms.send_success || 0 },
    { name: '发送失败', count: sms.send_fail || 0 },
    { name: '接收成功', count: sms.receive_success || 0 },
    { name: '接收失败', count: sms.receive_fail || 0 },
    { name: '接收中', count: sms.receiving || 0 }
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
      data: dialStatusRows.value.map((row) => ({ name: row.name, value: row.count }))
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

function buildCalledParams() {
  const params = {
    result_statuses: calledFilters.resultStatuses,
    intent_level_codes: calledFilters.intentLevelCodes,
    customer_concern: calledFilters.customerConcern,
    redial_times: calledFilters.redialTimes ?? '',
    import_time_start: calledFilters.importRange?.[0] || '',
    import_time_end: calledFilters.importRange?.[1] || '',
    earliest_creation_time: calledFilters.callTimeRange?.[0] || '',
    latest_creation_time: calledFilters.callTimeRange?.[1] || '',
    chat_duration_min: calledFilters.chatDurationMin ?? '',
    chat_duration_max: calledFilters.chatDurationMax ?? '',
    chat_round_min: calledFilters.chatRoundMin ?? '',
    chat_round_max: calledFilters.chatRoundMax ?? '',
    call_count_min: calledFilters.callCountMin ?? '',
    call_count_max: calledFilters.callCountMax ?? '',
    last_call_record: calledFilters.lastCallRecord,
    real_intent: calledFilters.realIntent
  }
  const keyword = (calledFilters.keyword || '').trim()
  if (keyword) {
    if (calledFilters.searchType === 'record_id') params.call_record_id = keyword
    else if (calledFilters.searchType === 'customer_name') params.customer_person_name = keyword
    else params.called_phone_number = keyword
  }
  return params
}

function buildUncalledParams() {
  const params = {
    task_status: uncalledFilters.taskStatus || '',
    import_time_start: uncalledFilters.importRange?.[0] || '',
    import_time_end: uncalledFilters.importRange?.[1] || '',
    last_import_time_start: uncalledFilters.lastImportRange?.[0] || '',
    last_import_time_end: uncalledFilters.lastImportRange?.[1] || '',
    add_wechat_account_ids: uncalledFilters.addWechatAccountIds
  }
  const keyword = (uncalledFilters.keyword || '').trim()
  if (keyword) {
    if (uncalledFilters.searchType === 'customer_name') params.customer_person_name = keyword
    else params.called_phone_number = keyword
  }
  return params
}

function buildFilteredParams() {
  const params = {
    filter_type_list: filteredFilters.filterTypeList,
    earliest_creation_time: filteredFilters.creationRange?.[0] || '',
    latest_creation_time: filteredFilters.creationRange?.[1] || '',
    exclude_called: filteredFilters.excludeCalled,
    last_filter: filteredFilters.lastFilter,
    called_min: filteredFilters.calledMin ?? '',
    called_max: filteredFilters.calledMax ?? ''
  }
  const keyword = (filteredFilters.keyword || '').trim()
  if (keyword) {
    if (filteredFilters.searchType === 'customer_name') params.customer_person_name = keyword
    else params.called_phone_number = keyword
  }
  return params
}

function buildSmsParams() {
  const params = {
    sms_template_id: smsFilters.smsTemplateId ?? '',
    send_status: smsFilters.sendStatus || '',
    report_status: smsFilters.reportStatus || '',
    send_start_time: smsFilters.sendRange?.[0] || '',
    send_end_time: smsFilters.sendRange?.[1] || ''
  }
  const keyword = (smsFilters.keyword || '').trim()
  if (keyword) {
    if (smsFilters.searchType === 'record_id') params.record_id = keyword
    else params.phone_number = keyword
  }
  return params
}

function buildLogsParams() {
  return {
    operation_type: logsFilters.operationType || '',
    create_user_id: logsFilters.createUserId ?? '',
    start_date: logsFilters.dateRange?.[0] || '',
    end_date: logsFilters.dateRange?.[1] || ''
  }
}

function buildTabParams(key) {
  if (key === 'called') return buildCalledParams()
  if (key === 'uncalled') return buildUncalledParams()
  if (key === 'filtered') return buildFilteredParams()
  if (key === 'sms') return buildSmsParams()
  if (key === 'logs') return buildLogsParams()
  return {}
}

function resetCalledFilters(reload = true) {
  clearTimeout(calledFilterTimer)
  Object.assign(calledFilters, newCalledFilters())
  tableState.called.page = 1
  if (reload && selectedId.value) loadTable('called')
}

function resetUncalledFilters(reload = true) {
  clearTimeout(tableFilterTimer)
  Object.assign(uncalledFilters, newUncalledFilters())
  tableState.uncalled.page = 1
  if (reload && selectedId.value) loadTable('uncalled')
}

function resetFilteredFilters(reload = true) {
  clearTimeout(tableFilterTimer)
  Object.assign(filteredFilters, newFilteredFilters())
  tableState.filtered.page = 1
  if (reload && selectedId.value) loadTable('filtered')
}

function resetSmsFilters(reload = true) {
  clearTimeout(tableFilterTimer)
  Object.assign(smsFilters, newSmsFilters())
  tableState.sms.page = 1
  if (reload && selectedId.value) loadTable('sms')
}

function resetLogsFilters(reload = true) {
  clearTimeout(tableFilterTimer)
  Object.assign(logsFilters, newLogsFilters())
  tableState.logs.page = 1
  if (reload && selectedId.value) loadTable('logs')
}

function resetAllTabFilters() {
  clearTimeout(calledFilterTimer)
  clearTimeout(tableFilterTimer)
  Object.assign(calledFilters, newCalledFilters())
  Object.assign(uncalledFilters, newUncalledFilters())
  Object.assign(filteredFilters, newFilteredFilters())
  Object.assign(smsFilters, newSmsFilters())
  Object.assign(logsFilters, newLogsFilters())
}

function onCalledFilterChange() {
  if (!selectedId.value) return
  tableState.called.page = 1
  clearTimeout(calledFilterTimer)
  calledFilterTimer = setTimeout(() => loadTable('called'), 200)
}

function onCalledSearch() {
  if (!selectedId.value) return
  tableState.called.page = 1
  clearTimeout(calledFilterTimer)
  loadTable('called')
}

function onCalledSearchTypeChange() {
  calledFilters.keyword = ''
  onCalledSearch()
}

function onCalledLastCallRecordChange() {
  if (calledFilters.lastCallRecord) {
    calledFilters.customerConcern = []
    calledFilters.realIntent = false
    calledFilters.keyword = ''
  } else {
    calledFilters.redialTimes = null
  }
  onCalledFilterChange()
}

function scheduleTabReload(key) {
  if (!selectedId.value || !tableState[key]) return
  tableState[key].page = 1
  clearTimeout(tableFilterTimer)
  tableFilterTimer = setTimeout(() => loadTable(key), 200)
}

function searchTab(key) {
  if (!selectedId.value || !tableState[key]) return
  tableState[key].page = 1
  clearTimeout(tableFilterTimer)
  loadTable(key)
}

function onTabSearchTypeChange(key) {
  if (key === 'uncalled') {
    uncalledFilters.keyword = ''
  } else if (key === 'filtered') {
    filteredFilters.keyword = ''
  } else if (key === 'sms') {
    smsFilters.keyword = ''
  }
  searchTab(key)
}

function onFilteredExcludeCalledChange() {
  if (filteredFilters.excludeCalled) {
    filteredFilters.calledMin = null
    filteredFilters.calledMax = null
  }
  scheduleTabReload('filtered')
}

async function loadFilterOptions(taskId) {
  filterOptions.value = newFilterOptions()
  try {
    const data = await fetchCallTaskFilterOptions(taskId)
    if (selectedId.value !== taskId) return
    filterOptions.value = { ...newFilterOptions(), ...(data || {}) }
  } catch {
    // 下拉选项失败不阻断列表与筛选参数透传
  }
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
      refresh,
      ...buildTabParams(key)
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
  resetAllTabFilters()
  calledAdvancedOpen.value = false
  loadFilterOptions(taskId)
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

function openCreate() {
  editingTask.value = null
  formMode.value = 'create'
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

async function onSaved(result) {
  if (result?.created) {
    listPage.value = 1
    keyword.value = ''
    statusFilter.value = 'ALL'
    await loadTasks({ refresh: true, keepSelection: !!result.id })
    if (result.id) await selectTask(result.id)
    return
  }
  await afterAction()
}

function importStatusMeta(status) {
  return IMPORT_STATUS_META[status] || { label: status || '-', color: 'gray' }
}

function resetImport() {
  stopImportPolling()
  importToken.value = ''
  importState.value = null
  importTaskId.value = null
  importUploading.value = false
  importLoading.value = false
  importRefreshed = false
}

function openImport() {
  if (!detail.value) return
  const active =
    importState.value &&
    ['PARSING', 'SUBMITTING', 'WAITING_CONFIRM'].includes(importState.value.status) &&
    importTaskId.value === detail.value.id
  if (!active) resetImport()
  importVisible.value = true
  if (active) startImportPolling()
}

function triggerImportFile() {
  importFileInput.value?.click()
}

function downloadImportTemplate() {
  window.open(callTaskImportTemplateUrl, '_blank', 'noopener')
}

async function onImportFilePicked(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || !detail.value) return
  const suffix = file.name.split('.').pop()?.toLowerCase()
  if (!['xlsx', 'xls'].includes(suffix || '')) {
    Message.warning('仅支持 .xlsx / .xls 文件')
    return
  }
  if (file.size > 50 * 1024 * 1024) {
    Message.warning('文件不能超过 50MB')
    return
  }
  importUploading.value = true
  try {
    const data = await uploadCallTaskList(detail.value.id, file)
    importToken.value = data.token
    importState.value = data
    importTaskId.value = detail.value.id
    importRefreshed = false
    startImportPolling()
  } catch (err) {
    Message.error(err.message || '名单上传失败')
  } finally {
    importUploading.value = false
  }
}

function stopImportPolling() {
  if (!importPollTimer) return
  clearInterval(importPollTimer)
  importPollTimer = null
}

let importRefreshing = false

async function refreshImportState() {
  if (!importToken.value || importRefreshing) return
  importRefreshing = true
  try {
    const data = await fetchCallTaskImport(importToken.value)
    importState.value = data
    if (['DONE', 'FAILED', 'WAITING_CONFIRM'].includes(data.status)) {
      stopImportPolling()
      if (data.status === 'DONE' && !importRefreshed) {
        importRefreshed = true
        await afterAction()
      }
    }
  } catch (err) {
    stopImportPolling()
    Message.error(err.message || '名单导入进度加载失败')
  } finally {
    importRefreshing = false
  }
}

function startImportPolling() {
  stopImportPolling()
  importPollTimer = setInterval(refreshImportState, 1500)
  refreshImportState()
}

async function doConfirmImport() {
  if (!importToken.value) return
  importLoading.value = true
  try {
    importState.value = await confirmCallTaskImport(importToken.value)
    startImportPolling()
  } catch (err) {
    Message.error(err.message || '名单提交失败')
  } finally {
    importLoading.value = false
  }
}

async function doCancelImport() {
  if (!importToken.value) return
  importLoading.value = true
  try {
    importState.value = await cancelCallTaskImport(importToken.value)
    stopImportPolling()
  } catch (err) {
    Message.error(err.message || '取消导入失败')
  } finally {
    importLoading.value = false
  }
}

async function closeImport() {
  if (importState.value?.status === 'WAITING_CONFIRM') {
    await doCancelImport()
  }
  stopImportPolling()
  importVisible.value = false
}

onBeforeUnmount(() => {
  stopImportPolling()
  clearTimeout(calledFilterTimer)
  clearTimeout(tableFilterTimer)
})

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

        <a-button type="primary" long class="create-task-btn" @click="openCreate">
          新建任务
        </a-button>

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
              <a-button v-if="canImport" size="small" @click="openImport">上传名单</a-button>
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
                  <template v-for="card in kpiCards" :key="card.label || card.divider">
                    <div v-if="card.divider" class="kpi-divider">{{ card.divider }}</div>
                    <div v-else class="kpi-card">
                      <span class="kpi-label">
                        {{ card.label }}
                        <a-tag v-if="card.tag" size="mini" class="kpi-tag">{{ card.tag }}</a-tag>
                      </span>
                      <div class="kpi-main">
                        <b class="kpi-value">{{ card.value }}</b>
                        <span v-if="card.unit" class="kpi-unit">{{ card.unit }}</span>
                      </div>
                    </div>
                  </template>
                </div>

                <div class="panel overview-block">
                  <div class="section-head">
                    <h4>客户意向等级</h4>
                    <span class="muted">共 {{ detail.stats?.intent_total || 0 }} 个意向客户</span>
                  </div>
                  <EChart v-if="intentRows.length" :option="intentOption" :height="280" />
                  <EmptyBlock v-else />
                </div>

                <div class="three-col">
                  <div class="panel">
                    <div class="section-head">
                      <h4>接听状态</h4>
                    </div>
                    <EChart v-if="dialStatusRows.length" :option="dialOption" :height="240" />
                    <EmptyBlock v-else />
                  </div>

                  <div class="panel">
                    <div class="section-head">
                      <h4>短信发送状态</h4>
                    </div>
                    <div class="sms-list">
                      <div v-for="row in smsRows" :key="row.name" class="sms-row">
                        <span class="sms-name">{{ row.name }}</span>
                        <span class="sms-value">{{ row.count }}</span>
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
                  <div v-if="tab.key === 'called'" class="called-filters">
                    <div class="cf-row">
                      <div class="cf-search-group">
                        <a-select
                          v-model="calledFilters.searchType"
                          :options="CALLED_SEARCH_TYPES"
                          size="small"
                          class="cf-search-type"
                          @change="onCalledSearchTypeChange"
                        />
                        <a-input
                          v-model="calledFilters.keyword"
                          size="small"
                          allow-clear
                          :disabled="calledFilters.lastCallRecord"
                          :placeholder="calledKeywordPlaceholder"
                          class="cf-search-input"
                          @press-enter="onCalledSearch"
                          @clear="onCalledSearch"
                        />
                        <a-button type="primary" size="small" @click="onCalledSearch">
                          查询
                        </a-button>
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">通话状态</span>
                        <a-select
                          v-model="calledFilters.resultStatuses"
                          :options="CALLED_STATUS_OPTIONS"
                          multiple
                          allow-clear
                          size="small"
                          placeholder="通话状态"
                          :max-tag-count="1"
                          class="cf-select"
                          @change="onCalledFilterChange"
                        />
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">客户意向</span>
                        <a-select
                          v-model="calledFilters.intentLevelCodes"
                          :options="intentLevelOptions"
                          multiple
                          allow-clear
                          size="small"
                          placeholder="最近意向等级"
                          :max-tag-count="1"
                          class="cf-select cf-select-wide"
                          @change="onCalledFilterChange"
                        />
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">客户关注点</span>
                        <a-select
                          v-model="calledFilters.customerConcern"
                          :options="customerConcernOptions"
                          :disabled="calledFilters.lastCallRecord"
                          multiple
                          allow-clear
                          size="small"
                          placeholder="客户关注点"
                          :max-tag-count="1"
                          class="cf-select cf-select-wide"
                          @change="onCalledFilterChange"
                        />
                      </div>
                    </div>

                    <div class="cf-row">
                      <div class="cf-item">
                        <span class="cf-label">首次导入</span>
                        <a-range-picker
                          v-model="calledFilters.importRange"
                          size="small"
                          show-time
                          allow-clear
                          format="YYYY-MM-DD HH:mm:ss"
                          value-format="YYYY-MM-DD HH:mm:ss"
                          class="cf-range"
                          @change="onCalledFilterChange"
                        />
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">呼叫时间</span>
                        <a-range-picker
                          v-model="calledFilters.callTimeRange"
                          size="small"
                          show-time
                          allow-clear
                          format="YYYY-MM-DD HH:mm:ss"
                          value-format="YYYY-MM-DD HH:mm:ss"
                          class="cf-range"
                          @change="onCalledFilterChange"
                        />
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">通话时长</span>
                        <div class="cf-range-num">
                          <a-input-number
                            v-model="calledFilters.chatDurationMin"
                            :min="0"
                            size="small"
                            placeholder="最小值"
                            class="cf-num"
                            @change="onCalledFilterChange"
                          />
                          <span class="cf-split">~</span>
                          <a-input-number
                            v-model="calledFilters.chatDurationMax"
                            :min="0"
                            size="small"
                            placeholder="最大值"
                            class="cf-num"
                            @change="onCalledFilterChange"
                          />
                          <span class="cf-unit">秒</span>
                        </div>
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">自动重拨</span>
                        <a-select
                          v-model="calledFilters.redialTimes"
                          :options="redialTimesOptions"
                          :disabled="!calledFilters.lastCallRecord"
                          allow-clear
                          size="small"
                          placeholder="重拨次数"
                          class="cf-select"
                          @change="onCalledFilterChange"
                        />
                      </div>
                      <div class="cf-actions">
                        <a-button size="small" @click="resetCalledFilters(true)">重置</a-button>
                        <a-button size="small" type="text" @click="calledAdvancedOpen = !calledAdvancedOpen">
                          {{ calledAdvancedOpen ? '收起' : '展开' }}
                        </a-button>
                      </div>
                    </div>

                    <div v-if="calledAdvancedOpen" class="cf-row">
                      <div class="cf-item">
                        <span class="cf-label">对话轮次</span>
                        <div class="cf-range-num">
                          <a-input-number
                            v-model="calledFilters.chatRoundMin"
                            :min="0"
                            size="small"
                            placeholder="最小值"
                            class="cf-num"
                            @change="onCalledFilterChange"
                          />
                          <span class="cf-split">~</span>
                          <a-input-number
                            v-model="calledFilters.chatRoundMax"
                            :min="0"
                            size="small"
                            placeholder="最大值"
                            class="cf-num"
                            @change="onCalledFilterChange"
                          />
                          <span class="cf-unit">次</span>
                        </div>
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">呼叫次数</span>
                        <div class="cf-range-num">
                          <a-input-number
                            v-model="calledFilters.callCountMin"
                            :min="0"
                            size="small"
                            placeholder="最小值"
                            class="cf-num"
                            @change="onCalledFilterChange"
                          />
                          <span class="cf-split">~</span>
                          <a-input-number
                            v-model="calledFilters.callCountMax"
                            :min="0"
                            size="small"
                            placeholder="最大值"
                            class="cf-num"
                            @change="onCalledFilterChange"
                          />
                          <span class="cf-unit">次</span>
                        </div>
                      </div>
                    </div>

                    <div class="cf-row cf-flags">
                      <a-checkbox v-model="calledFilters.lastCallRecord" @change="onCalledLastCallRecordChange">
                        客户信息去重
                      </a-checkbox>
                      <a-checkbox v-model="calledFilters.realIntent" @change="onCalledFilterChange">
                        人工意向分类
                      </a-checkbox>
                    </div>
                  </div>

                  <div v-if="tab.key === 'uncalled'" class="called-filters">
                    <div class="cf-row">
                      <div class="cf-search-group">
                        <a-select
                          v-model="uncalledFilters.searchType"
                          :options="PHONE_NAME_SEARCH_TYPES"
                          size="small"
                          class="cf-search-type"
                          @change="onTabSearchTypeChange('uncalled')"
                        />
                        <a-input
                          v-model="uncalledFilters.keyword"
                          size="small"
                          allow-clear
                          :placeholder="uncalledKeywordPlaceholder"
                          class="cf-search-input"
                          @press-enter="searchTab('uncalled')"
                          @clear="searchTab('uncalled')"
                        />
                        <a-button type="primary" size="small" @click="searchTab('uncalled')">
                          查询
                        </a-button>
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">执行状态</span>
                        <a-select
                          v-model="uncalledFilters.taskStatus"
                          :options="uncalledStatusOptions"
                          allow-clear
                          size="small"
                          placeholder="全部状态"
                          class="cf-select"
                          @change="scheduleTabReload('uncalled')"
                        />
                      </div>
                      <div v-if="addWechatAccountOptions.length" class="cf-item">
                        <span class="cf-label">加微账号</span>
                        <a-select
                          v-model="uncalledFilters.addWechatAccountIds"
                          :options="addWechatAccountOptions"
                          multiple
                          allow-clear
                          size="small"
                          placeholder="加微账号"
                          :max-tag-count="1"
                          class="cf-select cf-select-wide"
                          @change="scheduleTabReload('uncalled')"
                        />
                      </div>
                    </div>
                    <div class="cf-row">
                      <div class="cf-item">
                        <span class="cf-label">首次导入</span>
                        <a-range-picker
                          v-model="uncalledFilters.importRange"
                          size="small"
                          show-time
                          allow-clear
                          format="YYYY-MM-DD HH:mm:ss"
                          value-format="YYYY-MM-DD HH:mm:ss"
                          class="cf-range"
                          @change="scheduleTabReload('uncalled')"
                        />
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">最新导入</span>
                        <a-range-picker
                          v-model="uncalledFilters.lastImportRange"
                          size="small"
                          show-time
                          allow-clear
                          format="YYYY-MM-DD HH:mm:ss"
                          value-format="YYYY-MM-DD HH:mm:ss"
                          class="cf-range"
                          @change="scheduleTabReload('uncalled')"
                        />
                      </div>
                      <div class="cf-actions">
                        <a-button size="small" @click="resetUncalledFilters(true)">重置</a-button>
                      </div>
                    </div>
                  </div>

                  <div v-if="tab.key === 'filtered'" class="called-filters">
                    <div class="cf-row">
                      <div class="cf-search-group">
                        <a-select
                          v-model="filteredFilters.searchType"
                          :options="PHONE_NAME_SEARCH_TYPES"
                          size="small"
                          class="cf-search-type"
                          @change="onTabSearchTypeChange('filtered')"
                        />
                        <a-input
                          v-model="filteredFilters.keyword"
                          size="small"
                          allow-clear
                          :placeholder="filteredKeywordPlaceholder"
                          class="cf-search-input"
                          @press-enter="searchTab('filtered')"
                          @clear="searchTab('filtered')"
                        />
                        <a-button type="primary" size="small" @click="searchTab('filtered')">
                          查询
                        </a-button>
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">过滤原因</span>
                        <a-select
                          v-model="filteredFilters.filterTypeList"
                          :options="filterReasonOptions"
                          multiple
                          allow-clear
                          size="small"
                          placeholder="过滤原因"
                          :max-tag-count="1"
                          class="cf-select cf-select-wide"
                          @change="scheduleTabReload('filtered')"
                        />
                      </div>
                    </div>
                    <div class="cf-row">
                      <div class="cf-item">
                        <span class="cf-label">过滤时间</span>
                        <a-range-picker
                          v-model="filteredFilters.creationRange"
                          size="small"
                          show-time
                          allow-clear
                          format="YYYY-MM-DD HH:mm:ss"
                          value-format="YYYY-MM-DD HH:mm:ss"
                          class="cf-range"
                          @change="scheduleTabReload('filtered')"
                        />
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">呼叫次数</span>
                        <div class="cf-range-num">
                          <a-input-number
                            v-model="filteredFilters.calledMin"
                            :min="0"
                            :disabled="filteredFilters.excludeCalled"
                            size="small"
                            placeholder="最小值"
                            class="cf-num"
                            @change="scheduleTabReload('filtered')"
                          />
                          <span class="cf-split">~</span>
                          <a-input-number
                            v-model="filteredFilters.calledMax"
                            :min="0"
                            :disabled="filteredFilters.excludeCalled"
                            size="small"
                            placeholder="最大值"
                            class="cf-num"
                            @change="scheduleTabReload('filtered')"
                          />
                          <span class="cf-unit">次</span>
                        </div>
                      </div>
                      <div class="cf-actions">
                        <a-button size="small" @click="resetFilteredFilters(true)">重置</a-button>
                      </div>
                    </div>
                    <div class="cf-row cf-flags">
                      <a-checkbox
                        v-model="filteredFilters.excludeCalled"
                        @change="onFilteredExcludeCalledChange"
                      >
                        过滤已呼客户
                      </a-checkbox>
                      <a-checkbox
                        v-model="filteredFilters.lastFilter"
                        @change="scheduleTabReload('filtered')"
                      >
                        客户信息去重
                      </a-checkbox>
                    </div>
                  </div>

                  <div v-if="tab.key === 'sms'" class="called-filters">
                    <div class="cf-row">
                      <div class="cf-search-group">
                        <a-select
                          v-model="smsFilters.searchType"
                          :options="SMS_SEARCH_TYPES"
                          size="small"
                          class="cf-search-type"
                          @change="onTabSearchTypeChange('sms')"
                        />
                        <a-input
                          v-model="smsFilters.keyword"
                          size="small"
                          allow-clear
                          :placeholder="smsKeywordPlaceholder"
                          class="cf-search-input"
                          @press-enter="searchTab('sms')"
                          @clear="searchTab('sms')"
                        />
                        <a-button type="primary" size="small" @click="searchTab('sms')">
                          查询
                        </a-button>
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">短信模板</span>
                        <a-select
                          v-model="smsFilters.smsTemplateId"
                          :options="smsTemplateOptions"
                          allow-clear
                          allow-search
                          size="small"
                          placeholder="全部"
                          class="cf-select cf-select-wide"
                          @change="scheduleTabReload('sms')"
                        />
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">发送状态</span>
                        <a-select
                          v-model="smsFilters.sendStatus"
                          :options="smsSendStatusOptions"
                          allow-clear
                          size="small"
                          placeholder="全部"
                          class="cf-select"
                          @change="scheduleTabReload('sms')"
                        />
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">接收状态</span>
                        <a-select
                          v-model="smsFilters.reportStatus"
                          :options="smsReportStatusOptions"
                          allow-clear
                          size="small"
                          placeholder="全部"
                          class="cf-select"
                          @change="scheduleTabReload('sms')"
                        />
                      </div>
                    </div>
                    <div class="cf-row">
                      <div class="cf-item">
                        <span class="cf-label">发送时间</span>
                        <a-range-picker
                          v-model="smsFilters.sendRange"
                          size="small"
                          show-time
                          allow-clear
                          format="YYYY-MM-DD HH:mm:ss"
                          value-format="YYYY-MM-DD HH:mm:ss"
                          class="cf-range"
                          @change="scheduleTabReload('sms')"
                        />
                      </div>
                      <div class="cf-actions">
                        <a-button size="small" @click="resetSmsFilters(true)">重置</a-button>
                      </div>
                    </div>
                  </div>

                  <div v-if="tab.key === 'logs'" class="called-filters">
                    <div class="cf-row">
                      <div class="cf-item">
                        <span class="cf-label">操作类型</span>
                        <a-select
                          v-model="logsFilters.operationType"
                          :options="operationTypeOptions"
                          allow-clear
                          allow-search
                          size="small"
                          placeholder="请选择操作类型"
                          class="cf-select cf-select-wide"
                          @change="scheduleTabReload('logs')"
                        />
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">执行者</span>
                        <a-select
                          v-model="logsFilters.createUserId"
                          :options="logUserOptions"
                          allow-clear
                          allow-search
                          size="small"
                          placeholder="请选择执行者"
                          class="cf-select"
                          @change="scheduleTabReload('logs')"
                        />
                      </div>
                      <div class="cf-item">
                        <span class="cf-label">执行日期</span>
                        <a-range-picker
                          v-model="logsFilters.dateRange"
                          size="small"
                          show-time
                          allow-clear
                          format="YYYY-MM-DD HH:mm:ss"
                          value-format="YYYY-MM-DD HH:mm:ss"
                          class="cf-range"
                          @change="scheduleTabReload('logs')"
                        />
                      </div>
                      <div class="cf-actions">
                        <a-button size="small" @click="resetLogsFilters(true)">重置</a-button>
                      </div>
                    </div>
                  </div>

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
                    <template #callDetail="{ record }">
                      <a-link @click="openCallDetail(record)">查看</a-link>
                    </template>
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

    <a-drawer
      v-model:visible="callDetailVisible"
      title="通话详情"
      :width="440"
      :footer="false"
    >
      <a-descriptions v-if="callDetailRow" :column="1" bordered size="medium">
        <a-descriptions-item label="通话记录id">{{ callDetailRow.id }}</a-descriptions-item>
        <a-descriptions-item label="客户名">{{ callDetailRow.customer_name }}</a-descriptions-item>
        <a-descriptions-item label="联系电话">{{ callDetailRow.phone }}</a-descriptions-item>
        <a-descriptions-item label="通话状态">{{ callDetailRow.call_status_label }}</a-descriptions-item>
        <a-descriptions-item label="通话时长">{{ callDetailRow.chat_duration }} 秒</a-descriptions-item>
        <a-descriptions-item label="对话轮次">{{ callDetailRow.chat_round }}</a-descriptions-item>
        <a-descriptions-item label="客户意向">{{ callDetailRow.intent }}</a-descriptions-item>
        <a-descriptions-item label="AI分类">{{ callDetailRow.ai_category }}</a-descriptions-item>
        <a-descriptions-item label="呼叫次数">{{ callDetailRow.call_count }}</a-descriptions-item>
        <a-descriptions-item label="主叫号码">{{ callDetailRow.caller_number }}</a-descriptions-item>
        <a-descriptions-item label="呼叫时间">{{ callDetailRow.create_time }}</a-descriptions-item>
        <a-descriptions-item label="任务名称">{{ callDetailRow.job_name }}</a-descriptions-item>
        <a-descriptions-item label="BOT名称">{{ callDetailRow.bot_name }}</a-descriptions-item>
      </a-descriptions>
    </a-drawer>

    <CallTaskForm
      v-model:visible="formVisible"
      :mode="formMode"
      :task="editingTask"
      :options="options"
      @saved="onSaved"
    />

    <a-modal
      v-model:visible="importVisible"
      title="上传名单"
      :width="680"
      :mask-closable="false"
      :footer="false"
      @cancel="closeImport"
    >
      <template v-if="!importState">
        <a-alert type="info" class="import-alert">
          <template #title>模板要求</template>
          Sheet 名固定「导入模板」，A 列「联系电话」，B 列「客户名」；支持
          .xlsx / .xls，最大 50MB、50 万行。名单中的号码必须已在客户档案入库，
          未入库的号码会自动跳过。
        </a-alert>
        <div class="import-upload-box">
          <div>
            <b>客户名单 Excel</b>
            <p class="muted">上传后会在后台解析并匹配本地客户档案。</p>
          </div>
          <div class="import-upload-actions">
            <a-button size="small" @click="downloadImportTemplate">下载模板</a-button>
            <a-button
              type="primary"
              size="small"
              :loading="importUploading"
              @click="triggerImportFile"
            >
              选择文件并上传
            </a-button>
            <input
              ref="importFileInput"
              type="file"
              accept=".xlsx,.xls"
              class="file-input"
              @change="onImportFilePicked"
            />
          </div>
        </div>
      </template>

      <template v-else>
        <div class="import-head">
          <div class="import-head-main">
            <b>{{ importState.file_name }}</b>
            <span class="muted">
              任务：{{ importState.task_name || detail?.name }} · {{ importState.phase }}
            </span>
          </div>
          <a-tag :color="importStatusMeta(importState.status).color" size="small">
            {{ importStatusMeta(importState.status).label }}
          </a-tag>
        </div>

        <a-alert
          v-if="importState.status === 'FAILED'"
          type="error"
          class="import-alert"
        >
          {{ importState.error || importState.message }}
        </a-alert>
        <a-alert
          v-else-if="importState.status === 'WAITING_CONFIRM'"
          type="warning"
          class="import-alert"
        >
          <template #title>提交前请确认</template>
          <div v-for="item in importState.warnings" :key="item">{{ item }}</div>
        </a-alert>
        <a-alert
          v-else-if="importState.status === 'DONE'"
          type="success"
          class="import-alert"
        >
          {{ importState.message }}
        </a-alert>

        <a-progress
          v-if="['PARSING', 'SUBMITTING'].includes(importState.status)"
          :percent="importPercent"
          :show-text="false"
          class="import-progress"
        />
        <div v-if="importState.status === 'PARSING'" class="muted import-progress-text">
          已解析 {{ importState.progress?.processed || 0 }} 行
        </div>

        <div class="import-stats">
          <div v-for="item in importStatItems" :key="item.label" class="import-stat">
            <span>{{ item.label }}</span>
            <b>{{ item.value }}</b>
          </div>
        </div>

        <div v-if="importState.samples?.unmatched?.length" class="import-samples">
          <div class="samples-title">未入库示例（该客户信息还未入库，已跳过）</div>
          <div
            v-for="item in importState.samples.unmatched"
            :key="`unmatched-${item.row}`"
            class="sample-line"
          >
            第 {{ item.row }} 行 · {{ item.phone }}
          </div>
        </div>

        <div v-if="importState.samples?.multi?.length" class="import-samples">
          <div class="samples-title">一个号码命中多个档案，姓名无法区分，已跳过</div>
          <div
            v-for="item in importState.samples.multi"
            :key="`multi-${item.row}`"
            class="sample-line"
          >
            第 {{ item.row }} 行 · {{ item.phone }} · 命中 {{ item.subjects }} 个档案
          </div>
        </div>

        <div v-if="importState.samples?.blocked?.length" class="import-samples">
          <div class="samples-title">命中黑名单/禁拨，已跳过</div>
          <div
            v-for="item in importState.samples.blocked"
            :key="`blocked-${item.row}`"
            class="sample-line"
          >
            第 {{ item.row }} 行 · {{ item.phone }} · {{ item.reason }}
          </div>
        </div>

        <div v-if="importState.samples?.invalid?.length" class="import-samples">
          <div class="samples-title">号码格式不正确，已跳过</div>
          <div
            v-for="item in importState.samples.invalid"
            :key="`invalid-${item.row}`"
            class="sample-line"
          >
            第 {{ item.row }} 行 · {{ item.phone || '（空）' }} · {{ item.reason }}
          </div>
        </div>

        <div v-if="importState.batch_ids?.length" class="import-batches">
          <span class="muted">批次号：</span>
          <span v-for="id in importState.batch_ids" :key="id" class="batch-id">{{ id }}</span>
        </div>

        <div class="import-foot">
          <template v-if="importState.status === 'WAITING_CONFIRM'">
            <a-button @click="doCancelImport">取消</a-button>
            <a-button type="primary" :loading="importLoading" @click="doConfirmImport">
              仍然提交
            </a-button>
          </template>
          <template v-else-if="importState.status === 'FAILED'">
            <a-button type="primary" @click="resetImport">重新上传</a-button>
            <a-button @click="closeImport">关闭</a-button>
          </template>
          <template v-else-if="importState.status === 'DONE'">
            <a-button type="primary" @click="closeImport">关闭</a-button>
          </template>
          <template v-else>
            <span class="muted import-hint">关闭窗口不会中断导入，可稍后重新打开查看进度。</span>
            <a-button @click="closeImport">关闭窗口</a-button>
          </template>
        </div>
      </template>
    </a-modal>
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

.create-task-btn {
  margin: 2px 0 0;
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
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  padding-top: 16px;
}

.kpi-divider {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-3);
  font-size: 12px;
}

.kpi-divider::after {
  flex: 1;
  height: 1px;
  background: var(--border);
  content: '';
}

.kpi-tag {
  margin-left: 4px;
  transform: scale(0.85);
  transform-origin: left center;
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

.three-col {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-top: 16px;
}

.overview-block {
  margin-top: 16px;
}

.sms-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 4px 0;
}

.sms-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 10px;
  border-bottom: 1px dashed var(--border);
  font-size: 13px;
}

.sms-row:last-child {
  border-bottom: none;
  padding-bottom: 0;
}

.sms-name {
  color: var(--text-3);
}

.sms-value {
  color: var(--text-1);
  font-weight: 600;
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

.called-filters {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  margin-bottom: 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fafbfc;
}

.cf-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
}

.cf-item {
  display: flex;
  align-items: center;
  gap: 6px;
}

.cf-label {
  flex: none;
  color: var(--text-3);
  font-size: 12px;
  white-space: nowrap;
}

.cf-search-group {
  display: flex;
  align-items: center;
  gap: 6px;
}

.cf-search-type {
  width: 108px;
}

.cf-search-input {
  width: 170px;
}

.cf-select {
  width: 160px;
}

.cf-select-wide {
  width: 190px;
}

.cf-range {
  width: 350px;
}

.cf-range-num {
  display: flex;
  align-items: center;
  gap: 4px;
}

.cf-num {
  width: 80px;
}

.cf-split,
.cf-unit {
  color: var(--text-3);
  font-size: 12px;
}

.cf-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}

.cf-flags {
  gap: 18px;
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

.file-input {
  display: none;
}

.import-alert {
  margin-bottom: 12px;
}

.import-upload-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 18px;
  border: 1px dashed var(--border);
  border-radius: 4px;
  background: var(--bg-2, #f7f8fa);
}

.import-upload-box p {
  margin: 6px 0 0;
  font-size: 12px;
}

.import-upload-actions {
  display: flex;
  flex: none;
  gap: 8px;
}

.import-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.import-head-main {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.import-head-main b {
  font-size: 14px;
  word-break: break-all;
}

.import-head-main .muted {
  font-size: 12px;
}

.import-progress {
  margin-bottom: 14px;
}

.import-progress-text {
  margin: -6px 0 12px;
  font-size: 12px;
}

.import-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.import-stat {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border-radius: 4px;
  background: var(--bg-2, #f7f8fa);
  font-size: 12px;
}

.import-stat span {
  color: var(--text-3);
}

.import-stat b {
  font-size: 18px;
  color: var(--text-1);
}

.import-samples {
  margin-top: 14px;
  padding: 10px 12px;
  border-radius: 4px;
  background: var(--bg-2, #f7f8fa);
  font-size: 12px;
}

.samples-title {
  margin-bottom: 6px;
  color: var(--text-2);
  font-weight: 500;
}

.sample-line {
  color: var(--text-3);
  line-height: 20px;
}

.import-batches {
  margin-top: 12px;
  font-size: 12px;
  line-height: 20px;
  word-break: break-all;
}

.batch-id {
  display: inline-block;
  margin: 0 8px 4px 0;
  padding: 0 6px;
  border-radius: 3px;
  background: var(--bg-2, #f7f8fa);
  color: var(--text-2);
}

.import-foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 18px;
}

.import-hint {
  margin-right: auto;
  font-size: 12px;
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

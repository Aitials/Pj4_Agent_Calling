<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { Message } from '@arco-design/web-vue'
import { IconSearch } from '@arco-design/web-vue/es/icon'
import EmptyBlock from '../components/EmptyBlock.vue'
import CallTaskForm from '../components/CallTaskForm.vue'
import { fetchProfileFieldVersions } from '../api/profileField'
import {
  fetchCallTaskImport,
  fetchCallTaskOptions,
  fetchTaskImportCandidates,
  importBatchToTask,
  importSubjectsToTask,
  previewBatchImport
} from '../api/callTasks'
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
const versionOptions = ref([])
const filters = reactive({
  version: '',
  lastIntentLevel: '',
  bestIntentLevel: '',
  blacklist: '',
  callTimesMin: undefined,
  callTimesMax: undefined,
  lastCallRange: [],
  createdRange: []
})
const intentOptions = [
  { value: 'HIGH', label: '高意向' },
  { value: 'MEDIUM', label: '中意向' },
  { value: 'LOW', label: '低意向' },
  { value: 'INVALID', label: '无效' },
  { value: '__UNRATED__', label: '未评定' }
]
const blacklistOptions = [
  { value: '1', label: '是' },
  { value: '0', label: '否' }
]

const selectedKeys = reactive(new Set())
const importModalVisible = ref(false)
const importStep = ref('select')
const candidateTasks = ref([])
const candidateLoading = ref(false)
const candidateKeyword = ref('')
const candidateError = ref('')
const selectedTaskId = ref(null)
const importStarting = ref(false)
const importToken = ref('')
const importState = ref(null)
const taskFormVisible = ref(false)
const taskOptions = ref({})
const pendingImportAfterCreate = ref(false)
const importSource = ref('selection')
const batchVisible = ref(false)
const batchKeyword = ref('')
const batchFilters = reactive({
  version: '',
  lastIntentLevel: '',
  bestIntentLevel: '',
  blacklist: '',
  callTimesMin: undefined,
  callTimesMax: undefined,
  lastCallRange: [],
  createdRange: []
})
const batchPreview = ref(null)
const batchLoading = ref(false)
const batchError = ref('')
const batchLimit = ref(0)
const batchStarting = ref(false)
const batchStale = ref(false)
let importPollTimer = null
let importRefreshing = false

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

const versionFilterOptions = computed(() => [
  { value: '', label: '全部版本' },
  ...versionOptions.value.map((item) => ({
    value: item.version,
    label: item.version
  }))
])

const selectedCount = computed(() => selectedKeys.size)
const pageAllSelected = computed(
  () => items.value.length > 0 && items.value.every((item) => selectedKeys.has(item.subject_key))
)
const pageSomeSelected = computed(
  () => !pageAllSelected.value && items.value.some((item) => selectedKeys.has(item.subject_key))
)

const IMPORT_STATUS_META = {
  PARSING: { label: '匹配档案中', color: 'arcoblue' },
  SUBMITTING: { label: '提交一知中', color: 'arcoblue' },
  DONE: { label: '已完成', color: 'green' },
  FAILED: { label: '失败', color: 'red' }
}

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
    return total ? Math.min(1, Number(state.progress?.processed || 0) / total) : 0
  }
  return 0
})

const importStatItems = computed(() => {
  const counts = importState.value?.counts || {}
  return [
    { label: '客户数', value: counts.total_rows || 0 },
    { label: '已提交', value: counts.submitted || 0 },
    { label: '无有效号码', value: counts.unmatched || 0 },
    { label: '黑名单', value: counts.blocked || 0 },
    { label: '号码重复', value: counts.duplicate || 0 }
  ]
})

const batchLimitMax = computed(() => Number(batchPreview.value?.limit || 0))
const batchCanImport = computed(
  () =>
    !!batchPreview.value &&
    !batchStale.value &&
    Number(batchPreview.value.total || 0) > 0 &&
    Number(batchLimit.value || 0) >= 1 &&
    Number(batchLimit.value || 0) <= batchLimitMax.value
)
const candidateImportSummary = computed(() =>
  importSource.value === 'batch'
    ? `批量导入 ${batchLimit.value || 0} 个客户，选择一个未开始任务后导入。`
    : `已勾选 ${selectedCount.value} 个客户，选择一个未开始任务后导入。`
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

async function loadFilterOptions() {
  try {
    const data = await fetchProfileFieldVersions()
    versionOptions.value = data.items || []
  } catch {
    versionOptions.value = []
  }
}

async function loadList() {
  listLoading.value = true
  listError.value = ''
  try {
    const data = await fetchSubjects({
      keyword: keyword.value.trim(),
      page: page.value,
      size: size.value,
      version: filters.version,
      lastIntentLevel: filters.lastIntentLevel,
      bestIntentLevel: filters.bestIntentLevel,
      blacklist: filters.blacklist,
      callTimesMin: filters.callTimesMin,
      callTimesMax: filters.callTimesMax,
      lastCallStart: filters.lastCallRange?.[0] || '',
      lastCallEnd: filters.lastCallRange?.[1] || '',
      createdStart: filters.createdRange?.[0] || '',
      createdEnd: filters.createdRange?.[1] || ''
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
  filters.version = ''
  filters.lastIntentLevel = ''
  filters.bestIntentLevel = ''
  filters.blacklist = ''
  filters.callTimesMin = undefined
  filters.callTimesMax = undefined
  filters.lastCallRange = []
  filters.createdRange = []
  page.value = 1
  loadList()
}

function toggleSelect(item, checked) {
  if (checked) {
    selectedKeys.add(item.subject_key)
  } else {
    selectedKeys.delete(item.subject_key)
  }
}

function togglePageSelection(checked) {
  items.value.forEach((item) => {
    if (checked) selectedKeys.add(item.subject_key)
    else selectedKeys.delete(item.subject_key)
  })
}

function clearSelection() {
  selectedKeys.clear()
}

function copyCurrentFiltersToBatch() {
  batchFilters.version = filters.version
  batchFilters.lastIntentLevel = filters.lastIntentLevel
  batchFilters.bestIntentLevel = filters.bestIntentLevel
  batchFilters.blacklist = filters.blacklist
  batchFilters.callTimesMin = filters.callTimesMin
  batchFilters.callTimesMax = filters.callTimesMax
  batchFilters.lastCallRange = [...(filters.lastCallRange || [])]
  batchFilters.createdRange = [...(filters.createdRange || [])]
}

function batchPayload() {
  return {
    keyword: batchKeyword.value.trim(),
    version: batchFilters.version,
    last_intent_level: batchFilters.lastIntentLevel,
    best_intent_level: batchFilters.bestIntentLevel,
    blacklist: batchFilters.blacklist,
    call_times_min: batchFilters.callTimesMin ?? null,
    call_times_max: batchFilters.callTimesMax ?? null,
    last_call_start: batchFilters.lastCallRange?.[0] || '',
    last_call_end: batchFilters.lastCallRange?.[1] || '',
    created_start: batchFilters.createdRange?.[0] || '',
    created_end: batchFilters.createdRange?.[1] || ''
  }
}

async function previewBatch() {
  batchLoading.value = true
  batchError.value = ''
  try {
    const data = await previewBatchImport(batchPayload())
    batchPreview.value = data
    batchLimit.value = Number(data.limit || 0)
    batchStale.value = false
  } catch (err) {
    batchError.value = err.message || '批量导入预览失败'
    batchPreview.value = null
    batchLimit.value = 0
  } finally {
    batchLoading.value = false
  }
}

function openBatchImportModal() {
  if (
    importToken.value &&
    ['PARSING', 'SUBMITTING'].includes(importState.value?.status)
  ) {
    importModalVisible.value = true
    importStep.value = 'progress'
    startImportPolling()
    return
  }
  copyCurrentFiltersToBatch()
  batchKeyword.value = ''
  batchPreview.value = null
  batchError.value = ''
  batchLimit.value = 0
  batchStarting.value = false
  batchVisible.value = true
  previewBatch()
}

function closeBatchModal() {
  batchVisible.value = false
}

function resetBatchFilters() {
  batchKeyword.value = ''
  batchFilters.version = ''
  batchFilters.lastIntentLevel = ''
  batchFilters.bestIntentLevel = ''
  batchFilters.blacklist = ''
  batchFilters.callTimesMin = undefined
  batchFilters.callTimesMax = undefined
  batchFilters.lastCallRange = []
  batchFilters.createdRange = []
  previewBatch()
}

function validateBatchLimit() {
  if (!batchPreview.value || Number(batchPreview.value.total || 0) <= 0) {
    Message.warning('当前筛选没有匹配客户')
    return false
  }
  if (batchStale.value) {
    Message.warning('筛选条件已修改，请先点击“查询 / 预览”')
    return false
  }
  const value = Number(batchLimit.value || 0)
  if (!Number.isInteger(value) || value < 1) {
    Message.warning('导入数量必须是大于等于 1 的整数')
    return false
  }
  if (value > batchLimitMax.value) {
    Message.warning(`导入数量不能超过 ${batchLimitMax.value}`)
    return false
  }
  return true
}

function openBatchExistingTask() {
  if (!validateBatchLimit()) return
  batchVisible.value = false
  openCandidateModal('batch')
}

async function openBatchNewTask() {
  if (!validateBatchLimit()) return
  importSource.value = 'batch'
  pendingImportAfterCreate.value = true
  batchVisible.value = false
  if (!taskOptions.value?.dialog_bots?.length) {
    try {
      taskOptions.value = await fetchCallTaskOptions()
    } catch {
      taskOptions.value = {}
    }
  }
  taskFormVisible.value = true
}

function openCandidateModal(source) {
  importSource.value = source
  importModalVisible.value = true
  importStep.value = 'select'
  importState.value = null
  importToken.value = ''
  candidateKeyword.value = ''
  selectedTaskId.value = null
  loadCandidates()
}

async function loadCandidates() {
  candidateLoading.value = true
  candidateError.value = ''
  try {
    const data = await fetchTaskImportCandidates({
      keyword: candidateKeyword.value.trim(),
      page: 1,
      pageSize: 50
    })
    candidateTasks.value = data.items || []
    if (!candidateTasks.value.some((item) => item.id === selectedTaskId.value)) {
      selectedTaskId.value = candidateTasks.value[0]?.id ?? null
    }
  } catch (err) {
    candidateError.value = err.message || '未开始任务加载失败'
    candidateTasks.value = []
    selectedTaskId.value = null
  } finally {
    candidateLoading.value = false
  }
}

function openImportTaskModal() {
  if (
    importToken.value &&
    ['PARSING', 'SUBMITTING'].includes(importState.value?.status)
  ) {
    importModalVisible.value = true
    importStep.value = 'progress'
    startImportPolling()
    return
  }
  if (!selectedKeys.size) {
    Message.warning('请先勾选客户')
    return
  }
  openCandidateModal('selection')
}

function closeImportModal() {
  stopImportPolling()
  importModalVisible.value = false
  importStep.value = 'select'
  importState.value = null
  importToken.value = ''
}

function stopImportPolling() {
  if (!importPollTimer) return
  clearInterval(importPollTimer)
  importPollTimer = null
}

async function refreshImportState() {
  if (!importToken.value || importRefreshing) return
  importRefreshing = true
  try {
    const data = await fetchCallTaskImport(importToken.value)
    importState.value = data
    if (['DONE', 'FAILED'].includes(data.status)) {
      stopImportPolling()
      if (data.status === 'DONE') {
        if (importSource.value === 'selection') clearSelection()
        loadList()
      }
    }
  } catch (err) {
    stopImportPolling()
    Message.error(err.message || '导入进度加载失败')
  } finally {
    importRefreshing = false
  }
}

function startImportPolling() {
  stopImportPolling()
  importPollTimer = setInterval(refreshImportState, 1500)
  refreshImportState()
}

async function startImportForTask(taskId) {
  if (!taskId) {
    Message.warning('请选择未开始任务')
    return
  }
  if (!selectedKeys.size) {
    Message.warning('请先勾选客户')
    return
  }
  importStarting.value = true
  try {
    const state = await importSubjectsToTask(taskId, [...selectedKeys])
    importToken.value = state.token
    importState.value = state
    importStep.value = 'progress'
    importModalVisible.value = true
    startImportPolling()
  } catch (err) {
    Message.error(err.message || '导入任务失败')
  } finally {
    importStarting.value = false
  }
}

async function startBatchImportForTask(taskId) {
  if (!taskId) {
    Message.warning('请选择未开始任务')
    return
  }
  if (!validateBatchLimit()) return
  importStarting.value = true
  try {
    const state = await importBatchToTask(taskId, {
      ...batchPayload(),
      limit: Number(batchLimit.value)
    })
    importToken.value = state.token
    importState.value = state
    importStep.value = 'progress'
    importModalVisible.value = true
    startImportPolling()
  } catch (err) {
    Message.error(err.message || '批量导入任务失败')
  } finally {
    importStarting.value = false
  }
}

async function confirmImportExisting() {
  if (importSource.value === 'batch') {
    await startBatchImportForTask(selectedTaskId.value)
  } else {
    await startImportForTask(selectedTaskId.value)
  }
}

async function openNewTaskForImport() {
  importSource.value = 'selection'
  pendingImportAfterCreate.value = true
  importModalVisible.value = false
  if (!taskOptions.value?.dialog_bots?.length) {
    try {
      taskOptions.value = await fetchCallTaskOptions()
    } catch {
      taskOptions.value = {}
    }
  }
  taskFormVisible.value = true
}

async function onTaskCreated(result) {
  const shouldImport = pendingImportAfterCreate.value
  const source = importSource.value
  pendingImportAfterCreate.value = false
  if (shouldImport && result?.created && result.id) {
    if (source === 'batch') {
      await startBatchImportForTask(result.id)
    } else {
      await startImportForTask(result.id)
    }
  }
}

watch(taskFormVisible, (open) => {
  if (!open) pendingImportAfterCreate.value = false
})

watch(
  batchFilters,
  () => {
    if (batchPreview.value) batchStale.value = true
  },
  { deep: true }
)

watch(batchKeyword, () => {
  if (batchPreview.value) batchStale.value = true
})

onBeforeUnmount(stopImportPolling)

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

onMounted(() => {
  loadFilterOptions()
  loadList()
})
</script>

<template>
  <div class="customer-page">
    <section class="card filter-bar">
      <div class="filter-grid">
        <div class="filter-item filter-keyword">
          <span class="filter-label">关键词</span>
          <a-input
            v-model="keyword"
            size="small"
            allow-clear
            placeholder="客户名称 / 联系人 / 号码"
            @press-enter="search"
          >
            <template #prefix><IconSearch /></template>
          </a-input>
        </div>

        <div class="filter-item">
          <span class="filter-label">档案版本</span>
          <a-select
            v-model="filters.version"
            size="small"
            :options="versionFilterOptions"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">最近意向</span>
          <a-select
            v-model="filters.lastIntentLevel"
            size="small"
            :options="intentOptions"
            allow-clear
            placeholder="全部"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">最高意向</span>
          <a-select
            v-model="filters.bestIntentLevel"
            size="small"
            :options="intentOptions"
            allow-clear
            placeholder="全部"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">黑名单</span>
          <a-select
            v-model="filters.blacklist"
            size="small"
            :options="blacklistOptions"
            allow-clear
            placeholder="全部"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">外呼次数</span>
          <a-input-number
            v-model="filters.callTimesMin"
            size="small"
            :min="0"
            placeholder="最少"
            class="filter-number"
          />
          <span class="range-split">-</span>
          <a-input-number
            v-model="filters.callTimesMax"
            size="small"
            :min="0"
            placeholder="最多"
            class="filter-number"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">最近通话</span>
          <a-range-picker
            v-model="filters.lastCallRange"
            value-format="YYYY-MM-DD"
            format="YYYY-MM-DD"
            size="small"
            class="filter-range"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">创建时间</span>
          <a-range-picker
            v-model="filters.createdRange"
            value-format="YYYY-MM-DD"
            format="YYYY-MM-DD"
            size="small"
            class="filter-range"
          />
        </div>

        <div class="filter-actions filter-import-actions">
          <a-button
            type="primary"
            size="small"
            :disabled="
              !selectedCount && !['PARSING', 'SUBMITTING'].includes(importState?.status)
            "
            @click="openImportTaskModal"
          >
            导入任务
          </a-button>
          <a-button size="small" @click="openBatchImportModal">批量导入任务</a-button>
        </div>

        <div class="filter-actions">
          <a-button type="primary" size="small" @click="search">查询</a-button>
          <a-button size="small" @click="resetSearch">重置</a-button>
        </div>
      </div>
    </section>

    <div class="customer-body">
      <section class="card list-panel">
        <div class="list-head">
          <div class="list-head-title">
            <h3>客户档案</h3>
            <span class="list-count">共 {{ total }} 个</span>
          </div>
          <span class="selected-count">已选 {{ selectedCount }} 个</span>
        </div>

        <div class="selection-tools">
          <a-checkbox
            :model-value="pageAllSelected"
            :indeterminate="pageSomeSelected"
            @change="togglePageSelection"
          >
            全选当前页
          </a-checkbox>
          <a-button size="mini" :disabled="!selectedCount" @click="clearSelection">
            清空选择
          </a-button>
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
              <a-checkbox
                class="subject-check"
                :model-value="selectedKeys.has(item.subject_key)"
                @click.stop
                @change="(checked) => toggleSelect(item, checked)"
              />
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

    <a-modal
      v-model:visible="batchVisible"
      title="批量导入任务"
      :width="820"
      :mask-closable="false"
      :footer="false"
      @cancel="closeBatchModal"
    >
      <div class="filter-grid batch-filter-grid">
        <div class="filter-item filter-keyword">
          <span class="filter-label">关键词</span>
          <a-input
            v-model="batchKeyword"
            size="small"
            allow-clear
            placeholder="客户名称 / 联系人 / 号码"
            @press-enter="previewBatch"
          >
            <template #prefix><IconSearch /></template>
          </a-input>
        </div>

        <div class="filter-item">
          <span class="filter-label">档案版本</span>
          <a-select
            v-model="batchFilters.version"
            size="small"
            :options="versionFilterOptions"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">最近意向</span>
          <a-select
            v-model="batchFilters.lastIntentLevel"
            size="small"
            :options="intentOptions"
            allow-clear
            placeholder="全部"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">最高意向</span>
          <a-select
            v-model="batchFilters.bestIntentLevel"
            size="small"
            :options="intentOptions"
            allow-clear
            placeholder="全部"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">黑名单</span>
          <a-select
            v-model="batchFilters.blacklist"
            size="small"
            :options="blacklistOptions"
            allow-clear
            placeholder="全部"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">外呼次数</span>
          <a-input-number
            v-model="batchFilters.callTimesMin"
            size="small"
            :min="0"
            placeholder="最少"
            class="filter-number"
          />
          <span class="range-split">-</span>
          <a-input-number
            v-model="batchFilters.callTimesMax"
            size="small"
            :min="0"
            placeholder="最多"
            class="filter-number"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">最近通话</span>
          <a-range-picker
            v-model="batchFilters.lastCallRange"
            value-format="YYYY-MM-DD"
            format="YYYY-MM-DD"
            size="small"
            class="filter-range"
          />
        </div>

        <div class="filter-item">
          <span class="filter-label">创建时间</span>
          <a-range-picker
            v-model="batchFilters.createdRange"
            value-format="YYYY-MM-DD"
            format="YYYY-MM-DD"
            size="small"
            class="filter-range"
          />
        </div>
      </div>

      <div class="batch-filter-actions">
        <a-button type="primary" size="small" :loading="batchLoading" @click="previewBatch">
          查询 / 预览
        </a-button>
        <a-button size="small" @click="resetBatchFilters">重置</a-button>
      </div>

      <div v-if="batchStale" class="muted batch-stale-tip">
        筛选条件已修改，请重新点击“查询 / 预览”。
      </div>

      <a-alert v-if="batchError" type="error" class="import-alert">
        {{ batchError }}
      </a-alert>

      <a-spin :loading="batchLoading" class="batch-preview-spin">
        <template v-if="batchPreview">
          <div class="batch-summary">
            <div class="batch-summary-item">
              <span>匹配客户</span>
              <b>{{ batchPreview.total }}</b>
            </div>
            <div class="batch-summary-item">
              <span>可导入上限</span>
              <b>{{ batchPreview.limit }}</b>
            </div>
            <div class="batch-summary-item">
              <span>系统上限</span>
              <b>{{ batchPreview.max_limit }}</b>
            </div>
          </div>

          <div class="import-samples">
            <div class="samples-title">客户样例（前 2 条）</div>
            <div
              v-for="item in batchPreview.sample"
              :key="item.subject_key"
              class="batch-sample"
            >
              <b>{{ item.subject_name || '-' }}</b>
              <span>{{ primaryPhone(item) || '无号码' }}</span>
              <span>{{ intentLabel(item.last_intent_level) }}</span>
              <span>{{ item.version || '-' }}</span>
            </div>
            <EmptyBlock v-if="!batchPreview.sample.length" />
          </div>

          <div class="batch-limit">
            <span class="filter-label">导入数量</span>
            <a-input-number
              v-model="batchLimit"
              size="small"
              :min="1"
              :max="batchLimitMax"
              class="batch-limit-input"
            />
            <span class="muted">最多 {{ batchLimitMax }} 个</span>
          </div>

          <div v-if="batchPreview.total > batchPreview.max_limit" class="muted">
            匹配 {{ batchPreview.total }} 个，系统最多导入 {{ batchPreview.max_limit }} 个。
          </div>
        </template>
        <div v-else-if="!batchLoading" class="candidate-empty">
          <EmptyBlock />
          <span>点击“查询 / 预览”查看匹配客户</span>
        </div>
      </a-spin>

      <div class="import-modal-foot">
        <a-button :disabled="!batchCanImport" @click="openBatchExistingTask">
          导入现有任务
        </a-button>
        <a-button type="primary" :disabled="!batchCanImport" @click="openBatchNewTask">
          新建任务导入
        </a-button>
        <a-button @click="closeBatchModal">取消</a-button>
      </div>
    </a-modal>

    <a-modal
      v-model:visible="importModalVisible"
      :title="importSource === 'batch' ? '选择未开始任务' : '导入客户到任务'"
      :width="720"
      :mask-closable="false"
      :footer="false"
      @cancel="closeImportModal"
    >
      <template v-if="importStep === 'select'">
        <a-alert type="info" class="import-alert">
          {{ candidateImportSummary }}
        </a-alert>

        <a-input-search
          v-model="candidateKeyword"
          size="small"
          placeholder="搜索任务名称"
          allow-clear
          class="candidate-search"
          @search="loadCandidates"
          @press-enter="loadCandidates"
        />

        <a-alert v-if="candidateError" type="error" class="import-alert">
          {{ candidateError }}
        </a-alert>

        <a-spin :loading="candidateLoading" class="candidate-spin">
          <div v-if="candidateTasks.length" class="candidate-list">
            <div
              v-for="task in candidateTasks"
              :key="task.id"
              class="candidate-item"
              :class="{ active: selectedTaskId === task.id }"
              @click="selectedTaskId = task.id"
            >
              <a-radio :model-value="selectedTaskId === task.id" />
              <div class="candidate-main">
                <div class="candidate-name">{{ task.name }}</div>
                <div class="candidate-meta">
                  话术：{{ task.dialog_flow_name || '-' }} · 创建：{{ task.create_time || '-' }}
                </div>
              </div>
              <a-tag color="blue" size="small">未开始</a-tag>
            </div>
          </div>
          <div v-else class="candidate-empty">
            <EmptyBlock />
            <span>暂无未开始任务，可以新建任务并导入</span>
          </div>
        </a-spin>

        <div class="import-modal-foot">
          <a-button v-if="importSource !== 'batch'" @click="openNewTaskForImport">
            新建任务并导入
          </a-button>
          <a-button
            type="primary"
            :loading="importStarting"
            :disabled="!selectedTaskId"
            @click="confirmImportExisting"
          >
            确认导入
          </a-button>
        </div>
      </template>

      <template v-else>
        <div class="progress-head">
          <div class="progress-head-main">
            <b>{{ importState?.task_name || '-' }}</b>
            <span class="muted">{{ importState?.file_name || '' }}</span>
          </div>
          <a-tag
            :color="IMPORT_STATUS_META[importState?.status]?.color || 'gray'"
            size="small"
          >
            {{ IMPORT_STATUS_META[importState?.status]?.label || importState?.status || '-' }}
          </a-tag>
        </div>

        <a-alert
          v-if="importState?.status === 'FAILED'"
          type="error"
          class="import-alert"
        >
          {{ importState.error || importState.message }}
        </a-alert>
        <a-alert
          v-else-if="importState?.status === 'DONE'"
          type="success"
          class="import-alert"
        >
          {{ importState.message }}
        </a-alert>

        <a-alert
          v-if="importState?.warnings?.length"
          type="warning"
          class="import-alert"
        >
          <div v-for="item in importState.warnings" :key="item">{{ item }}</div>
        </a-alert>

        <a-progress
          v-if="['PARSING', 'SUBMITTING'].includes(importState?.status)"
          :percent="importPercent"
          :show-text="false"
          class="import-progress"
        />

        <div class="import-stats">
          <div v-for="item in importStatItems" :key="item.label" class="import-stat">
            <span>{{ item.label }}</span>
            <b>{{ item.value }}</b>
          </div>
        </div>

        <div v-if="importState?.samples?.unmatched?.length" class="import-samples">
          <div class="samples-title">无有效号码，已跳过</div>
          <div
            v-for="item in importState.samples.unmatched"
            :key="`u-${item.row}`"
            class="sample-line"
          >
            第 {{ item.row }} 个客户 · {{ item.reason || '无有效号码' }}
          </div>
        </div>

        <div v-if="importState?.samples?.blocked?.length" class="import-samples">
          <div class="samples-title">命中黑名单/禁拨，已跳过</div>
          <div
            v-for="item in importState.samples.blocked"
            :key="`b-${item.row}`"
            class="sample-line"
          >
            第 {{ item.row }} 个客户 · {{ item.phone }} · {{ item.reason }}
          </div>
        </div>

        <div class="import-modal-foot">
          <span
            v-if="!['DONE', 'FAILED'].includes(importState?.status)"
            class="muted import-hint"
          >
            导入在后台执行，关闭窗口不会中断。
          </span>
          <a-button
            v-if="['DONE', 'FAILED'].includes(importState?.status)"
            type="primary"
            @click="closeImportModal"
          >
            关闭
          </a-button>
          <a-button v-else @click="closeImportModal">关闭窗口</a-button>
        </div>
      </template>
    </a-modal>

    <CallTaskForm
      v-model:visible="taskFormVisible"
      mode="create"
      :task="null"
      :options="taskOptions"
      @saved="onTaskCreated"
    />
  </div>
</template>

<style scoped>
.customer-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: calc(100vh - var(--header-height) - 32px);
  min-height: 560px;
}

.customer-body {
  flex: 1;
  min-height: 0;
  display: flex;
  gap: 16px;
}

.filter-bar {
  flex: none;
  padding: 14px 16px;
}

.filter-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px 16px;
}

.filter-keyword {
  grid-column: span 2;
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
.filter-item :deep(.arco-select),
.filter-item :deep(.arco-picker) {
  flex: 1;
  min-width: 0;
}

.filter-number {
  flex: 1;
  width: auto;
  min-width: 0;
}

.range-split {
  color: var(--text-4);
  font-size: 12px;
}

.filter-range {
  flex: 1;
  min-width: 0;
}

.filter-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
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

.list-head-title {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.selected-count {
  color: var(--primary);
  font-size: 12px;
  font-weight: 500;
}

.selection-tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.subject-check {
  flex: none;
}

.filter-import-actions {
  justify-content: flex-start;
}

.filter-actions {
  flex-wrap: wrap;
}

.import-alert {
  margin-bottom: 12px;
}

.batch-filter-grid {
  padding-bottom: 12px;
  margin-bottom: 12px;
  border-bottom: 1px solid var(--border-light);
}

.batch-filter-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-bottom: 12px;
}

.batch-stale-tip {
  margin: -4px 0 10px;
}

.batch-preview-spin {
  display: block;
  min-height: 120px;
}

.batch-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 12px;
}

.batch-summary-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border-radius: 4px;
  background: #f7f8fa;
  font-size: 12px;
}

.batch-summary-item span {
  color: var(--text-3);
}

.batch-summary-item b {
  color: var(--text-1);
  font-size: 18px;
}

.batch-sample {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--border-light);
  color: var(--text-2);
  font-size: 12px;
}

.batch-sample:last-child {
  border-bottom: none;
}

.batch-sample b {
  min-width: 140px;
  color: var(--text-1);
  font-weight: 500;
}

.batch-limit {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
  font-size: 12px;
}

.batch-limit-input {
  width: 140px;
}

.candidate-search {
  margin-bottom: 12px;
}

.candidate-spin {
  display: block;
  min-height: 160px;
}

.candidate-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 360px;
  overflow-y: auto;
}

.candidate-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius);
  cursor: pointer;
}

.candidate-item.active {
  border-color: #bedaff;
  background: var(--primary-light);
}

.candidate-main {
  flex: 1;
  min-width: 0;
}

.candidate-name {
  color: var(--text-1);
  font-size: 13px;
  font-weight: 500;
}

.candidate-meta {
  margin-top: 4px;
  color: var(--text-3);
  font-size: 12px;
}

.candidate-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 30px 0;
  color: var(--text-3);
  font-size: 12px;
}

.import-modal-foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 18px;
}

.import-hint {
  margin-right: auto;
}

.progress-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.progress-head-main {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.progress-head-main b {
  font-size: 14px;
  word-break: break-all;
}

.import-progress {
  margin-bottom: 14px;
}

.import-stats {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
}

.import-stat {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border-radius: 4px;
  background: #f7f8fa;
  font-size: 12px;
}

.import-stat span {
  color: var(--text-3);
}

.import-stat b {
  color: var(--text-1);
  font-size: 18px;
}

.import-samples {
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 4px;
  background: #f7f8fa;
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

@media (max-width: 1200px) {
  .filter-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .filter-keyword {
    grid-column: span 2;
  }

  .list-panel {
    width: 330px;
    flex-basis: 330px;
  }
}

@media (max-width: 900px) {
  .customer-page {
    height: auto;
  }

  .customer-body {
    flex-direction: column;
  }

  .filter-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .filter-keyword {
    grid-column: span 1;
  }

  .filter-actions {
    justify-content: flex-start;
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

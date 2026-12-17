<script setup>
import { computed, onMounted, ref } from 'vue'
import { IconQuestionCircle } from '@arco-design/web-vue/es/icon'
import {
  fetchBusinessLocation,
  fetchBusinessOptions,
  fetchBusinessProvinces
} from '../api/businessAnalysis'
import './businessAnalysis.css'

const MAX_SPAN_DAYS = 89

const pad = (n) => String(n).padStart(2, '0')
const fmtDate = (value) => `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`
const addDays = (value, days) => {
  const next = new Date(value)
  next.setDate(next.getDate() + days)
  return next
}
const recentRange = (days) => {
  const now = new Date()
  return [fmtDate(addDays(now, -(days - 1))), fmtDate(now)]
}

const scope = ref('province')
const provinces = ref([])
const province = ref('')

const filterTypes = [
  { value: 'STATS_CALL_JOB', label: '任务名' },
  { value: 'STATS_DIALOG_FLOW', label: 'BOT名' }
]
const filterType = ref('STATS_CALL_JOB')
const tasks = ref([])
const bots = ref([])
const taskId = ref('')
const botId = ref('')

const quickDays = ref(7)
const dateRange = ref(recentRange(7))
const pickerStart = ref(null)

const loading = ref(false)
const error = ref('')
const data = ref(null)

const provinceOptions = computed(() =>
  provinces.value.map((item) => ({ value: item.province, label: item.name }))
)
const objectOptions = computed(() => {
  const list = filterType.value === 'STATS_CALL_JOB' ? tasks.value : bots.value
  return list.map((item) => ({ value: item.id, label: item.name }))
})
const objectValue = computed(() =>
  filterType.value === 'STATS_CALL_JOB' ? taskId.value : botId.value
)
const rows = computed(() =>
  (data.value?.rows || []).map((row, index) => ({
    ...row,
    row_key: `${row.province || ''}-${row.city || ''}-${index}`
  }))
)

const columns = computed(() => [
  { title: '手机号归属地', slotName: 'regionCell', width: 220 },
  { title: '归属地占比', slotName: 'locationRateCell', width: 200, align: 'center' },
  { title: '外呼客户数（位）', dataIndex: 'task_total_completed', width: 200, align: 'center' },
  {
    title: '归属地接听率',
    slotName: 'answeredRateCell',
    titleSlotName: 'answeredRateTitle',
    width: 230,
    align: 'center'
  },
  {
    title: '归属地意向转化率(A和B)',
    slotName: 'abRateCell',
    titleSlotName: 'abRateTitle',
    width: 260,
    align: 'center'
  }
])

function currentStatsId() {
  return filterType.value === 'STATS_CALL_JOB' ? taskId.value : botId.value
}

async function loadOptions() {
  try {
    const res = await fetchBusinessOptions()
    tasks.value = res.tasks || []
    bots.value = res.bots || []
    if (!taskId.value && tasks.value.length) taskId.value = tasks.value[0].id
    if (!botId.value && bots.value.length) botId.value = bots.value[0].id
  } catch {
    tasks.value = []
    bots.value = []
  }
}

async function loadProvinces() {
  try {
    const res = await fetchBusinessProvinces()
    provinces.value = res.items || []
    if (!province.value && provinces.value.length) {
      province.value = provinces.value[0].province
    }
  } catch {
    provinces.value = []
  }
}

async function load() {
  if (!Array.isArray(dateRange.value) || dateRange.value.length !== 2) return
  loading.value = true
  error.value = ''
  try {
    data.value = await fetchBusinessLocation({
      statsDim: filterType.value,
      statsId: currentStatsId(),
      startDate: dateRange.value[0],
      endDate: dateRange.value[1],
      scope: scope.value,
      province: scope.value === 'city' ? province.value : ''
    })
  } catch (err) {
    error.value = err.message || '商机分析数据获取失败'
    data.value = null
  } finally {
    loading.value = false
  }
}

async function onScopeChange(next) {
  if (scope.value === next) return
  scope.value = next
  if (next === 'city' && !province.value) {
    await loadProvinces()
  }
  load()
}

function onTypeChange(value) {
  filterType.value = value
  if (filterType.value === 'STATS_DIALOG_FLOW' && !botId.value && bots.value.length) {
    botId.value = bots.value[0].id
  }
  load()
}

function onObjectChange(value) {
  const next = value === undefined || value === null ? '' : String(value)
  if (filterType.value === 'STATS_CALL_JOB') taskId.value = next
  else botId.value = next
  load()
}

function setQuick(days) {
  quickDays.value = days
  dateRange.value = recentRange(days)
  pickerStart.value = null
  load()
}

function onDateChange() {
  quickDays.value = 0
  pickerStart.value = null
  load()
}

function onSelect(_values, selectedDates) {
  if (Array.isArray(selectedDates) && selectedDates.length === 1 && selectedDates[0]) {
    pickerStart.value = selectedDates[0]
  } else {
    pickerStart.value = null
  }
}

function onPopupVisible(visible) {
  if (visible) pickerStart.value = null
}

function disabledDate(current) {
  if (!pickerStart.value || !current) return false
  return (current.getTime() - pickerStart.value.getTime()) / 86400000 > MAX_SPAN_DAYS
}

function rateText(value) {
  return Number(value) ? `${value}%` : '--'
}

onMounted(async () => {
  await Promise.all([loadOptions(), loadProvinces()])
  load()
})
</script>

<template>
  <div class="biz-pane">
    <div class="biz-mode-group">
      <span
        class="mode-btn"
        :class="{ active: scope === 'province' }"
        @click="onScopeChange('province')"
      >按省份分析</span>
      <span
        class="mode-btn"
        :class="{ active: scope === 'city' }"
        @click="onScopeChange('city')"
      >按城市分析</span>
    </div>

    <div class="biz-filter">
      <div v-if="scope === 'city'" class="biz-filter-item">
        <span class="biz-filter-label">所属省份:</span>
        <a-select
          v-model="province"
          :options="provinceOptions"
          size="small"
          class="biz-province-select"
          placeholder="请选择省份"
          @change="load"
        />
      </div>

      <div class="biz-filter-item biz-filter-combo">
        <a-select
          :model-value="filterType"
          :options="filterTypes"
          size="small"
          class="biz-type-select"
          @change="onTypeChange"
        />
        <a-select
          :model-value="objectValue"
          :options="objectOptions"
          size="small"
          allow-search
          clearable
          class="biz-object-select"
          :placeholder="filterType === 'STATS_CALL_JOB' ? '选择任务' : '选择BOT'"
          @change="onObjectChange"
        />
      </div>

      <a-radio-group
        :model-value="quickDays"
        type="button"
        class="quick-group"
        @change="setQuick"
      >
        <a-radio :value="7">近7天</a-radio>
        <a-radio :value="15">近15天</a-radio>
        <a-radio :value="30">近30天</a-radio>
      </a-radio-group>

      <a-range-picker
        v-model="dateRange"
        value-format="YYYY-MM-DD"
        format="YYYY-MM-DD"
        size="small"
        class="biz-date-range"
        :disabled-date="disabledDate"
        @select="onSelect"
        @popup-visible-change="onPopupVisible"
        @change="onDateChange"
      />
    </div>

    <a-alert v-if="error" type="error" closable class="biz-alert" @close="error = ''">
      {{ error }}
    </a-alert>

    <a-table
      class="biz-table"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="false"
      :bordered="false"
      row-key="row_key"
    >
      <template #regionCell="{ record }">
        {{ (scope === 'city' ? record.city : record.province) || '--' }}
      </template>

      <template #locationRateCell="{ record }">
        {{ rateText(record.location_rate) }}
      </template>

      <template #answeredRateCell="{ record }">
        {{ rateText(record.answered_call_rate) }}
      </template>

      <template #abRateCell="{ record }">
        {{ rateText(record.intent_level_ab_rate) }}
      </template>

      <template #answeredRateTitle>
        <span class="biz-header-tip">
          <span>归属地接听率</span>
          <a-tooltip content="号码归属地接听率=所在归属地已接通的数量/已外呼该归属地的通话数">
            <IconQuestionCircle class="biz-tip-icon" />
          </a-tooltip>
        </span>
      </template>

      <template #abRateTitle>
        <span class="biz-header-tip">
          <span>归属地意向转化率(A和B)</span>
          <a-tooltip content="号码归属地意向转化率=归属地意向为A和B客户的数量/已接通的该归属地的客户数">
            <IconQuestionCircle class="biz-tip-icon" />
          </a-tooltip>
        </span>
      </template>

      <template #empty>
        <div class="biz-table-empty">暂无数据</div>
      </template>
    </a-table>
  </div>
</template>

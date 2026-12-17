<script setup>
import { computed, onMounted, ref } from 'vue'
import { IconQuestionCircle } from '@arco-design/web-vue/es/icon'
import { fetchBusinessHourly, fetchBusinessOptions } from '../api/businessAnalysis'
import './businessAnalysis.css'

const MAX_SPAN_DAYS = 29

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

const filterTypes = [
  { value: 'STATS_CALL_JOB', label: '任务名' },
  { value: 'STATS_DIALOG_FLOW', label: 'BOT名' },
  { value: 'STATS_CALL_LINE', label: '线路名' }
]
const filterType = ref('STATS_CALL_JOB')
const tasks = ref([])
const bots = ref([])
const lines = ref([])
const taskId = ref('')
const botId = ref('')
const lineId = ref('')
const analysisInfoType = ref('CALL')

const quickDays = ref(7)
const dateRange = ref(recentRange(7))
const pickerStart = ref(null)

const loading = ref(false)
const error = ref('')
const data = ref(null)

const objectOptions = computed(() => {
  let list = tasks.value
  if (filterType.value === 'STATS_DIALOG_FLOW') list = bots.value
  if (filterType.value === 'STATS_CALL_LINE') list = lines.value
  return list.map((item) => ({ value: item.id, label: item.name }))
})
const objectValue = computed({
  get: () => {
    if (filterType.value === 'STATS_DIALOG_FLOW') return botId.value
    if (filterType.value === 'STATS_CALL_LINE') return lineId.value
    return taskId.value
  },
  set: (value) => {
    const next = value === undefined || value === null ? '' : String(value)
    if (filterType.value === 'STATS_DIALOG_FLOW') botId.value = next
    else if (filterType.value === 'STATS_CALL_LINE') lineId.value = next
    else taskId.value = next
  }
})

const unitChar = computed(() => (analysisInfoType.value === 'CUSTOMER' ? '位' : '通'))
const rows = computed(() => data.value?.rows || [])
const maxes = computed(() => data.value?.maxes || {})
const firstTag = computed(() => data.value?.first_tag || '--')
const secondTag = computed(() => data.value?.second_tag || '--')

const columns = computed(() => [
  { title: '时间段', dataIndex: 'label', width: 200 },
  { title: `外呼总数(${unitChar.value})`, slotName: 'callCell', width: 220, align: 'center' },
  { title: `接听总数(${unitChar.value})`, slotName: 'answerCallCell', width: 220, align: 'center' },
  { title: '接听率（%）', slotName: 'answerRateCell', width: 200, align: 'center' },
  { title: '平均通话时长（s）', slotName: 'avgDurationCell', width: 220, align: 'center' },
  {
    title: `重点${analysisInfoType.value === 'CUSTOMER' ? '客户' : '通话'}占比（%）`,
    slotName: 'abRateCell',
    titleSlotName: 'abRateTitle',
    width: 240,
    align: 'center'
  }
])

function currentStatsId() {
  if (filterType.value === 'STATS_DIALOG_FLOW') return botId.value
  if (filterType.value === 'STATS_CALL_LINE') return lineId.value
  return taskId.value
}

function firstIdOf(type) {
  if (type === 'STATS_DIALOG_FLOW') return bots.value[0]?.id || ''
  if (type === 'STATS_CALL_LINE') return lines.value[0]?.id || ''
  return tasks.value[0]?.id || ''
}

async function loadOptions() {
  try {
    const res = await fetchBusinessOptions()
    tasks.value = res.tasks || []
    bots.value = res.bots || []
    lines.value = res.lines || []
    taskId.value = tasks.value[0]?.id || ''
    botId.value = bots.value[0]?.id || ''
    lineId.value = lines.value[0]?.id || ''
  } catch {
    tasks.value = []
    bots.value = []
    lines.value = []
  }
}

async function load() {
  if (!Array.isArray(dateRange.value) || dateRange.value.length !== 2) return
  const statsId = currentStatsId()
  if (!statsId) {
    data.value = null
    error.value = ''
    return
  }
  loading.value = true
  error.value = ''
  try {
    data.value = await fetchBusinessHourly({
      statsDim: filterType.value,
      statsId,
      startDate: dateRange.value[0],
      endDate: dateRange.value[1],
      analysisInfoType: analysisInfoType.value
    })
  } catch (err) {
    error.value = err.message || '商机分析数据获取失败'
    data.value = null
  } finally {
    loading.value = false
  }
}

function onTypeChange(value) {
  filterType.value = value
  if (!currentStatsId()) {
    const fallback = firstIdOf(value)
    if (value === 'STATS_DIALOG_FLOW') botId.value = fallback
    else if (value === 'STATS_CALL_LINE') lineId.value = fallback
    else taskId.value = fallback
  }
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

function isMax(record, field) {
  const value = Number(record[field]) || 0
  return value !== 0 && value === Number(maxes.value[field] || 0)
}

onMounted(async () => {
  await loadOptions()
  load()
})
</script>

<template>
  <div class="biz-pane">
    <div class="biz-filter">
      <div class="biz-filter-item biz-filter-combo">
        <a-select
          :model-value="filterType"
          :options="filterTypes"
          size="small"
          class="biz-type-select"
          @change="onTypeChange"
        />
        <a-select
          v-model="objectValue"
          :options="objectOptions"
          size="small"
          allow-search
          class="biz-object-select"
          placeholder="选择任务"
          @change="load"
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

      <div class="biz-filter-item">
        <span class="biz-filter-label">统计维度:</span>
        <a-radio-group
          v-model="analysisInfoType"
          type="button"
          class="dim-group"
          @change="load"
        >
          <a-radio value="CUSTOMER">客户</a-radio>
          <a-radio value="CALL">通话</a-radio>
        </a-radio-group>
        <a-tooltip>
          <template #content>
            <div>
              以客户维度统计，系统将以最后一次客户通话的数据作为依据进行统计。
              <br />
              以通话维度统计，系统将以每通通话数据作为依据进行统计。
            </div>
          </template>
          <IconQuestionCircle class="biz-tip-icon" />
        </a-tooltip>
      </div>

      <div class="biz-max-note">
        <span class="max-num">12.34</span>
        <span>表示当日最大值</span>
      </div>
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
      row-key="hour"
    >
      <template #callCell="{ record }">
        <template v-if="record.call === 0">--</template>
        <a-tooltip v-else-if="isMax(record, 'call')" content="外呼总数最多时段">
          <span class="max-number">{{ record.call }}</span>
        </a-tooltip>
        <span v-else>{{ record.call }}</span>
      </template>

      <template #answerCallCell="{ record }">
        <template v-if="record.call === 0">--</template>
        <a-tooltip v-else-if="isMax(record, 'answer_call')" content="接听总数最多时段">
          <span class="max-number">{{ record.answer_call }}</span>
        </a-tooltip>
        <span v-else>{{ record.answer_call }}</span>
      </template>

      <template #answerRateCell="{ record }">
        <template v-if="record.call === 0">--</template>
        <a-tooltip v-else-if="isMax(record, 'answer_rate')" content="接听率最高时段">
          <span class="max-number">{{ record.answer_rate }}</span>
        </a-tooltip>
        <span v-else>{{ record.answer_rate }}</span>
      </template>

      <template #avgDurationCell="{ record }">
        <template v-if="record.call === 0">--</template>
        <a-tooltip v-else-if="isMax(record, 'avg_duration')" content="平均通话时长最长时段">
          <span class="max-number">{{ record.avg_duration }}</span>
        </a-tooltip>
        <span v-else>{{ record.avg_duration }}</span>
      </template>

      <template #abRateCell="{ record }">
        <template v-if="record.call === 0">--</template>
        <a-tooltip v-else-if="isMax(record, 'ab_rate')" content="重点关注客户占比最高时段">
          <span class="max-number">{{ record.ab_rate }}%</span>
        </a-tooltip>
        <span v-else>{{ record.ab_rate }}%</span>
      </template>

      <template #abRateTitle>
        <span class="biz-header-tip">
          <span>重点{{ analysisInfoType === 'CUSTOMER' ? '客户' : '通话' }}占比（%）</span>
          <a-tooltip>
            <template #content>
              重点关注客户意向为“{{ firstTag }}”“{{ secondTag }}”
            </template>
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

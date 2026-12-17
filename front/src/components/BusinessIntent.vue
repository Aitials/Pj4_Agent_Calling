<script setup>
import { computed, onMounted, ref } from 'vue'
import EChart from './EChart.vue'
import BusinessWordCloud from './BusinessWordCloud.vue'
import { fetchBusinessIntent, fetchBusinessOptions } from '../api/businessAnalysis'
import './businessAnalysis.css'

const MAX_SPAN_DAYS = 89
const PALETTE = [
  '#5b8ff9', '#61ddaa', '#65789b', '#f6bd16', '#7262fd', '#78d3f8', '#9661bc',
  '#f6903d', '#008685', '#f08bb4', '#4ea8de', '#b37feb', '#ff9d4d', '#5ad8a6'
]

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
const concernMode = ref('top10')

const taskOptions = computed(() => [
  { value: '', label: '全部任务' },
  ...tasks.value.map((item) => ({ value: item.id, label: item.name }))
])
const botOptions = computed(() =>
  bots.value.map((item) => ({ value: item.id, label: item.name }))
)
const objectOptions = computed(() =>
  filterType.value === 'STATS_CALL_JOB' ? taskOptions.value : botOptions.value
)
const objectValue = computed({
  get: () => (filterType.value === 'STATS_CALL_JOB' ? taskId.value : botId.value),
  set: (value) => {
    const next = value === undefined || value === null ? '' : String(value)
    if (filterType.value === 'STATS_CALL_JOB') taskId.value = next
    else botId.value = next
  }
})

const tags = computed(() => data.value?.tags || [])
const dates = computed(() =>
  (data.value?.dates || []).map((item) => String(item).replace(/-/g, '/'))
)
const hasIntentData = computed(() =>
  (data.value?.intent_series || []).some(
    (item) => Array.isArray(item.data) && item.data.length > 0
  )
)
const abSeries = computed(() => data.value?.ab_series || [])
const hasAbData = computed(() =>
  abSeries.value.some((item) => (item.data || []).some((value) => Number(value) > 0))
)

const axisLabel = { fontSize: 12, color: '#8c93a2' }
const axisLine = {
  lineStyle: { color: 'rgba(180, 185, 198, 0.35)', type: 'dashed' }
}

const intentOption = computed(() => {
  const seriesMap = new Map(
    (data.value?.intent_series || []).map((item) => [String(item.code), item])
  )
  return {
    color: PALETTE,
    tooltip: { trigger: 'axis' },
    legend: {
      type: 'scroll',
      top: 10,
      left: 16,
      right: 16,
      align: 'left',
      pageButtonPosition: 'end',
      icon: 'rect',
      itemWidth: 12,
      itemHeight: 2,
      itemGap: 20,
      data: tags.value.map((tag) => tag.name),
      textStyle: { fontSize: 12, color: '#8c93a2', lineHeight: 14 }
    },
    grid: { left: 20, right: 100, bottom: 20, top: 70, containLabel: true },
    xAxis: {
      name: '日期',
      type: 'category',
      nameTextStyle: { fontSize: 14, color: '#8C93A2' },
      axisTick: { show: false },
      axisLabel: { ...axisLabel, margin: 16 },
      axisLine,
      data: dates.value
    },
    yAxis: {
      name: '客户数量（位）',
      type: 'value',
      nameTextStyle: { align: 'left', fontSize: 14, color: '#8C93A2' },
      minInterval: 1,
      axisTick: { show: false },
      axisLabel,
      axisLine: { lineStyle: { color: '#fff' } },
      splitLine: {
        lineStyle: { color: 'rgba(180, 185, 198, 0.5)', type: 'dashed' }
      },
      splitArea: { areaStyle: { color: ['#fff'] } },
      scale: false
    },
    series: tags.value.map((tag, index) => {
      const hit = seriesMap.get(String(tag.code))
      return {
        name: tag.name,
        type: 'line',
        smooth: false,
        symbol: 'circle',
        symbolSize: 1,
        color: PALETTE[index % PALETTE.length],
        data: hit?.data || []
      }
    })
  }
})

const abOption = computed(() => ({
  color: ['#1890FF', '#36CFC9'],
  tooltip: { trigger: 'axis' },
  legend: {
    top: 10,
    right: 20,
    itemGap: 36,
    data: abSeries.value.map((item) => item.name),
    textStyle: { fontSize: 12, color: '#8c93a2' }
  },
  grid: { left: 20, right: 50, bottom: 20, top: 60, containLabel: true },
  xAxis: {
    type: 'category',
    axisTick: { show: false },
    axisLabel: { ...axisLabel, margin: 16 },
    axisLine,
    data: dates.value
  },
  yAxis: {
    name: '客户占比（%）',
    type: 'value',
    nameTextStyle: { align: 'left', fontSize: 14, color: '#8C93A2' },
    minInterval: 1,
    axisTick: { show: false },
    axisLabel,
    axisLine: { show: false },
    splitLine: {
      lineStyle: { color: 'rgba(180, 185, 198, 0.5)', type: 'dashed' }
    },
    splitArea: { areaStyle: { color: ['#fff'] } }
  },
  series: abSeries.value.slice(0, 2).map((item, index) => ({
    name: item.name,
    type: 'bar',
    stack: '客户',
    smooth: true,
    barWidth: 22,
    barGap: '5%',
    itemStyle: { borderRadius: [2, 2, 0, 0] },
    color: index === 0 ? '#1890FF' : '#36CFC9',
    data: item.data || []
  }))
}))

const concerns = computed(() => data.value?.concerns || [])
const topConcerns = computed(() => concerns.value.slice(0, 10))
const maxConcern = computed(() =>
  Math.max(1, ...concerns.value.map((item) => Number(item.value) || 0))
)

function concernPercent(item) {
  const ratio = (Number(item.value) || 0) / maxConcern.value
  return Math.round(ratio * 10000) / 100
}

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

async function load() {
  if (!Array.isArray(dateRange.value) || dateRange.value.length !== 2) return
  loading.value = true
  error.value = ''
  try {
    data.value = await fetchBusinessIntent({
      statsDim: filterType.value,
      statsId: currentStatsId(),
      startDate: dateRange.value[0],
      endDate: dateRange.value[1]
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
  if (filterType.value === 'STATS_DIALOG_FLOW' && !botId.value && bots.value.length) {
    botId.value = bots.value[0].id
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
    </div>

    <a-alert v-if="error" type="error" closable class="biz-alert" @close="error = ''">
      {{ error }}
    </a-alert>

    <div class="biz-cards-row">
      <section class="biz-panel biz-col-main">
        <div class="biz-panel-head">
          <span class="biz-panel-title">客户意向分布</span>
        </div>
        <div class="biz-panel-body">
          <EChart v-if="hasIntentData" :option="intentOption" :height="450" />
          <div v-else class="biz-empty">暂无数据</div>
        </div>
      </section>

      <section class="biz-panel biz-col-side">
        <div class="biz-panel-head">
          <span class="biz-panel-title">客户关注点</span>
          <div v-if="concerns.length" class="biz-concern-filter">
            <span
              class="concern-btn"
              :class="{ active: concernMode === 'top10' }"
              @click="concernMode = 'top10'"
            >前十</span>
            <span class="concern-line"></span>
            <span
              class="concern-btn"
              :class="{ active: concernMode === 'all' }"
              @click="concernMode = 'all'"
            >全部</span>
          </div>
        </div>
        <div class="biz-panel-body">
          <div v-if="!concerns.length" class="biz-empty">暂无数据</div>
          <div v-else-if="concernMode === 'top10'" class="biz-concern-list">
            <div
              v-for="item in topConcerns"
              :key="item.name"
              class="biz-concern-item"
            >
              <span class="biz-concern-label" :title="item.name">{{ item.name }}</span>
              <div class="biz-concern-progress">
                <div
                  class="biz-concern-bar"
                  :style="{ width: `${concernPercent(item)}%` }"
                ></div>
                <span
                  class="biz-concern-count"
                  :style="{ left: `calc(${concernPercent(item)}% + 6px)` }"
                >{{ item.value }}</span>
              </div>
            </div>
          </div>
          <BusinessWordCloud v-else :items="concerns" />
        </div>
      </section>
    </div>

    <div class="biz-cards-row biz-ab-row">
      <section class="biz-panel biz-col-main">
        <div class="biz-panel-head">
          <span class="biz-panel-title">A/B类客户占比</span>
        </div>
        <div class="biz-panel-body">
          <EChart v-if="hasAbData" :option="abOption" :height="420" />
          <div v-else class="biz-empty">暂无数据</div>
        </div>
      </section>
    </div>
  </div>
</template>

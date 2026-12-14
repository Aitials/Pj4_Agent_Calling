<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import EChart from './EChart.vue'
import { fetchCallStatsCharts } from '../api/callStats'

const props = defineProps({
  dimension: { type: String, default: 'customer' },
  startDate: { type: String, default: '' },
  endDate: { type: String, default: '' },
  taskId: { type: String, default: '' },
  planId: { type: String, default: '' }
})

const loading = ref(false)
const error = ref('')
const data = ref(null)

const unit = computed(() => data.value?.unit || '位')
const charts = computed(() => data.value?.charts || {})

const hasSeries = computed(() => (charts.value.outbound?.dates || []).length > 0)
const hasStatus = computed(() =>
  (charts.value.call_status?.items || []).some((item) => Number(item.value) > 0)
)
const hasRound = computed(() =>
  (charts.value.chat_round?.items || []).some((item) => Number(item.value) > 0)
)

const axisLabel = { fontSize: 11, color: '#8c93a2' }
const legendStyle = { bottom: 0, itemWidth: 10, itemHeight: 10, textStyle: { fontSize: 12 } }

// 数据全为 0 时一知默认会出现 0.2/0.4 这种小数刻度，这里锁成整数刻度
function countAxis(values) {
  const hasValue = (values || []).some((value) => Number(value) > 0)
  return hasValue ? { minInterval: 1 } : { max: 1, interval: 1 }
}

const outboundOption = computed(() => ({
  color: ['#0074ff', '#2ec7c9'],
  tooltip: { trigger: 'axis' },
  legend: { ...legendStyle, data: (charts.value.outbound?.series || []).map((item) => item.name) },
  grid: { left: 48, right: 20, top: 40, bottom: 56 },
  xAxis: {
    type: 'category',
    data: charts.value.outbound?.dates || [],
    axisLabel,
    axisLine: { lineStyle: { color: '#e5e6eb' } },
    axisTick: { show: false }
  },
  yAxis: {
    type: 'value',
    name: `客户数量（${unit.value}）`,
    nameTextStyle: { fontSize: 11, color: '#8c93a2', padding: [0, 0, 8, 0] },
    ...countAxis(
      (charts.value.outbound?.series || []).reduce((all, item) => all.concat(item.data || []), [])
    ),
    axisLabel,
    splitLine: { lineStyle: { color: '#f2f3f5' } }
  },
  series: (charts.value.outbound?.series || []).map((item) => ({
    name: item.name,
    type: 'line',
    smooth: true,
    symbol: 'none',
    areaStyle: { opacity: 0.08 },
    data: item.data
  }))
}))

const answerRateOption = computed(() => ({
  color: ['#0074ff'],
  tooltip: { trigger: 'axis', valueFormatter: (value) => `${value}%` },
  grid: { left: 48, right: 20, top: 40, bottom: 40 },
  xAxis: {
    type: 'category',
    data: charts.value.answer_rate?.dates || [],
    axisLabel,
    axisLine: { lineStyle: { color: '#e5e6eb' } },
    axisTick: { show: false }
  },
  yAxis: {
    type: 'value',
    name: '接听率（%）',
    nameTextStyle: { fontSize: 11, color: '#8c93a2', padding: [0, 0, 8, 0] },
    ...countAxis(charts.value.answer_rate?.data || []),
    axisLabel,
    splitLine: { lineStyle: { color: '#f2f3f5' } }
  },
  series: [
    {
      name: '接听率',
      type: 'line',
      smooth: true,
      symbol: 'none',
      data: charts.value.answer_rate?.data || []
    }
  ]
}))

const durationOption = computed(() => ({
  color: ['#0074ff', '#2ec7c9'],
  tooltip: { trigger: 'axis' },
  legend: { ...legendStyle, data: ['总通话时长', '平均通话时长'] },
  grid: { left: 48, right: 48, top: 40, bottom: 56 },
  xAxis: {
    type: 'category',
    data: charts.value.duration?.dates || [],
    axisLabel,
    axisLine: { lineStyle: { color: '#e5e6eb' } },
    axisTick: { show: false }
  },
  yAxis: [
    {
      type: 'value',
      name: '总通话时长（s）',
      nameTextStyle: { fontSize: 11, color: '#8c93a2', padding: [0, 0, 8, 0] },
      ...countAxis(charts.value.duration?.total || []),
      axisLabel,
      splitLine: { lineStyle: { color: '#f2f3f5' } }
    },
    {
      type: 'value',
      name: '平均时长（s）',
      nameTextStyle: { fontSize: 11, color: '#8c93a2', padding: [0, 0, 8, 0] },
      axisLabel,
      splitLine: { show: false }
    }
  ],
  series: [
    { name: '总通话时长', type: 'bar', barMaxWidth: 18, data: charts.value.duration?.total || [] },
    {
      name: '平均通话时长',
      type: 'line',
      yAxisIndex: 1,
      smooth: true,
      symbol: 'none',
      data: charts.value.duration?.average || []
    }
  ]
}))

function itemsOption(items, name, unitText, rotate) {
  return {
    color: ['#0074ff'],
    tooltip: { trigger: 'axis' },
    grid: { left: 48, right: 20, top: 40, bottom: rotate ? 70 : 40 },
    xAxis: {
      type: 'category',
      data: (items || []).map((item) => item.name),
      axisLabel: rotate ? { ...axisLabel, rotate } : axisLabel,
      axisLine: { lineStyle: { color: '#e5e6eb' } },
      axisTick: { show: false }
    },
    yAxis: {
      type: 'value',
      name: `${name}（${unitText}）`,
      nameTextStyle: { fontSize: 11, color: '#8c93a2', padding: [0, 0, 8, 0] },
      ...countAxis((items || []).map((item) => item.value)),
      axisLabel,
      splitLine: { lineStyle: { color: '#f2f3f5' } }
    },
    series: [
      {
        name,
        type: 'bar',
        barMaxWidth: 26,
        data: (items || []).map((item) => item.value)
      }
    ]
  }
}

const callStatusOption = computed(() => itemsOption(charts.value.call_status?.items, '客户数量', unit.value, 30))
const chatRoundOption = computed(() => itemsOption(charts.value.chat_round?.items, '客户数量', unit.value, 0))

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await fetchCallStatsCharts({
      dimension: props.dimension,
      startDate: props.startDate,
      endDate: props.endDate,
      taskId: props.taskId,
      planId: props.planId
    })
  } catch (err) {
    error.value = err.message || '通话数据统计获取失败'
    data.value = null
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.dimension, props.startDate, props.endDate, props.taskId, props.planId],
  load
)

onMounted(load)
</script>

<template>
  <div class="charts-wrap" :class="{ loading }">
    <a-alert v-if="error" type="error" closable class="charts-alert" @close="error = ''">
      {{ error }}
    </a-alert>

    <div class="charts-grid">
      <section class="chart-card">
        <div class="chart-title">外呼数据</div>
        <div v-if="hasSeries" class="chart-body">
          <EChart :option="outboundOption" :height="376" />
        </div>
        <div v-else class="chart-empty">暂无数据</div>
      </section>

      <section class="chart-card">
        <div class="chart-title">接听率</div>
        <div v-if="hasSeries" class="chart-body">
          <EChart :option="answerRateOption" :height="376" />
        </div>
        <div v-else class="chart-empty">暂无数据</div>
      </section>

      <section class="chart-card">
        <div class="chart-title">通话时长</div>
        <div v-if="hasSeries" class="chart-body">
          <EChart :option="durationOption" :height="376" />
        </div>
        <div v-else class="chart-empty">暂无数据</div>
      </section>

      <section class="chart-card">
        <div class="chart-title">通话状态</div>
        <div v-if="hasStatus" class="chart-body">
          <EChart :option="callStatusOption" :height="376" />
        </div>
        <div v-else class="chart-empty">暂无数据</div>
      </section>

      <section class="chart-card">
        <div class="chart-title">对话轮次</div>
        <div v-if="hasRound" class="chart-body">
          <EChart :option="chatRoundOption" :height="376" />
        </div>
        <div v-else class="chart-empty">暂无数据</div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.charts-wrap {
  position: relative;
}

.charts-alert {
  margin-bottom: 12px;
}

.charts-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.chart-card {
  display: flex;
  flex-direction: column;
  height: 448px;
  background: #fff;
  border: 1px solid #f0f1f4;
  border-radius: 6px;
  overflow: hidden;
}

.chart-title {
  flex: none;
  height: 55px;
  line-height: 55px;
  padding-left: 16px;
  color: #2e3846;
  font-size: 14px;
  font-weight: 600;
  border-bottom: 1px solid #f2f3f5;
}

.chart-body {
  flex: 1;
  min-height: 0;
  padding: 0 8px 4px;
}

.chart-empty {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #8c93a2;
  font-size: 13px;
}

@media (max-width: 1200px) {
  .charts-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import EChart from '../components/EChart.vue'
import EmptyBlock from '../components/EmptyBlock.vue'
import { fetchUsageDaily, fetchUsageLogs, fetchUsageOverview } from '../api/tokenUsage'

const pad = (n) => String(n).padStart(2, '0')
const fmtDay = (value) => `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`
const addDays = (value, days) => {
  const next = new Date(value)
  next.setDate(next.getDate() + days)
  return next
}

const overview = ref(null)
const rows = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(20)
const scene = ref('')
const loading = ref(false)
const error = ref('')

const today = new Date()
const chartRange = ref([fmtDay(addDays(today, -6)), fmtDay(today)])
const daily = ref({ days: [], scene_totals: {} })
const chartLoading = ref(false)

const sceneMeta = [
  { key: 'feishu', label: '飞书', color: '#165DFF', tag: 'blue' },
  { key: 'wecom', label: '企业微信', color: '#00B42A', tag: 'green' },
  { key: 'dingtalk', label: '钉钉', color: '#FF7D00', tag: 'orange' },
  { key: 'cli', label: '命令行', color: '#86909C', tag: 'gray' },
  { key: 'analyzer', label: '客户分析', color: '#722ED1', tag: 'purple' }
]

const sceneOptions = [
  { value: '', label: '全部场景' },
  ...sceneMeta.map((item) => ({ value: item.key, label: item.label }))
]

const sceneColors = Object.fromEntries(sceneMeta.map((item) => [item.key, item.tag]))

const fmtNum = (value) => Number(value || 0).toLocaleString('zh-CN')
const percent = computed(() => Number(overview.value?.percent || 0))

const dailyDays = computed(() => daily.value?.days || [])
const dailyTotal = computed(() =>
  dailyDays.value.reduce((sum, item) => sum + Number(item.total || 0), 0)
)

const compact = (value) => {
  const n = Number(value || 0)
  if (n >= 10000) return `${(n / 10000).toFixed(n >= 100000 ? 0 : 1)}万`
  return String(Math.round(n))
}

const chartOption = computed(() => {
  const days = dailyDays.value
  return {
    color: sceneMeta.map((item) => item.color),
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (params) => {
        if (!Array.isArray(params) || !params.length) return ''
        const values = params.filter((item) => Number(item.value || 0) > 0)
        if (!values.length) return `${params[0].axisValue}<br/>当日无用量`
        const sum = values.reduce((acc, item) => acc + Number(item.value || 0), 0)
        const lines = values.map(
          (item) => `${item.marker}${item.seriesName}：${fmtNum(item.value)}`
        )
        return `${params[0].axisValue}<br/>${lines.join('<br/>')}<br/>合计：${fmtNum(sum)}`
      }
    },
    legend: {
      bottom: 0,
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: '#86909C', fontSize: 12 }
    },
    grid: { left: 56, right: 24, top: 18, bottom: 58 },
    xAxis: {
      type: 'category',
      data: days.map((item) => (item.date || '').slice(5)),
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#E5E6EB' } },
      axisLabel: { color: '#86909C', fontSize: 11 }
    },
    yAxis: {
      type: 'value',
      name: 'token',
      nameTextStyle: { color: '#86909C', fontSize: 11, align: 'left' },
      axisLabel: { color: '#86909C', fontSize: 11, formatter: compact },
      splitLine: { lineStyle: { type: 'dashed', color: '#F2F3F5' } }
    },
    series: sceneMeta.map((item) => ({
      name: item.label,
      type: 'bar',
      stack: 'total',
      barWidth: 24,
      emphasis: { focus: 'series' },
      universalTransition: true,
      data: days.map((day) => Number(day.scenes?.[item.key] || 0))
    })),
    animationDuration: 700,
    animationDurationUpdate: 500,
    animationEasing: 'cubicOut',
    animationEasingUpdate: 'cubicOut'
  }
})

const columns = [
  { title: '时间', dataIndex: 'created_at', width: 168 },
  { title: '场景', dataIndex: 'scene', slotName: 'scene', width: 110 },
  { title: '员工 / 会话', dataIndex: 'thread_name', slotName: 'thread', width: 160 },
  { title: '模型', dataIndex: 'model', width: 170 },
  { title: '请求摘要', dataIndex: 'prompt_preview', slotName: 'preview', ellipsis: true, tooltip: true },
  { title: '输入', dataIndex: 'prompt_tokens', slotName: 'prompt_tokens', width: 96, align: 'right' },
  { title: '输出', dataIndex: 'completion_tokens', slotName: 'completion_tokens', width: 96, align: 'right' },
  { title: '合计', dataIndex: 'total_tokens', slotName: 'total_tokens', width: 110, align: 'right' }
]

const pagination = computed(() => ({
  current: page.value,
  pageSize: size.value,
  total: total.value,
  showTotal: true,
  showPageSize: true,
  pageSizeOptions: [20, 50, 100]
}))

async function loadOverview() {
  try {
    overview.value = await fetchUsageOverview()
  } catch (err) {
    error.value = err.message || '用量概览查询失败'
  }
}

async function loadLogs() {
  try {
    const data = await fetchUsageLogs({
      page: page.value,
      size: size.value,
      scene: scene.value
    })
    rows.value = data.items || []
    total.value = Number(data.total || 0)
  } catch (err) {
    error.value = err.message || '请求记录查询失败'
  }
}

async function loadDaily() {
  if (!Array.isArray(chartRange.value) || chartRange.value.length !== 2) return
  chartLoading.value = true
  try {
    daily.value = await fetchUsageDaily({
      start: chartRange.value[0],
      end: chartRange.value[1]
    })
  } catch (err) {
    error.value = err.message || '每日用量查询失败'
  } finally {
    chartLoading.value = false
  }
}

async function load(refresh = false) {
  loading.value = true
  error.value = ''
  if (refresh) {
    page.value = 1
  }
  try {
    await Promise.all([loadOverview(), loadLogs(), loadDaily()])
  } finally {
    loading.value = false
  }
}

function onSceneChange() {
  page.value = 1
  load()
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

watch(chartRange, loadDaily)
onMounted(() => load())
</script>

<template>
  <div class="usage-page">
    <a-alert v-if="error" type="error" closable class="page-alert" @close="error = ''">
      {{ error }}
    </a-alert>

    <a-spin :loading="loading" class="usage-spin">
      <div class="card hero-card">
        <div class="card-head hero-head">
          <div>
            <h3>本月 Token 用量</h3>
            <div class="hero-sub">
              {{ overview?.month || '-' }} · 聊天与分析共用月度额度
            </div>
          </div>
          <a-button size="small" @click="load(true)">刷新</a-button>
        </div>

        <div class="hero-stats">
          <div class="stat">
            <span>本月已用</span>
            <b>{{ fmtNum(overview?.used_tokens) }}</b>
          </div>
          <div class="stat">
            <span>月度上限</span>
            <b>{{ fmtNum(overview?.limit_tokens) }}</b>
          </div>
          <div class="stat">
            <span>剩余额度</span>
            <b class="remaining">{{ fmtNum(overview?.remaining_tokens) }}</b>
          </div>
          <div class="stat">
            <span>今日用量</span>
            <b>{{ fmtNum(overview?.today_tokens) }}</b>
          </div>
        </div>

        <div class="progress-row">
          <a-progress
            :percent="Math.min(1, percent / 100)"
            :show-text="false"
            :stroke-width="10"
            :status="percent >= 100 ? 'danger' : 'normal'"
          />
          <span class="progress-text">{{ percent }}%</span>
        </div>

        <div class="hero-foot">
          分析任务积压 {{ overview?.pending_analysis ?? '-' }} 条
          <span class="dot">·</span>
          额度用完时聊天会提示，分析任务保持排队
        </div>
      </div>

      <div class="card chart-card">
        <div class="card-head chart-head">
          <div class="chart-title">
            <h3>每日用量</h3>
            <span class="muted">按场景堆叠 · 单位 token</span>
          </div>
          <a-range-picker
            v-model="chartRange"
            value-format="YYYY-MM-DD"
            format="YYYY-MM-DD"
            size="small"
            class="chart-range"
          />
        </div>

        <a-spin :loading="chartLoading" class="chart-spin">
          <EChart v-if="dailyTotal > 0" :option="chartOption" :height="300" />
          <EmptyBlock v-else />
        </a-spin>
      </div>

      <div class="card table-card">
        <div class="card-head">
          <h3>请求记录</h3>
          <a-select
            v-model="scene"
            :options="sceneOptions"
            size="small"
            class="scene-select"
            @change="onSceneChange"
          />
        </div>

        <a-table
          :columns="columns"
          :data="rows"
          :pagination="pagination"
          row-key="id"
          :bordered="false"
          @page-change="onPageChange"
          @page-size-change="onPageSizeChange"
        >
          <template #scene="{ record }">
            <a-tag :color="sceneColors[record.scene] || 'gray'" size="small">
              {{ record.scene_label || record.scene }}
            </a-tag>
          </template>
          <template #thread="{ record }">
            <span v-if="record.thread_name">{{ record.thread_name }}</span>
            <span v-else-if="record.thread_id" class="muted">{{ record.thread_id }}</span>
            <span v-else class="muted">-</span>
          </template>
          <template #preview="{ record }">
            <span class="preview">{{ record.prompt_preview || '-' }}</span>
          </template>
          <template #prompt_tokens="{ record }">{{ fmtNum(record.prompt_tokens) }}</template>
          <template #completion_tokens="{ record }">{{ fmtNum(record.completion_tokens) }}</template>
          <template #total_tokens="{ record }">{{ fmtNum(record.total_tokens) }}</template>
        </a-table>
      </div>
    </a-spin>
  </div>
</template>

<style scoped>
.usage-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.usage-spin {
  display: block;
}

.page-alert {
  margin-bottom: 0;
}

.hero-head {
  align-items: flex-start;
}

.hero-sub {
  margin-top: 6px;
  color: var(--text-3);
  font-size: 12px;
}

.hero-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin: 0 0 20px;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-left: 20px;
  border-left: 1px solid var(--border-light);
}

.stat:first-child {
  padding-left: 0;
  border-left: none;
}

.stat span {
  color: var(--text-3);
  font-size: 12px;
}

.stat b {
  color: var(--text-1);
  font-size: 24px;
  font-weight: 600;
  line-height: 1;
}

.stat b.remaining {
  color: var(--primary);
}

.progress-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.progress-row :deep(.arco-progress) {
  flex: 1;
}

.progress-text {
  flex: none;
  color: var(--text-2);
  font-size: 12px;
  min-width: 42px;
  text-align: right;
}

.hero-foot {
  margin-top: 14px;
  color: var(--text-3);
  font-size: 12px;
}

.hero-foot .dot {
  margin: 0 6px;
}

.chart-head {
  align-items: center;
}

.chart-title {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}

.chart-range {
  width: 240px;
}

.chart-spin {
  display: block;
}

.scene-select {
  width: 132px;
}

.preview {
  color: var(--text-2);
}

.muted {
  color: var(--text-3);
}

@media (max-width: 900px) {
  .hero-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 18px;
  }

  .stat:nth-child(3) {
    padding-left: 0;
    border-left: none;
  }

  .chart-title {
    flex-direction: column;
    gap: 4px;
  }

  .chart-range {
    width: 100%;
  }
}
</style>

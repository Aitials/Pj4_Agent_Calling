<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { IconQuestionCircle, IconSearch } from '@arco-design/web-vue/es/icon'
import EChart from '../components/EChart.vue'
import EmptyBlock from '../components/EmptyBlock.vue'
import { fetchDashboard } from '../api/dashboard'

const pad = (n) => String(n).padStart(2, '0')
const fmt = (date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
const addDays = (date, days) => {
  const next = new Date(date)
  next.setDate(next.getDate() + days)
  return next
}

const today = new Date()
const mainRange = ref([fmt(today), fmt(today)])
const chartRange = ref([fmt(addDays(today, -6)), fmt(today)])
const trendMode = ref('week')
const onlyWithData = ref(false)
const jobStatus = ref('')
const taskFilter = ref('')
const dimFilter = ref('day')
const intentTag = ref('0')

const loading = ref(false)
const error = ref('')
const data = ref(null)
const guideCollapsed = ref(false)

async function load() {
  if (!Array.isArray(mainRange.value) || mainRange.value.length !== 2) return
  loading.value = true
  error.value = ''
  try {
    data.value = await fetchDashboard({
      start: mainRange.value[0],
      end: mainRange.value[1],
      trendStart: chartRange.value?.[0],
      trendEnd: chartRange.value?.[1]
    })
  } catch (err) {
    error.value = err.message || '看板数据获取失败'
  } finally {
    loading.value = false
  }
}

watch(mainRange, load)
watch(chartRange, load)
onMounted(load)

function setTrendMode(mode) {
  const end = new Date()
  const days = mode === 'day' ? 0 : mode === 'week' ? 6 : 29
  chartRange.value = [fmt(addDays(end, -days)), fmt(end)]
}

const steps = [
  {
    title: '第1步-前期准备',
    lines: ['1.账户余额充足', '2.BOT话术配置成功', '3.线路搭建成功'],
    note: '确认是否准备完毕',
    link: ''
  },
  {
    title: '第2步-数据导入',
    lines: ['字段管理处创建自定义字段并启用', '根据自定义字段导入数据'],
    link: '字段管理  >  数据导入 ',
    button: ' 查看视频演示'
  },
  {
    title: '第3步-启动任务',
    lines: ['创建任务并导入拨打名单', '启动任务'],
    link: '呼叫中心 > 呼叫任务'
  },
  {
    title: '第4步-监控数据',
    lines: ['首页看板、任务详情页', '实时监控任务数据'],
    link: '首页'
  }
]

const kpi = computed(() => data.value?.kpi || {})

function num(value, digits = 0) {
  const n = Number(value || 0)
  if (!Number.isFinite(n)) return '0'
  return digits ? String(Number(n.toFixed(digits))) : String(Math.round(n))
}

function pct(value) {
  return num(value, 2)
}

const kpis = computed(() => [
  {
    key: 'answered',
    label: '接听率',
    value: pct(kpi.value.answered_rate),
    unit: '%',
    sub: `接听总量：${num(kpi.value.answered_total)} 位`,
    deco: 'ring-green'
  },
  {
    key: 'ab',
    label: 'A/B类客户占比',
    value: pct(kpi.value.ab_percent),
    unit: '%',
    sub: `A/B类客户总数：${num(kpi.value.ab_total)} 位`,
    deco: 'ring-purple'
  },
  {
    key: 'duration',
    label: '平均通话时长',
    value: num(kpi.value.average_duration),
    unit: '秒',
    sub: `总通话时长：${num(kpi.value.total_duration)} 秒`,
    deco: 'spark'
  },
  {
    key: 'call',
    label: '外呼总量',
    value: num(kpi.value.call_total),
    unit: '位',
    sub: `挂机率：${pct(kpi.value.hangup_percent)}%`,
    deco: 'ring-orange'
  }
])

const trendRows = computed(() => {
  const rows = data.value?.trend || []
  if (!onlyWithData.value) return rows
  return rows.filter(
    (row) =>
      row.completed || row.answered || row.rate || row.line_issue || row.called_issue
  )
})

const trendOption = computed(() => {
  const rows = trendRows.value
  return {
    color: ['#165DFF', '#00B42A', '#FF7D00', '#C9B6F5'],
    tooltip: { trigger: 'axis' },
    legend: {
      bottom: 0,
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: '#86909C', fontSize: 12 },
      data: ['线路问题', '已接通', '被叫问题', '接听率']
    },
    grid: { left: 44, right: 52, top: 24, bottom: 52 },
    xAxis: {
      type: 'category',
      boundaryGap: true,
      data: rows.map((row) => (row.date || '').slice(5)),
      axisLine: { lineStyle: { color: '#E5E6EB' } },
      axisTick: { show: false },
      axisLabel: { color: '#86909C', fontSize: 12 }
    },
    yAxis: [
      {
        type: 'value',
        minInterval: 1,
        axisLabel: { color: '#86909C', fontSize: 12 },
        splitLine: { lineStyle: { type: 'dashed', color: '#F2F3F5' } }
      },
      {
        type: 'value',
        min: 0,
        max: 100,
        axisLabel: { formatter: '{value} %', color: '#86909C', fontSize: 12 },
        splitLine: { show: false }
      }
    ],
    series: [
      {
        name: '线路问题',
        type: 'bar',
        barWidth: 10,
        data: rows.map((row) => row.line_issue)
      },
      {
        name: '已接通',
        type: 'bar',
        barWidth: 10,
        data: rows.map((row) => row.answered)
      },
      {
        name: '被叫问题',
        type: 'bar',
        barWidth: 10,
        data: rows.map((row) => row.called_issue)
      },
      {
        name: '接听率',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        symbol: 'circle',
        symbolSize: 6,
        data: rows.map((row) => row.rate)
      }
    ]
  }
})

const intentRows = computed(() =>
  (data.value?.intent || []).filter((row) => Number(row.value) > 0)
)
const intentTotal = computed(() =>
  intentRows.value.reduce((sum, row) => sum + Number(row.value || 0), 0)
)

const intentOption = computed(() => ({
  color: ['#165DFF', '#00B42A', '#FF7D00', '#F53F3F', '#722ED1', '#14C9C9'],
  tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
  legend: {
    bottom: 0,
    itemWidth: 8,
    itemHeight: 8,
    textStyle: { color: '#86909C', fontSize: 12 }
  },
  series: [
    {
      type: 'pie',
      radius: ['52%', '72%'],
      center: ['50%', '44%'],
      label: { show: false },
      data: intentRows.value
    }
  ]
}))

const robotInfo = computed(() => data.value?.robots || { free: 0, used: 0, total: 0 })

const botOption = computed(() => ({
  color: ['#2BD6A8', '#E8F8F3'],
  graphic: [
    {
      type: 'text',
      left: 'center',
      top: '38%',
      style: { text: 'BOT总数', fontSize: 12, fill: '#86909C' }
    },
    {
      type: 'text',
      left: 'center',
      top: '45%',
      style: {
        text: `${num(robotInfo.value.total)}个`,
        fontSize: 20,
        fontWeight: 600,
        fill: '#1D2129'
      }
    }
  ],
  legend: {
    bottom: 4,
    itemWidth: 8,
    itemHeight: 8,
    textStyle: { color: '#86909C', fontSize: 12 }
  },
  series: [
    {
      type: 'pie',
      radius: ['58%', '74%'],
      center: ['50%', '44%'],
      startAngle: 90,
      label: {
        show: true,
        position: 'outside',
        formatter: '空闲BOT数: {c}个',
        color: '#4E5969',
        fontSize: 12
      },
      labelLine: { length: 10, length2: 12 },
      data: [
        { name: '空闲BOT数', value: robotInfo.value.free },
        { name: '占用BOT数', value: robotInfo.value.used }
      ]
    }
  ]
}))

const jobColumns = [
  { title: '任务名', dataIndex: 'name', ellipsis: true },
  { title: '状态', slotName: 'status', width: 110 },
  { title: '进度', slotName: 'progress', width: 140 },
  { title: 'BOT数量', dataIndex: 'robot_count', width: 110 },
  { title: '创建者', dataIndex: 'creator', width: 140 }
]

const jobs = computed(() => {
  const rows = data.value?.jobs || []
  if (!jobStatus.value) return rows
  return rows.filter((row) => row.status_label === jobStatus.value)
})
const jobTotal = computed(() => data.value?.job_total || 0)

const statusColor = (label) => {
  if (['进行中', '可运行', '排队中'].includes(label)) return 'green'
  if (['已完成'].includes(label)) return 'blue'
  if (['已暂停', '用户暂停', '系统暂停', '等待重呼'].includes(label)) return 'orange'
  if (['已终止', '任务超时'].includes(label)) return 'red'
  return 'gray'
}
</script>

<template>
  <a-spin :loading="loading" class="dashboard-spin">
    <section class="dashboard">
      <a-alert v-if="error" type="error" closable class="page-alert" @close="error = ''">
        {{ error }}
      </a-alert>

      <!-- 新手引导 -->
      <div class="card guide-card">
        <div class="guide-head">
          <h3>新手引导</h3>
          <span class="guide-sub">助你轻松玩转AI外呼</span>
          <a class="guide-collapse" @click="guideCollapsed = !guideCollapsed">
            {{ guideCollapsed ? '展开' : '收起' }}
          </a>
        </div>
        <div v-show="!guideCollapsed" class="guide-body">
          <div class="guide-video">
            <div class="video-cover">
              <span class="video-play"></span>
            </div>
            <p>3分钟了解AI外呼平台</p>
          </div>
          <div class="guide-steps">
            <div v-for="(step, index) in steps" :key="step.title" class="guide-step">
              <div class="step-line"><span class="step-dot"></span></div>
              <h4>{{ step.title }}</h4>
              <p v-for="line in step.lines" :key="line">{{ line }}</p>
              <p v-if="step.note" class="step-note">{{ step.note }}</p>
              <a v-if="step.link" class="link">{{ step.link }}</a>
              <a-button v-if="step.button" type="primary" size="mini" class="step-button">
                {{ step.button }}
              </a-button>
              <span v-if="index === steps.length - 1" class="guide-end"></span>
            </div>
          </div>
        </div>
      </div>

      <!-- 今日实时数据 -->
      <div class="card">
        <div class="card-head">
          <h3>今日实时数据</h3>
          <a-button class="outline-button">外呼日报</a-button>
        </div>

        <div class="filters">
          <div class="filter-task">
            <a-select v-model="taskFilter" placeholder="全部任务" size="small">
              <a-option value="">全部任务</a-option>
            </a-select>
          </div>
          <div class="filter-dim">
            <a-select v-model="dimFilter" size="small" placeholder="按日汇总">
              <a-option value="day">按日汇总</a-option>
              <a-option value="hour">按小时汇总</a-option>
            </a-select>
          </div>
          <a-range-picker
            v-model="mainRange"
            value-format="YYYY-MM-DD"
            format="YYYY-MM-DD"
            size="small"
            class="filter-range"
          />
          <a-button size="small" class="search-button">
            <template #icon><IconSearch /></template>
          </a-button>
        </div>

        <div class="kpi-grid">
          <div v-for="item in kpis" :key="item.key" class="kpi-card">
            <div class="kpi-main">
              <div class="kpi-label">
                {{ item.label }}
                <IconQuestionCircle class="kpi-hint" />
              </div>
              <div class="kpi-value">
                {{ item.value }}<span class="kpi-unit">{{ item.unit }}</span>
              </div>
              <div class="kpi-sub">{{ item.sub }}</div>
            </div>

            <svg v-if="item.deco === 'spark'" class="kpi-spark" viewBox="0 0 96 34">
              <path
                d="M2 28 C 16 28, 18 8, 34 8 S 50 28, 66 28 S 80 10, 94 10"
                fill="none"
                stroke="#165DFF"
                stroke-width="2"
                stroke-linecap="round"
              />
            </svg>
            <span v-else class="kpi-ring" :class="item.deco"></span>
          </div>
        </div>
      </div>

      <!-- 通话状态 -->
      <div class="card">
        <div class="card-head chart-head">
          <h3>通话状态</h3>
          <div class="chart-controls">
            <a-radio-group
              :model-value="trendMode"
              type="button"
              size="small"
              @change="setTrendMode"
            >
              <a-radio value="day">当天</a-radio>
              <a-radio value="week">近7天</a-radio>
              <a-radio value="month">近一个月</a-radio>
            </a-radio-group>
            <a-range-picker
              v-model="chartRange"
              value-format="YYYY-MM-DD"
              format="YYYY-MM-DD"
              size="small"
              class="chart-range"
            />
            <a-checkbox v-model="onlyWithData" class="chart-check">仅展示有数据的日期</a-checkbox>
          </div>
        </div>
        <EChart :option="trendOption" :height="286" />
      </div>

      <!-- 意向等级 + BOT -->
      <div class="bottom-grid">
        <div class="card intent-card">
          <div class="card-head">
            <h3>客户意向等级</h3>
            <div class="filters filters-right">
              <div class="intent-select">
                <a-select v-model="intentTag" size="small" placeholder="内置意向分类标签">
                  <a-option value="0">内置意向分类标签</a-option>
                </a-select>
              </div>
              <a-range-picker
                v-model="mainRange"
                value-format="YYYY-MM-DD"
                format="YYYY-MM-DD"
                size="small"
                class="intent-range"
              />
            </div>
          </div>
          <div class="intent-body">
            <EChart v-if="intentTotal > 0" :option="intentOption" :height="248" />
            <EmptyBlock v-else />
          </div>
        </div>

        <div class="card bot-card">
          <div class="card-head">
            <h3>BOT使用数据</h3>
          </div>
          <EChart :option="botOption" :height="292" />
        </div>
      </div>

      <!-- 实时外呼任务 -->
      <div class="card">
        <div class="card-head">
          <h3>实时外呼任务数据</h3>
          <div class="job-filter">
            <span>任务状态：</span>
            <a-select v-model="jobStatus" size="small" class="job-select">
              <a-option value="">全部</a-option>
              <a-option value="进行中">进行中</a-option>
              <a-option value="已暂停">已暂停</a-option>
              <a-option value="已完成">已完成</a-option>
            </a-select>
          </div>
        </div>

        <a-table
          :columns="jobColumns"
          :data="jobs"
          :pagination="false"
          row-key="id"
          :bordered="false"
          class="job-table"
        >
          <template #status="{ record }">
            <a-tag :color="statusColor(record.status_label)" size="small">
              {{ record.status_label }}
            </a-tag>
          </template>
          <template #progress="{ record }">
            <span class="progress-text">{{ record.progress }}%</span>
          </template>
          <template #empty>
            <EmptyBlock />
          </template>
        </a-table>

        <div class="table-footer">
          <a-pagination
            :total="jobTotal"
            :page-size="20"
            show-total
            show-page-size
            show-jumper
            size="small"
          />
        </div>
      </div>
    </section>
  </a-spin>
</template>

<style scoped>
.dashboard-spin {
  display: block;
}

.dashboard {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.page-alert {
  margin-bottom: 0;
}

/* 新手引导 */
.guide-card {
  padding-bottom: 12px;
}

.guide-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 18px;
}

.guide-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.guide-sub {
  color: var(--text-3);
  font-size: 12px;
}

.guide-collapse {
  margin-left: auto;
  color: var(--text-3);
  font-size: 12px;
}

.guide-body {
  display: flex;
  gap: 24px;
  flex-wrap: wrap;
}

.guide-video {
  width: 176px;
  flex: 0 0 176px;
}

.video-cover {
  position: relative;
  height: 104px;
  border-radius: 4px;
  background: linear-gradient(135deg, #f7f8fa 0%, #eef1f5 100%);
  border: 1px solid var(--border);
}

.video-play {
  position: absolute;
  left: 50%;
  top: 50%;
  width: 34px;
  height: 34px;
  margin: -17px 0 0 -17px;
  border-radius: 50%;
  background: rgba(29, 33, 41, 0.6);
}

.video-play::after {
  content: '';
  position: absolute;
  left: 13px;
  top: 10px;
  border-style: solid;
  border-width: 7px 0 7px 11px;
  border-color: transparent transparent transparent #fff;
}

.guide-video p {
  margin: 8px 0 0;
  color: var(--text-2);
  font-size: 12px;
}

.guide-steps {
  flex: 1 1 520px;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  min-width: 0;
}

.guide-step {
  position: relative;
  padding: 0 20px;
  border-right: 1px solid var(--border-light);
}

.guide-step:first-child {
  padding-left: 0;
}

.guide-step:last-child {
  border-right: none;
  padding-right: 0;
}

.step-line {
  position: relative;
  height: 2px;
  margin-bottom: 16px;
  background: var(--primary);
}

.step-dot {
  position: absolute;
  right: -3px;
  top: -3px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--primary);
}

.guide-end {
  position: absolute;
  left: -3px;
  top: -3px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--primary);
}

.guide-step h4 {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-1);
}

.guide-step p {
  margin: 6px 0;
  color: var(--text-3);
  font-size: 12px;
  line-height: 1.6;
}

.guide-step .step-note {
  margin-top: 12px;
  color: var(--text-4);
}

.step-button {
  margin-top: 8px;
}

/* 筛选器 */
.filters {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 16px;
}

.filters-right {
  margin-bottom: 0;
}

.filter-task {
  width: 180px;
}

.filter-dim {
  width: 130px;
}

.filter-task :deep(.arco-select),
.filter-dim :deep(.arco-select),
.intent-select :deep(.arco-select) {
  width: 100%;
}

.filter-range {
  width: 260px;
}

.search-button {
  color: var(--text-2);
}

.intent-select {
  width: 190px;
}

.intent-range {
  width: 250px;
}

/* KPI */
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.kpi-card {
  position: relative;
  display: flex;
  align-items: center;
  min-height: 132px;
  padding: 20px 22px;
  border-radius: 4px;
  background: #fafbfc;
  overflow: hidden;
}

.kpi-main {
  position: relative;
  z-index: 1;
}

.kpi-label {
  display: flex;
  align-items: center;
  gap: 4px;
  color: var(--text-3);
  font-size: 12px;
}

.kpi-hint {
  font-size: 12px;
  color: var(--text-4);
}

.kpi-value {
  margin: 10px 0 8px;
  color: var(--text-1);
  font-size: 30px;
  font-weight: 600;
  line-height: 1;
}

.kpi-unit {
  margin-left: 6px;
  font-size: 14px;
  font-weight: 400;
  color: var(--text-2);
}

.kpi-sub {
  color: var(--text-3);
  font-size: 12px;
}

.kpi-ring {
  position: absolute;
  right: 24px;
  top: 50%;
  width: 56px;
  height: 56px;
  margin-top: -28px;
  border-radius: 50%;
  border: 4px solid transparent;
}

.ring-green {
  border-color: #d6f5e6;
}

.ring-purple {
  border-color: #ebe4ff;
}

.ring-orange {
  border-color: #ffe9d6;
}

.kpi-spark {
  position: absolute;
  right: 40px;
  top: 50%;
  width: 92px;
  height: 32px;
  margin-top: -16px;
}

/* 图表 */
.chart-head {
  align-items: flex-start;
}

.chart-controls {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.chart-range {
  width: 240px;
}

.chart-check {
  font-size: 12px;
  color: var(--text-3);
}

.bottom-grid {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);
  gap: 16px;
}

.intent-body {
  min-height: 250px;
  display: flex;
  align-items: center;
  justify-content: center;
}

/* 任务表 */
.job-filter {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--text-3);
  font-size: 12px;
}

.job-select {
  width: 110px;
}

.job-table {
  border-top: 1px solid var(--border-light);
}

.progress-text {
  color: var(--text-2);
  font-size: 12px;
}

.table-footer {
  display: flex;
  justify-content: flex-end;
  padding-top: 12px;
}

.outline-button {
  color: var(--primary);
  border-color: var(--primary);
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

@media (max-width: 1280px) {
  .bottom-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .guide-steps {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    row-gap: 20px;
  }

  .guide-step:nth-child(2n) {
    border-right: none;
  }
}

@media (max-width: 900px) {
  .kpi-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .guide-steps {
    grid-template-columns: minmax(0, 1fr);
  }

  .guide-step {
    padding: 0 0 16px;
    border-right: none;
  }
}
</style>

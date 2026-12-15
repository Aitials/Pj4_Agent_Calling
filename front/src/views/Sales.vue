<script setup>
import { ref } from 'vue'
import EmptyBlock from '../components/EmptyBlock.vue'
import { fetchSales } from '../api/sales'

const keyword = ref('')
const page = ref(1)
const size = ref(20)
const total = ref(0)
const rows = ref([])
const loading = ref(false)
const error = ref('')

const columns = [
  { title: '姓名', dataIndex: 'name', width: 120 },
  { title: '飞书 open_id', dataIndex: 'open_id', width: 220, ellipsis: true },
  { title: '钉钉 userId', dataIndex: 'dingtalk_userid', width: 180, ellipsis: true },
  { title: '企微工号', dataIndex: 'wecom_userid', width: 130 },
  { title: '企微 wot ID', dataIndex: 'wecom_open_id', width: 240, ellipsis: true },
  { title: '启用', dataIndex: 'enabled', width: 80, slotName: 'enabled' },
  { title: '轮转顺序', dataIndex: 'sort_order', width: 90 }
]

function fmtValue(v) {
  if (v === null || v === undefined || v === '') return '-'
  return v
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await fetchSales({
      keyword: keyword.value,
      page: page.value,
      size: size.value
    })
    total.value = data.total || 0
    rows.value = data.rows || []
  } catch (e) {
    error.value = e.message || '查询失败'
    rows.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function onSearch() {
  page.value = 1
  load()
}

function onPageChange(p) {
  page.value = p
  load()
}

load()
</script>

<template>
  <div class="card sales-page">
    <div class="toolbar">
      <a-input-search
        v-model="keyword"
        placeholder="搜索姓名 / open_id / 钉钉 / 企微"
        style="width: 320px"
        @search="onSearch"
        allow-clear
      />
      <span class="hint">共 {{ total }} 条</span>
    </div>

    <a-alert v-if="error" type="error" closable @close="error = ''">
      {{ error }}
    </a-alert>

    <a-table
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="false"
      row-key="open_id"
      size="small"
      :scroll="{ x: 1060 }"
    >
      <template #cell="{ record, column }">
        <template v-if="column.slotName === 'enabled'">
          <a-tag :color="record.enabled ? 'green' : 'gray'" size="small">
            {{ record.enabled ? '启用' : '停用' }}
          </a-tag>
        </template>
        <template v-else>
          {{ fmtValue(record[column.dataIndex]) }}
        </template>
      </template>
      <template #empty>
        <EmptyBlock />
      </template>
    </a-table>

    <div class="table-footer">
      <a-pagination
        :total="total"
        :current="page"
        :page-size="size"
        size="small"
        show-total
        @change="onPageChange"
      />
    </div>
  </div>
</template>

<style scoped>
.sales-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
}

.hint {
  color: var(--text-3);
  font-size: 12px;
}

.table-footer {
  display: flex;
  justify-content: flex-end;
  padding-top: 4px;
}
</style>

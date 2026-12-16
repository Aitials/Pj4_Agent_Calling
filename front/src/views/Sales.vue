<script setup>
import { reactive, ref } from 'vue'
import { Message } from '@arco-design/web-vue'
import EmptyBlock from '../components/EmptyBlock.vue'
import { fetchSales, updatePersonEnabled } from '../api/sales'

const keyword = ref('')
const page = ref(1)
const size = ref(20)
const total = ref(0)
const rows = ref([])
const loading = ref(false)
const error = ref('')
const switching = reactive({})

const columns = [
  { title: '姓名', dataIndex: 'name', width: 120 },
  { title: '飞书 open_id', dataIndex: 'open_id', width: 220, ellipsis: true },
  { title: '钉钉 userId', dataIndex: 'dingtalk_userid', width: 180, ellipsis: true },
  { title: '企微工号', dataIndex: 'wecom_userid', width: 130 },
  { title: '企微 wot ID', dataIndex: 'wecom_open_id', width: 240, ellipsis: true },
  { title: '是否销售', dataIndex: 'enabled', width: 110, slotName: 'enabled' },
  { title: '轮转顺序', dataIndex: 'sort_order', width: 90 }
]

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

async function onToggleEnabled(record, value) {
  if (switching[record.id]) return
  switching[record.id] = true
  try {
    const data = await updatePersonEnabled(record.id, value)
    record.enabled = data.enabled
    Message.success(value ? '已设为销售' : '已取消销售')
  } catch (e) {
    Message.error(e.message || '保存失败')
  } finally {
    switching[record.id] = false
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
      <span class="hint">共 {{ total }} 人，开启「是否销售」后参与派单轮转</span>
    </div>

    <a-alert v-if="error" type="error" closable @close="error = ''">
      {{ error }}
    </a-alert>

    <a-table
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="false"
      row-key="id"
      size="small"
      :scroll="{ x: 1100 }"
    >
      <template #enabled="{ record }">
        <span class="enabled-cell">
          <a-switch
            :model-value="!!record.enabled"
            :loading="!!switching[record.id]"
            :disabled="!!switching[record.id]"
            size="small"
            @change="(val) => onToggleEnabled(record, val)"
          />
          <span class="enabled-text" :class="{ on: record.enabled }">
            {{ record.enabled ? '销售' : '非销售' }}
          </span>
        </span>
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

.enabled-cell {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.enabled-text {
  color: var(--text-3);
  font-size: 12px;
}

.enabled-text.on {
  color: #00b42a;
}

.table-footer {
  display: flex;
  justify-content: flex-end;
  padding-top: 4px;
}
</style>

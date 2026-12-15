<script setup>
import { ref, watch } from 'vue'
import { Message } from '@arco-design/web-vue'
import { IconSync } from '@arco-design/web-vue/es/icon'
import EmptyBlock from '../components/EmptyBlock.vue'
import { fetchContacts, syncContacts } from '../api/contacts'

const channel = ref('feishu')
const keyword = ref('')
const page = ref(1)
const size = ref(20)
const total = ref(0)
const rows = ref([])
const loading = ref(false)
const error = ref('')
const syncing = ref(false)

const tabs = [
  { key: 'feishu', title: '飞书', syncable: true },
  { key: 'dingtalk', title: '钉钉', syncable: false },
  { key: 'wecom', title: '企业微信', syncable: false }
]

const columns = [
  { title: '姓名', dataIndex: 'name', width: 120 },
  { title: '渠道 ID', dataIndex: 'channel_id', width: 240, ellipsis: true },
  { title: '部门', dataIndex: 'department', width: 200, ellipsis: true },
  { title: '状态', dataIndex: 'status', width: 80 },
  { title: '最近同步', dataIndex: 'last_seen', width: 170 },
  { title: '来源', dataIndex: 'source', width: 140, ellipsis: true }
]

function fmtValue(v) {
  if (v === null || v === undefined || v === '') return '-'
  return v
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await fetchContacts({
      channel: channel.value,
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

function isSyncable(tabKey) {
  return tabs.find((t) => t.key === tabKey)?.syncable ?? false
}

async function onSync() {
  if (!isSyncable(channel.value)) return
  syncing.value = true
  try {
    const res = await syncContacts({ channel: channel.value })
    Message.success(res.message || '同步完成')
    await load()
  } catch (e) {
    Message.error(e.message || '同步失败')
  } finally {
    syncing.value = false
  }
}

watch(channel, () => {
  page.value = 1
  keyword.value = ''
  load()
})

load()
</script>

<template>
  <div class="card contacts-page">
    <div class="top-bar">
      <a-tabs v-model:active-key="channel" @change="onSearch">
        <a-tab-pane v-for="t in tabs" :key="t.key" :title="t.title" />
      </a-tabs>
      <a-button
        type="primary"
        size="small"
        :loading="syncing"
        :disabled="!isSyncable(channel)"
        @click="onSync"
      >
        <template #icon><IconSync /></template>
        {{ syncing ? '同步中…' : '同步名单' }}
      </a-button>
    </div>

    <div class="toolbar">
      <a-input-search
        v-model="keyword"
        placeholder="搜索姓名 / ID"
        style="width: 240px"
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
      row-key="channel_id"
      size="small"
      :scroll="{ x: 1100 }"
    >
      <template #cell="{ record, column }">
        {{ fmtValue(record[column.dataIndex]) }}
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
.contacts-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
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

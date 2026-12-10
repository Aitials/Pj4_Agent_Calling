<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Message, Modal } from '@arco-design/web-vue'
import EmptyBlock from '../components/EmptyBlock.vue'
import {
  createProfileField,
  disableProfileField,
  enableProfileField,
  fetchProfileFieldVersions,
  fetchProfileFields,
  updateProfileField
} from '../api/profileField'

const DATA_TYPES = [
  { value: 'STRING', label: 'STRING（短文本）' },
  { value: 'TEXT', label: 'TEXT（长文本）' },
  { value: 'INTEGER', label: 'INTEGER（整数）' },
  { value: 'DECIMAL', label: 'DECIMAL（小数）' },
  { value: 'DATE', label: 'DATE（日期）' },
  { value: 'BOOLEAN', label: 'BOOLEAN（布尔）' },
  { value: 'ENUM', label: 'ENUM（枚举）' }
]
const MAX_ENABLED = 15

const versions = ref([])
const version = ref('')
const rows = ref([])
const loading = ref(false)
const error = ref('')
const togglingId = ref(0)

const modalVisible = ref(false)
const modalMode = ref('create')
const editing = ref(null)
const submitting = ref(false)
const form = reactive({
  field_name: '',
  data_type: 'STRING',
  description: '',
  agent_visible: true,
  sort_order: null
})

const versionOptions = computed(() =>
  versions.value.map((item) => ({
    value: item.version,
    label: item.registered ? item.version : `${item.version}（未注册）`
  }))
)
const currentRegistered = computed(() => {
  const found = versions.value.find((item) => item.version === version.value)
  return found ? Boolean(found.registered) : true
})
const enabledCount = computed(
  () => rows.value.filter((row) => Number(row.is_enabled) === 1).length
)

const columns = [
  { title: '字段键', dataIndex: 'field_key', width: 110 },
  { title: '字段名称', dataIndex: 'field_name', width: 150, ellipsis: true },
  { title: '数据类型', slotName: 'data_type', width: 110 },
  { title: '业务含义', dataIndex: 'description', ellipsis: true, tooltip: true },
  { title: 'Agent 可见', slotName: 'agent_visible', width: 100 },
  { title: '状态', slotName: 'status', width: 88 },
  { title: '排序', dataIndex: 'sort_order', width: 70, align: 'right' },
  { title: '操作', slotName: 'actions', width: 150 }
]

function resetForm() {
  form.field_name = ''
  form.data_type = 'STRING'
  form.description = ''
  form.agent_visible = true
  form.sort_order = null
}

async function loadVersions() {
  const data = await fetchProfileFieldVersions()
  versions.value = data.items || []
  const current = String(data.current || '').toUpperCase()
  const exists = versions.value.some((item) => item.version === current)
  version.value = exists ? current : versions.value[0]?.version || ''
}

async function loadFields() {
  if (!version.value) {
    rows.value = []
    return
  }
  loading.value = true
  error.value = ''
  try {
    const data = await fetchProfileFields(version.value)
    rows.value = data.items || []
  } catch (err) {
    error.value = err.message || '字段定义加载失败'
    rows.value = []
  } finally {
    loading.value = false
  }
}

function openCreate() {
  modalMode.value = 'create'
  editing.value = null
  resetForm()
  modalVisible.value = true
}

function openEdit(record) {
  modalMode.value = 'edit'
  editing.value = record
  form.field_name = record.field_name || ''
  form.data_type = record.data_type || 'STRING'
  form.description = record.description || ''
  form.agent_visible = Number(record.agent_visible) === 1
  form.sort_order = Number(record.sort_order || 0)
  modalVisible.value = true
}

async function handleSubmit() {
  const fieldName = form.field_name.trim()
  if (!fieldName) {
    Message.warning('请填写字段名称')
    return
  }
  const sortOrder =
    form.sort_order === null || form.sort_order === undefined || form.sort_order === ''
      ? undefined
      : Number(form.sort_order)

  submitting.value = true
  try {
    if (modalMode.value === 'create') {
      const payload = {
        version: version.value,
        field_name: fieldName,
        data_type: form.data_type,
        description: form.description,
        agent_visible: form.agent_visible ? 1 : 0
      }
      if (sortOrder !== undefined) payload.sort_order = sortOrder
      await createProfileField(payload)
      Message.success('字段已创建，请确认启用')
    } else {
      await updateProfileField(editing.value.id, {
        field_name: fieldName,
        description: form.description,
        agent_visible: form.agent_visible ? 1 : 0,
        sort_order: sortOrder === undefined ? Number(editing.value.sort_order || 0) : sortOrder
      })
      Message.success('字段已更新')
    }
    modalVisible.value = false
    await loadFields()
  } catch (err) {
    Message.error(err.message || '保存失败')
  } finally {
    submitting.value = false
  }
}

function confirmEnable(record) {
  Modal.confirm({
    title: '确认启用字段',
    content: `启用「${record.field_name}」后，字段键与数据类型将锁定，Agent 可读取该字段。`,
    okText: '确认启用',
    cancelText: '取消',
    onOk: async () => {
      togglingId.value = record.id
      try {
        await enableProfileField(record.id)
        Message.success('字段已启用')
        await loadFields()
      } catch (err) {
        Message.error(err.message || '字段启用失败')
      } finally {
        togglingId.value = 0
      }
    }
  })
}

function confirmDisable(record) {
  Modal.confirm({
    title: '确认停用字段',
    content: `停用「${record.field_name}」后，Agent 与客户档案将不再读取该字段，历史数据保留。`,
    okText: '确认停用',
    cancelText: '取消',
    onOk: async () => {
      togglingId.value = record.id
      try {
        await disableProfileField(record.id)
        Message.success('字段已停用')
        await loadFields()
      } catch (err) {
        Message.error(err.message || '字段停用失败')
      } finally {
        togglingId.value = 0
      }
    }
  })
}

function rowClass(record) {
  return Number(record.is_enabled) === 1 ? '' : 'row-disabled'
}

onMounted(async () => {
  try {
    await loadVersions()
  } catch (err) {
    error.value = err.message || '字段版本加载失败'
  }
  await loadFields()
})
</script>

<template>
  <div class="field-page">
    <div class="card">
      <div class="card-head page-head">
        <div class="head-left">
          <h3>字段管理</h3>
          <a-select
            v-model="version"
            :options="versionOptions"
            size="small"
            class="version-select"
            placeholder="选择档案版本"
            @change="loadFields"
          />
          <a-tag v-if="version && !currentRegistered" color="gray" size="small">
            未注册版本
          </a-tag>
        </div>
        <a-button type="primary" size="small" @click="openCreate">新增字段</a-button>
      </div>

      <a-alert type="info" class="hint">
        先定义字段再导入数据；新增字段为草稿，确认启用后才生效；启用后字段键与数据类型不可修改。
      </a-alert>

      <a-alert v-if="error" type="error" closable class="hint" @close="error = ''">
        {{ error }}
      </a-alert>

      <a-table
        :columns="columns"
        :data="rows"
        :loading="loading"
        :pagination="false"
        :row-class="rowClass"
        row-key="id"
        size="small"
        class="field-table"
      >
        <template #field_key="{ record }">
          <span class="field-key">{{ record.field_key }}</span>
        </template>
        <template #data_type="{ record }">
          <a-tag color="arcoblue" size="small">{{ record.data_type }}</a-tag>
        </template>
        <template #agent_visible="{ record }">
          <a-tag :color="Number(record.agent_visible) === 1 ? 'green' : 'gray'" size="small">
            {{ Number(record.agent_visible) === 1 ? '是' : '否' }}
          </a-tag>
        </template>
        <template #status="{ record }">
          <a-tag :color="Number(record.is_enabled) === 1 ? 'green' : 'gray'" size="small">
            {{ Number(record.is_enabled) === 1 ? '启用' : '停用' }}
          </a-tag>
        </template>
        <template #actions="{ record }">
          <a-button type="text" size="small" @click="openEdit(record)">编辑</a-button>
          <a-button
            v-if="Number(record.is_enabled) === 1"
            type="text"
            size="small"
            status="danger"
            :loading="togglingId === record.id"
            @click="confirmDisable(record)"
          >
            停用
          </a-button>
          <a-tooltip
            v-else
            :content="enabledCount >= MAX_ENABLED ? '启用字段已达上限 15 个' : ''"
          >
            <a-button
              type="text"
              size="small"
              :disabled="enabledCount >= MAX_ENABLED"
              :loading="togglingId === record.id"
              @click="confirmEnable(record)"
            >
              启用
            </a-button>
          </a-tooltip>
        </template>
        <template #empty><EmptyBlock /></template>
      </a-table>

      <div class="table-foot">
        已启用 {{ enabledCount }} / {{ MAX_ENABLED }} 个字段；停用字段保留历史数据，不提供删除。
      </div>
    </div>

    <a-modal
      v-model:visible="modalVisible"
      :title="modalMode === 'create' ? '新增字段' : '编辑字段'"
      :width="520"
      :mask-closable="false"
      :footer="false"
    >
      <a-form :model="form" layout="vertical" class="field-form">
        <a-form-item label="字段键">
          <a-input
            :model-value="modalMode === 'create' ? '保存后自动生成' : editing?.field_key"
            disabled
          />
        </a-form-item>
        <a-form-item label="字段名称" required>
          <a-input
            v-model="form.field_name"
            placeholder="例如：法定代表人"
            :max-length="100"
            show-word-limit
          />
        </a-form-item>
        <a-form-item label="数据类型">
          <a-select
            v-model="form.data_type"
            :options="DATA_TYPES"
            :disabled="modalMode === 'edit'"
          />
        </a-form-item>
        <a-form-item label="业务含义">
          <a-textarea
            v-model="form.description"
            :auto-size="{ minRows: 2, maxRows: 4 }"
            placeholder="说明字段含义，Agent 分析时会参考"
          />
        </a-form-item>
        <a-form-item label="Agent 可见">
          <a-switch v-model="form.agent_visible" />
          <span class="form-hint">关闭后仅网页展示，不提供给 Agent</span>
        </a-form-item>
        <a-form-item label="排序">
          <a-input-number
            v-model="form.sort_order"
            :min="0"
            placeholder="留空自动排序"
            class="sort-input"
          />
        </a-form-item>
      </a-form>

      <div class="modal-foot">
        <a-button @click="modalVisible = false">取消</a-button>
        <a-button type="primary" :loading="submitting" @click="handleSubmit">保存</a-button>
      </div>
    </a-modal>
  </div>
</template>

<style scoped>
.field-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.page-head {
  align-items: center;
}

.head-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.head-left h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--text-1);
}

.version-select {
  width: 200px;
}

.hint {
  margin-bottom: 12px;
}

.field-table :deep(.arco-table-th) {
  background: #f7f8fa;
  color: var(--text-2);
  font-size: 12px;
  font-weight: 500;
}

.field-table :deep(.arco-table-td) {
  font-size: 13px;
}

.field-table :deep(.row-disabled .arco-table-td) {
  color: var(--text-4);
}

.field-key {
  color: var(--text-2);
  font-family: Consolas, 'Courier New', monospace;
  font-size: 12px;
}

.table-foot {
  margin-top: 12px;
  color: var(--text-3);
  font-size: 12px;
}

.field-form :deep(.arco-form-item) {
  margin-bottom: 14px;
}

.form-hint {
  margin-left: 10px;
  color: var(--text-3);
  font-size: 12px;
}

.sort-input {
  width: 180px;
}

.modal-foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 4px;
}

@media (max-width: 900px) {
  .head-left {
    flex-wrap: wrap;
  }

  .version-select {
    width: 170px;
  }
}
</style>

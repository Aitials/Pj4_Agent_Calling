<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { Message } from '@arco-design/web-vue'
import EmptyBlock from '../components/EmptyBlock.vue'
import { fetchProfileFieldVersions, fetchProfileFields } from '../api/profileField'
import {
  fetchImportBatch,
  fetchImportBatches,
  fetchImportMapping,
  previewImport,
  runImport,
  saveImportMapping,
  uploadImportFile
} from '../api/imports'

const STATUS = {
  RUNNING: { label: '进行中', color: 'arcoblue' },
  SUCCESS: { label: '成功', color: 'green' },
  PARTIAL: { label: '部分成功', color: 'orange' },
  FAILED: { label: '失败', color: 'red' }
}
const STATUS_OPTIONS = [
  { value: '', label: '全部状态' },
  { value: 'RUNNING', label: '进行中' },
  { value: 'SUCCESS', label: '成功' },
  { value: 'PARTIAL', label: '部分成功' },
  { value: 'FAILED', label: '失败' }
]

const batches = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(10)
const statusFilter = ref('')
const loading = ref(false)
const error = ref('')

const versions = ref([])
const importVersion = ref('')

const modalVisible = ref(false)
const step = ref(0)
const uploadInfo = ref(null)
const uploading = ref(false)
const running = ref(false)
const previewLoading = ref(false)
const previewResult = ref(null)
const previewError = ref('')
const enabledFields = ref([])
const savedMapping = ref(null)
const saveMappingFlag = ref(true)
const fileInputRef = ref(null)

const mapping = reactive({
  header_row: 1,
  external_id: null,
  subject_name: null,
  phone_primary: null,
  phone_extra: null,
  custom_fields: {}
})

const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref(null)

let pollTimer = null

const versionOptions = computed(() =>
  versions.value.map((item) => ({
    value: item.version,
    label: item.registered ? item.version : `${item.version}（未注册）`
  }))
)
const columnOptions = computed(() => {
  const headers = uploadInfo.value?.headers || []
  return headers.map((header, index) => ({
    value: index,
    label: `第${index + 1}列 · ${header || '空表头'}`
  }))
})
const hasRunning = computed(() =>
  batches.value.some((item) => item.status === 'RUNNING')
)
const progressPercent = computed(() => {
  const progress = detail.value?.progress
  if (!progress || !progress.total) return 0
  return Math.min(1, Number(progress.processed || 0) / Number(progress.total || 1))
})

const batchColumns = [
  { title: '批次号', dataIndex: 'batch_no', width: 180 },
  { title: '文件名', dataIndex: 'file_name', ellipsis: true, tooltip: true },
  { title: '版本', dataIndex: 'version', width: 110 },
  { title: '状态', slotName: 'status', width: 100 },
  { title: '总行数', dataIndex: 'total_rows', width: 86, align: 'right' },
  { title: '主体数', dataIndex: 'subject_count', width: 86, align: 'right' },
  { title: '号码数', dataIndex: 'contact_count', width: 86, align: 'right' },
  { title: '导入时间', slotName: 'created_at', width: 156 },
  { title: '操作', slotName: 'actions', width: 80 }
]

const sampleColumns = [
  { title: '外部标识', dataIndex: 'external_id', width: 150, ellipsis: true },
  { title: '主体名称', dataIndex: 'subject_name', ellipsis: true },
  { title: '号码', slotName: 'phones', width: 190 },
  { title: '扩展字段', slotName: 'fields', width: 220 }
]

const errorColumns = [
  { title: '行号', dataIndex: 'row', width: 76 },
  { title: '原因', dataIndex: 'reason' }
]

function fmtTime(value) {
  if (!value) return '-'
  return String(value).replace('T', ' ').slice(0, 19)
}

function statusMeta(status) {
  return STATUS[status] || { label: status || '-', color: 'gray' }
}

async function loadBatches(silent = false) {
  if (!silent) loading.value = true
  error.value = ''
  try {
    const data = await fetchImportBatches({
      page: page.value,
      size: size.value,
      status: statusFilter.value
    })
    batches.value = data.items || []
    total.value = Number(data.total || 0)
    page.value = Number(data.page || page.value)
  } catch (err) {
    if (!silent) {
      error.value = err.message || '导入批次加载失败'
      batches.value = []
      total.value = 0
    }
  } finally {
    loading.value = false
  }
  syncPolling()
}

function reload() {
  page.value = 1
  loadBatches()
}

function onPageChange(current) {
  page.value = current
  loadBatches()
}

function startPolling() {
  if (pollTimer) return
  pollTimer = setInterval(async () => {
    await loadBatches(true)
    if (detailVisible.value && detail.value?.batch?.status === 'RUNNING') {
      await loadDetail(detail.value.batch.id, true)
    }
  }, 2500)
}

function stopPolling() {
  if (!pollTimer) return
  clearInterval(pollTimer)
  pollTimer = null
}

function syncPolling() {
  if (hasRunning.value) startPolling()
  else stopPolling()
}

async function loadVersions() {
  const data = await fetchProfileFieldVersions()
  versions.value = data.items || []
  const current = String(data.current || '').toUpperCase()
  const exists = versions.value.some((item) => item.version === current)
  importVersion.value = exists ? current : versions.value[0]?.version || ''
}

function resetImport() {
  step.value = 0
  uploadInfo.value = null
  uploading.value = false
  running.value = false
  previewResult.value = null
  previewError.value = ''
  mapping.header_row = 1
  mapping.external_id = null
  mapping.subject_name = null
  mapping.phone_primary = null
  mapping.phone_extra = null
  mapping.custom_fields = {}
}

async function loadVersionContext() {
  if (!importVersion.value) return
  const [fieldsData, mappingData] = await Promise.all([
    fetchProfileFields(importVersion.value),
    fetchImportMapping(importVersion.value).catch(() => null)
  ])
  enabledFields.value = (fieldsData.items || []).filter(
    (item) => Number(item.is_enabled) === 1
  )
  savedMapping.value = mappingData?.mapping || null
  mapping.custom_fields = {}
  enabledFields.value.forEach((field) => {
    mapping.custom_fields[field.field_key] = null
  })
  if (savedMapping.value) applyMapping(savedMapping.value)
}

async function openImport() {
  resetImport()
  modalVisible.value = true
  try {
    if (!versions.value.length) await loadVersions()
    await loadVersionContext()
  } catch (err) {
    Message.error(err.message || '导入配置加载失败')
  }
}

async function onVersionChange() {
  resetImport()
  try {
    await loadVersionContext()
  } catch (err) {
    Message.error(err.message || '导入配置加载失败')
  }
}

function applyMapping(source) {
  if (!source) return
  const columnCount = uploadInfo.value?.headers?.length || 0
  const pick = (value) =>
    value === null || value === undefined || Number(value) >= columnCount
      ? null
      : Number(value)

  mapping.header_row = Number(source.header_row || 1)
  mapping.external_id = pick(source.external_id)
  mapping.subject_name = pick(source.subject_name)
  mapping.phone_primary = pick(source.phone_primary)
  mapping.phone_extra = pick(source.phone_extra)

  const saved = source.custom_fields || {}
  const next = {}
  enabledFields.value.forEach((field) => {
    next[field.field_key] = pick(saved[field.field_key])
  })
  mapping.custom_fields = next
}

function pickFile() {
  fileInputRef.value?.click()
}

async function onFilePicked(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  const suffix = file.name.split('.').pop().toLowerCase()
  if (!['xlsx', 'xlsm'].includes(suffix)) {
    Message.warning('仅支持 .xlsx / .xlsm 文件')
    return
  }
  uploading.value = true
  previewResult.value = null
  try {
    const data = await uploadImportFile(importVersion.value, file)
    uploadInfo.value = data
    applyMapping(savedMapping.value || data.suggested_mapping)
    step.value = 1
    Message.success(`已读取 ${data.row_count} 行`)
  } catch (err) {
    Message.error(err.message || '文件读取失败')
  } finally {
    uploading.value = false
  }
}

function buildMapping() {
  const custom = {}
  Object.entries(mapping.custom_fields || {}).forEach(([key, value]) => {
    if (value !== null && value !== undefined && value !== '') {
      custom[key] = Number(value)
    }
  })
  return {
    header_row: Number(mapping.header_row || 1),
    external_id: mapping.external_id,
    subject_name: mapping.subject_name,
    phone_primary: mapping.phone_primary,
    phone_extra:
      mapping.phone_extra === null || mapping.phone_extra === undefined
        ? null
        : Number(mapping.phone_extra),
    custom_fields: custom,
    empty_tokens: ['-', '—', '/', '']
  }
}

function mappingReady() {
  const required = [
    mapping.external_id,
    mapping.subject_name,
    mapping.phone_primary
  ]
  if (required.some((value) => value === null || value === undefined || value === '')) {
    Message.warning('请先选择外部标识、主体名称和主号码所在的列')
    return false
  }
  return true
}

async function doPreview() {
  if (!uploadInfo.value || !mappingReady()) return
  previewLoading.value = true
  previewError.value = ''
  try {
    previewResult.value = await previewImport({
      token: uploadInfo.value.token,
      version: importVersion.value,
      mapping: buildMapping()
    })
  } catch (err) {
    previewResult.value = null
    previewError.value = err.message || '导入预览失败'
  } finally {
    previewLoading.value = false
  }
}

async function goPreview() {
  if (!mappingReady()) return
  step.value = 2
  await doPreview()
}

async function confirmRun() {
  if (!uploadInfo.value || !previewResult.value) return
  running.value = true
  try {
    if (saveMappingFlag.value) {
      try {
        await saveImportMapping(importVersion.value, buildMapping(), '管理员')
      } catch (err) {
        Message.warning(err.message || '映射保存失败，仍继续导入')
      }
    }
    await runImport({
      token: uploadInfo.value.token,
      version: importVersion.value,
      mapping: buildMapping(),
      file_name: uploadInfo.value.file_name,
      operator: '管理员'
    })
    Message.success('导入任务已开始')
    modalVisible.value = false
    page.value = 1
    await loadBatches()
  } catch (err) {
    Message.error(err.message || '导入启动失败')
  } finally {
    running.value = false
  }
}

async function loadDetail(batchId, silent = false) {
  if (!silent) detailLoading.value = true
  try {
    detail.value = await fetchImportBatch(batchId)
  } catch (err) {
    if (!silent) Message.error(err.message || '批次详情加载失败')
  } finally {
    detailLoading.value = false
  }
}

function openDetail(record) {
  detailVisible.value = true
  detail.value = null
  loadDetail(record.id)
}

onMounted(async () => {
  try {
    await loadVersions()
  } catch (err) {
    error.value = err.message || '字段版本加载失败'
  }
  await loadBatches()
})

onBeforeUnmount(stopPolling)
</script>

<template>
  <div class="import-page">
    <div class="card">
      <div class="card-head page-head">
        <div class="head-left">
          <h3>数据导入</h3>
          <span class="muted">支持 .xlsx / .xlsm，单次最多 5 万行</span>
        </div>
        <div class="head-right">
          <a-select
            v-model="statusFilter"
            :options="STATUS_OPTIONS"
            size="small"
            class="status-select"
            @change="reload"
          />
          <a-button size="small" @click="loadBatches()">刷新</a-button>
          <a-button type="primary" size="small" @click="openImport">新建导入</a-button>
        </div>
      </div>

      <a-alert v-if="error" type="error" closable class="hint" @close="error = ''">
        {{ error }}
      </a-alert>

      <a-table
        :columns="batchColumns"
        :data="batches"
        :loading="loading"
        :pagination="false"
        row-key="id"
        size="small"
        class="import-table"
      >
        <template #status="{ record }">
          <a-tag :color="statusMeta(record.status).color" size="small">
            {{ statusMeta(record.status).label }}
          </a-tag>
        </template>
        <template #created_at="{ record }">
          {{ fmtTime(record.created_at) }}
        </template>
        <template #actions="{ record }">
          <a-button type="text" size="small" @click="openDetail(record)">详情</a-button>
        </template>
        <template #empty><EmptyBlock /></template>
      </a-table>

      <div class="table-foot">
        <span class="muted">同一时间只允许一个导入任务运行</span>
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

    <a-modal
      v-model:visible="modalVisible"
      title="新建导入"
      :width="780"
      :mask-closable="false"
      :footer="false"
    >
      <a-steps :current="step + 1" class="import-steps" small>
        <a-step>上传文件</a-step>
        <a-step>列映射</a-step>
        <a-step>预览确认</a-step>
      </a-steps>

      <div v-if="step === 0" class="step-body">
        <div class="form-row">
          <span class="form-label">档案版本</span>
          <a-select
            v-model="importVersion"
            :options="versionOptions"
            size="small"
            class="form-select"
            @change="onVersionChange"
          />
        </div>
        <div class="upload-box">
          <div class="upload-text">
            <div v-if="uploadInfo" class="upload-file">
              <b>{{ uploadInfo.file_name }}</b>
              <span class="muted">
                共 {{ uploadInfo.row_count }} 行 · {{ uploadInfo.headers.length }} 列
              </span>
            </div>
            <span v-else class="muted">仅支持 .xlsx / .xlsm，最大 20MB</span>
          </div>
          <a-button size="small" :loading="uploading" @click="pickFile">
            {{ uploadInfo ? '重新选择' : '选择文件' }}
          </a-button>
          <input
            ref="fileInputRef"
            type="file"
            accept=".xlsx,.xlsm"
            class="file-input"
            @change="onFilePicked"
          />
        </div>
      </div>

      <div v-else-if="step === 1" class="step-body">
        <div class="mapping-grid">
          <div class="mapping-item">
            <span class="form-label">外部标识列 *</span>
            <a-select
              v-model="mapping.external_id"
              :options="columnOptions"
              size="small"
              allow-clear
              placeholder="请选择"
            />
          </div>
          <div class="mapping-item">
            <span class="form-label">主体名称列 *</span>
            <a-select
              v-model="mapping.subject_name"
              :options="columnOptions"
              size="small"
              allow-clear
              placeholder="请选择"
            />
          </div>
          <div class="mapping-item">
            <span class="form-label">主号码列 *</span>
            <a-select
              v-model="mapping.phone_primary"
              :options="columnOptions"
              size="small"
              allow-clear
              placeholder="请选择"
            />
          </div>
          <div class="mapping-item">
            <span class="form-label">更多电话列</span>
            <a-select
              v-model="mapping.phone_extra"
              :options="columnOptions"
              size="small"
              allow-clear
              placeholder="不导入"
            />
          </div>
          <div class="mapping-item">
            <span class="form-label">表头行号</span>
            <a-input-number v-model="mapping.header_row" :min="1" size="small" />
          </div>
        </div>

        <div class="mapping-fields">
          <h4>扩展字段</h4>
          <div v-if="enabledFields.length" class="field-list">
            <div v-for="field in enabledFields" :key="field.field_key" class="field-row">
              <span class="field-name">
                {{ field.field_name }}
                <em>{{ field.data_type }}</em>
              </span>
              <a-select
                v-model="mapping.custom_fields[field.field_key]"
                :options="columnOptions"
                size="small"
                allow-clear
                placeholder="不导入"
                class="field-select"
              />
            </div>
          </div>
          <EmptyBlock v-else />
        </div>
      </div>

      <div v-else class="step-body">
        <a-alert v-if="previewError" type="error" class="hint">
          {{ previewError }}
        </a-alert>
        <a-spin :loading="previewLoading" class="preview-spin">
          <template v-if="previewResult">
            <div class="stat-grid">
              <div class="stat-item">
                <div class="stat-label">总行数</div>
                <div class="stat-value">{{ previewResult.total_rows }}</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">有效行</div>
                <div class="stat-value">{{ previewResult.valid_count }}</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">无效行</div>
                <div class="stat-value">{{ previewResult.invalid_count }}</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">文件内重复</div>
                <div class="stat-value">{{ previewResult.duplicated_count }}</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">号码冲突</div>
                <div class="stat-value">{{ previewResult.conflict_count }}</div>
              </div>
              <div class="stat-item">
                <div class="stat-label">黑名单命中</div>
                <div class="stat-value">{{ previewResult.blacklist_count }}</div>
              </div>
            </div>

            <a-table
              :columns="sampleColumns"
              :data="previewResult.sample"
              :pagination="false"
              row-key="external_id"
              size="small"
              class="inner-table"
            >
              <template #phones="{ record }">
                {{ (record.phones || []).join('、') || '-' }}
              </template>
              <template #fields="{ record }">
                <span class="field-preview">
                  {{ Object.keys(record.fields || {}).length }} 个字段
                </span>
              </template>
              <template #empty><EmptyBlock /></template>
            </a-table>

            <div v-if="previewResult.errors?.length" class="error-list">
              <h4>错误示例（前 10 条）</h4>
              <div v-for="(item, index) in previewResult.errors.slice(0, 10)" :key="index" class="error-line">
                第 {{ item.row }} 行：{{ item.reason }}
              </div>
            </div>
          </template>
        </a-spin>

        <div class="save-mapping">
          <a-checkbox v-model="saveMappingFlag">保存本次列映射，下次自动套用</a-checkbox>
        </div>
      </div>

      <div class="modal-foot">
        <a-button v-if="step > 0" @click="step -= 1; previewResult = null">
          上一步
        </a-button>
        <a-button @click="modalVisible = false">取消</a-button>
        <a-button v-if="step === 0" type="primary" :disabled="!uploadInfo" @click="step = 1">
          下一步
        </a-button>
        <a-button v-if="step === 1" type="primary" @click="goPreview">下一步</a-button>
        <a-button
          v-if="step === 2"
          type="primary"
          :loading="running"
          :disabled="!previewResult"
          @click="confirmRun"
        >
          确认导入
        </a-button>
      </div>
    </a-modal>

    <a-drawer
      v-model:visible="detailVisible"
      title="批次详情"
      :width="660"
      :footer="false"
    >
      <a-spin :loading="detailLoading" class="detail-spin">
        <template v-if="detail">
          <div class="detail-head">
            <div class="detail-title">
              <b>{{ detail.batch.batch_no }}</b>
              <a-tag :color="statusMeta(detail.batch.status).color" size="small">
                {{ statusMeta(detail.batch.status).label }}
              </a-tag>
            </div>
            <div class="muted">
              {{ detail.batch.file_name }} · {{ detail.batch.version }} ·
              {{ fmtTime(detail.batch.created_at) }}
            </div>
          </div>

          <div v-if="detail.batch.status === 'RUNNING'" class="progress-block">
            <a-progress :percent="progressPercent" size="small" />
            <span class="muted">
              {{ detail.progress?.processed || 0 }} / {{ detail.progress?.total || detail.batch.total_rows }}
            </span>
          </div>

          <div class="stat-grid">
            <div class="stat-item">
              <div class="stat-label">总行数</div>
              <div class="stat-value">{{ detail.batch.total_rows }}</div>
            </div>
            <div class="stat-item">
              <div class="stat-label">主体数</div>
              <div class="stat-value">{{ detail.batch.subject_count }}</div>
            </div>
            <div class="stat-item">
              <div class="stat-label">号码数</div>
              <div class="stat-value">{{ detail.batch.contact_count }}</div>
            </div>
            <div class="stat-item">
              <div class="stat-label">无效行</div>
              <div class="stat-value">{{ detail.batch.invalid_count }}</div>
            </div>
            <div class="stat-item">
              <div class="stat-label">重复行</div>
              <div class="stat-value">{{ detail.batch.duplicated_count }}</div>
            </div>
            <div class="stat-item">
              <div class="stat-label">号码冲突</div>
              <div class="stat-value">{{ detail.batch.conflict_count }}</div>
            </div>
            <div class="stat-item">
              <div class="stat-label">黑名单命中</div>
              <div class="stat-value">{{ detail.batch.blacklist_count }}</div>
            </div>
          </div>

          <div class="error-list">
            <h4>错误明细（最多展示 10 条）</h4>
            <a-table
              v-if="detail.errors?.length"
              :columns="errorColumns"
              :data="detail.errors.slice(0, 10)"
              :pagination="false"
              size="small"
              class="inner-table"
            />
            <EmptyBlock v-else />
          </div>
        </template>
      </a-spin>
    </a-drawer>
  </div>
</template>

<style scoped>
.import-page {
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
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}

.head-left h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--text-1);
}

.head-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.status-select {
  width: 130px;
}

.hint {
  margin-bottom: 12px;
}

.import-table :deep(.arco-table-th),
.inner-table :deep(.arco-table-th) {
  background: #f7f8fa;
  color: var(--text-2);
  font-size: 12px;
  font-weight: 500;
}

.import-table :deep(.arco-table-td),
.inner-table :deep(.arco-table-td) {
  font-size: 12px;
}

.table-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 12px;
}

.import-steps {
  margin-bottom: 18px;
}

.step-body {
  min-height: 260px;
}

.form-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}

.form-label {
  color: var(--text-2);
  font-size: 12px;
  white-space: nowrap;
}

.form-select {
  width: 220px;
}

.upload-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 22px 20px;
  border: 1px dashed var(--border);
  border-radius: var(--radius);
  background: #fafbfc;
}

.upload-text {
  min-width: 0;
}

.upload-file {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.file-input {
  display: none;
}

.mapping-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 20px;
  margin-bottom: 18px;
}

.mapping-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.mapping-item :deep(.arco-select) {
  width: 100%;
}

.mapping-fields {
  border-top: 1px solid var(--border-light);
  padding-top: 14px;
}

.mapping-fields h4,
.error-list h4 {
  margin: 0 0 10px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-1);
}

.field-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 20px;
  max-height: 220px;
  overflow-y: auto;
  padding-right: 4px;
}

.field-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.field-name {
  flex: 1;
  min-width: 0;
  color: var(--text-2);
  font-size: 12px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.field-name em {
  margin-left: 4px;
  color: var(--text-4);
  font-style: normal;
  font-size: 11px;
}

.field-select {
  width: 170px;
  flex: none;
}

.preview-spin {
  display: block;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}

.stat-item {
  padding: 12px 14px;
  border-radius: var(--radius);
  background: #fafbfc;
}

.stat-label {
  color: var(--text-3);
  font-size: 12px;
}

.stat-value {
  margin-top: 6px;
  color: var(--text-1);
  font-size: 22px;
  font-weight: 600;
  line-height: 1;
}

.field-preview {
  color: var(--text-3);
  font-size: 12px;
}

.error-list {
  margin-top: 16px;
}

.error-line {
  padding: 4px 0;
  color: var(--text-2);
  font-size: 12px;
  border-bottom: 1px dashed var(--border-light);
}

.save-mapping {
  margin-top: 14px;
  font-size: 12px;
  color: var(--text-2);
}

.modal-foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 16px;
  margin-top: 8px;
  border-top: 1px solid var(--border-light);
}

.detail-spin {
  display: block;
}

.detail-head {
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border-light);
  margin-bottom: 14px;
}

.detail-title {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
  color: var(--text-1);
  font-size: 14px;
}

.progress-block {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
}

.progress-block :deep(.arco-progress) {
  flex: 1;
}

@media (max-width: 900px) {
  .head-right {
    flex-wrap: wrap;
  }

  .mapping-grid,
  .field-list {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { Message } from '@arco-design/web-vue'
import { createCallTask, updateCallTask } from '../api/callTasks'

const props = defineProps({
  visible: { type: Boolean, default: false },
  mode: { type: String, default: 'create' },
  task: { type: Object, default: null },
  options: { type: Object, default: () => ({}) }
})
const emit = defineEmits(['update:visible', 'saved'])

const formRef = ref(null)
const saving = ref(false)

const EMPTY_FORM = () => ({
  name: '',
  dialog_flow_id: undefined,
  phone_number_ids: [],
  concurrency_quota: 1,
  robot_count: 1,
  daily_start_time: '09:00:00',
  daily_end_time: '18:00:00',
  days_of_week: ['MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY'],
  mode: 'MANUAL',
  priority: 100,
  description: ''
})

const form = ref(EMPTY_FORM())

const rules = {
  name: [{ required: true, message: '请输入任务名称' }],
  dialog_flow_id: [{ required: true, message: '请选择话术 BOT' }],
  phone_number_ids: [{ required: true, type: 'array', minLength: 1, message: '请选择主叫线路' }],
  daily_start_time: [{ required: true, message: '请选择开始时间' }],
  daily_end_time: [{ required: true, message: '请选择结束时间' }],
  days_of_week: [{ required: true, type: 'array', minLength: 1, message: '请选择拨打星期' }]
}

const botOptions = computed(() => {
  const list = (props.options?.dialog_bots || []).map((bot) => ({
    label: bot.name,
    value: bot.id
  }))
  const current = props.task
  if (
    current?.dialog_flow_id &&
    !list.some((item) => item.value === current.dialog_flow_id)
  ) {
    list.unshift({
      label: current.dialog_flow_name || String(current.dialog_flow_id),
      value: current.dialog_flow_id
    })
  }
  return list
})

const lineOptions = computed(() =>
  (props.options?.lines || []).map((line) => {
    const primary = line.phone || line.name
    const secondary = line.name && line.phone && line.name !== line.phone ? ` · ${line.name}` : ''
    return {
      label: `${primary}${secondary}（${line.type}）`,
      value: line.id,
      disabled: !line.enabled || !line.support_out || line.stopped
    }
  })
)

const dayOptions = computed(
  () => props.options?.days || [
    { value: 'MONDAY', label: '周一' },
    { value: 'TUESDAY', label: '周二' },
    { value: 'WEDNESDAY', label: '周三' },
    { value: 'THURSDAY', label: '周四' },
    { value: 'FRIDAY', label: '周五' },
    { value: 'SATURDAY', label: '周六' },
    { value: 'SUNDAY', label: '周日' }
  ]
)

watch(
  () => props.visible,
  (open) => {
    if (!open) return
    if (props.mode === 'edit' && props.task) {
      form.value = {
        name: props.task.name || '',
        dialog_flow_id: props.task.dialog_flow_id || undefined,
        phone_number_ids: [...(props.task.phone_number_ids || [])],
        concurrency_quota: props.task.concurrency || 1,
        robot_count: props.task.robot_count || 1,
        daily_start_time: props.task.daily_start || '09:00:00',
        daily_end_time: props.task.daily_end || '18:00:00',
        days_of_week: [...(props.task.days || [])],
        mode: props.task.mode || 'MANUAL',
        priority: props.task.priority ?? 100,
        description: props.task.description || ''
      }
    } else {
      form.value = EMPTY_FORM()
    }
    nextTick(() => formRef.value?.clearValidate())
  }
)

function close() {
  emit('update:visible', false)
}

async function submit() {
  const errors = await formRef.value?.validate()
  if (errors) return

  saving.value = true
  try {
    const payload = {
      ...form.value,
      days_of_week: [...form.value.days_of_week]
    }
    if (props.mode === 'edit' && props.task) {
      await updateCallTask(props.task.id, payload)
      Message.success('任务已更新')
    } else {
      await createCallTask(payload)
      Message.success('任务已创建')
    }
    emit('saved')
    close()
  } catch (err) {
    Message.error(err.message || '保存失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <a-drawer
    :visible="visible"
    :width="580"
    unmount-on-close
    @cancel="close"
  >
    <template #title>{{ mode === 'edit' ? '编辑任务' : '新建任务' }}</template>

    <a-alert v-if="!botOptions.length" type="warning" class="form-alert">
      未配置话术白名单（AICC_DIALOG_BOTS），请先在 .env 中配置后再创建任务。
    </a-alert>

    <a-form ref="formRef" :model="form" :rules="rules" layout="vertical">
      <a-form-item field="name" label="任务名称">
        <a-input v-model="form.name" placeholder="请输入任务名称" allow-clear />
      </a-form-item>

      <a-form-item field="dialog_flow_id" label="话术 BOT">
        <a-select
          v-model="form.dialog_flow_id"
          :options="botOptions"
          placeholder="请选择话术"
          allow-search
        />
      </a-form-item>

      <a-form-item field="phone_number_ids" label="主叫线路">
        <a-select
          v-model="form.phone_number_ids"
          :options="lineOptions"
          placeholder="请选择线路，可多选"
          multiple
          allow-search
        />
      </a-form-item>

      <div class="form-row">
        <a-form-item field="concurrency_quota" label="并发数">
          <a-input-number v-model="form.concurrency_quota" :min="1" :max="999" />
        </a-form-item>
        <a-form-item field="robot_count" label="BOT 数量">
          <a-input-number v-model="form.robot_count" :min="1" :max="999" />
        </a-form-item>
      </div>

      <div class="form-row">
        <a-form-item field="daily_start_time" label="每日开始时间">
          <a-time-picker v-model="form.daily_start_time" format="HH:mm:ss" />
        </a-form-item>
        <a-form-item field="daily_end_time" label="每日结束时间">
          <a-time-picker v-model="form.daily_end_time" format="HH:mm:ss" />
        </a-form-item>
      </div>

      <a-form-item field="days_of_week" label="拨打星期">
        <a-checkbox-group v-model="form.days_of_week" :options="dayOptions" />
      </a-form-item>

      <a-form-item field="mode" label="启动方式">
        <a-radio-group v-model="form.mode">
          <a-radio value="MANUAL">手动启动</a-radio>
          <a-radio value="AUTO">自动启动</a-radio>
        </a-radio-group>
      </a-form-item>

      <a-form-item field="priority" label="优先级">
        <a-input-number v-model="form.priority" :min="0" :max="9999" />
      </a-form-item>

      <a-form-item field="description" label="任务描述">
        <a-textarea
          v-model="form.description"
          placeholder="选填，用于备注任务用途"
          :auto-size="{ minRows: 2, maxRows: 4 }"
        />
      </a-form-item>
    </a-form>

    <template #footer>
      <a-button @click="close">取消</a-button>
      <a-button type="primary" :loading="saving" @click="submit">保存</a-button>
    </template>
  </a-drawer>
</template>

<style scoped>
.form-alert {
  margin-bottom: 16px;
}

.form-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

:deep(.arco-input-number),
:deep(.arco-time-picker),
:deep(.arco-select) {
  width: 100%;
}
</style>

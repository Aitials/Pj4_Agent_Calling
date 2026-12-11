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
const advancedKeys = ref([])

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
  description: '',
  start_time: '',
  is_prior: false,
  cs_staff_group_id: 0,
  sms_template_id: 0,
  redial_times: 0,
  redial_interval: 0,
  redial_condition: [],
  customer_white_group_ids: []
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

const staffOptions = computed(() => [
  { value: 0, label: '不转人工' },
  ...(props.options?.staff_groups || []).map((item) => ({
    value: item.id,
    label: item.name
  }))
])

const smsOptions = computed(() => [
  { value: 0, label: '不发送短信' },
  ...(props.options?.sms_templates || []).map((item) => ({
    value: item.id,
    label: item.name
  }))
])

const whiteGroupOptions = computed(() =>
  (props.options?.white_groups || []).map((item) => ({
    value: item.id,
    label: item.name
  }))
)

const redialOptions = computed(() => props.options?.redial_conditions || [])

watch(
  () => props.visible,
  (open) => {
    if (!open) return
    advancedKeys.value = []
    if (props.mode === 'edit' && props.task) {
      const base = EMPTY_FORM()
      form.value = {
        ...base,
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

  if (props.mode !== 'edit') {
    if (form.value.mode === 'AUTO' && !form.value.start_time) {
      Message.warning('请选择自动开始日期')
      return
    }
    const redialTimes = Number(form.value.redial_times || 0)
    const redialInterval = Number(form.value.redial_interval || 0)
    if (Boolean(redialTimes) !== Boolean(redialInterval)) {
      Message.warning('重拨次数与重拨间隔必须同时填写')
      return
    }
    if (form.value.redial_condition?.length && !redialTimes) {
      Message.warning('设置重拨条件前请先填写重拨次数与重拨间隔')
      return
    }
  }

  saving.value = true
  try {
    const payload = {
      ...form.value,
      days_of_week: [...form.value.days_of_week]
    }
    if (props.mode === 'edit' && props.task) {
      await updateCallTask(props.task.id, payload)
      Message.success('任务已更新')
      emit('saved', { created: false, id: props.task.id })
    } else {
      const result = await createCallTask(payload)
      Message.success(result.message || '任务已创建')
      emit('saved', { created: true, id: result.id })
    }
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

      <template v-if="mode === 'edit'">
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
      </template>

      <a-collapse
        v-else
        v-model:active-key="advancedKeys"
        :bordered="false"
        class="advanced-collapse"
      >
        <a-collapse-item key="advanced" header="高级选项（选填）">
          <a-form-item field="mode" label="启动方式">
            <a-radio-group v-model="form.mode">
              <a-radio value="MANUAL">手动启动</a-radio>
              <a-radio value="AUTO">自动启动</a-radio>
            </a-radio-group>
          </a-form-item>

          <a-form-item
            v-if="form.mode === 'AUTO'"
            field="start_time"
            label="自动开始日期"
          >
            <a-date-picker
              v-model="form.start_time"
              show-time
              format="YYYY-MM-DD HH:mm:ss"
              value-format="YYYY-MM-DD HH:mm:ss"
              placeholder="请选择自动开始时间"
            />
          </a-form-item>

          <a-form-item field="is_prior" label="优先任务">
            <a-switch v-model="form.is_prior" />
            <span class="field-tip">开启后多任务并发不足时优先执行</span>
          </a-form-item>

          <div class="form-row">
            <a-form-item field="redial_times" label="重拨次数">
              <a-input-number v-model="form.redial_times" :min="0" :max="10" />
            </a-form-item>
            <a-form-item field="redial_interval" label="重拨间隔（分钟）">
              <a-input-number v-model="form.redial_interval" :min="0" :max="10000" />
            </a-form-item>
          </div>

          <a-form-item field="redial_condition" label="重拨条件">
            <a-select
              v-model="form.redial_condition"
              :options="redialOptions"
              multiple
              allow-clear
              placeholder="不选则不限"
            />
          </a-form-item>

          <a-form-item field="cs_staff_group_id" label="转人工坐席组">
            <a-select v-model="form.cs_staff_group_id" :options="staffOptions" />
          </a-form-item>

          <a-form-item field="sms_template_id" label="短信模板">
            <a-select v-model="form.sms_template_id" :options="smsOptions" />
          </a-form-item>

          <a-form-item field="customer_white_group_ids" label="客户白名单组">
            <a-select
              v-model="form.customer_white_group_ids"
              :options="whiteGroupOptions"
              multiple
              allow-clear
              placeholder="不选则不限制"
            />
          </a-form-item>

          <a-form-item field="description" label="任务描述">
            <a-textarea
              v-model="form.description"
              placeholder="选填，用于备注任务用途"
              :auto-size="{ minRows: 2, maxRows: 4 }"
            />
          </a-form-item>
        </a-collapse-item>
      </a-collapse>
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

.advanced-collapse {
  margin-top: 4px;
  background: #f7f8fa;
  border-radius: 4px;
  padding: 0 12px;
}

.field-tip {
  margin-left: 10px;
  color: var(--text-3, #86909c);
  font-size: 12px;
}

:deep(.arco-input-number),
:deep(.arco-time-picker),
:deep(.arco-date-picker),
:deep(.arco-select) {
  width: 100%;
}
</style>

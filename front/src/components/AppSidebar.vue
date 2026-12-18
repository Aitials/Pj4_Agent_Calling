<script setup>
import { computed, ref, watch } from 'vue'
import {
  IconBarChart,
  IconBulb,
  IconDown,
  IconFile,
  IconHistory,
  IconHome,
  IconPhone,
  IconRobot,
  IconSafe,
  IconSettings,
  IconUser,
  IconUserGroup
} from '@arco-design/web-vue/es/icon'
import logoUrl from '../assets/logo.png'

const props = defineProps({
  module: { type: String, default: 'call-center' },
  modelValue: { type: String, default: 'home' }
})
const emit = defineEmits(['update:modelValue'])

const callCenterItems = [
  { key: 'home', label: '首页', icon: IconHome },
  { key: 'call-task', label: '呼叫任务', icon: IconPhone },
  { key: 'seat', label: '建设中~', icon: IconUserGroup },
  { key: 'history', label: '联系历史', icon: IconHistory },
  { key: 'call-stats', label: '通话统计', icon: IconBarChart },
  { key: 'opportunity', label: '商机分析', icon: IconBulb },
  { key: 'billing', label: '计费汇总', icon: IconFile },
  { key: 'ai-analysis', label: 'AI分析设置', icon: IconRobot },
  { key: 'token-usage', label: 'Token用量', icon: IconSafe },
  { key: 'settings', label: '设置', icon: IconSettings }
]

const moduleConfig = {
  'call-center': { title: 'AI外呼', items: callCenterItems },
  customer: {
    title: '客户档案',
    items: [{ key: 'customer-profile', label: '客户档案', icon: IconUser }]
  },
  fields: {
    title: '字段管理',
    items: [
      { key: 'field-manage', label: '字段管理', icon: IconSettings },
      { key: 'data-import', label: '数据导入', icon: IconFile }
    ]
  },
  enterprise: {
    title: '企业',
    items: [
      { key: 'enterprise-info', label: '企业信息', icon: IconUserGroup },
      { key: 'enterprise-contacts', label: '通讯录', icon: IconUser },
      { key: 'enterprise-sales', label: '人员管理', icon: IconUser }
    ]
  }
}

const group = computed(() => moduleConfig[props.module] || moduleConfig['call-center'])
const items = computed(() => group.value.items)

const collapsed = ref(false)
watch(() => props.module, () => {
  collapsed.value = false
})
</script>

<template>
  <aside class="sidebar">
    <div class="brand">
      <img class="brand-logo" :src="logoUrl" alt="派易科技" />
      <span class="brand-name">派易科技</span>
    </div>

    <div class="menu-group">
      <div class="group-title" @click="collapsed = !collapsed">
        <span>{{ group.title }}</span>
        <IconDown class="group-arrow" :class="{ collapsed }" />
      </div>
      <nav v-show="!collapsed" class="menu">
        <a
          v-for="item in items"
          :key="item.key"
          class="menu-item"
          :class="{ active: modelValue === item.key }"
          @click="emit('update:modelValue', item.key)"
        >
          <component :is="item.icon" class="menu-icon" />
          <span>{{ item.label }}</span>
        </a>
        <div v-if="!items.length" class="menu-empty">建设中~</div>
      </nav>
    </div>
  </aside>
</template>

<style scoped>
.sidebar {
  width: var(--sidebar-width);
  flex: none;
  background: #fff;
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  overflow-y: auto;
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 64px;
  padding: 0 20px;
  flex: none;
}

.brand-logo {
  width: 32px;
  height: 32px;
  object-fit: contain;
}

.brand-name {
  font-size: 16px;
  font-weight: 600;
  color: var(--text-1);
  letter-spacing: 0.5px;
}

.menu-group {
  padding: 4px 12px 16px;
}

.group-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 8px;
  color: var(--text-3);
  font-size: 12px;
  cursor: pointer;
  user-select: none;
  border-radius: 4px;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.group-title:hover {
  background: #f7f8fa;
  color: var(--text-2);
}

.group-arrow {
  font-size: 12px;
  transform: rotate(180deg);
  transition: transform 0.2s ease;
}

.group-arrow.collapsed {
  transform: rotate(0deg);
}

.menu {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.menu-item {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 38px;
  padding: 0 10px;
  border-radius: 4px;
  color: var(--text-2);
  font-size: 14px;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.menu-item:hover {
  background: #f7f8fa;
}

.menu-item.active {
  background: var(--primary-light);
  color: var(--primary);
  font-weight: 500;
}

.menu-icon {
  font-size: 16px;
}

.menu-empty {
  padding: 10px;
  color: var(--text-4);
  font-size: 12px;
}
</style>

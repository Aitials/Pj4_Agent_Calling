<script setup>
import {
  IconBarChart,
  IconCustomerService,
  IconDesktop,
  IconDown,
  IconMore,
  IconNotification,
  IconSettings
} from '@arco-design/web-vue/es/icon'

const props = defineProps({
  activeModule: { type: String, default: 'call-center' }
})
const emit = defineEmits(['update:activeModule'])

const menus = [
  { key: 'call-center', label: '呼叫中心' },
  { key: 'customer', label: '客户档案' },
  { key: 'fields', label: '字段管理' }
]

function selectModule(key) {
  if (key !== props.activeModule) emit('update:activeModule', key)
}
</script>

<template>
  <header class="topbar">
    <nav class="topnav">
      <a
        v-for="item in menus"
        :key="item.key"
        class="topnav-item"
        :class="{ active: activeModule === item.key }"
        @click="selectModule(item.key)"
      >
        {{ item.label }}
      </a>
      <span class="gear"><IconSettings /></span>
    </nav>

    <div class="topbar-right">
      <div class="calling-pill">
        <span class="calling-icon"><IconCustomerService /></span>
        正在呼叫 <b>0</b>
      </div>
      <span
        class="entry"
        :class="{ active: activeModule === 'enterprise' }"
        @click="selectModule('enterprise')"
      ><IconDesktop /> 企业</span>
      <span class="icon-btn"><IconNotification /></span>
      <span class="icon-btn"><IconBarChart /></span>
      <span class="icon-btn"><IconMore /></span>
      <span class="divider"></span>
      <span class="avatar">派</span>
      <span class="account">
        <b>派易科技</b>
        <em>管理员</em>
      </span>
      <IconDown class="icon-btn" />
    </div>
  </header>
</template>

<style scoped>
.topbar {
  height: var(--header-height);
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px;
  background: #fff;
  border-bottom: 1px solid var(--border);
}

.topnav {
  display: flex;
  align-items: center;
  gap: 26px;
  height: 100%;
}

.topnav-item {
  position: relative;
  color: var(--text-2);
  font-size: 14px;
  line-height: var(--header-height);
  cursor: pointer;
  white-space: nowrap;
}

.topnav-item.active {
  color: var(--primary);
  font-weight: 500;
}

.topnav-item.active::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  background: var(--primary);
}

.gear {
  display: inline-flex;
  color: var(--text-3);
  font-size: 16px;
  cursor: pointer;
}

.topbar-right {
  display: flex;
  align-items: center;
  gap: 14px;
  color: var(--text-2);
  font-size: 13px;
  white-space: nowrap;
}

.calling-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 14px 0 8px;
  border-radius: 16px;
  background: #f7f8fa;
  color: var(--text-2);
}

.calling-pill b {
  color: var(--text-1);
  font-size: 15px;
}

.calling-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: var(--primary);
  color: #fff;
  font-size: 12px;
}

.entry {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
}

.entry.active {
  color: var(--primary);
}

.icon-btn {
  display: inline-flex;
  color: var(--text-2);
  font-size: 16px;
  cursor: pointer;
}

.divider {
  width: 1px;
  height: 16px;
  background: var(--border);
}

.avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--primary);
  color: #fff;
  font-size: 13px;
}

.account {
  display: flex;
  flex-direction: column;
  line-height: 1.25;
}

.account b {
  color: var(--text-1);
  font-size: 13px;
  font-weight: 600;
}

.account em {
  color: var(--text-3);
  font-size: 11px;
  font-style: normal;
}
</style>

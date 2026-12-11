<script setup>
import { computed, ref } from 'vue'
import { IconCustomerService } from '@arco-design/web-vue/es/icon'
import AppHeader from './components/AppHeader.vue'
import AppSidebar from './components/AppSidebar.vue'
import AppWatermark from './components/AppWatermark.vue'
import DashboardHome from './views/DashboardHome.vue'
import BillingHome from './views/BillingHome.vue'
import TokenUsage from './views/TokenUsage.vue'
import CallTasks from './views/CallTasks.vue'
import CallStats from './views/CallStats.vue'
import CallHistory from './views/CallHistory.vue'
import CustomerProfile from './views/CustomerProfile.vue'
import FieldManage from './views/FieldManage.vue'
import ImportData from './views/ImportData.vue'

const activeModule = ref('call-center')
const menuState = ref({
  'call-center': 'home',
  customer: 'customer-profile',
  fields: 'field-manage'
})

const activeMenu = computed({
  get: () => menuState.value[activeModule.value] || '',
  set: (value) => {
    menuState.value[activeModule.value] = value
  }
})

const callCenterViews = {
  home: DashboardHome,
  billing: BillingHome,
  'token-usage': TokenUsage,
  'call-task': CallTasks,
  'call-stats': CallStats,
  history: CallHistory
}
const currentCallCenterView = computed(
  () => callCenterViews[activeMenu.value] || null
)
</script>

<template>
  <div class="app">
    <AppHeader v-model:active-module="activeModule" />
    <div class="app-body">
      <AppSidebar :module="activeModule" v-model="activeMenu" />
      <main class="app-main">
        <CustomerProfile v-if="activeModule === 'customer'" />
        <template v-else-if="activeModule === 'fields'">
          <ImportData v-if="activeMenu === 'data-import'" />
          <FieldManage v-else />
        </template>
        <component
          :is="currentCallCenterView"
          v-else-if="activeModule === 'call-center' && currentCallCenterView"
        />
        <div v-else class="card placeholder">该模块尚未接入</div>
      </main>
    </div>
    <button class="help-fab" title="在线帮助">
      <IconCustomerService />
    </button>
    <AppWatermark />
  </div>
</template>

<style scoped>
.app {
  height: 100%;
  display: flex;
  flex-direction: column;
  background: var(--bg-page);
}

.app-body {
  flex: 1;
  min-height: 0;
  display: flex;
}

.app-main {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  padding: 16px;
}

.placeholder {
  color: var(--text-3);
  text-align: center;
  padding: 60px 0;
}

.help-fab {
  position: fixed;
  right: 0;
  top: 58%;
  width: 40px;
  height: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: none;
  border-radius: 6px 0 0 6px;
  background: var(--primary);
  color: #fff;
  font-size: 18px;
  cursor: pointer;
  box-shadow: 0 2px 8px rgba(22, 93, 255, 0.35);
}
</style>

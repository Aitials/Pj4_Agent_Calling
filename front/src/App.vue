<script setup>
import { IconCustomerService } from '@arco-design/web-vue/es/icon'
import AppHeader from './components/AppHeader.vue'
import AppSidebar from './components/AppSidebar.vue'
import DashboardHome from './views/DashboardHome.vue'
</script>

<template>
  <div class="app">
    <AppHeader />
    <div class="app-body">
      <AppSidebar />
      <main class="app-main">
        <DashboardHome />
      </main>
    </div>
    <button class="help-fab" title="在线帮助">
      <IconCustomerService />
    </button>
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

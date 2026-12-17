<script setup>
import { ref } from 'vue'
import BusinessIntent from '../components/BusinessIntent.vue'
import BusinessHourly from '../components/BusinessHourly.vue'
import BusinessLocation from '../components/BusinessLocation.vue'

const activeTab = ref('intent')
</script>

<template>
  <div class="biz-page">
    <div class="card biz-tabs-card">
      <a-tabs v-model:active-key="activeTab" lazy-load class="biz-tabs">
        <a-tab-pane key="intent" title="意向分析">
          <BusinessIntent />
        </a-tab-pane>
        <a-tab-pane key="hourly" title="时段分析">
          <BusinessHourly />
        </a-tab-pane>
        <a-tab-pane key="location" title="归属地分析">
          <BusinessLocation />
        </a-tab-pane>
      </a-tabs>
    </div>
  </div>
</template>

<style scoped>
.biz-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.biz-tabs-card {
  padding: 18px 16px 16px;
  border-radius: 6px;
}

.biz-tabs :deep(.arco-tabs-content) {
  padding-top: 6px;
}
</style>

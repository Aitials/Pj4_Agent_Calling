<template>
  <div class="enterprise-info">
    <!-- 企业概览大卡 -->
    <div class="card overview">
      <div class="card-head">
        <h3>派易科技</h3>
      </div>
      <div class="balance-row">
        <span class="balance-label">账户余额</span>
        <span class="balance-value">¥ 0.00 元</span>
      </div>
    </div>

    <!-- 三占位卡 -->
    <div class="placeholder-grid">
      <div v-for="i in 3" :key="i" class="card placeholder-card">建设中~</div>
    </div>
  </div>
</template>

<style scoped>
.enterprise-info {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.overview {
  /* 复用全局 .card */
}

.balance-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-top: 4px;
}

.balance-label {
  color: var(--text-3);
  font-size: 13px;
}

.balance-value {
  font-size: 22px;
  font-weight: 600;
  color: var(--text-1);
  letter-spacing: 0.5px;
}

.placeholder-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
}

.placeholder-card {
  min-height: 140px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-3);
  font-size: 13px;
}
</style>

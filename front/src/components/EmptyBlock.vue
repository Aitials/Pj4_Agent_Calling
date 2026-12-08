<template>
  <div class="empty-state">
    <svg width="64" height="58" viewBox="0 0 64 58" fill="none" xmlns="http://www.w3.org/2000/svg">
      <rect x="21" y="9" width="26" height="34" rx="3" fill="#E5E6EB" />
      <rect x="26" y="17" width="12" height="2" rx="1" fill="#C9CDD4" />
      <rect x="26" y="23" width="16" height="2" rx="1" fill="#C9CDD4" />
      <rect x="26" y="29" width="9" height="2" rx="1" fill="#C9CDD4" />
      <circle cx="46" cy="15" r="7" fill="#FFD54D" />
      <circle cx="15" cy="37" r="2" fill="#FFD54D" />
    </svg>
    <span>暂无数据</span>
  </div>
</template>

<style scoped>
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 28px 0;
  color: var(--text-3);
  font-size: 12px;
}
</style>

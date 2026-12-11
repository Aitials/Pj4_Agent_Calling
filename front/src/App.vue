<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { IconCustomerService } from '@arco-design/web-vue/es/icon'
import AppHeader from './components/AppHeader.vue'
import AppSidebar from './components/AppSidebar.vue'
import AppWatermark from './components/AppWatermark.vue'
import { MEMORY_KEY, MENU_PATH, MODULE_DEFAULT, VALID_PATHS } from './router'

const route = useRoute()
const router = useRouter()

const mainRef = ref(null)

/** 占位菜单（席位 / 商机 / 机器人 / 设置）的高亮，不产生 URL */
const pendingPlaceholder = ref('')

/** 读模块记忆：非法路径一律丢弃，避免旧 key 把用户带到 404 */
function readMemory() {
  try {
    const raw = JSON.parse(localStorage.getItem(MEMORY_KEY) || '{}')
    const safe = {}
    if (raw && typeof raw === 'object') {
      for (const [mod, path] of Object.entries(raw)) {
        if (VALID_PATHS.has(path)) safe[mod] = path
      }
    }
    return safe
  } catch {
    return {}
  }
}

const lastPath = ref(readMemory())

/** 一级模块：唯一来源是当前路由 */
const activeModule = computed(() => route.meta.module || 'call-center')

/**
 * 二级菜单：get 由路由派生（占位时用 pendingPlaceholder 覆盖），
 * set 负责把点击翻译成路由跳转，AppSidebar 的 v-model 无需改动。
 */
const activeMenu = computed({
  get: () => pendingPlaceholder.value || route.meta.menu || '',
  set: (key) => {
    const target = MENU_PATH.get(`${activeModule.value}:${key}`)
    if (target) {
      pendingPlaceholder.value = ''
      router.push(target)
    } else {
      pendingPlaceholder.value = key
    }
  }
})

/** 顶部模块切换：回该模块上次访问的子页 */
const headerModule = computed({
  get: () => activeModule.value,
  set: (mod) => {
    if (mod === activeModule.value) return
    pendingPlaceholder.value = ''
    const target =
      lastPath.value[mod] || MODULE_DEFAULT[mod] || MODULE_DEFAULT['call-center']
    router.push(target)
  }
})

watch(
  () => route.fullPath,
  (path) => {
    // 统一在此清理占位态，避免出现「高亮 A、URL 是 B」的漂移
    pendingPlaceholder.value = ''

    const mod = route.meta.module
    if (mod) {
      lastPath.value = { ...lastPath.value, [mod]: path }
      try {
        localStorage.setItem(MEMORY_KEY, JSON.stringify(lastPath.value))
      } catch {
        /* 隐私模式等场景写不进去，忽略即可 */
      }
    }

    // .app-main 是滚动容器（不是 window），scrollBehavior 对它无效，需手动回顶
    nextTick(() => mainRef.value?.scrollTo({ top: 0 }))
  }
)
</script>

<template>
  <div class="app">
    <AppHeader v-model:active-module="headerModule" />
    <div class="app-body">
      <AppSidebar :module="activeModule" v-model="activeMenu" />
      <main ref="mainRef" class="app-main">
        <div v-if="pendingPlaceholder" class="card placeholder">该模块尚未接入</div>
        <router-view v-else />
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

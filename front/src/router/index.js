import { createRouter, createWebHashHistory } from 'vue-router'
import DashboardHome from '../views/DashboardHome.vue'
import BillingHome from '../views/BillingHome.vue'
import TokenUsage from '../views/TokenUsage.vue'
import BotAnalysisSettings from '../views/BotAnalysisSettings.vue'
import CallTasks from '../views/CallTasks.vue'
import CallStats from '../views/CallStats.vue'
import OpportunityAnalysis from '../views/OpportunityAnalysis.vue'
import CallHistory from '../views/CallHistory.vue'
import Settings from '../views/Settings.vue'
import CustomerProfile from '../views/CustomerProfile.vue'
import FieldManage from '../views/FieldManage.vue'
import ImportData from '../views/ImportData.vue'
import EnterpriseHome from '../views/EnterpriseHome.vue'
import Contacts from '../views/Contacts.vue'
import Sales from '../views/Sales.vue'

/** 一级模块 -> 默认落点（从未访问过该模块时使用） */
export const MODULE_DEFAULT = {
  'call-center': '/call-center/home',
  customer: '/customer/profile',
  fields: '/fields/manage',
  enterprise: '/enterprise/info'
}

/** 模块记忆（切换模块时回上次子页）使用的 localStorage key */
export const MEMORY_KEY = 'aicc.lastPath'

export const routes = [
  { path: '/', redirect: MODULE_DEFAULT['call-center'] },

  // ---------------- 呼叫中心 ----------------
  { path: '/call-center/home', component: DashboardHome, meta: { module: 'call-center', menu: 'home' } },
  { path: '/call-center/call-task', component: CallTasks, meta: { module: 'call-center', menu: 'call-task' } },
  { path: '/call-center/history', component: CallHistory, meta: { module: 'call-center', menu: 'history' } },
  { path: '/call-center/call-stats', component: CallStats, meta: { module: 'call-center', menu: 'call-stats' } },
  { path: '/call-center/opportunity', component: OpportunityAnalysis, meta: { module: 'call-center', menu: 'opportunity' } },
  { path: '/call-center/billing', component: BillingHome, meta: { module: 'call-center', menu: 'billing' } },
  { path: '/call-center/ai-analysis', component: BotAnalysisSettings, meta: { module: 'call-center', menu: 'ai-analysis' } },
  { path: '/call-center/token-usage', component: TokenUsage, meta: { module: 'call-center', menu: 'token-usage' } },
  { path: '/call-center/settings', component: Settings, meta: { module: 'call-center', menu: 'settings' } },

  // ---------------- 客户档案 ----------------
  { path: '/customer/profile', component: CustomerProfile, meta: { module: 'customer', menu: 'customer-profile' } },

  // ---------------- 字段管理 ----------------
  { path: '/fields/manage', component: FieldManage, meta: { module: 'fields', menu: 'field-manage' } },
  { path: '/fields/import', component: ImportData, meta: { module: 'fields', menu: 'data-import' } },

  // ---------------- 企业 ----------------
  { path: '/enterprise/info', component: EnterpriseHome, meta: { module: 'enterprise', menu: 'enterprise-info' } },
  { path: '/enterprise/contacts', component: Contacts, meta: { module: 'enterprise', menu: 'enterprise-contacts' } },
  { path: '/enterprise/sales', component: Sales, meta: { module: 'enterprise', menu: 'enterprise-sales' } },

  // 未知 hash 一律回落首页
  { path: '/:pathMatch(.*)*', redirect: MODULE_DEFAULT['call-center'] }
]

/**
 * 二级菜单 key -> 路径，由路由表反推，避免路由和菜单两处维护。
 * key 形如 `call-center:home`
 */
export const MENU_PATH = new Map(
  routes.filter((r) => r.meta).map((r) => [`${r.meta.module}:${r.meta.menu}`, r.path])
)

/** 合法页面路径集合：用于校验 localStorage 里的历史路径，脏数据一律丢弃 */
export const VALID_PATHS = new Set(
  routes.filter((r) => r.component && r.path !== '/').map((r) => r.path)
)

export default createRouter({
  history: createWebHashHistory(),
  routes
})

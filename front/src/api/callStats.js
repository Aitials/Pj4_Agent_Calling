async function getJson(path, params = {}) {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      query.set(key, value)
    }
  })
  const suffix = query.toString()
  const res = await fetch(`${path}${suffix ? `?${suffix}` : ''}`, {
    headers: { Accept: 'application/json' }
  })
  if (!res.ok) {
    let message = '通话统计数据获取失败'
    try {
      const body = await res.json()
      if (body && body.detail) message = body.detail
    } catch {
      // 非 JSON 响应，保留默认提示
    }
    throw new Error(message)
  }
  return res.json()
}

export function fetchCallStatsSummary({
  view = 'date',
  dimension = 'customer',
  startDate = '',
  endDate = '',
  taskId = '',
  planId = '',
  page = 1,
  size = 20,
  refresh = 0
} = {}) {
  return getJson('/api/call-stats/summary', {
    view,
    dimension,
    start_date: startDate,
    end_date: endDate,
    task_id: taskId,
    plan_id: planId,
    page,
    size,
    refresh
  })
}

export function fetchCallStatsOptions(keyword = '') {
  return getJson('/api/call-stats/options', { keyword })
}

export function fetchCallStatsCharts({
  dimension = 'customer',
  startDate = '',
  endDate = '',
  taskId = '',
  planId = '',
  refresh = 0
} = {}) {
  return getJson('/api/call-stats/charts', {
    dimension,
    start_date: startDate,
    end_date: endDate,
    task_id: taskId,
    plan_id: planId,
    refresh
  })
}

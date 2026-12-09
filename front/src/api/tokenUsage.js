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
    let message = 'Token 用量查询失败'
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

export function fetchUsageOverview() {
  return getJson('/api/token-usage/overview')
}

export function fetchUsageDaily({ start = '', end = '' } = {}) {
  return getJson('/api/token-usage/daily', { start, end })
}

export function fetchUsageLogs({ page = 1, size = 20, scene = '', threadId = '' } = {}) {
  return getJson('/api/token-usage/logs', {
    page,
    size,
    scene,
    thread_id: threadId
  })
}

async function requestJson(path, options = {}) {
  const res = await fetch(path, {
    headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}) },
    ...options
  })
  if (!res.ok) {
    let message = '人员列表操作失败'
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

export function fetchSales({ keyword = '', page = 1, size = 20 } = {}) {
  const query = new URLSearchParams()
  Object.entries({ keyword, page, size }).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      query.set(key, value)
    }
  })
  const suffix = query.toString()
  return requestJson(`/api/sales${suffix ? `?${suffix}` : ''}`)
}

export function updatePersonEnabled(personId, enabled) {
  return requestJson(`/api/sales/${personId}/enabled`, {
    method: 'PATCH',
    body: JSON.stringify({ enabled: !!enabled })
  })
}

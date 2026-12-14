async function getJson(path, options = {}) {
  const res = await fetch(path, {
    headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}) },
    ...options
  })
  if (!res.ok) {
    let message = '设置操作失败'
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

export function fetchWaitingTimeout() {
  return getJson('/api/settings/waiting-timeout')
}

export function saveWaitingTimeout(seconds) {
  return getJson('/api/settings/waiting-timeout', {
    method: 'POST',
    body: JSON.stringify({ task_waiting_timeout: seconds })
  })
}

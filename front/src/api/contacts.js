async function getJson(path, params = {}, method = 'GET') {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      query.set(key, value)
    }
  })
  const suffix = query.toString()
  const res = await fetch(`${path}${suffix ? `?${suffix}` : ''}`, {
    method,
    headers: { Accept: 'application/json' }
  })
  if (!res.ok) {
    let message = '通讯录操作失败'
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

export function fetchContacts({ channel = 'feishu', keyword = '', page = 1, size = 20 } = {}) {
  return getJson('/api/contacts', { channel, keyword, page, size })
}

export function syncContacts({ channel = 'feishu' } = {}) {
  return getJson('/api/contacts/sync', { channel }, 'POST')
}

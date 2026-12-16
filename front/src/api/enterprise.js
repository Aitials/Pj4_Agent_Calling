async function getJson(path, options = {}) {
  const res = await fetch(path, {
    headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}) },
    ...options
  })
  if (!res.ok) {
    let message = '企业凭证操作失败'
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

export function fetchEnterpriseCredentials() {
  return getJson('/api/enterprise/credentials')
}

export function saveEnterpriseCredentials(values) {
  return getJson('/api/enterprise/credentials', {
    method: 'PUT',
    body: JSON.stringify({ values })
  })
}

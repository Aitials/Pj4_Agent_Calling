async function parseResponse(res, fallback) {
  if (res.ok) return res.json()
  let message = fallback
  try {
    const body = await res.json()
    if (body && body.detail) message = body.detail
  } catch {
    // 非 JSON 响应，保留默认提示
  }
  throw new Error(message)
}

function buildQuery(params = {}) {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      query.set(key, String(value))
    }
  })
  return query.toString()
}

export function fetchProfileFieldVersions() {
  return fetch('/api/profile-fields/versions', {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '字段版本加载失败'))
}

export function fetchProfileFields(version) {
  const query = buildQuery({ version })
  return fetch(`/api/profile-fields${query ? `?${query}` : ''}`, {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '字段定义加载失败'))
}

function sendJson(path, method, payload) {
  return fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload)
  }).then((res) => parseResponse(res, '字段保存失败'))
}

export function createProfileField(payload) {
  return sendJson('/api/profile-fields', 'POST', payload)
}

export function updateProfileField(fieldId, payload) {
  return sendJson(`/api/profile-fields/${fieldId}`, 'PUT', payload)
}

function toggle(path, fallback) {
  return fetch(path, {
    method: 'POST',
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, fallback))
}

export function enableProfileField(fieldId) {
  return toggle(`/api/profile-fields/${fieldId}/enable`, '字段启用失败')
}

export function disableProfileField(fieldId) {
  return toggle(`/api/profile-fields/${fieldId}/disable`, '字段停用失败')
}

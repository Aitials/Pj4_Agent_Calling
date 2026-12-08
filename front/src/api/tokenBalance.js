export async function fetchTokenBalance(refresh = false) {
  const query = refresh ? '?refresh=1' : ''
  const res = await fetch(`/api/token-balance${query}`, {
    headers: { Accept: 'application/json' }
  })
  if (!res.ok) {
    let message = '余额查询失败'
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

export function fetchModelConfig() {
  return fetch('/api/model-config', {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '模型配置读取失败'))
}

export function saveModelConfig({ base_url, model, api_key }) {
  return fetch('/api/model-config', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ base_url, model, api_key })
  }).then((res) => parseResponse(res, '模型配置保存失败'))
}

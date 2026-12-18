async function parseResponse(res, fallback) {
  let data = null
  try {
    data = await res.json()
  } catch {
    data = null
  }
  if (!res.ok) {
    throw new Error(data?.detail || data?.message || fallback)
  }
  return data
}

export function fetchBotAnalysisRules() {
  return fetch('/api/bot-analysis/rules', {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, 'BOT 分析设置加载失败'))
}

export function saveBotAnalysisRule(botId, payload) {
  return fetch(`/api/bot-analysis/rules/${botId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload)
  }).then((res) => parseResponse(res, '保存失败'))
}

export function resetBotAnalysisRule(botId) {
  return fetch(`/api/bot-analysis/rules/${botId}`, {
    method: 'DELETE',
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '清除失败'))
}

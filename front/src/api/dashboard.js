export async function fetchDashboard({ start, end, trendStart, trendEnd } = {}) {
  const params = new URLSearchParams()
  if (start) params.set('start_date', start)
  if (end) params.set('end_date', end)
  if (trendStart) params.set('trend_start_date', trendStart)
  if (trendEnd) params.set('trend_end_date', trendEnd)

  const query = params.toString()
  const res = await fetch(`/api/dashboard/summary${query ? `?${query}` : ''}`, {
    headers: { Accept: 'application/json' }
  })

  if (!res.ok) {
    let message = '看板数据获取失败'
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

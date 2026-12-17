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
    let message = '商机分析数据获取失败'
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

export function fetchBusinessIntent({
  statsDim = 'STATS_CALL_JOB',
  statsId = '',
  startDate = '',
  endDate = ''
} = {}) {
  return getJson('/api/business-analysis/intent', {
    stats_dim: statsDim,
    stats_id: statsId,
    start_date: startDate,
    end_date: endDate
  })
}

export function fetchBusinessHourly({
  statsDim = 'STATS_CALL_JOB',
  statsId = '',
  startDate = '',
  endDate = '',
  analysisInfoType = 'CALL'
} = {}) {
  return getJson('/api/business-analysis/hourly', {
    stats_dim: statsDim,
    stats_id: statsId,
    start_date: startDate,
    end_date: endDate,
    analysis_info_type: analysisInfoType
  })
}

export function fetchBusinessLocation({
  statsDim = 'STATS_CALL_JOB',
  statsId = '',
  startDate = '',
  endDate = '',
  scope = 'province',
  province = ''
} = {}) {
  return getJson('/api/business-analysis/location', {
    stats_dim: statsDim,
    stats_id: statsId,
    start_date: startDate,
    end_date: endDate,
    scope,
    province
  })
}

export function fetchBusinessProvinces() {
  return getJson('/api/business-analysis/provinces')
}

export function fetchBusinessOptions(keyword = '') {
  return getJson('/api/business-analysis/options', { keyword })
}

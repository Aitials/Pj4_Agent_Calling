async function getJson(path, params = {}, fallback = '客户档案数据获取失败') {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      query.set(key, String(value))
    }
  })
  const suffix = query.toString()
  const res = await fetch(`${path}${suffix ? `?${suffix}` : ''}`, {
    headers: { Accept: 'application/json' }
  })
  if (!res.ok) {
    let message = fallback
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

export function fetchSubjects({ keyword = '', page = 1, size = 20, version = '' } = {}) {
  return getJson(
    '/api/subjects',
    { keyword, page, size, version },
    '客户档案列表获取失败'
  )
}

export function fetchSubjectDetail(subjectKey) {
  return getJson(
    `/api/subjects/${encodeURIComponent(subjectKey)}`,
    {},
    '客户档案详情获取失败'
  )
}

export function fetchSubjectCalls(subjectKey, { page = 1, size = 20 } = {}) {
  return getJson(
    `/api/subjects/${encodeURIComponent(subjectKey)}/calls`,
    { page, size },
    '通话历史获取失败'
  )
}

export function fetchSubjectAnalyses(
  subjectKey,
  { page = 1, size = 20, latestOnly = 0 } = {}
) {
  return getJson(
    `/api/subjects/${encodeURIComponent(subjectKey)}/analyses`,
    { page, size, latest_only: latestOnly ? 1 : '' },
    'AI 分析记录获取失败'
  )
}

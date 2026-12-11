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

export function fetchCallHistory({
  recordId = '',
  phone = '',
  customerName = '',
  localJobNo = '',
  callStatus = '',
  supplierLevel = '',
  startTime = '',
  endTime = '',
  minDuration = '',
  maxDuration = '',
  page = 1,
  size = 20
} = {}) {
  const query = buildQuery({
    record_id: recordId,
    phone,
    customer_name: customerName,
    local_job_no: localJobNo,
    call_status: callStatus,
    supplier_level: supplierLevel,
    start_time: startTime,
    end_time: endTime,
    min_duration: minDuration,
    max_duration: maxDuration,
    page,
    size
  })
  return fetch(`/api/call-history${query ? `?${query}` : ''}`, {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '通话记录获取失败'))
}

export function fetchCallDetail(recordId) {
  return fetch(`/api/call-history/${encodeURIComponent(recordId)}`, {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '通话详情获取失败'))
}

export function fetchAiReport(recordId, version = '') {
  const query = buildQuery({ version })
  return fetch(
    `/api/call-history/${encodeURIComponent(recordId)}/ai-report${query ? `?${query}` : ''}`,
    { headers: { Accept: 'application/json' } }
  ).then((res) => parseResponse(res, 'AI 分析报告获取失败'))
}

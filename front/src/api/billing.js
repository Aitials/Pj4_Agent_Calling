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
    let message = '计费数据获取失败'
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

export function fetchBillingOptions() {
  return getJson('/api/billing/options')
}

export function fetchBillingOverview({ dim, type, start, end, taskId, phoneId, userId }) {
  return getJson('/api/billing/overview', {
    dim,
    type,
    start_date: start,
    end_date: end,
    task_id: taskId,
    phone_id: phoneId,
    user_id: userId
  })
}

export function fetchBillingDetails({ page, pageSize, begin, end, phone, taskId, userId, model }) {
  return getJson('/api/billing/call-details', {
    page,
    page_size: pageSize,
    begin_date: begin,
    end_date: end,
    phone,
    task_id: taskId,
    user_id: userId,
    model
  })
}

export function fetchBillingSms({ start, end, taskIds }) {
  return getJson('/api/billing/sms', {
    start_date: start,
    end_date: end,
    task_ids: taskIds
  })
}

export function fetchBillingFare() {
  return getJson('/api/billing/fare')
}

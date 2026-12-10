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

export function uploadImportFile(version, file) {
  const form = new FormData()
  form.append('file', file)
  form.append('version', version)
  return fetch('/api/imports/upload', {
    method: 'POST',
    headers: { Accept: 'application/json' },
    body: form
  }).then((res) => parseResponse(res, '文件上传失败'))
}

function sendJson(path, method, payload, fallback) {
  return fetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload)
  }).then((res) => parseResponse(res, fallback))
}

export function previewImport(payload) {
  return sendJson('/api/imports/preview', 'POST', payload, '导入预览失败')
}

export function runImport(payload) {
  return sendJson('/api/imports/run', 'POST', payload, '导入任务启动失败')
}

export function fetchImportBatches({ page = 1, size = 20, status = '' } = {}) {
  const query = buildQuery({ page, size, status })
  return fetch(`/api/imports/batches${query ? `?${query}` : ''}`, {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '导入批次加载失败'))
}

export function fetchImportBatch(batchId) {
  return fetch(`/api/imports/batches/${batchId}`, {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '导入批次详情加载失败'))
}

export function fetchImportMapping(version) {
  return fetch(`/api/imports/mappings/${encodeURIComponent(version)}`, {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '映射配置加载失败'))
}

export function saveImportMapping(version, mapping, operator = '') {
  return sendJson(
    `/api/imports/mappings/${encodeURIComponent(version)}`,
    'PUT',
    { mapping, operator },
    '映射配置保存失败'
  )
}

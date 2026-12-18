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

export function fetchCallTasks(params = {}) {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return
    query.set(key, String(value))
  })
  return fetch(`/api/call-tasks?${query.toString()}`, {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '任务列表加载失败'))
}

export function fetchCallTaskOptions() {
  return fetch('/api/call-tasks/options', {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '任务选项加载失败'))
}

export function fetchCallTaskFilterOptions(taskId) {
  return fetch(`/api/call-tasks/${taskId}/filter-options`, {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '筛选选项加载失败'))
}

export function fetchCallTask(taskId, refresh = false) {
  const query = refresh ? '?refresh=1' : ''
  return fetch(`/api/call-tasks/${taskId}${query}`, {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '任务详情加载失败'))
}

export function createCallTask(payload) {
  return fetch('/api/call-tasks', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload)
  }).then((res) => parseResponse(res, '任务创建失败'))
}

export function updateCallTask(taskId, payload) {
  return fetch(`/api/call-tasks/${taskId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload)
  }).then((res) => parseResponse(res, '任务更新失败'))
}

export function startCallTask(taskId) {
  return fetch(`/api/call-tasks/${taskId}/start`, {
    method: 'POST',
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '任务启动失败'))
}

export function pauseCallTask(taskId) {
  return fetch(`/api/call-tasks/${taskId}/pause`, {
    method: 'POST',
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '任务暂停失败'))
}

export const callTaskImportTemplateUrl = '/api/call-task-imports/template'

export function uploadCallTaskList(taskId, file) {
  const form = new FormData()
  form.append('file', file)
  return fetch(`/api/call-task-imports/${taskId}`, {
    method: 'POST',
    headers: { Accept: 'application/json' },
    body: form
  }).then((res) => parseResponse(res, '名单上传失败'))
}

export function fetchCallTaskImport(token) {
  return fetch(`/api/call-task-imports/${token}`, {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '名单导入进度加载失败'))
}

export function confirmCallTaskImport(token) {
  return fetch(`/api/call-task-imports/${token}/confirm`, {
    method: 'POST',
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '名单提交失败'))
}

export function cancelCallTaskImport(token) {
  return fetch(`/api/call-task-imports/${token}/cancel`, {
    method: 'POST',
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '取消失败'))
}

export function fetchTaskImportCandidates({ keyword = '', page = 1, pageSize = 50 } = {}) {
  const query = new URLSearchParams()
  if (keyword) query.set('keyword', keyword)
  query.set('page', String(page))
  query.set('page_size', String(pageSize))
  return fetch(`/api/call-task-imports/candidates?${query.toString()}`, {
    headers: { Accept: 'application/json' }
  }).then((res) => parseResponse(res, '未开始任务加载失败'))
}

export function importSubjectsToTask(taskId, subjectKeys) {
  return fetch(`/api/call-task-imports/${taskId}/subjects`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ subject_keys: subjectKeys })
  }).then((res) => parseResponse(res, '导入任务失败'))
}

export function previewBatchImport(payload) {
  return fetch('/api/call-task-imports/batch/preview', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload)
  }).then((res) => parseResponse(res, '批量导入预览失败'))
}

export function importBatchToTask(taskId, payload) {
  return fetch(`/api/call-task-imports/batch/import/${taskId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload)
  }).then((res) => parseResponse(res, '批量导入任务失败'))
}

function tabFetcher(path, fallback) {
  return (taskId, params = {}) => {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value === undefined || value === null || value === '') return
      if (Array.isArray(value)) {
        value.forEach((item) => {
          if (item === undefined || item === null || item === '') return
          query.append(key, String(item))
        })
        return
      }
      query.set(key, String(value))
    })
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return fetch(`/api/call-tasks/${taskId}/${path}${suffix}`, {
      headers: { Accept: 'application/json' }
    }).then((res) => parseResponse(res, fallback))
  }
}

export const fetchCallTaskUncalled = tabFetcher('uncalled', '未呼客户加载失败')
export const fetchCallTaskCalled = tabFetcher('called', '已呼客户加载失败')
export const fetchCallTaskFiltered = tabFetcher('filtered', '过滤客户加载失败')
export const fetchCallTaskSms = tabFetcher('sms', '短信明细加载失败')
export const fetchCallTaskLogs = tabFetcher('logs', '操作日志加载失败')

// Single boundary between the UI and the backend. Every number the page
// shows comes through here from /api/v1/*; nothing is fabricated locally.

export class ApiError extends Error {
  constructor(status, detail) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

function queryString(params) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params || {})) {
    if (value === null || value === undefined || value === "") continue;
    query.set(key, String(value));
  }
  const text = query.toString();
  return text ? `?${text}` : "";
}

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
  } catch (error) {
    throw new ApiError(0, `无法连接后端服务：${error.message}`);
  }
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    const detail =
      (body && (body.detail || body.message)) ||
      `请求失败（HTTP ${response.status}）`;
    throw new ApiError(response.status, detail);
  }
  return body;
}

export const api = {
  search(q, limit = 20) {
    return request(`/api/v1/search${queryString({ q, limit })}`);
  },
  resolve(identifier) {
    return request(`/api/v1/resolve${queryString({ doi: identifier })}`);
  },
  sources() {
    return request("/api/v1/sources");
  },
  papers(params) {
    return request(`/api/v1/papers${queryString(params)}`);
  },
  createDownload(paperId) {
    return request("/api/v1/downloads", {
      method: "POST",
      body: JSON.stringify({ paper_id: paperId }),
    });
  },
  batchDownload(paperIds) {
    return request("/api/v1/downloads/batch", {
      method: "POST",
      body: JSON.stringify({ paper_ids: paperIds }),
    });
  },
  task(taskId) {
    return request(`/api/v1/tasks/${taskId}`);
  },
  ignoreTask(taskId) {
    return request(`/api/v1/tasks/${taskId}/ignore`, { method: "POST" });
  },
  exportUrl(format, params) {
    return `/api/v1/export${queryString({ format, ...params })}`;
  },
  fileUrl(fileId) {
    return `/api/v1/files/${fileId}`;
  },
};

// Batch outcome codes from POST /api/v1/downloads/batch, shown verbatim
// in Chinese. Unknown codes fall back to the raw value, never hidden.
export const OUTCOME_LABELS = {
  created: "已建任务",
  skipped_existing_file: "跳过（已有 PDF）",
  skipped_active_task: "跳过（任务进行中）",
  not_found: "跳过（论文不存在）",
};

export const TASK_STATUS_LABELS = {
  pending: "等待中",
  running: "下载中",
  done: "已完成",
  failed: "失败",
  ignored: "已忽略",
};

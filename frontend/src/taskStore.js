// The backend has no task-list endpoint yet (only GET /tasks/{id}), so
// the browser remembers the tasks it created and the tasks view polls
// each one. Entries are {taskId, paperId, title}; status always comes
// from the API, never from this store.

const KEY = "paperhub.tasks.v1";

export function listTaskRefs() {
  try {
    const rows = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(rows) ? rows.filter((r) => r && r.taskId) : [];
  } catch {
    return [];
  }
}

function save(rows) {
  try {
    localStorage.setItem(KEY, JSON.stringify(rows));
  } catch {
    // Storage full or blocked: the task still exists server-side, the
    // view just will not list it. Nothing else to do here.
  }
}

export function rememberTasks(entries) {
  const rows = listTaskRefs();
  const known = new Set(rows.map((r) => r.taskId));
  for (const entry of entries) {
    if (entry && entry.taskId && !known.has(entry.taskId)) {
      rows.unshift({
        taskId: entry.taskId,
        paperId: entry.paperId ?? null,
        title: entry.title || "",
      });
      known.add(entry.taskId);
    }
  }
  save(rows);
}

export function forgetTask(taskId) {
  save(listTaskRefs().filter((r) => r.taskId !== taskId));
}

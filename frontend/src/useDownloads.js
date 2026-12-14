import { ref } from "vue";
import { api, OUTCOME_LABELS } from "./api.js";
import { rememberTasks } from "./taskStore.js";

// Shared download actions for the search and library views. Notices list
// every per-paper outcome from the API; failures surface verbatim.
export function useDownloads() {
  const busy = ref(false);
  const notice = ref("");
  const error = ref("");

  async function downloadOne(paper) {
    busy.value = true;
    notice.value = "";
    error.value = "";
    try {
      const task = await api.createDownload(paper.id);
      rememberTasks([{ taskId: task.id, paperId: paper.id, title: paper.title }]);
      notice.value = `已为《${paper.title}》建下载任务 #${task.id}，到「下载任务」页查看进度。`;
    } catch (err) {
      error.value = `建任务失败：${err.detail || err.message}`;
    } finally {
      busy.value = false;
    }
  }

  async function downloadBatch(papers) {
    if (!papers.length) return;
    busy.value = true;
    notice.value = "";
    error.value = "";
    try {
      const body = await api.batchDownload(papers.map((p) => p.id));
      const titles = new Map(papers.map((p) => [p.id, p.title]));
      rememberTasks(
        (body.results || [])
          .filter((r) => r.task_id)
          .map((r) => ({
            taskId: r.task_id,
            paperId: r.paper_id,
            title: titles.get(r.paper_id) || "",
          })),
      );
      const lines = (body.results || []).map((r) => {
        const label = OUTCOME_LABELS[r.outcome] || r.outcome;
        const task = r.task_id ? `（任务 #${r.task_id}）` : "";
        return `《${titles.get(r.paper_id) || r.paper_id}》：${label}${task}`;
      });
      notice.value =
        `批量结果：共 ${body.total} 篇，新建 ${body.created}，跳过 ${body.skipped}。` +
        lines.join("；");
    } catch (err) {
      error.value = `批量建任务失败：${err.detail || err.message}`;
    } finally {
      busy.value = false;
    }
  }

  return { busy, notice, error, downloadOne, downloadBatch };
}

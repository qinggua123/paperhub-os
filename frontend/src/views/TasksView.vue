<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { api, TASK_STATUS_LABELS } from "../api.js";
import { forgetTask, listTaskRefs } from "../taskStore.js";

const rows = ref([]);
const loading = ref(false);
const error = ref("");
let timer = null;

const hasActive = computed(() =>
  rows.value.some(
    (row) => row.task && ["pending", "running"].includes(row.task.status),
  ),
);

async function load() {
  const refs = listTaskRefs();
  if (!refs.length) {
    rows.value = [];
    return;
  }
  loading.value = true;
  error.value = "";
  try {
    rows.value = await Promise.all(
      refs.map(async (refRow) => {
        try {
          const task = await api.task(refRow.taskId);
          return { ...refRow, task, loadError: "" };
        } catch (err) {
          return { ...refRow, task: null, loadError: err.detail || err.message };
        }
      }),
    );
  } finally {
    loading.value = false;
  }
  schedule();
}

function schedule() {
  if (timer) clearTimeout(timer);
  if (hasActive.value) timer = setTimeout(load, 5000);
}

function remove(taskId) {
  forgetTask(taskId);
  rows.value = rows.value.filter((row) => row.taskId !== taskId);
}

function clearFinished() {
  for (const row of rows.value) {
    if (!row.task || ["done", "failed", "ignored"].includes(row.task.status)) {
      forgetTask(row.taskId);
    }
  }
  load();
}

async function ignore(row) {
  if (!row.task || row.task.status !== "failed") return;
  error.value = "";
  try {
    row.task = await api.ignoreTask(row.taskId);
  } catch (err) {
    error.value = err.detail || err.message;
  }
}

function statusClass(status) {
  if (status === "done") return "ok";
  if (status === "failed") return "bad";
  if (status === "ignored") return "warn";
  return "warn";
}

onMounted(load);
onBeforeUnmount(() => {
  if (timer) clearTimeout(timer);
});
</script>

<template>
  <div class="toolbar">
    <strong>下载任务</strong>
    <span class="meta">
      这里列出本浏览器创建的任务，状态来自后端接口；进行中的任务每 5 秒自动刷新。
    </span>
    <span class="grow"></span>
    <button class="secondary" :disabled="loading" @click="load">
      {{ loading ? "刷新中…" : "刷新" }}
    </button>
    <button v-if="rows.length" class="secondary" @click="clearFinished">
      清除已结束
    </button>
  </div>

  <div v-if="error" class="notice error">{{ error }}</div>
  <div v-if="!rows.length" class="empty">
    还没有下载任务。在「检索」或「论文库」里点下载后，任务会出现在这里。
  </div>
  <table v-else>
    <thead>
      <tr>
        <th style="width: 70px">任务</th>
        <th>论文</th>
        <th style="width: 110px">状态</th>
        <th style="width: 80px">重试</th>
        <th>来源地址 / 错误原因</th>
        <th style="width: 170px">操作</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.taskId">
        <td class="mono">#{{ row.taskId }}</td>
        <td>
          <div class="title">{{ row.title || `论文 #${row.paperId ?? "?"}` }}</div>
          <div v-if="row.task" class="meta">
            创建于 {{ row.task.created_at || "—" }}
          </div>
        </td>
        <td>
          <span v-if="row.task" class="badge" :class="statusClass(row.task.status)">
            {{ TASK_STATUS_LABELS[row.task.status] || row.task.status }}
          </span>
          <span v-else class="badge bad">查询失败</span>
        </td>
        <td>{{ row.task ? row.task.retry_count : "—" }}</td>
        <td>
          <div v-if="row.loadError" class="meta">{{ row.loadError }}</div>
          <div v-if="row.task && row.task.error" class="meta">
            {{ row.task.error }}
          </div>
          <div v-if="row.task && row.task.source_url" class="meta mono">
            {{ row.task.source_url }}
          </div>
          <span
            v-if="row.task && !row.task.error && !row.task.source_url"
            class="meta"
          >
            —
          </span>
        </td>
        <td>
          <a
            v-if="row.task && row.task.status === 'done' && row.task.file_id"
            class="button secondary"
            :href="api.fileUrl(row.task.file_id)"
          >
            下载 PDF
          </a>
          <button
            v-if="row.task && row.task.status === 'failed'"
            class="secondary"
            @click="ignore(row)"
          >
            忽略
          </button>
          <button class="secondary" @click="remove(row.taskId)">移除</button>
        </td>
      </tr>
    </tbody>
  </table>
</template>

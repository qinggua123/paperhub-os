<script setup>
import { computed, ref } from "vue";
import { api } from "../api.js";
import { useDownloads } from "../useDownloads.js";
import PaperTable from "../components/PaperTable.vue";

const mode = ref("keyword");
const query = ref("");
const limit = ref(20);
const loading = ref(false);
const error = ref("");
const searched = ref(false);
const results = ref([]);
const sourceReport = ref([]);
const selectedIds = ref([]);

const downloads = useDownloads();
const selectedPapers = computed(() =>
  results.value.filter((paper) => selectedIds.value.includes(paper.id)),
);

async function run() {
  const text = query.value.trim();
  if (!text) {
    error.value = mode.value === "keyword" ? "请输入检索关键词。" : "请输入 DOI 或 arXiv id。";
    return;
  }
  loading.value = true;
  error.value = "";
  downloads.notice.value = "";
  downloads.error.value = "";
  selectedIds.value = [];
  try {
    if (mode.value === "keyword") {
      const body = await api.search(text, limit.value);
      results.value = body.results || [];
      sourceReport.value = body.sources || [];
    } else {
      const record = await api.resolve(text);
      results.value = [record];
      sourceReport.value = [];
    }
    searched.value = true;
  } catch (err) {
    error.value = err.detail || err.message;
    results.value = [];
    sourceReport.value = [];
    searched.value = true;
  } finally {
    loading.value = false;
  }
}
</script>

<template>
  <form class="toolbar" @submit.prevent="run">
    <select v-model="mode">
      <option value="keyword">关键词检索</option>
      <option value="identifier">DOI / arXiv id</option>
    </select>
    <input
      v-model="query"
      class="grow"
      type="text"
      :placeholder="
        mode === 'keyword'
          ? '输入关键词，例如 attention transformer'
          : '输入 DOI 或 arXiv id，例如 1706.03762'
      "
    />
    <select v-if="mode === 'keyword'" v-model.number="limit">
      <option :value="10">10 条</option>
      <option :value="20">20 条</option>
      <option :value="50">50 条</option>
    </select>
    <button type="submit" :disabled="loading">
      {{ loading ? "检索中…" : mode === "keyword" ? "检索" : "解析" }}
    </button>
  </form>

  <div v-if="error" class="notice error">{{ error }}</div>
  <div v-if="downloads.error.value" class="notice error">
    {{ downloads.error.value }}
  </div>
  <div v-if="downloads.notice.value" class="notice">
    {{ downloads.notice.value }}
  </div>

  <div v-if="sourceReport.length" class="toolbar">
    <span class="meta">各数据源返回：</span>
    <span
      v-for="row in sourceReport"
      :key="row.name"
      class="badge"
      :class="row.ok ? 'ok' : 'bad'"
    >
      {{ row.name }}：{{ row.ok ? `${row.count} 条` : `失败（${row.error}）` }}
    </span>
  </div>

  <div v-if="results.length" class="toolbar">
    <span class="meta">共 {{ results.length }} 篇，已勾选 {{ selectedIds.length }} 篇</span>
    <span class="grow"></span>
    <button
      class="secondary"
      :disabled="!selectedPapers.length || downloads.busy.value"
      @click="downloads.downloadBatch(selectedPapers)"
    >
      批量下载所选
    </button>
  </div>

  <div v-if="loading" class="empty">检索中，正在请求各数据源…</div>
  <div v-else-if="!searched" class="empty">
    输入关键词或 DOI / arXiv id 开始检索。结果会自动入库，可直接建下载任务。
  </div>
  <div v-else-if="!results.length && !error" class="empty">
    没有找到论文。换个关键词，或检查 DOI / arXiv id 是否正确。
  </div>
  <PaperTable
    v-else-if="results.length"
    :papers="results"
    v-model:selected-ids="selectedIds"
  >
    <template #actions="{ paper }">
      <button
        class="secondary"
        :disabled="!paper.id || downloads.busy.value"
        @click="downloads.downloadOne(paper)"
      >
        下载
      </button>
    </template>
  </PaperTable>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import { api } from "../api.js";
import { useDownloads } from "../useDownloads.js";
import PaperTable from "../components/PaperTable.vue";

const PAGE_SIZE = 20;

const filters = reactive({
  q: "",
  year_from: "",
  year_to: "",
  source: "",
  has_pdf: "",
});
const papers = ref([]);
const total = ref(0);
const offset = ref(0);
const loading = ref(false);
const error = ref("");
const selectedIds = ref([]);

const downloads = useDownloads();
const selectedPapers = computed(() =>
  papers.value.filter((paper) => selectedIds.value.includes(paper.id)),
);
const pageInfo = computed(() => {
  if (!total.value) return "共 0 篇";
  const from = offset.value + 1;
  const to = offset.value + papers.value.length;
  return `共 ${total.value} 篇，显示第 ${from}–${to} 篇`;
});

function filterParams() {
  return {
    q: filters.q.trim(),
    year_from: filters.year_from,
    year_to: filters.year_to,
    source: filters.source,
    has_pdf: filters.has_pdf,
  };
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const body = await api.papers({
      ...filterParams(),
      limit: PAGE_SIZE,
      offset: offset.value,
    });
    papers.value = body.papers || [];
    total.value = body.total ?? 0;
    selectedIds.value = selectedIds.value.filter((id) =>
      papers.value.some((paper) => paper.id === id),
    );
  } catch (err) {
    error.value = err.detail || err.message;
    papers.value = [];
    total.value = 0;
  } finally {
    loading.value = false;
  }
}

function applyFilters() {
  offset.value = 0;
  load();
}

function prevPage() {
  offset.value = Math.max(0, offset.value - PAGE_SIZE);
  load();
}

function nextPage() {
  offset.value += PAGE_SIZE;
  load();
}

onMounted(load);
</script>

<template>
  <form class="toolbar" @submit.prevent="applyFilters">
    <input
      v-model="filters.q"
      class="grow"
      type="text"
      placeholder="标题关键词"
    />
    <input v-model="filters.year_from" type="number" placeholder="起始年份" />
    <input v-model="filters.year_to" type="number" placeholder="结束年份" />
    <select v-model="filters.source">
      <option value="">全部来源</option>
      <option value="arxiv">arXiv</option>
      <option value="crossref">Crossref</option>
      <option value="unpaywall">Unpaywall</option>
    </select>
    <select v-model="filters.has_pdf">
      <option value="">PDF 不限</option>
      <option value="true">已有 PDF</option>
      <option value="false">暂无 PDF</option>
    </select>
    <button type="submit" :disabled="loading">
      {{ loading ? "查询中…" : "筛选" }}
    </button>
  </form>

  <div v-if="error" class="notice error">加载失败：{{ error }}</div>
  <div v-if="downloads.error.value" class="notice error">
    {{ downloads.error.value }}
  </div>
  <div v-if="downloads.notice.value" class="notice">
    {{ downloads.notice.value }}
  </div>

  <div class="toolbar">
    <span class="meta">{{ pageInfo }}，已勾选 {{ selectedIds.length }} 篇</span>
    <span class="grow"></span>
    <button
      class="secondary"
      :disabled="!selectedPapers.length || downloads.busy.value"
      @click="downloads.downloadBatch(selectedPapers)"
    >
      批量下载所选
    </button>
    <a class="button secondary" :href="api.exportUrl('bibtex', filterParams())">
      导出 BibTeX
    </a>
    <a class="button secondary" :href="api.exportUrl('csv', filterParams())">
      导出 CSV
    </a>
  </div>

  <div v-if="loading && !papers.length" class="empty">加载中…</div>
  <div v-else-if="!papers.length && !error" class="empty">
    论文库里没有符合条件的论文。先到「检索」页搜一批入库。
  </div>
  <PaperTable
    v-else-if="papers.length"
    :papers="papers"
    v-model:selected-ids="selectedIds"
  >
    <template #actions="{ paper }">
      <button
        v-if="!paper.has_pdf"
        class="secondary"
        :disabled="downloads.busy.value"
        @click="downloads.downloadOne(paper)"
      >
        下载
      </button>
    </template>
  </PaperTable>

  <div v-if="total > PAGE_SIZE" class="pager">
    <button class="secondary" :disabled="offset === 0 || loading" @click="prevPage">
      上一页
    </button>
    <span class="meta">{{ pageInfo }}</span>
    <button
      class="secondary"
      :disabled="offset + PAGE_SIZE >= total || loading"
      @click="nextPage"
    >
      下一页
    </button>
  </div>
</template>

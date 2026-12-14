<script setup>
import { api } from "../api.js";

const props = defineProps({
  papers: { type: Array, required: true },
  selectedIds: { type: Array, default: () => [] },
});
const emit = defineEmits(["update:selectedIds"]);

function toggle(paper, event) {
  const next = new Set(props.selectedIds);
  if (event.target.checked) next.add(paper.id);
  else next.delete(paper.id);
  emit("update:selectedIds", [...next]);
}

function sourceNames(paper) {
  if (paper.sources && paper.sources.length) return paper.sources;
  return paper.source ? [paper.source] : [];
}

function pdfBadge(paper) {
  if (paper.has_pdf) return { text: "已下载 PDF", cls: "ok" };
  if (paper.pdf_url) return { text: "有开放 PDF", cls: "ok" };
  if (paper.is_open_access === false) return { text: "非开放获取", cls: "bad" };
  return { text: "开放状态未知", cls: "warn" };
}
</script>

<template>
  <table>
    <thead>
      <tr>
        <th style="width: 36px"></th>
        <th>论文</th>
        <th style="width: 64px">年份</th>
        <th style="width: 150px">来源</th>
        <th style="width: 130px">开放 PDF</th>
        <th style="width: 150px">操作</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="paper in papers" :key="paper.id ?? paper.title">
        <td>
          <input
            type="checkbox"
            :disabled="!paper.id"
            :checked="selectedIds.includes(paper.id)"
            @change="toggle(paper, $event)"
          />
        </td>
        <td>
          <div class="title">{{ paper.title }}</div>
          <div class="meta">
            {{ (paper.authors || []).join("、") || "作者未知" }}
          </div>
          <div class="meta mono">
            <span v-if="paper.doi">DOI: {{ paper.doi }} </span>
            <span v-if="paper.arxiv_id">arXiv: {{ paper.arxiv_id }}</span>
          </div>
          <details v-if="paper.abstract" class="abstract">
            <summary>摘要</summary>
            <p>{{ paper.abstract }}</p>
          </details>
        </td>
        <td>{{ paper.year ?? "—" }}</td>
        <td>
          <span v-for="name in sourceNames(paper)" :key="name" class="badge">
            {{ name }}
          </span>
          <span v-if="!sourceNames(paper).length" class="meta">—</span>
        </td>
        <td>
          <span class="badge" :class="pdfBadge(paper).cls">
            {{ pdfBadge(paper).text }}
          </span>
        </td>
        <td>
          <slot name="actions" :paper="paper"></slot>
          <a
            v-if="paper.file_id"
            class="button secondary"
            :href="api.fileUrl(paper.file_id)"
          >
            下载 PDF
          </a>
        </td>
      </tr>
    </tbody>
  </table>
</template>

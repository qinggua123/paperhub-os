<script setup>
import { onMounted, ref } from "vue";
import { api } from "../api.js";

const sources = ref([]);
const loading = ref(false);
const error = ref("");

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const body = await api.sources();
    sources.value = body.sources || [];
  } catch (err) {
    error.value = err.detail || err.message;
    sources.value = [];
  } finally {
    loading.value = false;
  }
}

function statusClass(source) {
  if (source.status === "ready") return "ok";
  if (source.status === "disabled") return "warn";
  return "bad";
}

onMounted(load);
</script>

<template>
  <div class="toolbar">
    <strong>数据源状态</strong>
    <span class="meta">状态与说明来自后端接口，未接通的源如实显示，不美化。</span>
    <span class="grow"></span>
    <button class="secondary" :disabled="loading" @click="load">
      {{ loading ? "刷新中…" : "刷新" }}
    </button>
  </div>

  <div v-if="error" class="notice error">加载失败：{{ error }}</div>
  <div v-else-if="loading && !sources.length" class="empty">加载中…</div>
  <div v-else-if="!sources.length" class="empty">接口未返回任何数据源。</div>
  <table v-else>
    <thead>
      <tr>
        <th>数据源</th>
        <th>启用</th>
        <th>状态</th>
        <th>说明</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="source in sources" :key="source.name">
        <td class="mono">{{ source.name }}</td>
        <td>{{ source.enabled ? "是" : "否" }}</td>
        <td>
          <span class="badge" :class="statusClass(source)">{{ source.status }}</span>
        </td>
        <td class="meta">{{ source.detail || "—" }}</td>
      </tr>
    </tbody>
  </table>
</template>

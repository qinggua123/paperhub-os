<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import SearchView from "./views/SearchView.vue";
import LibraryView from "./views/LibraryView.vue";
import TasksView from "./views/TasksView.vue";
import SourcesView from "./views/SourcesView.vue";

// Hash routing keeps the app dependency-light; the backend still serves
// index.html for unknown paths so deep links work in production.
const ROUTES = [
  { hash: "#/search", label: "检索", view: SearchView },
  { hash: "#/library", label: "论文库", view: LibraryView },
  { hash: "#/tasks", label: "下载任务", view: TasksView },
  { hash: "#/sources", label: "数据源", view: SourcesView },
];

const currentHash = ref(window.location.hash || ROUTES[0].hash);

function onHashChange() {
  currentHash.value = window.location.hash || ROUTES[0].hash;
}

const currentRoute = computed(
  () => ROUTES.find((route) => route.hash === currentHash.value) || ROUTES[0],
);

onMounted(() => window.addEventListener("hashchange", onHashChange));
onBeforeUnmount(() => window.removeEventListener("hashchange", onHashChange));
</script>

<template>
  <header class="topbar">
    <h1>PaperHub OS</h1>
    <span class="subtitle">开放论文检索、下载与文献管理</span>
  </header>
  <nav class="tabs">
    <a
      v-for="route in ROUTES"
      :key="route.hash"
      :href="route.hash"
      :class="{ active: route.hash === currentRoute.hash }"
    >
      {{ route.label }}
    </a>
  </nav>
  <main>
    <component :is="currentRoute.view" />
  </main>
</template>

import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// Dev mode proxies API calls to the FastAPI backend. Production builds
// land in dist/ and are served by FastAPI itself, so no proxy is needed.
export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
    },
  },
});

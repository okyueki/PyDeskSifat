import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  base: "/",
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "../app/static/ui",
    emptyOutDir: true,
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/diabetes/export": "http://127.0.0.1:8000",
      "/farmasi/export": "http://127.0.0.1:8000",
      "/integrasi/export": "http://127.0.0.1:8000",
      "/keuangan/export": "http://127.0.0.1:8000",
      "/pemantauan/export": "http://127.0.0.1:8000",
      "/rujukan/export": "http://127.0.0.1:8000",
      "/sdm/export": "http://127.0.0.1:8000",
    },
  },
});

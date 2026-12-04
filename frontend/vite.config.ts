import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// HeroUI v3 requires Tailwind CSS v4 (CSS-first configuration, no tailwind.config.js).
// The `@tailwindcss/vite` plugin runs Tailwind's engine inside Vite; HeroUI's
// stylesheet is imported from src/styles/app.css.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      // Vite resolves a root-relative alias — no node:path import needed.
      "@": "/src",
    },
  },
  server: {
    port: 5173,
    proxy: {
      // The FastAPI backend (uvicorn app.main:app --port 8000).
      // Override with VITE_API_PROXY when the backend runs elsewhere.
      "/api": {
        target: process.env.VITE_API_PROXY ?? "http://127.0.0.1:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: true,
    chunkSizeWarningLimit: 1200,
  },
});

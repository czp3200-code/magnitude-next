import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { resolve } from "node:path";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: [
      {
        find: "@",
        replacement: resolve(__dirname, "src"),
      },
      {
        find: /^@magnitudedev\/sdk$/,
        replacement: resolve(__dirname, "../packages/sdk/src/index.ts"),
      },
    ],
  },
  define: {
    "process.platform": JSON.stringify("browser"),
    "process.arch": JSON.stringify("browser"),
    "process.pid": "0",
    "process.env": "{}",
    "process.versions": "{}",
  },
  optimizeDeps: {
    exclude: [
      "@magnitudedev/sdk",
      "@magnitudedev/client-common",
      "@magnitudedev/generate-id",
    ],
  },
  // `bun run dev` serves the browser app against the development service started by the desktop dev app or `magnitude serve`.
  // Chat/RPC/auth go to the ACN daemon (default 11101); the Monitor panel's /api/v1/*
  // goes to the inference service directly (default 18080, MAGNITUDE_DEV_INFERENCE).
  // MAGNITUDE_DEV_ACN overrides the ACN target; MAGNITUDE_DEV_SERVICE is kept as
  // the inference-target fallback for existing dev commands.
  server: {
    proxy: {
      ...Object.fromEntries(["/rpc", "/health", "/inference", "/auth"].map(path => [path, { target: process.env.MAGNITUDE_DEV_ACN ?? "http://127.0.0.1:11101", changeOrigin: false }])),
      "/api": {
        target: process.env.MAGNITUDE_DEV_INFERENCE ?? process.env.MAGNITUDE_DEV_SERVICE ?? "http://127.0.0.1:18080",
        changeOrigin: false,
        headers: process.env.MAGNITUDE_DEV_MANAGEMENT_TOKEN
          ? { authorization: `Bearer ${process.env.MAGNITUDE_DEV_MANAGEMENT_TOKEN}` }
          : undefined,
      },
    },
  },
  build: {
    outDir: "dist",
    target: "esnext",
  },
});

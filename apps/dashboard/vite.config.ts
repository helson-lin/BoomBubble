import path from "node:path"
import { fileURLToPath } from "node:url"
import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"
import tailwindcss from "@tailwindcss/vite"

const rootDir = path.dirname(fileURLToPath(import.meta.url))
const devPort = Number(process.env.VITE_DEV_PORT || 5180)
const apiProxyTarget = process.env.VITE_API_PROXY_TARGET || "http://127.0.0.1:8000"

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Load the repository-level public Turnstile key, matching the API's root
  // environment file. Vite only exposes variables prefixed with VITE_.
  envDir: path.resolve(rootDir, "../.."),
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            {
              name: "framework",
              test: /node_modules[\\/](react|react-dom|react-router|scheduler)[\\/]/,
              priority: 10,
            },
          ],
        },
      },
    },
  },
  resolve: {
    alias: {
      "@": path.resolve(rootDir, "./src"),
    },
  },
  server: {
    // 5180 avoids clash with other local Vite apps on 5173
    port: devPort,
    strictPort: true,
    proxy: {
      "/api": {
        target: apiProxyTarget,
        changeOrigin: true,
      },
      "/healthz": {
        target: apiProxyTarget,
        changeOrigin: true,
      },
    },
  },
})

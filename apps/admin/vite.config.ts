import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"

export default defineConfig({
  plugins: [react()],
  // Share the repository-level public Turnstile key with the creative dashboard.
  // Only VITE_* values are exposed to the browser; server secrets stay in the API.
  envDir: "../..",
  server: {
    port: 5667,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
})

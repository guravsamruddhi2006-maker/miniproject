import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  test: {
    // The UI suites render the full review and dashboard pages (including the
    // append-only trail), which can take several seconds under parallel load.
    // A higher per-test ceiling keeps the suite deterministic without changing
    // production behaviour.
    testTimeout: 15000,
  },
  server: {
    port: 5173,
    host: true,
    // Development proxy so the SPA can call the FastAPI backend on the same
    // origin. Override the backend target with VITE_PROXY_TARGET if needed.
    proxy: {
      '/api': {
        target: process.env.VITE_PROXY_TARGET || 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})

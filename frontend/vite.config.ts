import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In dev, the Vite server forwards /api to FastAPI, so the browser sees one
// origin and no CORS setup is needed. Override the target with VITE_API_PROXY.
const apiTarget = process.env.VITE_API_PROXY ?? 'http://localhost:8000'
const agentTarget = process.env.VITE_AGENT_PROXY ?? 'http://localhost:8001'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // More specific first: agents live in their own service.
      '/api/v1/agents': { target: agentTarget, changeOrigin: true },
      '/api': { target: apiTarget, changeOrigin: true },
    },
  },
})

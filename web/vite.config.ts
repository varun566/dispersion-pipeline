import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The browser calls /api on its own origin. In development Vite forwards that to FastAPI,
// and in Docker nginx does the same job.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: process.env.API_URL ?? 'http://127.0.0.1:8000',
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
})

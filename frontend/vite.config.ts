import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const BACKEND_PORT = 9520
const backendTarget = `http://127.0.0.1:${BACKEND_PORT}`
const APP_BASE_ASSET_PLACEHOLDER = '/__APP_BASE__/'

export default defineConfig({
  base: APP_BASE_ASSET_PLACEHOLDER,
  plugins: [react()],
  resolve: {
    dedupe: ['react', 'react-dom'],
  },
  server: {
    proxy: {
      '/login': {
        target: backendTarget,
        changeOrigin: true,
      },
      '/health': {
        target: backendTarget,
        changeOrigin: true,
      },
      '/service': {
        target: backendTarget,
        changeOrigin: true,
      },
      '/database': {
        target: backendTarget,
        changeOrigin: true,
      },
      '/elasticsearch': {
        target: backendTarget,
        changeOrigin: true,
      },
      '/file-access-smb': {
        target: backendTarget,
        changeOrigin: true,
      },
      '/vault': {
        target: backendTarget,
        changeOrigin: true,
      },
      '/update': {
        target: backendTarget,
        changeOrigin: true,
      },
      '/task': {
        target: backendTarget,
        changeOrigin: true,
      },
      '/search': {
        target: backendTarget,
        changeOrigin: true,
      },
      '/index': {
        target: backendTarget,
        changeOrigin: true,
      },
      '/ws': {
        target: backendTarget,
        changeOrigin: true,
        ws: true,
      },
    },
  },
  build: {
    outDir: '../build',
    emptyOutDir: true,
  },
})

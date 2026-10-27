import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 纯前端渲染层：base 用相对路径，产物既能挂在任意子路径下，也能被
// 后端生成的自包含 HTML / file:// 直接打开。
export default defineConfig({
  plugins: [vue()],
  base: './',
  server: {
    port: 5173,
    host: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8765',
        changeOrigin: true,
        secure: false
      }
    }
  },
  preview: {
    port: 4173,
    host: '127.0.0.1'
  },
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
    target: 'es2020',
    cssCodeSplit: false,
    sourcemap: false,
    chunkSizeWarningLimit: 900
  }
})

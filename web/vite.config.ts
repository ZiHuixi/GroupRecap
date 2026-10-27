import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 纯前端渲染层：base 用相对路径，产物既能挂在任意子路径下，也能被
// 后端生成的自包含 HTML / file:// 直接打开。

// dev 代理的目标端口。桌面壳的端口是从 8765 往上探测的（app/launcher.py 的
// BASE_PORT / PORT_PROBES），8765 被占用时会落到 8766…8784；写死会让 npm run dev
// 打到陌生服务。所以留一个环境变量口子：QQREPORT_API=http://127.0.0.1:8766 npm run dev
//: 不为了一个环境变量引入 @types/node（会把整套 Node 全局塞进前端的类型环境）。
declare const process: { env: Record<string, string | undefined> }

const API_TARGET = process.env.QQREPORT_API || 'http://127.0.0.1:8765'
export default defineConfig({
  plugins: [vue()],
  base: './',
  server: {
    port: 5173,
    host: true,
    proxy: {
      '/api': {
        target: API_TARGET,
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

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 单文件构建：把全部 chunk 合成一个 JS，方便后续内联进一个 .html。
// 只给 scripts/build-standalone.mjs 用，不参与正常构建。
export default defineConfig({
  plugins: [vue()],
  base: './',
  build: {
    outDir: 'dist-standalone',
    assetsDir: 'assets',
    target: 'es2020',
    cssCodeSplit: false,
    sourcemap: false,
    modulePreload: { polyfill: false },
    rollupOptions: {
      output: {
        inlineDynamicImports: true,
        entryFileNames: 'app.js',
        assetFileNames: 'app.[ext]'
      }
    }
  }
})

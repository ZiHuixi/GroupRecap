import { build } from 'vite'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
const scratch=fileURLToPath(new URL('../../tools/out/chart-build-temp/',import.meta.url))
mkdirSync(scratch,{recursive:true})
process.env.TEMP=scratch
process.env.TMP=scratch
const target = fileURLToPath(new URL('../../templates/_shared/', import.meta.url))
await build({configFile:false, define:{'process.env.NODE_ENV':JSON.stringify('production')}, build:{lib:{entry:fileURLToPath(new URL('./theme-charts.mjs',import.meta.url)),name:'QQ_CHARTS',formats:['iife'],fileName:()=> 'echarts.js'},outDir:target,emptyOutDir:false,minify:'esbuild'}})
const notices=[]
for(const name of ['echarts','zrender']) {
  for(const filename of ['LICENSE','NOTICE']) {
    try{notices.push(`${name} / ${filename}\n\n${readFileSync(new URL(`../node_modules/${name}/${filename}`,import.meta.url),'utf8')}`)}catch(error){if(filename==='LICENSE')throw error}
  }
}
const license=notices.join('\n\n---\n\n')
writeFileSync(new URL('../../templates/_shared/CHARTS-NOTICES.txt',import.meta.url),license)
const bundle=new URL('../../templates/_shared/echarts.js',import.meta.url)
writeFileSync(bundle,'/*!\n'+license.replaceAll('*/','* /')+'\n*/\n'+readFileSync(bundle,'utf8'))

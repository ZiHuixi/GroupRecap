import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createContext, runInContext } from 'node:vm'

// Execute every delivered script in browser order to catch broken boot exports.
const context = createContext({ window: {} })
for (const path of ['_shared/util.js', '_shared/primitives.js', '_shared/stage.js', 'standard/adaptations.js', 'standard/charts.js', 'standard/personal.js', 'standard/renderers.js']) {
  runInContext(readFileSync(new URL('../../templates/' + path, import.meta.url), 'utf8'), context, { filename: path })
}
for (const prim of ['rank', 'pairs', 'dist', 'series', 'stat', 'record', 'compare', 'meta', 'graph', 'cloud', 'person', 'calendar']) {
  assert.equal(typeof context.window.QQ_PRIM[prim], 'function', prim)
}
assert.equal(typeof context.window.QQ_STAGE.start, 'function')
assert.equal(typeof context.window.QQ_THEME.render, 'function')
console.log('Template scripts loaded: shared tools, primitives, stage and theme')

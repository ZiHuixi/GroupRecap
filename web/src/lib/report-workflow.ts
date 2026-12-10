import type { RouteLocationRaw } from 'vue-router'

export type AnalysisSource = 'history' | 'wechat' | 'archive' | 'reanalyze'
type PendingAnalysis = { analysisId: string; source: AnalysisSource; task?: string }
const pendingKey = 'groupreport.pending-analyses'


export function analysisProgressLocation(id: string, source: AnalysisSource, task?: string): RouteLocationRaw {
  return { name: 'reports', query: { analysis: id, source, task } }
}

export function progressRoute(id: string, source: AnalysisSource, task?: string): RouteLocationRaw {
  savePending([...pendingAnalyses().filter(job => job.analysisId !== id), { analysisId: id, source, task }].slice(-8))
  return analysisProgressLocation(id, source, task)
}

export function pendingAnalyses(): PendingAnalysis[] {
  try {
    const jobs = JSON.parse(localStorage.getItem(pendingKey) || '[]')
    return Array.isArray(jobs) ? jobs.filter(job => typeof job?.analysisId === 'string'
      && ['history', 'wechat', 'archive', 'reanalyze'].includes(job.source)) : []
  } catch { return [] }
}

export function forgetAnalysis(id: string) {
  savePending(pendingAnalyses().filter(job => job.analysisId !== id))
}

function savePending(jobs: PendingAnalysis[]) {
  try { localStorage.setItem(pendingKey, JSON.stringify(jobs)) } catch { /* The server still lists active tasks. */ }
}

export function analysisDateRange(start: string, end: string) {
  return {
    startMs: start ? Date.parse(`${start}T00:00:00+08:00`) : 0,
    endMs: end ? Date.parse(`${end}T23:59:59.999+08:00`) : 0,
  }
}

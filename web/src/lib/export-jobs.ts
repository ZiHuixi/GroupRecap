import { computed, onMounted, onUnmounted, ref } from 'vue'
import { fetchExportJobs, type ExportJob } from '../api/export'

export function exportActive(job: ExportJob) {
  return job.status === 'queued' || job.status === 'running'
}

export function useExportJobs(analysisId?: string) {
  const jobs = ref<ExportJob[]>([])
  const loaded = ref(false)
  const error = ref('')
  const completed = computed(() => jobs.value.filter(job => job.status === 'done').map(job => job.id).join(','))
  let timer: ReturnType<typeof setTimeout>
  let stopped = false
  let version = 0

  async function refresh() {
    const request = ++version
    try {
      const result = await fetchExportJobs(analysisId)
      if (stopped || request !== version) return
      jobs.value = result.jobs
      loaded.value = true
      error.value = ''
    } catch (failure) {
      if (!stopped && request === version) error.value = (failure as Error).message
    }
  }

  function follow(job: ExportJob) {
    if (!jobs.value.some(item => item.id === job.id)) jobs.value = [...jobs.value, job]
    void refresh()
  }

  async function poll() {
    await refresh()
    if (!stopped) timer = setTimeout(poll, jobs.value.some(exportActive) ? 650 : 2000)
  }

  onMounted(poll)
  onUnmounted(() => { stopped = true; clearTimeout(timer) })
  return { jobs, loaded, error, completed, refresh, follow }
}

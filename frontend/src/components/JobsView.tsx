import { useState } from 'react'
import { RefreshCw, Terminal, XCircle } from 'lucide-react'
import { cancelJob, retryJob, type Job } from '../api/client'
import { LiveJobTracker } from './LiveJobTracker'

interface JobsViewProps {
  jobs: Job[]
  onRefresh: () => void
}

export function JobsView({ jobs, onRefresh }: JobsViewProps) {
  const [inspectedJobId, setInspectedJobId] = useState<number | null>(null)
  const inspectedJob = jobs.find((j) => j.id === inspectedJobId) ?? null
  async function handleRetry(id: number) {
    await retryJob(id)
    onRefresh()
  }

  async function handleCancel(id: number) {
    await cancelJob(id)
    onRefresh()
  }

  return (
    <div className="space-y-4">
      <div className="overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-900/60">
        <table className="w-full text-left text-sm">
          <thead className="bg-zinc-900 text-xs uppercase text-zinc-400 border-b border-zinc-800">
            <tr>
              <th className="px-4 py-3">ID</th>
              <th className="px-4 py-3">Type</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Progress</th>
              <th className="px-4 py-3">Source Min</th>
              <th className="px-4 py-3">Elapsed</th>
              <th className="px-4 py-3">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-800/80">
            {jobs.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-8 text-center text-zinc-500">
                  No jobs recorded yet.
                </td>
              </tr>
            ) : (
              jobs.map((job) => (
                <tr key={job.id} className="hover:bg-zinc-900/40">
                  <td className="px-4 py-3 font-mono text-xs text-zinc-400">#{job.id}</td>
                  <td className="px-4 py-3 capitalize">{job.job_type}</td>
                  <td className="px-4 py-3">
                    <span
                      className={`px-2 py-0.5 rounded text-xs font-medium ${
                        job.status === 'completed'
                          ? 'bg-emerald-500/15 text-emerald-300'
                          : job.status === 'failed' || job.status === 'interrupted'
                            ? 'bg-rose-500/15 text-rose-300'
                            : job.status === 'cancelled'
                              ? 'bg-zinc-800 text-zinc-400'
                              : 'bg-amber-400/15 text-amber-300'
                      }`}
                    >
                      {job.status}
                    </span>
                    {job.error_message && (
                      <div className="text-[11px] text-rose-400 mt-1 max-w-xs truncate" title={job.error_message}>
                        {job.error_message}
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs text-zinc-300">{job.progress.toFixed(0)}%</td>
                  <td className="px-4 py-3 text-xs text-zinc-400">{job.source_minutes.toFixed(2)}m</td>
                  <td className="px-4 py-3 text-xs text-zinc-400">{job.processing_seconds.toFixed(1)}s</td>
                  <td className="px-4 py-3 flex items-center gap-2">
                    <button
                      onClick={() => setInspectedJobId(inspectedJobId === job.id ? null : job.id)}
                      className="px-2 py-1 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs inline-flex items-center gap-1"
                      title="Inspect live logs"
                    >
                      <Terminal className="h-3 w-3 text-amber-400" /> Logs
                    </button>
                    {(job.status === 'failed' || job.status === 'interrupted' || job.status === 'cancelled') && (
                      <button
                        onClick={() => handleRetry(job.id)}
                        className="px-2.5 py-1 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs inline-flex items-center gap-1"
                      >
                        <RefreshCw className="h-3 w-3" /> {job.status === 'interrupted' ? 'Resume' : 'Retry'}
                      </button>
                    )}
                    {(job.status === 'queued' || job.status === 'processing') && (
                      <button
                        onClick={() => handleCancel(job.id)}
                        className="px-2.5 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 text-xs inline-flex items-center gap-1"
                      >
                        <XCircle className="h-3 w-3" /> Cancel
                      </button>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      {inspectedJob && <LiveJobTracker job={inspectedJob} />}
    </div>
  )
}

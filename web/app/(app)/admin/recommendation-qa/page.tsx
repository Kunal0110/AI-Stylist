'use client'

import { useEffect, useMemo, useState } from 'react'
import { apiRequest } from '@/lib/supabase'
import { Bug, Loader2, RefreshCw } from 'lucide-react'
import { FuturisticCardGridSkeleton, FuturisticLoading } from '@/components/FuturisticLoading'

type RunRow = {
  id: string
  flow?: string
  status?: string
  requested_prompt?: string | null
  target_category?: string | null
  compatibility_mode?: boolean
  strict_gender?: boolean
  strict_category?: boolean
  created_at?: string
  candidate_counts?: { retrieved: number; filtered_out: number; final: number }
  parsed_intent?: any
  error_message?: string | null
}

type RunDetail = {
  run: any
  source_strategy?: {
    category?: string
    source_descriptor?: string
    garment_breakdown?: string
    matching_strategy?: string
    structured_strategy?: any
  } | null
  summary: {
    retrieved: number
    filtered_out: number
    final: number
    top_rejection_reasons: Array<{ reason: string; count: number; samples?: any[] }>
  }
  why_not_shown: Array<{ reason: string; count: number; samples?: any[] }>
  candidates: {
    final: any[]
    filtered_out: any[]
    retrieved: any[]
  }
}

export default function RecommendationQaPage() {
  const [runs, setRuns] = useState<RunRow[]>([])
  const [selectedRunId, setSelectedRunId] = useState<string>('')
  const [detail, setDetail] = useState<RunDetail | null>(null)
  const [loadingRuns, setLoadingRuns] = useState(false)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [statusFilter, setStatusFilter] = useState<string>('')
  const [flowFilter, setFlowFilter] = useState<string>('')
  const [error, setError] = useState<string>('')

  const loadRuns = async () => {
    setLoadingRuns(true)
    setError('')
    try {
      const qs = new URLSearchParams()
      if (statusFilter) qs.set('status', statusFilter)
      if (flowFilter) qs.set('flow', flowFilter)
      qs.set('limit', '40')
      const res = await apiRequest(`/api/experience/admin/recommendation-qa/runs?${qs.toString()}`)
      const rows = (res.items || []) as RunRow[]
      setRuns(rows)
      if (!selectedRunId && rows[0]?.id) setSelectedRunId(rows[0].id)
    } catch (e: any) {
      setError(e?.message || 'Failed to load QA runs')
      setRuns([])
    } finally {
      setLoadingRuns(false)
    }
  }

  const loadDetail = async (runId: string) => {
    if (!runId) return
    setLoadingDetail(true)
    try {
      const res = await apiRequest(`/api/experience/admin/recommendation-qa/runs/${runId}`)
      setDetail(res as RunDetail)
    } catch {
      setDetail(null)
    } finally {
      setLoadingDetail(false)
    }
  }

  useEffect(() => { loadRuns() }, [])
  useEffect(() => { if (selectedRunId) loadDetail(selectedRunId) }, [selectedRunId])

  const selectedRun = useMemo(() => runs.find((r) => r.id === selectedRunId) || null, [runs, selectedRunId])

  return (
    <div className="p-6 md:p-8 max-w-[1500px] mx-auto min-h-screen">
      <div className="mb-6">
        <p className="text-xs uppercase tracking-[0.18em] text-slate-500 font-semibold">Internal Admin</p>
        <h1 className="text-3xl font-bold mt-2 inline-flex items-center gap-2">
          <Bug className="w-6 h-6 text-cyan-700" /> Recommendation QA
        </h1>
        <p className="text-slate-600 mt-2 text-sm">
          Debug real recommendation runs quickly using `recommendation_runs` and `recommendation_candidates`, including filtered-out “why not shown” reasons.
        </p>
      </div>

      <div className="grid xl:grid-cols-[420px_1fr] gap-5">
        <section className="rounded-3xl border border-white/80 bg-white/90 backdrop-blur-sm shadow-sm p-4">
          <div className="flex items-center gap-2 mb-3">
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="rounded-xl border border-slate-200 px-3 py-2 text-sm">
              <option value="">All statuses</option>
              <option value="completed">completed</option>
              <option value="failed">failed</option>
              <option value="clarification_required">clarification_required</option>
            </select>
            <select value={flowFilter} onChange={(e) => setFlowFilter(e.target.value)} className="rounded-xl border border-slate-200 px-3 py-2 text-sm">
              <option value="">All flows</option>
              <option value="outfit_builder">outfit_builder</option>
              <option value="wardrobe_find_similar">wardrobe_find_similar</option>
            </select>
            <button onClick={loadRuns} className="ml-auto rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm inline-flex items-center gap-2">
              {loadingRuns ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />} Refresh
            </button>
          </div>

          {error && <p className="text-sm text-rose-600 mb-3">{error}</p>}

          <div className="space-y-2 max-h-[70vh] overflow-auto pr-1">
            {loadingRuns && !runs.length ? (
              <div className="py-2">
                <FuturisticLoading
                  compact
                  title="Loading recommendation runs"
                  subtitle="Pulling recent requests, candidate counts, and debug traces..."
                />
              </div>
            ) : runs.length ? runs.map((run) => {
              const active = selectedRunId === run.id
              return (
                <button
                  key={run.id}
                  type="button"
                  onClick={() => setSelectedRunId(run.id)}
                  className={`w-full text-left rounded-2xl border p-3 transition ${active ? 'border-cyan-300 bg-cyan-50/60' : 'border-slate-200 bg-white hover:bg-slate-50'}`}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">{run.flow || 'unknown_flow'}</span>
                    <span className={`px-2 py-0.5 rounded-lg text-[10px] font-semibold border ${
                      run.status === 'completed' ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                        : run.status === 'failed' ? 'border-rose-200 bg-rose-50 text-rose-700'
                        : 'border-amber-200 bg-amber-50 text-amber-700'
                    }`}>{run.status || 'unknown'}</span>
                    {run.target_category && <span className="px-2 py-0.5 rounded-lg text-[10px] border border-slate-200 bg-slate-50 text-slate-700 capitalize">{run.target_category}</span>}
                  </div>
                  <p className="text-sm font-semibold text-slate-800 mt-2 line-clamp-2">
                    {run.requested_prompt || '(No prompt captured)'}
                  </p>
                  <p className="text-xs text-slate-500 mt-1">
                    Retrieved {run.candidate_counts?.retrieved || 0} · Filtered {run.candidate_counts?.filtered_out || 0} · Final {run.candidate_counts?.final || 0}
                  </p>
                  {run.error_message && <p className="text-xs text-rose-600 mt-1 line-clamp-2">{run.error_message}</p>}
                </button>
              )
            }) : (
              <p className="text-sm text-slate-500 py-8 text-center">No recommendation runs found.</p>
            )}
          </div>
        </section>

        <section className="rounded-3xl border border-white/80 bg-white/90 backdrop-blur-sm shadow-sm p-5 min-h-[420px]">
          {!selectedRunId ? (
            <p className="text-sm text-slate-500">Select a run to inspect details.</p>
          ) : loadingDetail && !detail ? (
            <div className="py-4">
              <FuturisticLoading
                compact
                title="Loading run details"
                subtitle="Hydrating prompt intent, candidate scores, and filtered-out diagnostics..."
                className="mb-4"
              />
              <FuturisticCardGridSkeleton cards={4} />
            </div>
          ) : detail ? (
            <div className="space-y-5">
              <div className="grid md:grid-cols-2 gap-4">
                <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
                  <p className="text-xs uppercase tracking-[0.14em] text-slate-500 font-semibold">Run Summary</p>
                  <div className="mt-3 space-y-1.5 text-sm">
                    <p><span className="font-semibold">Flow:</span> {detail.run.flow}</p>
                    <p><span className="font-semibold">Status:</span> {detail.run.status}</p>
                    <p><span className="font-semibold">Target category:</span> <span className="capitalize">{detail.run.target_category || '—'}</span></p>
                    <p><span className="font-semibold">Gender strict:</span> {String(!!detail.run.strict_gender)} · <span className="font-semibold">Category strict:</span> {String(!!detail.run.strict_category)}</p>
                    <p><span className="font-semibold">Compatibility mode:</span> {String(!!detail.run.compatibility_mode)}</p>
                    <p><span className="font-semibold">Retrieved:</span> {detail.summary.retrieved} · <span className="font-semibold">Filtered out:</span> {detail.summary.filtered_out} · <span className="font-semibold">Final:</span> {detail.summary.final}</p>
                    <p><span className="font-semibold">Strategy mode:</span> {detail.run.retrieval_metadata?.strategy_mode || '—'}</p>
                    <p><span className="font-semibold">Target categories used:</span> {(detail.run.retrieval_metadata?.target_categories || detail.run.retrieval_metadata?.preferred_target_categories || []).join(', ') || '—'}</p>
                  </div>
                  <pre className="mt-3 text-[11px] leading-5 text-slate-700 bg-white border border-slate-200 rounded-xl p-3 overflow-auto max-h-40">{JSON.stringify(detail.run.retrieval_metadata || {}, null, 2)}</pre>
                </div>
                <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
                  <p className="text-xs uppercase tracking-[0.14em] text-slate-500 font-semibold">Prompt & Intent</p>
                  <p className="text-sm font-medium text-slate-800 mt-2">{detail.run.requested_prompt || '(No prompt)'}</p>
                  <pre className="mt-3 text-[11px] leading-5 text-slate-700 bg-white border border-slate-200 rounded-xl p-3 overflow-auto max-h-44">{JSON.stringify(detail.run.parsed_intent || {}, null, 2)}</pre>
                </div>
              </div>

              {detail.source_strategy && (
                <div className="rounded-2xl border border-cyan-200 bg-cyan-50 p-4">
                  <p className="text-xs uppercase tracking-[0.14em] text-cyan-800 font-semibold">Source Garment Strategy</p>
                  <div className="mt-3 space-y-1.5 text-sm text-slate-800">
                    <p><span className="font-semibold">Descriptor:</span> {detail.source_strategy.source_descriptor || '—'}</p>
                    <p><span className="font-semibold">Category:</span> <span className="capitalize">{detail.source_strategy.category || '—'}</span></p>
                    <p><span className="font-semibold">Garment breakdown:</span> {detail.source_strategy.garment_breakdown || '—'}</p>
                    <p><span className="font-semibold">Matching strategy:</span> {detail.source_strategy.matching_strategy || '—'}</p>
                  </div>
                  <pre className="mt-3 text-[11px] leading-5 text-slate-700 bg-white border border-cyan-200 rounded-xl p-3 overflow-auto max-h-52">{JSON.stringify(detail.source_strategy.structured_strategy || {}, null, 2)}</pre>
                </div>
              )}

              <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4">
                <p className="text-xs uppercase tracking-[0.14em] text-amber-700 font-semibold">Why Not Shown (Filtered Out Diagnostics)</p>
                <div className="mt-3 grid md:grid-cols-2 gap-3">
                  {(detail.why_not_shown || []).length ? (detail.why_not_shown || []).slice(0, 10).map((row, idx) => (
                    <div key={`${row.reason}-${idx}`} className="rounded-xl border border-amber-200 bg-white p-3">
                      <p className="text-sm font-semibold text-amber-900">{row.reason}</p>
                      <p className="text-xs text-amber-700 mt-1">Filtered count: {row.count}</p>
                      {!!row.samples?.length && (
                        <div className="mt-2 space-y-1">
                          {row.samples.slice(0, 3).map((s, i) => (
                            <p key={`${s.product_id || i}-${i}`} className="text-[11px] text-slate-700">
                              {s.brand || '—'} · {s.name || '—'} · <span className="capitalize">{s.category || '—'}</span> · <span className="capitalize">{s.gender || '—'}</span>
                            </p>
                          ))}
                        </div>
                      )}
                    </div>
                  )) : <p className="text-sm text-amber-900">No filtered-out reasons recorded for this run.</p>}
                </div>
              </div>

              <div className="grid xl:grid-cols-2 gap-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-4">
                  <p className="text-xs uppercase tracking-[0.14em] text-slate-500 font-semibold">Final Recommendations (Why Recommended)</p>
                  <div className="mt-3 space-y-2 max-h-[380px] overflow-auto pr-1">
                    {(detail.candidates?.final || []).length ? detail.candidates.final.slice(0, 40).map((c, idx) => (
                      <div key={`${c.id || idx}-${idx}`} className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="text-xs font-semibold text-slate-700">#{c.candidate_rank || idx + 1}</span>
                          {c.candidate_category && <span className="px-2 py-0.5 rounded-md text-[10px] border border-slate-200 bg-white capitalize">{c.candidate_category}</span>}
                          {c.candidate_gender && <span className="px-2 py-0.5 rounded-md text-[10px] border border-slate-200 bg-white capitalize">{c.candidate_gender}</span>}
                        </div>
                        <p className="text-sm font-semibold text-slate-800 mt-1">{c.candidate_name || 'Unnamed'}</p>
                        <p className="text-xs text-slate-500">{c.candidate_brand || 'Unknown brand'}</p>
                        {!!c.metadata && <pre className="mt-2 text-[10px] leading-4 text-slate-700 bg-white border border-slate-200 rounded-lg p-2 overflow-auto max-h-24">{JSON.stringify(c.metadata, null, 2)}</pre>}
                        <pre className="mt-2 text-[10px] leading-4 text-slate-700 bg-white border border-slate-200 rounded-lg p-2 overflow-auto max-h-28">{JSON.stringify(c.reasons || [], null, 2)}</pre>
                        <pre className="mt-2 text-[10px] leading-4 text-slate-600 bg-white border border-slate-200 rounded-lg p-2 overflow-auto max-h-28">{JSON.stringify(c.score_breakdown || {}, null, 2)}</pre>
                      </div>
                    )) : <p className="text-sm text-slate-500">No final candidates logged.</p>}
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-4">
                  <p className="text-xs uppercase tracking-[0.14em] text-slate-500 font-semibold">Filtered Candidates (Why Not Recommended)</p>
                  <div className="mt-3 space-y-2 max-h-[380px] overflow-auto pr-1">
                    {(detail.candidates?.filtered_out || []).length ? detail.candidates.filtered_out.slice(0, 80).map((c, idx) => (
                      <div key={`${c.id || idx}-${idx}`} className="rounded-xl border border-rose-200 bg-rose-50 p-3">
                        <p className="text-sm font-semibold text-rose-900">{c.candidate_name || 'Unnamed'}</p>
                        <p className="text-xs text-rose-700">{c.candidate_brand || 'Unknown brand'} · <span className="capitalize">{c.candidate_category || '—'}</span> · <span className="capitalize">{c.candidate_gender || '—'}</span></p>
                        <div className="flex flex-wrap gap-1 mt-2">
                          {((c.rejection_reasons || []) as any[]).slice(0, 6).map((r, i) => (
                            <span key={`${String(r)}-${i}`} className="px-2 py-0.5 rounded-md text-[10px] border border-rose-200 bg-white text-rose-800">{String(r)}</span>
                          ))}
                        </div>
                      </div>
                    )) : <p className="text-sm text-slate-500">No filtered candidates logged.</p>}
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <p className="text-sm text-slate-500">No detail available for the selected run.</p>
          )}
        </section>
      </div>
    </div>
  )
}

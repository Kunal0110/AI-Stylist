'use client'

import { useEffect, useMemo, useState } from 'react'
import { apiRequest } from '@/lib/supabase'
import { Loader2, Save, UserCircle2 } from 'lucide-react'
import { FuturisticLoading } from '@/components/FuturisticLoading'

export default function AvatarStudioPage() {
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [form, setForm] = useState({
    body_shape: 'balanced',
    skin_tone: 'medium',
    hair_style: 'short',
    pose: 'front_relaxed',
    notes: '',
  })
  const [dimensions, setDimensions] = useState<Record<string, number | ''>>({ height: '', chest: '', waist: '', hips: '', inseam: '' })
  const [source, setSource] = useState<string>('')

  useEffect(() => {
    ;(async () => {
      try {
        const res = await apiRequest('/api/experience/avatar-profile')
        const avatar = res.avatar_profile || {}
        setSource(res.source || '')
        setForm(prev => ({
          ...prev,
          body_shape: avatar.body_shape || prev.body_shape,
          skin_tone: avatar.skin_tone || prev.skin_tone,
          hair_style: avatar.hair_style || prev.hair_style,
          pose: avatar.pose || prev.pose,
          notes: avatar.notes || '',
        }))
        const dims = avatar.dimensions || avatar.dimensions_override || {}
        setDimensions({
          height: dims.height ?? '',
          chest: dims.chest ?? '',
          waist: dims.waist ?? '',
          hips: dims.hips ?? '',
          inseam: dims.inseam ?? '',
        })
      } catch {
      } finally {
        setLoading(false)
      }
    })()
  }, [])

  const silhouette = useMemo(() => ({
    shoulders: Number(dimensions.chest || 95) / 95,
    waist: Number(dimensions.waist || 80) / 80,
    hips: Number(dimensions.hips || 95) / 95,
  }), [dimensions])

  const save = async () => {
    setSaving(true)
    try {
      await apiRequest('/api/experience/avatar-profile', {
        method: 'PUT',
        body: JSON.stringify({
          ...form,
          dimensions_override: Object.fromEntries(Object.entries(dimensions).filter(([, v]) => v !== '').map(([k, v]) => [k, Number(v)])),
        }),
      })
      alert('Avatar profile saved')
    } catch (e) {
      alert(e instanceof Error ? e.message : 'Failed to save avatar profile')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="p-6 md:p-8 max-w-6xl mx-auto min-h-screen">
      <div className="mb-6">
        <p className="text-xs uppercase tracking-[0.18em] text-slate-500 font-semibold">Visual Preview</p>
        <h1 className="text-3xl font-bold mt-2">Avatar Studio</h1>
        <p className="text-slate-600 mt-2 text-sm">2D avatar profile placeholder for future swipe-based virtual styling. This keeps desktop and mobile aligned with the VTON roadmap.</p>
      </div>

      <div className="grid lg:grid-cols-[0.9fr_1.1fr] gap-5">
        <section className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5 h-fit">
          <div className="flex items-center gap-2 mb-3"><UserCircle2 className="w-4 h-4 text-cyan-700" /><h2 className="text-lg font-semibold">2D Avatar Preview</h2></div>
          <div className="rounded-2xl border border-slate-200 bg-slate-50/80 h-[460px] flex items-center justify-center relative overflow-hidden">
            <div className="absolute -top-10 right-4 h-36 w-36 rounded-full bg-cyan-100 blur-2xl" />
            <div className="relative flex flex-col items-center">
              <div className="h-14 w-14 rounded-full bg-slate-300" />
              <div className="mt-2 rounded-3xl bg-slate-300 transition-all" style={{ width: `${150 * Math.max(0.8, Math.min(1.3, silhouette.shoulders))}px`, height: '180px' }} />
              <div className="mt-2 rounded-2xl bg-slate-400 transition-all" style={{ width: `${125 * Math.max(0.75, Math.min(1.25, silhouette.waist))}px`, height: '80px' }} />
              <div className="mt-2 rounded-2xl bg-slate-300 transition-all" style={{ width: `${135 * Math.max(0.75, Math.min(1.25, silhouette.hips))}px`, height: '95px' }} />
              <p className="mt-4 text-sm text-slate-600">Render mode: 2D placeholder (ready for VTON integration later)</p>
              {source && <p className="text-xs text-slate-500 mt-1">Source: {source}</p>}
            </div>
          </div>
        </section>

        <section className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5">
          {loading ? (
            <FuturisticLoading compact title="Loading avatar profile" subtitle="Preparing your 2D profile and visual dimensions..." />
          ) : (
            <div className="space-y-4">
              <div className="grid md:grid-cols-2 gap-3">
                {([
                  { key: 'body_shape', label: 'Body Shape', options: ['balanced', 'athletic', 'curvy', 'rectangular'] },
                  { key: 'skin_tone', label: 'Skin Tone', options: ['light', 'medium', 'tan', 'deep'] },
                  { key: 'hair_style', label: 'Hair Style', options: ['short', 'medium', 'long', 'bun'] },
                  { key: 'pose', label: 'Pose', options: ['front_relaxed', 'front_straight', 'three_quarter'] },
                ] as const).map(({ key, label, options }) => (
                  <label key={String(key)} className="rounded-2xl border border-slate-200 bg-white p-3 block">
                    <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">{String(label)}</span>
                    <select value={(form as any)[key]} onChange={(e) => setForm(prev => ({ ...prev, [key]: e.target.value }))} className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white">
                      {options.map(opt => <option key={opt} value={opt}>{opt}</option>)}
                    </select>
                  </label>
                ))}
              </div>

              <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4">
                <p className="text-sm font-semibold mb-3">Dimension Overrides (optional)</p>
                <div className="grid sm:grid-cols-2 gap-3">
                  {Object.keys(dimensions).map(key => (
                    <label key={key} className="block">
                      <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">{key}</span>
                      <input type="number" step="0.1" value={String(dimensions[key])} onChange={(e) => setDimensions(prev => ({ ...prev, [key]: e.target.value === '' ? '' : Number(e.target.value) }))} className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white" />
                    </label>
                  ))}
                </div>
              </div>

              <label className="block rounded-2xl border border-slate-200 bg-white p-3">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Notes</span>
                <textarea value={form.notes} onChange={(e) => setForm(prev => ({ ...prev, notes: e.target.value }))} rows={4} className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm" placeholder="Preferred silhouette, style cues, layering notes..." />
              </label>

              <button onClick={save} disabled={saving} className="rounded-xl bg-slate-900 text-white px-5 py-3 font-semibold inline-flex items-center gap-2 hover:bg-slate-800 disabled:opacity-50">
                {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />} Save Avatar Profile
              </button>
            </div>
          )}
        </section>
      </div>
    </div>
  )
}

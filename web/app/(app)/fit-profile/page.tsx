'use client'

import { useEffect, useState } from 'react'
import { apiRequest } from '@/lib/supabase'
import { Loader2, Ruler, Save, Sparkles } from 'lucide-react'
import { FuturisticLoading } from '@/components/FuturisticLoading'

type FitProfile = {
  measurements?: Record<string, number | null>
  ideal_fit?: Record<string, string>
  fit_goals?: string[]
  occasion_focus?: string[]
  completeness?: number
  feedback_summary?: { total: number; distribution?: Record<string, number> }
}

const FIT_OPTIONS = ['slim', 'regular', 'relaxed']
const GOAL_OPTIONS = ['office', 'casual', 'date-night', 'travel', 'comfort', 'capsule-wardrobe']

export default function FitProfilePage() {
  const [lengthUnit, setLengthUnit] = useState<'cm' | 'in'>('cm')
  const [weightUnit, setWeightUnit] = useState<'kg' | 'lbs'>('kg')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [profile, setProfile] = useState<FitProfile | null>(null)
  const [form, setForm] = useState<any>({
    height: '', weight: '', chest: '', waist: '', hips: '', inseam: '', shoulder_width: '',
    preferred_fit_tops: 'regular', preferred_fit_bottoms: 'regular', preferred_fit_outerwear: 'regular',
    fit_goals: [] as string[], occasion_focus: [] as string[],
  })

  useEffect(() => {
    ; (async () => {
      try {
        const res = await apiRequest('/api/experience/fit-profile')
        setProfile(res)
        const m = res.measurements || {}
        setForm((prev: any) => ({
          ...prev,
          height: m.height ?? '',
          weight: m.weight ?? '',
          chest: m.chest ?? '',
          waist: m.waist ?? '',
          hips: m.hips ?? '',
          inseam: m.inseam ?? '',
          shoulder_width: m.shoulder_width ?? '',
          preferred_fit_tops: res.ideal_fit?.tops || 'regular',
          preferred_fit_bottoms: res.ideal_fit?.bottoms || 'regular',
          preferred_fit_outerwear: res.ideal_fit?.outerwear || 'regular',
          fit_goals: res.fit_goals || [],
          occasion_focus: res.occasion_focus || [],
        }))
        // Reset units to metric when fetching from DB (DB is strictly cm/kg)
        setLengthUnit('cm')
        setWeightUnit('kg')
      } catch {
        setProfile(null)
      } finally {
        setLoading(false)
      }
    })()
  }, [])

  const handleLengthUnitToggle = (newUnit: 'cm' | 'in') => {
    if (lengthUnit === newUnit) return
    setLengthUnit(newUnit)
    setForm((prev: any) => {
      const convert = (val: any, factor: number) => val ? Number((Number(val) * factor).toFixed(1)) : ''
      const isToInches = newUnit === 'in'
      const factor = isToInches ? 1 / 2.54 : 2.54

      return {
        ...prev,
        height: convert(prev.height, factor),
        chest: convert(prev.chest, factor),
        waist: convert(prev.waist, factor),
        hips: convert(prev.hips, factor),
        inseam: convert(prev.inseam, factor),
        shoulder_width: convert(prev.shoulder_width, factor),
      }
    })
  }

  const handleWeightUnitToggle = (newUnit: 'kg' | 'lbs') => {
    if (weightUnit === newUnit) return
    setWeightUnit(newUnit)
    setForm((prev: any) => {
      const convert = (val: any, factor: number) => val ? Number((Number(val) * factor).toFixed(1)) : ''
      const isToLbs = newUnit === 'lbs'
      const factor = isToLbs ? 2.20462 : 1 / 2.20462

      return {
        ...prev,
        weight: convert(prev.weight, factor),
      }
    })
  }

  const toggleList = (key: 'fit_goals' | 'occasion_focus', value: string) => {
    setForm((prev: any) => {
      const set = new Set<string>(prev[key] || [])
      set.has(value) ? set.delete(value) : set.add(value)
      return { ...prev, [key]: Array.from(set) }
    })
  }

  const save = async () => {
    setSaving(true)
    try {
      // Backend expects metric (cm / kg), so convert back if in imperial
      const convertBackLen = (val: any) => val === '' ? null : (lengthUnit === 'in' ? Number(val) * 2.54 : Number(val))
      const convertBackWt = (val: any) => val === '' ? null : (weightUnit === 'lbs' ? Number(val) / 2.20462 : Number(val))

      const payload = {
        ...form,
        height: convertBackLen(form.height),
        weight: convertBackWt(form.weight),
        chest: convertBackLen(form.chest),
        waist: convertBackLen(form.waist),
        hips: convertBackLen(form.hips),
        inseam: convertBackLen(form.inseam),
        shoulder_width: convertBackLen(form.shoulder_width),
      }
      const res = await apiRequest('/api/experience/fit-profile', {
        method: 'PUT',
        body: JSON.stringify(payload),
      })
      setProfile(res)
      alert('Fit profile saved')
    } catch (e) {
      alert(e instanceof Error ? e.message : 'Failed to save fit profile')
    } finally {
      setSaving(false)
    }
  }

  const completeness = Math.round(((profile?.completeness || 0) * 100))

  return (
    <div className="p-6 md:p-8 max-w-6xl mx-auto min-h-screen">
      <div className="mb-6">
        <p className="text-xs uppercase tracking-[0.18em] text-slate-500 font-semibold">Fit Intelligence</p>
        <h1 className="text-3xl font-bold mt-2">Fit Profile</h1>
        <p className="text-slate-600 mt-2 text-sm">Add your dimensions and ideal fit preferences so recommendations can show size guidance and better match confidence.</p>
      </div>

      <div className="grid xl:grid-cols-[1.2fr_0.8fr] gap-5">
        <section className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5">
          {loading ? (
            <FuturisticLoading compact title="Loading fit profile" subtitle="Pulling your measurements, fit goals, and size preferences..." />
          ) : (
            <div className="space-y-5">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div>
                  <h2 className="text-lg font-semibold">Body Measurements</h2>
                  <p className="text-sm text-slate-500 mt-1">These are stored privately and used for fit-intelligence overlays and size suggestions.</p>
                </div>
                <div className="flex flex-col gap-2 items-end">
                  <div className="flex bg-slate-100 p-1 rounded-full w-fit">
                    <button
                      onClick={() => handleLengthUnitToggle('cm')}
                      className={`px-4 py-1.5 rounded-full text-sm font-medium transition-colors ${lengthUnit === 'cm' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700'}`}
                    >
                      cm
                    </button>
                    <button
                      onClick={() => handleLengthUnitToggle('in')}
                      className={`px-4 py-1.5 rounded-full text-sm font-medium transition-colors ${lengthUnit === 'in' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700'}`}
                    >
                      in
                    </button>
                  </div>
                  <div className="flex bg-slate-100 p-1 rounded-full w-fit">
                    <button
                      onClick={() => handleWeightUnitToggle('kg')}
                      className={`px-4 py-1.5 rounded-full text-sm font-medium transition-colors ${weightUnit === 'kg' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700'}`}
                    >
                      kg
                    </button>
                    <button
                      onClick={() => handleWeightUnitToggle('lbs')}
                      className={`px-4 py-1.5 rounded-full text-sm font-medium transition-colors ${weightUnit === 'lbs' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700'}`}
                    >
                      lbs
                    </button>
                  </div>
                </div>
              </div>

              <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {[
                  ['height', `Height (${lengthUnit})`],
                  ['weight', `Weight (${weightUnit})`],
                  ['chest', `Chest (${lengthUnit})`],
                  ['waist', `Waist (${lengthUnit})`],
                  ['hips', `Hips (${lengthUnit})`],
                  ['inseam', `Inseam (${lengthUnit})`],
                  ['shoulder_width', `Shoulder Width (${lengthUnit})`],
                ].map(([key, label]) => (
                  <label key={key} className="rounded-2xl border border-slate-200 bg-white p-3 block">
                    <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</span>
                    <input
                      type="number"
                      step="0.1"
                      value={form[key]}
                      onChange={(e) => setForm((prev: any) => ({ ...prev, [key]: e.target.value }))}
                      className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-cyan-100"
                    />
                  </label>
                ))}
              </div>

              <div className="grid md:grid-cols-3 gap-3">
                {[
                  ['preferred_fit_tops', 'Tops'],
                  ['preferred_fit_bottoms', 'Bottoms'],
                  ['preferred_fit_outerwear', 'Outerwear'],
                ].map(([key, label]) => (
                  <label key={key} className="rounded-2xl border border-slate-200 bg-white p-3 block">
                    <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Ideal {label} Fit</span>
                    <select
                      value={form[key]}
                      onChange={(e) => setForm((prev: any) => ({ ...prev, [key]: e.target.value }))}
                      className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-cyan-100"
                    >
                      {FIT_OPTIONS.map(opt => <option key={opt} value={opt}>{opt}</option>)}
                    </select>
                  </label>
                ))}
              </div>

              <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4">
                <p className="text-sm font-semibold mb-2">Fit Goals</p>
                <div className="flex flex-wrap gap-2">
                  {GOAL_OPTIONS.map(goal => (
                    <button key={goal} type="button" onClick={() => toggleList('fit_goals', goal)} className={`px-3 py-1.5 rounded-full border text-sm ${form.fit_goals.includes(goal) ? 'border-cyan-300 bg-cyan-50 text-cyan-800' : 'border-slate-200 bg-white text-slate-700'}`}>{goal}</button>
                  ))}
                </div>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4">
                <p className="text-sm font-semibold mb-2">Occasion Focus</p>
                <div className="flex flex-wrap gap-2">
                  {['work', 'casual', 'weekend', 'formal', 'travel', 'gym'].map(occ => (
                    <button key={occ} type="button" onClick={() => toggleList('occasion_focus', occ)} className={`px-3 py-1.5 rounded-full border text-sm ${form.occasion_focus.includes(occ) ? 'border-cyan-300 bg-cyan-50 text-cyan-800' : 'border-slate-200 bg-white text-slate-700'}`}>{occ}</button>
                  ))}
                </div>
              </div>

              <button onClick={save} disabled={saving} className="rounded-xl bg-slate-900 text-white px-5 py-3 font-semibold inline-flex items-center gap-2 hover:bg-slate-800 disabled:opacity-50">
                {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />} Save Fit Profile
              </button>
            </div>
          )}
        </section>

        <section className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5 h-fit">
          <div className="flex items-center gap-2 mb-3"><Ruler className="w-4 h-4 text-cyan-700" /><h2 className="text-lg font-semibold">Readiness</h2></div>
          <div className="rounded-2xl border border-slate-200 bg-white p-4">
            <p className="text-xs uppercase tracking-wider text-slate-500">Fit Profile Completeness</p>
            <p className="text-3xl font-bold mt-2">{loading ? '…' : `${completeness}%`}</p>
            <div className="mt-3 h-2 rounded-full bg-slate-100 overflow-hidden">
              <div className="h-full bg-gradient-to-r from-cyan-400 to-blue-500" style={{ width: `${completeness}%` }} />
            </div>
          </div>
          <div className="rounded-2xl border border-slate-200 bg-white p-4 mt-3">
            <p className="text-sm font-semibold">Feedback Loop</p>
            <p className="text-xs text-slate-500 mt-1">User fit feedback improves size confidence over time.</p>
            <p className="mt-2 text-lg font-bold">{profile?.feedback_summary?.total || 0} fit feedback events</p>
            <div className="mt-2 space-y-1 text-xs text-slate-600">
              {Object.entries(profile?.feedback_summary?.distribution || {}).map(([k, v]) => (
                <div key={k} className="flex items-center justify-between"><span className="capitalize">{k}</span><span>{v}</span></div>
              ))}
              {!Object.keys(profile?.feedback_summary?.distribution || {}).length && <p>No fit feedback recorded yet.</p>}
            </div>
          </div>
          <div className="rounded-2xl border border-cyan-100 bg-cyan-50 p-4 mt-3 text-sm text-cyan-900">
            <Sparkles className="w-4 h-4 inline mr-1" /> Your avatar profile and try-on preview use this fit profile as the baseline.
          </div>
        </section>
      </div>
    </div>
  )
}

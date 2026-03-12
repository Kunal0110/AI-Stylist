'use client'

import { Loader2, Sparkles } from 'lucide-react'

type Props = {
  title?: string
  subtitle?: string
  compact?: boolean
  className?: string
}

export function FuturisticLoading({ title = 'Loading your style intelligence', subtitle = 'Preparing fit, catalog, and wardrobe signals...', compact = false, className = '' }: Props) {
  if (compact) {
    return (
      <div className={`rounded-3xl border border-cyan-100/80 bg-white/85 backdrop-blur-sm shadow-sm p-6 ${className}`}>
        <div className="flex items-center gap-4">
          <div className="relative h-12 w-12 shrink-0">
            <div className="absolute inset-0 rounded-full bg-gradient-to-br from-cyan-200 via-sky-100 to-white blur-md opacity-90" />
            <div className="absolute inset-0 rounded-full border border-cyan-200/70 bg-white/80 flex items-center justify-center">
              <Loader2 className="w-5 h-5 animate-spin text-cyan-700" />
            </div>
          </div>
          <div className="min-w-0">
            <p className="text-sm font-semibold text-slate-900">{title}</p>
            <p className="text-xs text-slate-500 mt-0.5">{subtitle}</p>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className={`min-h-[60vh] w-full flex items-center justify-center ${className}`}>
      <div className="relative overflow-hidden rounded-[2rem] border border-white/90 bg-white/80 backdrop-blur-xl shadow-[0_30px_90px_rgba(14,165,233,0.10)] px-8 py-9 md:px-12 md:py-12 max-w-xl w-full">
        <div className="pointer-events-none absolute inset-0">
          <div className="absolute -top-10 left-8 h-28 w-28 rounded-full bg-cyan-100/90 blur-3xl" />
          <div className="absolute top-6 right-10 h-24 w-24 rounded-full bg-blue-100/80 blur-3xl" />
          <div className="absolute bottom-4 left-1/2 h-20 w-20 -translate-x-1/2 rounded-full bg-slate-100 blur-2xl" />
        </div>

        <div className="relative">
          <div className="flex items-center justify-center mb-6">
            <div className="relative h-24 w-24">
              <div className="absolute inset-0 rounded-full border-4 border-cyan-100" />
              <div className="absolute inset-[6px] rounded-full border-4 border-transparent border-t-cyan-500 border-r-sky-400 animate-spin" />
              <div className="absolute inset-[18px] rounded-full border-4 border-transparent border-b-slate-300 border-l-cyan-300 animate-[spin_2.6s_linear_infinite_reverse]" />
              <div className="absolute inset-0 flex items-center justify-center">
                <Sparkles className="w-7 h-7 text-cyan-700" />
              </div>
            </div>
          </div>

          <div className="text-center">
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-slate-500">FitFinder Intelligence</p>
            <h2 className="mt-3 text-2xl md:text-3xl font-bold text-slate-900">{title}</h2>
            <p className="mt-2 text-sm md:text-base text-slate-600">{subtitle}</p>
          </div>

          <div className="mt-7 space-y-3">
            <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
              <div className="h-full w-2/3 rounded-full bg-gradient-to-r from-cyan-400 via-sky-400 to-cyan-200 animate-pulse" />
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div className="h-16 rounded-2xl bg-gradient-to-br from-cyan-50 to-white border border-cyan-100 animate-pulse" />
              <div className="h-16 rounded-2xl bg-gradient-to-br from-sky-50 to-white border border-sky-100 animate-pulse [animation-delay:150ms]" />
              <div className="h-16 rounded-2xl bg-gradient-to-br from-slate-50 to-white border border-slate-100 animate-pulse [animation-delay:300ms]" />
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export function FuturisticCardGridSkeleton({ cards = 8, className = '' }: { cards?: number; className?: string }) {
  return (
    <div className={`grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4 ${className}`}>
      {Array.from({ length: cards }).map((_, i) => (
        <div key={i} className="rounded-3xl overflow-hidden border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm">
          <div className="aspect-[4/5] bg-gradient-to-br from-slate-100 via-white to-cyan-50 animate-pulse" />
          <div className="p-4 space-y-3">
            <div className="h-3 rounded-full bg-slate-100 animate-pulse w-1/3" />
            <div className="h-4 rounded-full bg-slate-100 animate-pulse" />
            <div className="h-4 rounded-full bg-slate-100 animate-pulse w-4/5" />
            <div className="flex gap-2">
              <div className="h-6 w-20 rounded-full bg-cyan-50 border border-cyan-100 animate-pulse" />
              <div className="h-6 w-16 rounded-full bg-slate-50 border border-slate-100 animate-pulse" />
            </div>
          </div>
        </div>
      ))}
    </div>
  )
}

export function FuturisticPageShellSkeleton({ className = '' }: { className?: string }) {
  return (
    <div className={`p-6 md:p-8 max-w-[1320px] mx-auto min-h-screen ${className}`}>
      <div className="grid xl:grid-cols-[1.2fr_0.8fr] gap-5 mb-6">
        <div className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-6 space-y-4">
          <div className="h-3 w-28 rounded-full bg-slate-100 animate-pulse" />
          <div className="h-10 w-72 rounded-full bg-slate-100 animate-pulse" />
          <div className="h-4 w-full max-w-2xl rounded-full bg-slate-100 animate-pulse" />
          <div className="grid sm:grid-cols-3 gap-3 pt-2">
            {Array.from({ length: 3 }).map((_, i) => (
              <div key={i} className="h-24 rounded-2xl border border-slate-100 bg-gradient-to-br from-white to-slate-50 animate-pulse" />
            ))}
          </div>
        </div>
        <div className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-6 space-y-3">
          <div className="h-4 w-28 rounded-full bg-slate-100 animate-pulse" />
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-20 rounded-2xl border border-slate-100 bg-gradient-to-br from-white to-cyan-50/50 animate-pulse" />
          ))}
        </div>
      </div>
      <FuturisticCardGridSkeleton cards={8} />
    </div>
  )
}

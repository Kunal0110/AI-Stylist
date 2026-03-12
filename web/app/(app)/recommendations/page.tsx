'use client'

import { useEffect, useMemo, useState } from 'react'
import { apiRequest } from '@/lib/supabase'
import { Info, Loader2, RefreshCw, Sparkles } from 'lucide-react'
import ProductDetailDrawer, { ProductDrawerItem } from '@/components/ProductDetailDrawer'
import DynamicInsights from '@/components/DynamicInsights'
import { FuturisticLoading } from '@/components/FuturisticLoading'
import TooltipBadge from '@/components/TooltipBadge'

type Reason = { type: string; evidence: string }

type RecItem = {
  product_id: string
  source_id?: string
  name: string
  brand: string
  category?: string
  gender?: string
  price?: number
  image_url?: string
  primary_image_url?: string
  buy_url?: string
  source_type?: string
  match_score?: number
  fit_note?: string
  stylist_explanation?: string
  why_this_works_line?: string
  reasons?: Reason[]
  confidence_summary?: { fit_confidence_label?: string | null; return_flexibility_label?: string | null }
  review_summary?: { review_count: number; average_rating?: number | null; summary_lines?: string[] }
  review_confidence_summary?: { label?: string; tone?: 'high' | 'medium' | 'low'; detail?: string }
  availability_summary?: { in_stock?: boolean | null; last_checked_label?: string | null; is_stale?: boolean }
  price_change_summary?: { changed?: boolean; direction?: 'up' | 'down' | 'same' }
  confidence_dimensions?: {
    fit?: { score?: number; label?: string }
    style_match?: { score?: number; label?: string }
    catalog?: { score?: number; label?: string }
    review?: { score?: number; label?: string }
    overall?: { score?: number; label?: string }
  }
  size_guidance?: {
    source_label?: string
    primary?: { recommended_size?: string; confidence_label?: string; source_label?: string }
    brand_chart?: { recommended_size?: string; confidence_label?: string }
    profile_estimate?: { recommended_size?: string; confidence_label?: string }
  }
  size_recommendation_by_brand_chart?: { recommended_size?: string; confidence_label?: string; sizing_confidence_source?: string }
  sizing_confidence_source_label?: string
}

type FeedModule = {
  key: string
  title: string
  description?: string
  items: RecItem[]
  metadata?: any
}

type WardrobePreview = {
  id: string
  category?: string
  image_url?: string
  status?: string
  created_at?: string
}

const REASON_ICONS: Record<string, string> = {
  color_harmony: '🎨',
  pattern_balance: '🧩',
  fit_balance: '📏',
  occasion_alignment: '🗓️',
  fabric_compatibility: '🧵',
  return_policy: '🔄',
  size_confidence: '📐',
  visual_similarity: '👀',
}

function toneClass(tone?: 'high' | 'medium' | 'low') {
  if (tone === 'high') return 'border-emerald-200 bg-emerald-50 text-emerald-700'
  if (tone === 'medium') return 'border-amber-200 bg-amber-50 text-amber-700'
  if (tone === 'low') return 'border-rose-200 bg-rose-50 text-rose-700'
  return 'border-slate-200 bg-slate-50 text-slate-700'
}

export default function RecommendationsPage() {
  const [modules, setModules] = useState<FeedModule[]>([])
  const [recentWardrobe, setRecentWardrobe] = useState<WardrobePreview[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [selectedProduct, setSelectedProduct] = useState<ProductDrawerItem | null>(null)
  const [expandedReason, setExpandedReason] = useState<string | null>(null)

  const loadFeed = async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const res = await apiRequest('/api/experience/for-you?limit=8')
      setModules(res.modules || [])
      setRecentWardrobe(res.recent_wardrobe || [])
    } catch {
      setModules([])
      setRecentWardrobe([])
      setLoadError('Could not load your For You feed. Please refresh after restarting the backend.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadFeed()
  }, [])

  const totalItems = useMemo(() => modules.reduce((acc, m) => acc + (m.items?.length || 0), 0), [modules])

  const openDrawer = (item: RecItem) => {
    setSelectedProduct({
      product_id: item.product_id,
      name: item.name,
      brand: item.brand,
      category: item.category,
      gender: item.gender,
      price: item.price,
      image_url: item.image_url,
      primary_image_url: item.primary_image_url || item.image_url,
      buy_url: item.buy_url,
      source_type: item.source_type,
      fit_note: item.fit_note,
      stylist_explanation: item.stylist_explanation,
      confidence_summary: item.confidence_summary,
      review_summary: item.review_summary,
      review_confidence_summary: item.review_confidence_summary,
      availability_summary: item.availability_summary,
      price_change_summary: item.price_change_summary,
      reasons: item.reasons,
      size_recommendation_by_brand_chart: item.size_recommendation_by_brand_chart,
      sizing_confidence_source_label: item.sizing_confidence_source_label,
    })
  }

  return (
    <div className="p-8 max-w-7xl mx-auto text-gray-900 bg-white min-h-screen">
      <div className="mb-8 flex items-start justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">For You</h1>
          <p className="text-gray-600 mt-1 text-sm">Wardrobe intelligence feed: reuse ideas, gap fillers, price drops, restocks, and safer picks.</p>
          {!!totalItems && <p className="text-xs text-gray-500 mt-2">{modules.length} modules · {totalItems} products surfaced</p>}
        </div>
        <button onClick={loadFeed} disabled={loading} className="inline-flex items-center gap-2 rounded-xl border border-gray-200 px-3 py-2 text-sm font-medium hover:bg-gray-50 disabled:opacity-50">
          {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />} Refresh feed
        </button>
      </div>

      <DynamicInsights items={modules.flatMap(m => m.items || [])} className="mb-5" />

      {!!recentWardrobe.length && (
        <section className="rounded-3xl border border-gray-200 bg-white p-5 mb-6">
          <div className="mb-3">
            <h2 className="text-lg font-semibold">Your wardrobe (recent)</h2>
            <p className="text-sm text-gray-600 mt-1">We use your analyzed items to generate reuse ideas and gap-filler recommendations.</p>
          </div>
          <div className="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-6 xl:grid-cols-8 gap-3">
            {recentWardrobe.map((w, idx) => (
              <div key={`${w.id}-${idx}`} className="rounded-xl border border-gray-200 bg-white p-2">
                <div className="aspect-[3/4] rounded-lg bg-gray-100 overflow-hidden">
                  {w.image_url ? (
                    <img src={w.image_url} alt={w.category || 'wardrobe item'} className="w-full h-full object-cover" />
                  ) : (
                    <div className="w-full h-full flex items-center justify-center text-gray-400 text-xl">👕</div>
                  )}
                </div>
                <p className="text-[11px] text-gray-500 mt-1 capitalize">{w.status || 'saved'}</p>
                <p className="text-xs font-medium text-gray-800 capitalize truncate">{w.category || 'item'}</p>
              </div>
            ))}
          </div>
        </section>
      )}

      {loading && (
        <FuturisticLoading
          compact
          title="Building your personalized feed"
          subtitle="Combining wardrobe reuse, gap fillers, price drops, and safer picks..."
          className="mb-6"
        />
      )}

      {!loading && loadError && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 mb-6">
          {loadError}
        </div>
      )}

      {!loading && !modules.length && (
        <div className="rounded-2xl border border-gray-200 bg-white p-8 text-sm text-gray-600">
          No For You modules yet. Upload and analyze at least one wardrobe item, then come back here.
        </div>
      )}

      <div className="space-y-8">
        {modules.map((module, moduleIdx) => (
          <section key={`${module.key}-${moduleIdx}`} className="rounded-3xl border border-gray-200 bg-white p-5">
            <div className="mb-4">
              <h2 className="text-xl font-semibold">{module.title}</h2>
              {module.description && <p className="text-sm text-gray-600 mt-1">{module.description}</p>}
              {module.key === 'wardrobe_gap_recommendations' && module.metadata?.gap_cards?.length ? (
                <div className="flex flex-wrap gap-2 mt-2">
                  {module.metadata.gap_cards.slice(0, 3).map((g: any, idx: number) => (
                    <span key={`${g.title}-${idx}`} className="px-2 py-1 rounded-lg text-xs border border-cyan-200 bg-cyan-50 text-cyan-700">
                      {g.title}
                    </span>
                  ))}
                </div>
              ) : null}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
              {module.items.map((item, idx) => {
                const reasonKey = `${module.key}-${item.source_id || item.product_id || 'rec'}-${idx}`
                const primarySize = item.size_guidance?.primary?.recommended_size || item.size_recommendation_by_brand_chart?.recommended_size
                const primarySizeSource = item.size_guidance?.primary?.source_label || item.sizing_confidence_source_label
                return (
                  <article key={reasonKey} className="rounded-2xl overflow-hidden border border-gray-200 bg-white shadow-sm">
                    <div className="relative aspect-[4/5] bg-gray-100">
                      <button type="button" onClick={() => openDrawer(item)} className="w-full h-full text-left">
                        {item.image_url || item.primary_image_url ? (
                          <img src={item.image_url || item.primary_image_url} alt={item.name} className="w-full h-full object-cover" />
                        ) : (
                          <div className="w-full h-full flex items-center justify-center text-gray-400 text-2xl">🧥</div>
                        )}
                      </button>

                    </div>

                    <div className="p-3 space-y-2">
                      <p className="text-gray-500 text-xs uppercase tracking-wider truncate">{item.brand}</p>
                      <p className="text-gray-900 text-sm font-semibold leading-tight line-clamp-2">{item.name}</p>
                      <div className="flex flex-wrap gap-1">
                        {item.category && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-gray-200 bg-gray-50 capitalize">{item.category}</span>}
                        {item.gender && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-gray-200 bg-gray-50 capitalize">{item.gender}</span>}
                        {item.confidence_summary?.return_flexibility_label && (
                          <TooltipBadge tooltip={(item.confidence_summary as any).return_flexibility_reasons?.map((r: any) => `${r.label}: ${r.detail}`).join('\n') || ''}>
                            <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-amber-200 bg-amber-50 text-amber-700">{item.confidence_summary.return_flexibility_label}</span>
                          </TooltipBadge>
                        )}
                        {item.availability_summary?.in_stock === true && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-emerald-200 bg-emerald-50 text-emerald-700">In stock</span>}
                        {item.availability_summary?.is_stale && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-amber-200 bg-amber-50 text-amber-700">Stock may be stale</span>}
                        {item.price_change_summary?.changed && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-gray-200 bg-gray-50 text-gray-700">{item.price_change_summary.direction === 'down' ? 'Price drop' : 'Price change'}</span>}
                      </div>

                      <div className="flex flex-wrap gap-1">
                        {item.confidence_dimensions?.fit?.label && (
                          <TooltipBadge tooltip={(item.confidence_dimensions.fit as any).detail || ''}>
                            <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-emerald-200 bg-emerald-50 text-emerald-700">Fit: {item.confidence_dimensions.fit.label}</span>
                          </TooltipBadge>
                        )}
                        {item.confidence_dimensions?.style_match?.label && (
                          <TooltipBadge tooltip={(item.confidence_dimensions.style_match as any).detail || ''}>
                            <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-indigo-200 bg-indigo-50 text-indigo-700">Style: {item.confidence_dimensions.style_match.label}</span>
                          </TooltipBadge>
                        )}
                        {item.confidence_dimensions?.catalog?.label && (
                          <TooltipBadge tooltip={(item.confidence_dimensions.catalog as any).detail || ''}>
                            <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-cyan-200 bg-cyan-50 text-cyan-700">Catalog: {item.confidence_dimensions.catalog.label}</span>
                          </TooltipBadge>
                        )}
                        {item.review_confidence_summary?.label && (
                          <TooltipBadge tooltip={item.review_confidence_summary.detail || ''}>
                            <span className={`px-1.5 py-0.5 rounded-md text-[10px] border ${toneClass(item.review_confidence_summary.tone)}`}>{item.review_confidence_summary.label}</span>
                          </TooltipBadge>
                        )}
                      </div>

                      {item.price != null && <p className="text-gray-900 font-bold">${item.price.toFixed(2)}</p>}

                      {primarySize && (
                        <div className="rounded-xl border border-cyan-100 bg-cyan-50 p-2.5">
                          <p className="text-xs font-semibold text-cyan-900">Best size: {primarySize}</p>
                          <p className="text-[11px] text-cyan-700 mt-0.5">Source: {primarySizeSource || 'Size guidance'}</p>
                        </div>
                      )}

                      {item.why_this_works_line && <p className="text-xs text-indigo-700 line-clamp-2"><span className="font-semibold">Why this works:</span> {item.why_this_works_line}</p>}
                      {item.review_summary?.summary_lines?.[0] && <p className="text-[11px] text-gray-600 line-clamp-2">Shoppers say: {item.review_summary.summary_lines[0]}</p>}
                      {item.stylist_explanation && <p className="text-xs text-gray-600 line-clamp-2"><Sparkles className="w-3 h-3 inline mr-1" />{item.stylist_explanation}</p>}

                      <div className="flex items-center justify-between gap-2 pt-1">
                        <button type="button" onClick={() => openDrawer(item)} className="text-xs font-semibold text-indigo-700 hover:text-indigo-800">View full details</button>
                        <button type="button" onClick={() => setExpandedReason(expandedReason === reasonKey ? null : reasonKey)} className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700">
                          <Info className="w-3 h-3" /> Why this?
                        </button>
                      </div>

                      {expandedReason === reasonKey && !!item.reasons?.length && (
                        <div className="mt-2 space-y-1.5 border-t border-gray-200 pt-2">
                          {item.reasons.slice(0, 5).map((r, i) => (
                            <div key={`${reasonKey}-r-${i}`} className="flex items-start gap-2">
                              <span className="text-sm">{REASON_ICONS[r.type] || '✨'}</span>
                              <p className="text-gray-600 text-xs leading-snug">{r.evidence}</p>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </article>
                )
              })}
            </div>
          </section>
        ))}
      </div>

      <ProductDetailDrawer item={selectedProduct} onClose={() => setSelectedProduct(null)} />
    </div>
  )
}

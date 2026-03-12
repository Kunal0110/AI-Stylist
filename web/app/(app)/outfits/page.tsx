'use client'

import { useEffect, useMemo, useState } from 'react'
import { apiRequest } from '@/lib/supabase'
import { CircleHelp, ExternalLink, Loader2, Shirt, Wand2 } from 'lucide-react'
import ProductDetailDrawer, { ProductDrawerItem } from '@/components/ProductDetailDrawer'
import DynamicInsights from '@/components/DynamicInsights'
import TooltipBadge from '@/components/TooltipBadge'
import { FuturisticCardGridSkeleton, FuturisticLoading } from '@/components/FuturisticLoading'
interface WardrobeItem { id: string; category?: string; image_url?: string; mask_url?: string; status?: string }
interface OutfitItem {
  product_id: string
  source_id: string
  name: string
  brand: string
  category?: string
  price?: number
  image_url?: string
  buy_url?: string
  gender?: string
  source_type?: string
  match_score?: number
  visual_similarity_score?: number
  ranking_score?: number
  fit_note?: string
  stylist_explanation?: string
  size_recommendation?: {
    recommended_size?: string
    confidence?: number
    confidence_label?: string
    confidence_reasons?: { label: string; detail: string }[]
    fit_preference?: string
    fit_text?: string
    sizing_confidence_source?: string
  }
  profile_size_recommendation?: {
    recommended_size?: string
    confidence?: number
    confidence_label?: string
    confidence_reasons?: { label: string; detail: string }[]
    fit_preference?: string
    fit_text?: string
    sizing_confidence_source?: string
  }
  size_recommendation_by_brand_chart?: {
    recommended_size?: string
    confidence?: number
    confidence_label?: string
    sizing_confidence_source?: string
  }
  sizing_confidence_source_label?: string
  confidence_summary?: {
    fit_confidence_label?: string | null
    return_flexibility_label?: string | null
  }
  review_summary?: {
    review_count: number
    average_rating?: number | null
    summary_lines?: string[]
  }
  review_confidence_summary?: {
    label?: string
    tone?: 'high' | 'medium' | 'low'
    detail?: string
  }
  availability_summary?: {
    in_stock?: boolean | null
    last_checked_label?: string | null
    is_stale?: boolean
  }
  price_change_summary?: {
    changed?: boolean
    direction?: 'up' | 'down' | 'same'
  }
  confidence_dimensions?: {
    fit?: { score?: number; label?: string }
    style_match?: { score?: number; label?: string }
    catalog?: { score?: number; label?: string }
    review?: { score?: number; label?: string }
    overall?: { score?: number; label?: string }
  }
  compatibility?: {
    style_match_score?: number
    why_this_works?: string
    color_reason?: string
    pattern_reason?: string
    fit_reason?: string
    occasion_reason?: string
    fabric_reason?: string
    source_strategy_alignment_reason?: string
    candidate_descriptor?: string
  }
  reasoning_quality?: {
    is_grounded?: boolean
    has_required_reason_fields?: boolean
    contains_placeholder_language?: boolean
    fallback_used?: boolean
    repair_pass_used?: boolean
    score?: number
  }
  size_guidance?: {
    source_label?: string
    primary?: {
      recommended_size?: string
      confidence?: number
      confidence_label?: string
      source_label?: string
    }
    brand_chart?: { recommended_size?: string; confidence_label?: string; sizing_confidence_source?: string }
    profile_estimate?: { recommended_size?: string; confidence_label?: string; sizing_confidence_source?: string }
    has_conflict?: boolean
  }
  why_this_works_line?: string
  reasons?: Array<{ type: string; evidence: string }>
}

interface OutfitGroup {
  key: string
  title: string
  description?: string
  items: OutfitItem[]
}

export default function OutfitsPage() {
  const [wardrobe, setWardrobe] = useState<WardrobeItem[]>([])
  const [baseItemId, setBaseItemId] = useState('')
  const [targetCategory, setTargetCategory] = useState<string | null>(null)
  const [occasion, setOccasion] = useState('')
  const [maxPrice, setMaxPrice] = useState('')
  const [recommendationGoalPrompt, setRecommendationGoalPrompt] = useState('')
  const [uploadTypeHint, setUploadTypeHint] = useState('')
  const [loading, setLoading] = useState(false)
  const [results, setResults] = useState<OutfitItem[]>([])
  const [groups, setGroups] = useState<OutfitGroup[]>([])
  const [selectedProduct, setSelectedProduct] = useState<ProductDrawerItem | null>(null)
  const [appliedIntent, setAppliedIntent] = useState<any | null>(null)

  useEffect(() => {
    ; (async () => {
      try {
        const res = await apiRequest('/api/wardrobe/items')
        const items = (res.items || []).filter((i: WardrobeItem) => ['analyzed', 'completed'].includes(i.status || ''))
        setWardrobe(items)
        if (items[0]?.id) setBaseItemId(items[0].id)
        if (items[0]?.category) {
          setUploadTypeHint(items[0].category)
        }
      } catch {
        setWardrobe([])
      }
    })()
  }, [])

  const baseItem = useMemo(() => wardrobe.find(w => w.id === baseItemId) || null, [wardrobe, baseItemId])

  const buildOutfit = async () => {
    if (!baseItemId) return
    setLoading(true)
    try {
      const res = await apiRequest('/api/experience/outfit-builder', {
        method: 'POST',
        body: JSON.stringify({
          base_item_id: baseItemId,
          target_category: targetCategory || null,
          occasion: occasion || null,
          max_price: maxPrice ? Number(maxPrice) : null,
          recommendation_goal_prompt: recommendationGoalPrompt || null,
          upload_type_hint: uploadTypeHint || baseItem?.category || null,
          use_live_web: true,
          limit: 12,
        }),
      })
      setResults(res.items || [])
      setGroups(res.groups || [])
      setAppliedIntent(res.applied_intent || null)
    } catch {
      setResults([])
      setGroups([])
      setAppliedIntent(null)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (baseItemId) buildOutfit()
  }, [baseItemId])

  useEffect(() => {
    if (baseItem?.category) {
      setUploadTypeHint(baseItem.category)
    }
  }, [baseItem?.id, baseItem?.category])

  const submitFitFeedback = async (item: OutfitItem, actualFit: 'too_tight' | 'perfect' | 'too_loose') => {
    try {
      await apiRequest('/api/experience/fit-feedback', {
        method: 'POST',
        body: JSON.stringify({
          product_id: item.product_id,
          recommended_size: item.size_recommendation?.recommended_size || 'M',
          actual_fit: actualFit,
          product_measurements_snapshot: {},
        }),
      })
    } catch { }
  }

  return (
    <div className="p-6 md:p-8 max-w-7xl mx-auto min-h-screen">
      <div className="mb-6">
        <p className="text-xs uppercase tracking-[0.18em] text-slate-500 font-semibold">Closet Reuse</p>
        <h1 className="text-3xl font-bold mt-2">Outfit Builder</h1>
        <p className="text-slate-600 mt-2 text-sm">Pick a wardrobe item, choose the missing piece, and get deterministic matches with size recommendations and stylist reasoning.</p>
      </div>

      <section className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5 mb-5">
        <div className="grid lg:grid-cols-[1.1fr_1fr] gap-4">
          <div>
            <p className="text-sm font-semibold mb-2">Base Wardrobe Item</p>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {wardrobe.map((item, idx) => (
                <button key={`${item.id}-base-${idx}`} onClick={() => setBaseItemId(item.id)} className={`rounded-2xl border p-2 text-left ${baseItemId === item.id ? 'border-cyan-300 bg-cyan-50/60' : 'border-slate-200 bg-white'}`}>
                  <div className="aspect-[3/4] rounded-xl bg-slate-100 overflow-hidden">
                    {item.mask_url || item.image_url ? <img src={item.mask_url || item.image_url} alt={item.category || 'wardrobe'} className="w-full h-full object-cover" /> : <div className="w-full h-full flex items-center justify-center"><Shirt className="w-6 h-6 text-slate-400" /></div>}
                  </div>
                  <p className="text-xs text-slate-500 mt-2 capitalize">{item.status}</p>
                  <p className="text-sm font-medium capitalize truncate">{item.category || 'item'}</p>
                </button>
              ))}
              {!wardrobe.length && <p className="text-sm text-slate-500 col-span-full">No analyzed wardrobe items yet. Upload an item from the dashboard first.</p>}
            </div>
          </div>

          <div className="space-y-3">
            <div className="rounded-2xl border border-slate-200 bg-white p-4">
              <p className="text-sm font-semibold mb-2">What do you want to match this with?</p>
              <p className="text-xs text-slate-500">
                Describe what you want in natural language. Example: <span className="font-medium">men&apos;s straight-fit chinos for office, under $90</span>.
              </p>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 grid sm:grid-cols-2 gap-3">
              <label className="block text-sm">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Occasion</span>
                <input value={occasion} onChange={(e) => setOccasion(e.target.value)} placeholder="casual, office, date night" className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2" />
              </label>
              <label className="block text-sm">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Max Price ($)</span>
                <input value={maxPrice} onChange={(e) => setMaxPrice(e.target.value)} type="number" placeholder="120" className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2" />
              </label>
              <label className="block text-sm sm:col-span-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">What do you want from these recommendations?</span>
                <input
                  value={recommendationGoalPrompt}
                  onChange={(e) => setRecommendationGoalPrompt(e.target.value)}
                  placeholder="Match this t-shirt with men's bottoms for office-casual, breathable, under $90"
                  className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2"
                />
              </label>
              <label className="block text-sm sm:col-span-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">Base item type hint (helps categorization)</span>
                <input
                  value={uploadTypeHint}
                  onChange={(e) => setUploadTypeHint(e.target.value)}
                  placeholder={baseItem?.category || 'pants'}
                  className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2"
                />
              </label>
              <button onClick={buildOutfit} disabled={!baseItemId || loading} className="sm:col-span-2 rounded-xl bg-slate-900 text-white py-3 font-semibold inline-flex items-center justify-center gap-2 hover:bg-slate-800 disabled:opacity-50">
                {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Wand2 className="w-4 h-4" />} Build Outfit Recommendations
              </button>
            </div>
            {appliedIntent && (
              <div className="rounded-2xl border border-cyan-100 bg-cyan-50 p-4 text-sm text-cyan-900">
                <p className="font-semibold">Applied intent</p>
                <p className="text-xs mt-1">
                  Target: <span className="capitalize">{appliedIntent.target_category || targetCategory}</span>
                  {appliedIntent.occasion ? ` · Occasion: ${appliedIntent.occasion}` : ''}
                  {appliedIntent.color ? ` · Color: ${appliedIntent.color}` : ''}
                  {appliedIntent.max_price ? ` · Budget: $${appliedIntent.max_price}` : ''}
                </p>
                {appliedIntent.needs_clarification && (
                  <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-900">
                    <p className="text-xs font-semibold uppercase tracking-wider">Clarification needed</p>
                    <p className="text-sm mt-1">{appliedIntent.clarification_question || 'Please clarify what type of item you want to match.'}</p>
                    {!!appliedIntent.clarification_candidates?.length && (
                      <div className="flex flex-wrap gap-2 mt-2">
                        {appliedIntent.clarification_candidates.map((c: string, idx: number) => (
                          <button
                            key={`${c}-${idx}`}
                            type="button"
                            onClick={() => setRecommendationGoalPrompt(`Match this ${uploadTypeHint || 'item'} with ${c}`)}
                            className="px-2.5 py-1 rounded-full border border-amber-200 bg-white text-xs capitalize"
                          >
                            {c}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
            {baseItem && (
              <div className="rounded-2xl border border-cyan-100 bg-cyan-50 p-4 text-sm text-cyan-900">
                Building around your <span className="font-semibold capitalize">{baseItem.category || 'garment'}</span>. We will try to recommend missing pieces rather than full outfit replacement.
              </div>
            )}
          </div>
        </div>
      </section>

      {loading ? (
        <div className="space-y-4">
          <FuturisticLoading compact title="Generating outfit recommendations" subtitle="Scoring compatibility, size guidance, and wardrobe-aware matches..." />
          <FuturisticCardGridSkeleton cards={6} />
        </div>
      ) : (
        <section>
          {!!results.length && <DynamicInsights items={results} className="mb-4" compact />}
          {(groups.length ? groups : [{ key: 'all', title: 'Recommendations', items: results }]).map((group) => (
            <div key={group.key} className="mb-8">
              <div className="mb-3">
                <h2 className="text-lg font-semibold">{group.title}</h2>
                {group.description && <p className="text-sm text-slate-500 mt-1">{group.description}</p>}
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                {group.items.map((item, idx) => (
                  <article key={`${item.source_id || item.product_id || 'outfit'}-${idx}`} className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm overflow-hidden">
                    <div className="aspect-[4/5] bg-slate-100 overflow-hidden relative">
                      <button
                        type="button"
                        onClick={() => setSelectedProduct({
                          product_id: item.product_id,
                          name: item.name,
                          brand: item.brand,
                          category: item.category,
                          gender: item.gender,
                          price: item.price,
                          primary_image_url: item.image_url,
                          image_url: item.image_url,
                          buy_url: item.buy_url,
                          source_type: item.source_type,
                          fit_note: item.fit_note,
                          stylist_explanation: item.stylist_explanation,
                          reasons: item.reasons,
                          size_recommendation: item.size_recommendation,
                          profile_size_recommendation: item.profile_size_recommendation,
                          size_recommendation_by_brand_chart: item.size_recommendation_by_brand_chart,
                          sizing_confidence_source_label: item.sizing_confidence_source_label,
                          confidence_summary: item.confidence_summary,
                          review_summary: item.review_summary,
                          review_confidence_summary: item.review_confidence_summary,
                          availability_summary: item.availability_summary,
                          price_change_summary: item.price_change_summary,
                          compatibility: item.compatibility,
                          reasoning_quality: item.reasoning_quality,
                        })}
                        className="w-full h-full text-left"
                      >
                        {item.image_url ? <img src={item.image_url} alt={item.name} className="w-full h-full object-cover" /> : <div className="w-full h-full flex items-center justify-center"><Shirt className="w-7 h-7 text-slate-400" /></div>}
                      </button>

                    </div>
                    <div className="p-4 space-y-2">
                      <p className="text-xs uppercase tracking-wide text-slate-500">{item.brand}{item.gender ? ` · ${item.gender}` : ''}</p>
                      <p className="text-base font-semibold leading-tight line-clamp-2">{item.name}</p>
                      {item.price != null && <p className="text-lg font-bold">${item.price.toFixed(2)}</p>}
                      <div className="flex flex-wrap gap-1">
                        {item.category && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-slate-200 bg-slate-50 capitalize">{item.category}</span>}
                        {item.gender && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-slate-200 bg-slate-50 capitalize">{item.gender}</span>}
                        {item.confidence_summary?.fit_confidence_label && (
                          <TooltipBadge tooltip={(item.confidence_summary as any).fit_confidence_reasons?.map((r: any) => `${r.label}: ${r.detail}`).join('\n') || ''}>
                            <span className={`px-1.5 py-0.5 rounded-md text-[10px] border font-semibold ${item.confidence_summary.fit_confidence_label === 'High' ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                              : item.confidence_summary.fit_confidence_label === 'Medium' ? 'border-amber-200 bg-amber-50 text-amber-700'
                                : 'border-rose-200 bg-rose-50 text-rose-700'
                              }`}>Fit: {item.confidence_summary.fit_confidence_label}</span>
                          </TooltipBadge>
                        )}
                        {item.confidence_dimensions?.style_match?.label && (
                          <TooltipBadge tooltip={(item.confidence_dimensions.style_match as any).detail || ''}>
                            <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-indigo-200 bg-indigo-50 text-indigo-700">
                              Style: {item.confidence_dimensions.style_match.label}
                            </span>
                          </TooltipBadge>
                        )}
                        {item.confidence_dimensions?.catalog?.label && (
                          <TooltipBadge tooltip={(item.confidence_dimensions.catalog as any).detail || ''}>
                            <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-cyan-200 bg-cyan-50 text-cyan-700">
                              Catalog: {item.confidence_dimensions.catalog.label}
                            </span>
                          </TooltipBadge>
                        )}
                        {item.confidence_dimensions?.review?.label && (
                          <TooltipBadge tooltip={(item.confidence_dimensions.review as any).detail || ''}>
                            <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-fuchsia-200 bg-fuchsia-50 text-fuchsia-700">
                              Reviews: {item.confidence_dimensions.review.label}
                            </span>
                          </TooltipBadge>
                        )}
                        {item.confidence_summary?.return_flexibility_label && (
                          <TooltipBadge tooltip={(item.confidence_summary as any).return_flexibility_reasons?.map((r: any) => `${r.label}: ${r.detail}`).join('\n') || ''}>
                            <span className={`px-1.5 py-0.5 rounded-md text-[10px] border font-semibold ${item.confidence_summary.return_flexibility_label === 'Easy returns'
                              ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                              : item.confidence_summary.return_flexibility_label === 'Final sale risk'
                                ? 'border-rose-200 bg-rose-50 text-rose-700'
                                : 'border-amber-200 bg-amber-50 text-amber-700'
                              }`}>{item.confidence_summary.return_flexibility_label}</span>
                          </TooltipBadge>
                        )}
                        {item.availability_summary?.in_stock === true && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-emerald-200 bg-emerald-50 text-emerald-700">In stock</span>}
                        {item.availability_summary?.is_stale && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-amber-200 bg-amber-50 text-amber-700">Stock may be stale</span>}
                        {item.price_change_summary?.changed && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-slate-200 bg-slate-50 text-slate-700">{item.price_change_summary.direction === 'down' ? 'Price drop' : 'Price change'}</span>}
                        {item.review_confidence_summary?.label && (
                          <TooltipBadge tooltip={item.review_confidence_summary.detail || ''}>
                            <span className={`px-1.5 py-0.5 rounded-md text-[10px] border ${item.review_confidence_summary.tone === 'high' ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                              : item.review_confidence_summary.tone === 'medium' ? 'border-amber-200 bg-amber-50 text-amber-700'
                                : 'border-rose-200 bg-rose-50 text-rose-700'
                              }`}>{item.review_confidence_summary.label}</span>
                          </TooltipBadge>
                        )}
                      </div>
                      {item.size_guidance?.primary?.recommended_size ? (
                        <div className="rounded-xl border border-cyan-100 bg-cyan-50 p-3 text-sm text-cyan-900">
                          <p className="font-semibold">Best size for you: {item.size_guidance.primary.recommended_size}</p>
                          <p className="text-xs mt-0.5">
                            Source: {item.size_guidance.primary.source_label || item.size_guidance.source_label || 'Size guidance'}
                            {item.size_guidance.primary.confidence_label ? ` · ${item.size_guidance.primary.confidence_label}` : ''}
                          </p>
                          {item.size_guidance.has_conflict && (
                            <p className="text-[11px] mt-1 text-cyan-700">
                              We compared your fit profile with the brand sizing data and chose the stronger size signal.
                            </p>
                          )}
                        </div>
                      ) : item.size_recommendation ? (
                        <div className="rounded-xl border border-cyan-100 bg-cyan-50 p-3 text-sm text-cyan-900">
                          <p className="font-semibold">Best size for you: {item.size_recommendation.recommended_size}</p>
                          <p className="text-xs mt-0.5">Source: {item.size_recommendation.sizing_confidence_source || 'Estimated from your profile'}</p>
                        </div>
                      ) : null}
                      {item.review_summary?.summary_lines?.[0] && (
                        <p className="text-xs text-slate-600 line-clamp-2">Shoppers say: {item.review_summary.summary_lines[0]}</p>
                      )}
                      {item.why_this_works_line && (
                        <p className="text-xs text-indigo-700 line-clamp-2">
                          <span className="font-semibold">Why this works:</span> {item.why_this_works_line}
                        </p>
                      )}
                      {item.stylist_explanation && <p className="text-sm text-slate-600 line-clamp-3">{item.stylist_explanation}</p>}
                      <button
                        type="button"
                        onClick={() => setSelectedProduct({
                          product_id: item.product_id,
                          name: item.name,
                          brand: item.brand,
                          category: item.category,
                          gender: item.gender,
                          price: item.price,
                          primary_image_url: item.image_url,
                          image_url: item.image_url,
                          buy_url: item.buy_url,
                          source_type: item.source_type,
                          fit_note: item.fit_note,
                          stylist_explanation: item.stylist_explanation,
                          reasons: item.reasons,
                          size_recommendation: item.size_recommendation,
                          profile_size_recommendation: item.profile_size_recommendation,
                          size_recommendation_by_brand_chart: item.size_recommendation_by_brand_chart,
                          sizing_confidence_source_label: item.sizing_confidence_source_label,
                          confidence_summary: item.confidence_summary,
                          review_summary: item.review_summary,
                          review_confidence_summary: item.review_confidence_summary,
                          availability_summary: item.availability_summary,
                          price_change_summary: item.price_change_summary,
                          compatibility: item.compatibility,
                          reasoning_quality: item.reasoning_quality,
                        })}
                        className="text-sm font-semibold text-cyan-700 hover:text-cyan-800"
                      >
                        View full details
                      </button>
                      <div className="flex flex-wrap gap-2 pt-1">
                        <button onClick={() => submitFitFeedback(item, 'too_tight')} className="px-2.5 py-1 rounded-lg border border-slate-200 text-xs">Too tight</button>
                        <button onClick={() => submitFitFeedback(item, 'perfect')} className="px-2.5 py-1 rounded-lg border border-emerald-200 bg-emerald-50 text-xs text-emerald-700">Perfect</button>
                        <button onClick={() => submitFitFeedback(item, 'too_loose')} className="px-2.5 py-1 rounded-lg border border-slate-200 text-xs">Too loose</button>
                      </div>
                      {(item.buy_url) && (
                        <a href={item.buy_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex items-center gap-2 text-sm font-semibold text-cyan-700 hover:text-cyan-800">
                          Open product <ExternalLink className="w-4 h-4" />
                        </a>
                      )}
                    </div>
                  </article>
                ))}
              </div>
            </div>
          ))}
          {!results.length && !loading && <p className="text-sm text-slate-500">No outfit recommendations yet. Choose a base item and build.</p>}
        </section>
      )}
      <ProductDetailDrawer item={selectedProduct} onClose={() => setSelectedProduct(null)} />
    </div>
  )
}

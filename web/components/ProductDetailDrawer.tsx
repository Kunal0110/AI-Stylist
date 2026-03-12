'use client'

import { Fragment, type ReactNode, useEffect, useMemo, useState } from 'react'
import { apiRequest } from '@/lib/supabase'
import {
  Bookmark,
  CircleHelp,
  ExternalLink,
  GitCompare,
  Loader2,
  Palette,
  Ruler,
  Search,
  Shirt,
  ShieldCheck,
  Sparkles,
  Store,
  Tag,
  TriangleAlert,
  UserRound,
  Wand2,
  X,
  ZoomIn,
} from 'lucide-react'

export interface DrawerReason { type: string; evidence: string }

type ConfidenceWhy = { label: string; detail: string }

type AlternativeProduct = {
  product_id: string
  name: string
  brand: string
  category?: string
  gender?: string
  price?: number
  currency?: string
  primary_image_url?: string
  source_url?: string
  source_type?: string
}

export interface ProductDrawerItem {
  product_id: string
  source_id?: string
  name: string
  brand: string
  category?: string
  gender?: string
  price?: number
  currency?: string
  primary_image_url?: string
  image_url?: string
  source_url?: string
  buy_url?: string
  source_type?: string
  fit_note?: string
  stylist_explanation?: string
  reasons?: DrawerReason[]
  score_breakdown?: {
    rerank_score?: number
    style_match_score?: number
    [key: string]: any
  }
  compatibility?: Record<string, any>
  style_tags?: string[]
  fabric_tags?: string[]
  occasion_tags?: string[]
  color_theory_tags?: string[]
  description?: string
  images?: string[]
  sizes?: string[]
  size_recommendation?: {
    recommended_size?: string
    confidence?: number
    confidence_label?: string
    confidence_reasons?: ConfidenceWhy[]
    fit_preference?: string
    fit_text?: string
    sizing_confidence_source?: string
    size_source_label?: string
  }
  profile_size_recommendation?: {
    recommended_size?: string
    confidence?: number
    confidence_label?: string
    confidence_reasons?: ConfidenceWhy[]
    fit_preference?: string
    fit_text?: string
    sizing_confidence_source?: string
    size_source_label?: string
  }
  size_recommendation_by_brand_chart?: {
    recommended_size?: string
    confidence?: number
    confidence_label?: string
    confidence_reasons?: ConfidenceWhy[]
    sizing_confidence_source?: string
    source_type?: string
    chart_metadata?: {
      brand?: string
      region?: string
      gender?: string
      chart_confidence?: number
      verified_at?: string
    }
  }
  sizing_confidence_source_label?: string
  confidence_summary?: {
    fit_confidence_score?: number | null
    fit_confidence_label?: string | null
    fit_confidence_reasons?: ConfidenceWhy[]
    return_flexibility_label?: string | null
    return_flexibility_reasons?: ConfidenceWhy[]
    badges?: string[]
  }
  review_summary?: {
    review_count: number
    average_rating?: number | null
    fit_signals?: Record<string, number>
    summary_lines?: string[]
  }
  review_confidence_summary?: {
    label?: string
    tone?: 'high' | 'medium' | 'low'
    detail?: string
  }
  availability_summary?: {
    in_stock?: boolean | null
    status?: string | null
    last_checked_at?: string | null
    last_checked_label?: string | null
    is_stale?: boolean
    freshness_label?: string | null
    stale_threshold_hours?: number
  }
  price_change_summary?: {
    changed?: boolean
    direction?: 'up' | 'down' | 'same'
    delta_amount?: number
    delta_percent?: number | null
    current_price?: number
    previous_price?: number
    last_changed_at?: string | null
  }
  price_history_series?: Array<{ price: number; currency?: string; observed_at?: string }>
  provenance_summary?: {
    source_type?: string
    source_count?: number
    source_domains?: string[]
    source_brands?: string[]
    buy_url_domain?: string
    seller_label?: string
    has_affiliate_feed_match?: boolean
    affiliate_networks?: string[]
  }
  pros_watchouts?: {
    pros?: string[]
    watchouts?: string[]
  }
  variant_size_matrix?: Array<{
    size: string
    in_stock?: boolean | null
    price?: number | null
    currency?: string | null
    colors?: string[]
    measurements?: Record<string, any> | null
    measurement_source?: string | null
    measurement_confidence?: number | null
  }>
  same_brand_alternatives?: AlternativeProduct[]
  similar_color_alternatives?: AlternativeProduct[]
  reasoning_quality?: {
    is_grounded?: boolean
    has_required_reason_fields?: boolean
    contains_placeholder_language?: boolean
    fallback_used?: boolean
    repair_pass_used?: boolean
    score?: number
  }
  why_this_works_summary?: string
}

interface Props {
  item: ProductDrawerItem | null
  onClose: () => void
}

type CompareTrayItem = {
  product_id: string
  name: string
  brand: string
  category?: string
  gender?: string
  price?: number
  currency?: string
  image_url?: string
  fit_confidence_label?: string | null
  returns_label?: string | null
  review_count?: number
  average_rating?: number | null
  best_size?: string
}

const COMPARE_KEY = 'fitfinder-compare-tray'
const BOOKMARK_KEY = 'fitfinder-bookmarks'

function DrawerSection({ icon, title, children, action }: { icon: ReactNode; title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white">
      <div className="flex items-center justify-between gap-2 px-3.5 py-2.5 border-b border-slate-100">
        <div className="flex items-center gap-2 min-w-0">
          <span className="text-slate-500 shrink-0">{icon}</span>
          <h3 className="text-xs uppercase tracking-[0.14em] font-semibold text-slate-500 truncate">{title}</h3>
        </div>
        {action}
      </div>
      <div className="p-3.5">{children}</div>
    </section>
  )
}

function Chip({ label, tone = 'slate', title }: { label: string; tone?: 'slate' | 'emerald' | 'amber' | 'rose' | 'cyan' | 'indigo'; title?: string }) {
  const toneMap: Record<string, string> = {
    slate: 'border-slate-200 bg-slate-50 text-slate-700',
    emerald: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    amber: 'border-amber-200 bg-amber-50 text-amber-700',
    rose: 'border-rose-200 bg-rose-50 text-rose-700',
    cyan: 'border-cyan-200 bg-cyan-50 text-cyan-700',
    indigo: 'border-indigo-200 bg-indigo-50 text-indigo-700',
  }
  return (
    <span title={title} className={`px-2 py-0.5 rounded-lg border text-[11px] font-semibold ${toneMap[tone] || toneMap.slate}`}>
      {label}
    </span>
  )
}

function SkeletonBlock({ className }: { className?: string }) {
  return <div className={`animate-pulse rounded-lg bg-slate-100 ${className || 'h-4'}`} />
}

function Sparkline({ points }: { points: Array<{ price: number }> }) {
  if (!points || points.length < 2) return null
  const prices = points.map((p) => Number(p.price)).filter((n) => Number.isFinite(n))
  if (prices.length < 2) return null
  const min = Math.min(...prices)
  const max = Math.max(...prices)
  const width = 280
  const height = 56
  const pad = 6
  const xStep = (width - pad * 2) / Math.max(1, prices.length - 1)
  const yFor = (v: number) => {
    if (max === min) return height / 2
    const norm = (v - min) / (max - min)
    return height - pad - norm * (height - pad * 2)
  }
  const d = prices.map((p, i) => `${i === 0 ? 'M' : 'L'} ${pad + i * xStep} ${yFor(p)}`).join(' ')
  const last = prices[prices.length - 1]
  const prev = prices[prices.length - 2]
  const up = last > prev
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 p-2">
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full h-14">
        <path d={d} fill="none" stroke={up ? '#f59e0b' : '#10b981'} strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <p className="text-[11px] text-slate-600 mt-1">
        Recent price trend {up ? 'moved up' : 'moved down / stayed flat'} based on tracked snapshots.
      </p>
    </div>
  )
}

function formatMoney(value?: number | null, currency = 'USD') {
  if (value == null || Number.isNaN(Number(value))) return null
  try {
    return new Intl.NumberFormat('en-US', { style: 'currency', currency }).format(Number(value))
  } catch {
    return `$${Number(value).toFixed(2)}`
  }
}

export default function ProductDetailDrawer({ item, onClose }: Props) {
  const [resolved, setResolved] = useState<ProductDrawerItem | null>(item)
  const [loading, setLoading] = useState(false)
  const [buyLoading, setBuyLoading] = useState(false)
  const [confidenceApi, setConfidenceApi] = useState<any | null>(null)
  const [activeImage, setActiveImage] = useState<string | null>(null)
  const [zoomed, setZoomed] = useState(false)
  const [compareTray, setCompareTray] = useState<CompareTrayItem[]>([])
  const [bookmarks, setBookmarks] = useState<string[]>([])
  const [showHowAiWorks, setShowHowAiWorks] = useState(false)

  const loadSavedListsFromApi = async () => {
    try {
      const res = await apiRequest('/api/experience/saved-products')
      const compare = Array.isArray(res?.compare) ? res.compare : []
      const bookmarkIds = Array.isArray(res?.bookmark_ids) ? res.bookmark_ids.map(String) : []
      const compareRows: CompareTrayItem[] = compare.slice(0, 3).map((c: any) => ({
        product_id: String(c.product_id),
        name: c.name,
        brand: c.brand,
        category: c.category,
        gender: c.gender,
        price: c.price,
        currency: c.currency,
        image_url: c.primary_image_url,
      }))
      setCompareTray(compareRows)
      setBookmarks(bookmarkIds)
      try {
        window.localStorage.setItem(COMPARE_KEY, JSON.stringify(compareRows))
        window.localStorage.setItem(BOOKMARK_KEY, JSON.stringify(bookmarkIds))
      } catch { }
      return true
    } catch {
      return false
    }
  }

  useEffect(() => {
    try {
      const savedCompare = JSON.parse(window.localStorage.getItem(COMPARE_KEY) || '[]')
      if (Array.isArray(savedCompare)) setCompareTray(savedCompare.slice(0, 3))
      const savedBookmarks = JSON.parse(window.localStorage.getItem(BOOKMARK_KEY) || '[]')
      if (Array.isArray(savedBookmarks)) setBookmarks(savedBookmarks.map(String))
    } catch {
      setCompareTray([])
      setBookmarks([])
    }
    loadSavedListsFromApi().catch(() => null)
  }, [])

  useEffect(() => {
    setResolved(item)
    setConfidenceApi(null)
    setZoomed(false)
    const first = item?.primary_image_url || item?.image_url || item?.images?.[0] || null
    setActiveImage(first)
    if (!item) return

    if (item.product_id) {
      apiRequest('/api/experience/product-view', {
        method: 'POST',
        body: JSON.stringify({ product_id: item.product_id }),
      }).catch(() => null)
    }

    if (!item.product_id || item.source_type === 'live_web') return
    let cancelled = false
    setLoading(true)
    apiRequest(`/api/products/${item.product_id}`)
      .then((detail) => {
        if (cancelled) return
        setResolved((prev) => {
          const merged = {
            ...(prev || item),
            ...detail,
            primary_image_url: detail.primary_image_url || prev?.primary_image_url || item.primary_image_url || item.image_url,
            image_url: detail.primary_image_url || prev?.image_url || item.image_url,
            reasons: prev?.reasons || item.reasons,
            stylist_explanation: prev?.stylist_explanation || item.stylist_explanation,
            fit_note: prev?.fit_note || item.fit_note,
            compatibility: prev?.compatibility || item.compatibility,
            reasoning_quality: prev?.reasoning_quality || item.reasoning_quality,
            size_recommendation: prev?.size_recommendation || item.size_recommendation,
            profile_size_recommendation: prev?.profile_size_recommendation || item.profile_size_recommendation,
            size_recommendation_by_brand_chart:
              detail.size_recommendation_by_brand_chart
              || prev?.size_recommendation_by_brand_chart
              || item.size_recommendation_by_brand_chart,
            sizing_confidence_source_label:
              detail.sizing_confidence_source_label
              || prev?.sizing_confidence_source_label
              || item.sizing_confidence_source_label,
          }
          setActiveImage(merged.primary_image_url || merged.image_url || merged.images?.[0] || null)
          return merged
        })
      })
      .catch(() => null)
      .finally(() => !cancelled && setLoading(false))

    apiRequest(`/api/confidence/${item.product_id}`)
      .then((data) => {
        if (!cancelled) setConfidenceApi(data)
      })
      .catch(() => null)

    return () => {
      cancelled = true
    }
  }, [item?.product_id, item?.source_type])

  const display = resolved || item
  const allImages = useMemo(() => {
    const urls = [display?.primary_image_url, display?.image_url, ...(display?.images || [])].filter(Boolean) as string[]
    return Array.from(new Set(urls))
  }, [display?.primary_image_url, display?.image_url, display?.images])
  const mainImage = activeImage || allImages[0] || null
  const priceText = formatMoney(display?.price, display?.currency || 'USD')
  const isBookmarked = !!display?.product_id && bookmarks.includes(display.product_id)

  const profileSize = display?.profile_size_recommendation || (!display?.size_recommendation_by_brand_chart ? display?.size_recommendation : undefined)
  const chartSize = display?.size_recommendation_by_brand_chart
  const primarySize = useMemo(() => {
    const chartConf = Number(chartSize?.confidence || 0)
    const profileConf = Number(profileSize?.confidence || 0)
    if (chartSize?.recommended_size && (!profileSize?.recommended_size || chartConf >= profileConf)) {
      return {
        ...chartSize,
        source_label: chartSize.sizing_confidence_source || display?.sizing_confidence_source_label || 'Brand size chart',
      }
    }
    if (profileSize?.recommended_size) {
      return {
        ...profileSize,
        source_label: profileSize.sizing_confidence_source || profileSize.size_source_label || 'Estimated from your profile',
      }
    }
    return null
  }, [chartSize, profileSize, display?.sizing_confidence_source_label])
  const sizeConfidencePct = Math.round(((primarySize?.confidence || 0) * 100))
  const sizeConfidenceTooltip = (((primarySize?.confidence_reasons || []) as ConfidenceWhy[]).map((x) => `${x.label}: ${x.detail}`)).join('\n')
  const sizeMismatch = !!(chartSize?.recommended_size && profileSize?.recommended_size && chartSize.recommended_size !== profileSize.recommended_size)

  const fitTrustPct = Math.round((((display?.confidence_summary?.fit_confidence_score ?? confidenceApi?.measurement_reliability) || 0) * 100))
  const fitTrustLabel = display?.confidence_summary?.fit_confidence_label || (fitTrustPct ? (fitTrustPct >= 85 ? 'High' : fitTrustPct >= 60 ? 'Medium' : 'Low') : null)
  const fitTrustTooltip = [
    ...((display?.confidence_summary?.fit_confidence_reasons || []).map((x) => `${x.label}: ${x.detail}`)),
    ...(confidenceApi?.measurement_source ? [`Source: ${confidenceApi.measurement_source}`] : []),
  ].join('\n')
  const returnTooltip = (display?.confidence_summary?.return_flexibility_reasons || []).map((x) => `${x.label}: ${x.detail}`).join('\n')

  const groupedReasons = useMemo(() => {
    const grounded = display?.reasoning_quality?.is_grounded ?? display?.compatibility?.reasoning_quality?.is_grounded
    const reasons = display?.reasons || []
    const hasSpecificCompatibilityReasons = reasons.some((r) => ['color_harmony', 'pattern_balance', 'fit_balance', 'occasion_alignment', 'fabric_compatibility', 'source_strategy_alignment'].includes(r.type))
    if (grounded === false && !hasSpecificCompatibilityReasons) {
      return [
        { title: 'Other signals', items: (display?.reasons || []).filter((r) => ['return_policy', 'size_confidence', 'geometry_fit', 'brand_fit_prior', 'live_web_match'].includes(r.type)) },
        { title: 'Reviews', items: (display?.review_summary?.summary_lines || []).map((line) => ({ type: 'review_summary', evidence: line })) },
      ].filter((g) => g.items.length > 0)
    }
    const makeGroup = (title: string, types: string[]) => ({ title, items: reasons.filter((r) => types.includes(r.type)) })
    const groups: Array<{ title: string; items: Array<{ type: string; evidence: string }> }> = [
      makeGroup('Color', ['color_match', 'color_harmony']),
      makeGroup('Fit', ['size_confidence', 'geometry_fit', 'fit_balance', 'brand_fit_prior']),
      makeGroup('Occasion & Style', ['occasion_alignment', 'style_alignment', 'category_match', 'pattern_balance', 'fabric_compatibility', 'source_strategy_alignment']),
      { title: 'Reviews', items: (display?.review_summary?.summary_lines || []).map((line) => ({ type: 'review_summary', evidence: line })) },
    ].filter((g) => g.items.length > 0)
    const used = new Set(groups.flatMap((g) => g.items.map((r) => `${r.type}:${r.evidence}`)))
    const other = reasons.filter((r) => !used.has(`${r.type}:${r.evidence}`))
    if (other.length) groups.push({ title: 'Other signals', items: other })
    return groups
  }, [display?.reasons, display?.review_summary])

  const summaryRows = useMemo(() => {
    const rows: Array<{ label: string; value?: string | null }> = [
      { label: 'Brand', value: display?.brand || null },
      { label: 'Category', value: display?.category || null },
      { label: 'Audience', value: display?.gender || null },
      { label: 'Source', value: display?.source_type === 'live_web' ? 'Live shopping result' : 'Catalog item' },
      { label: 'Best size for you', value: primarySize?.recommended_size || null },
      { label: 'Sizing source', value: (primarySize as any)?.source_label || null },
      { label: 'Product fit-data confidence', value: fitTrustLabel ? `${fitTrustLabel}${fitTrustPct ? ` (${fitTrustPct}%)` : ''}` : null },
      { label: 'Returns', value: display?.confidence_summary?.return_flexibility_label || null },
      { label: 'Seller', value: display?.provenance_summary?.seller_label || null },
      { label: 'Availability', value: display?.availability_summary?.in_stock == null ? null : (display.availability_summary.in_stock ? 'In stock' : 'Out of stock') },
      { label: 'Stock freshness', value: display?.availability_summary?.freshness_label || null },
      { label: 'Last checked', value: display?.availability_summary?.last_checked_label || null },
    ]
    return rows.filter((r) => r.value)
  }, [display, fitTrustLabel, fitTrustPct])

  const productTags = useMemo(() => ({
    style: (display?.style_tags || []).filter(Boolean),
    fabric: (display?.fabric_tags || []).filter(Boolean),
    occasion: (display?.occasion_tags || []).filter(Boolean),
    colorTheory: (display?.color_theory_tags || []).filter(Boolean),
  }), [display?.style_tags, display?.fabric_tags, display?.occasion_tags, display?.color_theory_tags])

  const priceTrendLabel = useMemo(() => {
    const pc = display?.price_change_summary
    if (!pc?.changed) return null
    const amt = typeof pc.delta_amount === 'number' ? ` ${formatMoney(Math.abs(pc.delta_amount), display?.currency || 'USD')}` : ''
    const pct = typeof pc.delta_percent === 'number' ? ` (${Math.abs(pc.delta_percent)}%)` : ''
    return `${pc.direction === 'down' ? 'Price dropped' : 'Price changed'}${amt}${pct}`
  }, [display?.price_change_summary, display?.currency])

  const sparklinePoints = useMemo(() => {
    const series = (display?.price_history_series || []).filter((x) => x && typeof x.price === 'number')
    if (series.length >= 2) return series
    const pc = display?.price_change_summary
    if (pc && pc.current_price != null && pc.previous_price != null) {
      return [
        { price: Number(pc.previous_price), observed_at: pc.last_changed_at || '' },
        { price: Number(pc.current_price), observed_at: new Date().toISOString() },
      ]
    }
    return []
  }, [display?.price_history_series, display?.price_change_summary])

  const persistCompareTray = async (next: CompareTrayItem[]) => {
    setCompareTray(next.slice(0, 3))
    try { window.localStorage.setItem(COMPARE_KEY, JSON.stringify(next.slice(0, 3))) } catch { }
    try {
      await apiRequest('/api/experience/saved-products/compare', {
        method: 'PUT',
        body: JSON.stringify({ product_ids: next.slice(0, 3).map((x) => x.product_id) }),
      })
    } catch { }
  }
  const persistBookmarks = (next: string[]) => {
    setBookmarks(next)
    try { window.localStorage.setItem(BOOKMARK_KEY, JSON.stringify(next)) } catch { }
  }

  const toggleBookmark = async () => {
    if (!display?.product_id) return
    const nextLocal = bookmarks.includes(display.product_id)
      ? bookmarks.filter((id) => id !== display.product_id)
      : Array.from(new Set([...bookmarks, display.product_id]))
    persistBookmarks(nextLocal)

    // Telemetry ping
    if (!bookmarks.includes(display.product_id) && display.source_id) {
      apiRequest('/api/telemetry/interaction', {
        method: 'POST',
        body: JSON.stringify({
          source_garment_id: display.source_id,
          recommended_candidate_id: display.product_id,
          action_type: 'SAVED',
          context_data: {
            category: display.category,
            confidence_score: display.score_breakdown?.rerank_score
          }
        })
      }).catch(() => null)
    }

    try {
      await apiRequest('/api/experience/saved-products/toggle', {
        method: 'POST',
        body: JSON.stringify({ product_id: display.product_id, list_type: 'bookmark' }),
      })
      await loadSavedListsFromApi()
    } catch {
      // local fallback already applied
    }
  }

  const toggleCompare = async () => {
    if (!display?.product_id) return
    const existing = compareTray.find((x) => x.product_id === display.product_id)
    if (existing) {
      await persistCompareTray(compareTray.filter((x) => x.product_id !== display.product_id))
      return
    }
    const nextItem: CompareTrayItem = {
      product_id: display.product_id,
      name: display.name,
      brand: display.brand,
      category: display.category,
      gender: display.gender,
      price: display.price,
      currency: display.currency,
      image_url: display.primary_image_url || display.image_url,
      fit_confidence_label: display.confidence_summary?.fit_confidence_label || null,
      returns_label: display.confidence_summary?.return_flexibility_label || null,
      review_count: display.review_summary?.review_count,
      average_rating: display.review_summary?.average_rating ?? null,
      best_size: display.size_recommendation_by_brand_chart?.recommended_size || display.size_recommendation?.recommended_size,
    }
    await persistCompareTray([...compareTray, nextItem].slice(-3))
  }

  const openInlineProduct = async (next: AlternativeProduct | CompareTrayItem) => {
    if (!next?.product_id) return
    const base: ProductDrawerItem = {
      product_id: next.product_id,
      name: next.name,
      brand: next.brand,
      category: next.category,
      gender: next.gender,
      price: next.price,
      currency: next.currency,
      primary_image_url: (next as any).primary_image_url || (next as any).image_url,
      image_url: (next as any).primary_image_url || (next as any).image_url,
      source_url: (next as any).source_url,
      source_type: (next as any).source_type || 'catalog',
    }
    setResolved(base)
    setConfidenceApi(null)
    setZoomed(false)
    setActiveImage(base.primary_image_url || base.image_url || null)
    try {
      await apiRequest('/api/experience/product-view', {
        method: 'POST',
        body: JSON.stringify({ product_id: next.product_id }),
      })
    } catch { }
    setLoading(true)
    try {
      const [detail, conf] = await Promise.all([
        apiRequest(`/api/products/${next.product_id}`),
        apiRequest(`/api/confidence/${next.product_id}`).catch(() => null),
      ])
      setResolved((prev) => ({
        ...(prev || base),
        ...detail,
        primary_image_url: detail.primary_image_url || prev?.primary_image_url || base.primary_image_url,
        image_url: detail.primary_image_url || prev?.image_url || base.image_url,
        size_recommendation_by_brand_chart:
          detail.size_recommendation_by_brand_chart
          || prev?.size_recommendation_by_brand_chart
          || base.size_recommendation_by_brand_chart,
        profile_size_recommendation:
          detail.profile_size_recommendation
          || prev?.profile_size_recommendation
          || base.profile_size_recommendation,
        sizing_confidence_source_label:
          detail.sizing_confidence_source_label
          || prev?.sizing_confidence_source_label
          || base.sizing_confidence_source_label,
      }))
      setConfidenceApi(conf)
      setActiveImage(detail.primary_image_url || detail.image_url || (detail.images || [])[0] || base.primary_image_url || null)
    } catch {
      // keep the lightweight card details
    } finally {
      setLoading(false)
    }
  }

  const handleBuy = async () => {
    if (!display) return
    setBuyLoading(true)

    // Telemetry ping
    if (display.source_id && display.product_id) {
      apiRequest('/api/telemetry/interaction', {
        method: 'POST',
        body: JSON.stringify({
          source_garment_id: display.source_id,
          recommended_candidate_id: display.product_id,
          action_type: 'PURCHASED',
          context_data: {
            category: display.category,
            score: display.score_breakdown?.rerank_score
          }
        })
      }).catch(() => null)
    }

    try {
      if (display.product_id && display.source_type !== 'live_web') {
        const res = await apiRequest(`/api/products/${display.product_id}/track-click`, { method: 'POST' })
        window.open(res.buy_url, '_blank', 'noopener,noreferrer')
      } else {
        const url = display.buy_url || display.source_url
        if (url) window.open(url, '_blank', 'noopener,noreferrer')
      }
    } catch {
      const fallback = display.buy_url || display.source_url
      if (fallback) window.open(fallback, '_blank', 'noopener,noreferrer')
    } finally {
      setBuyLoading(false)
    }
  }

  if (!display) return null

  return (
    <div className="fixed inset-0 z-50 flex">
      <div className="flex-1 bg-slate-900/35 backdrop-blur-sm" onClick={onClose} />
      <div className="w-full max-w-2xl bg-white border-l border-gray-200 flex flex-col h-full shadow-2xl">
        <div className="flex items-center justify-between p-5 border-b border-gray-200 sticky top-0 bg-white z-10">
          <div className="min-w-0">
            <p className="text-gray-500 text-xs uppercase tracking-wider truncate">{display.brand}</p>
            <h2 className="text-gray-900 font-bold text-lg leading-tight line-clamp-2">{display.name}</h2>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={toggleBookmark}
              className={`w-8 h-8 rounded-full border flex items-center justify-center ${isBookmarked ? 'border-amber-300 bg-amber-50 text-amber-700' : 'border-gray-200 bg-gray-50 text-gray-600 hover:bg-gray-100'}`}
              title={isBookmarked ? 'Remove bookmark' : 'Save bookmark'}
            >
              <Bookmark className={`w-4 h-4 ${isBookmarked ? 'fill-current' : ''}`} />
            </button>
            <button
              type="button"
              onClick={toggleCompare}
              className={`w-8 h-8 rounded-full border flex items-center justify-center ${compareTray.some((x) => x.product_id === display.product_id) ? 'border-cyan-300 bg-cyan-50 text-cyan-700' : 'border-gray-200 bg-gray-50 text-gray-600 hover:bg-gray-100'}`}
              title="Add to compare tray"
            >
              <GitCompare className="w-4 h-4" />
            </button>
            <button onClick={onClose} className="w-8 h-8 flex items-center justify-center rounded-full bg-gray-100 hover:bg-gray-200 transition-colors text-gray-600" title="Close">
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto">
          <div className="aspect-square bg-gray-50 overflow-hidden relative group">
            {mainImage ? (
              <img
                src={mainImage}
                alt={display.name}
                className={`w-full h-full object-cover transition-transform duration-300 ${zoomed ? 'scale-150 cursor-zoom-out' : 'cursor-zoom-in group-hover:scale-[1.02]'}`}
                onClick={() => setZoomed((z) => !z)}
              />
            ) : (
              <div className="w-full h-full flex items-center justify-center text-gray-300"><Shirt className="w-8 h-8" /></div>
            )}
            <button
              type="button"
              onClick={() => setZoomed((z) => !z)}
              className="absolute right-3 top-3 w-8 h-8 rounded-full border border-white/80 bg-white/90 text-slate-700 flex items-center justify-center shadow-sm"
              title={zoomed ? 'Zoom out' : 'Zoom in'}
            >
              <ZoomIn className="w-4 h-4" />
            </button>
            {loading && (
              <div className="absolute inset-0 bg-white/70 flex items-center justify-center">
                <Loader2 className="w-6 h-6 animate-spin text-indigo-600" />
              </div>
            )}
          </div>

          {allImages.length > 1 && (
            <div className="flex gap-2 px-5 py-3 overflow-x-auto border-b border-gray-200">
              {allImages.slice(0, 10).map((url, idx) => (
                <button
                  type="button"
                  key={`${url}-${idx}`}
                  onClick={() => { setActiveImage(url); setZoomed(false) }}
                  className={`w-16 h-16 rounded-xl overflow-hidden flex-shrink-0 border ${url === mainImage ? 'border-cyan-300 ring-2 ring-cyan-100' : 'border-gray-200'}`}
                >
                  <img src={url} alt="" className="w-full h-full object-cover" />
                </button>
              ))}
            </div>
          )}

          <div className="p-5 space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                {priceText && <p className="text-2xl font-bold text-gray-900">{priceText}</p>}
                <div className="flex flex-wrap gap-2 mt-2">
                  {display.category && <Chip label={display.category} tone="slate" />}
                  {display.gender && <Chip label={display.gender} tone="slate" />}
                  {display.availability_summary?.in_stock === true && <Chip label="In stock" tone="emerald" />}
                  {display.availability_summary?.in_stock === false && <Chip label="Out of stock" tone="rose" />}
                  {display.availability_summary?.is_stale && <Chip label="Stock check may be stale" tone="amber" title={`Older than ${(display.availability_summary.stale_threshold_hours || 24)}h`} />}
                  {!!display.confidence_summary?.return_flexibility_label && (
                    <Chip
                      label={display.confidence_summary.return_flexibility_label}
                      tone={display.confidence_summary.return_flexibility_label === 'Easy returns' ? 'emerald' : display.confidence_summary.return_flexibility_label === 'Final sale risk' ? 'rose' : 'amber'}
                    />
                  )}
                  {!!display.review_confidence_summary?.label && (
                    <Chip
                      label={display.review_confidence_summary.label}
                      tone={display.review_confidence_summary.tone === 'high' ? 'emerald' : display.review_confidence_summary.tone === 'medium' ? 'amber' : 'rose'}
                      title={display.review_confidence_summary.detail || ''}
                    />
                  )}
                  {display.price_change_summary?.changed && (
                    <Chip label={display.price_change_summary.direction === 'down' ? 'Price drop' : 'Price change'} tone={display.price_change_summary.direction === 'down' ? 'emerald' : 'amber'} title={priceTrendLabel || undefined} />
                  )}
                </div>
              </div>
              {display.source_type && (
                <span className={`px-2 py-1 rounded-lg text-xs font-semibold border ${display.source_type === 'live_web' ? 'bg-indigo-50 border-indigo-200 text-indigo-700' : 'bg-gray-50 border-gray-200 text-gray-700'}`}>
                  {display.source_type === 'live_web' ? 'LIVE RESULT' : 'CATALOG'}
                </span>
              )}
            </div>

            {loading && !display.description && (
              <div className="space-y-3">
                <SkeletonBlock className="h-16" />
                <SkeletonBlock className="h-24" />
                <SkeletonBlock className="h-20" />
              </div>
            )}

            {primarySize && (
              <DrawerSection icon={<Ruler className="w-4 h-4" />} title="Size Guidance">
                <div className="space-y-3">
                  <div className="rounded-xl border border-cyan-100 bg-cyan-50 p-3 text-sm text-cyan-900">
                    <p className="font-semibold">Best size for you: {primarySize.recommended_size || 'N/A'}</p>
                    <p className="text-xs mt-1 flex items-center gap-1.5">
                      Confidence: {sizeConfidencePct}% {primarySize.confidence_label ? `(${primarySize.confidence_label})` : ''}
                      {sizeConfidenceTooltip && (
                        <span title={sizeConfidenceTooltip} className="inline-flex items-center cursor-help text-cyan-700">
                          <CircleHelp className="w-3.5 h-3.5" />
                        </span>
                      )}
                      {(primarySize as any).source_label ? ` · ${(primarySize as any).source_label}` : ''}
                    </p>
                    {sizeMismatch && (
                      <p className="text-[11px] mt-1 text-cyan-800">
                        We compared your profile with the brand sizing data and chose the stronger size signal for this item.
                      </p>
                    )}
                    {profileSize?.fit_text && <p className="text-xs mt-1 text-cyan-800">{profileSize.fit_text}</p>}
                  </div>
                </div>
              </DrawerSection>
            )}

            <div className="flex justify-center py-2">
              <button
                onClick={() => setShowHowAiWorks(true)}
                className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-600 hover:border-slate-300 hover:bg-slate-50 transition shadow-sm"
              >
                <CircleHelp className="w-4 h-4 text-slate-400" />
                How AI Works
              </button>
            </div>

            {(fitTrustLabel || display.confidence_summary?.return_flexibility_label || (confidenceApi?.badges?.length ?? 0) > 0) && (
              <DrawerSection icon={<ShieldCheck className="w-4 h-4" />} title="Fit & Returns Confidence">
                <div className="rounded-xl border border-emerald-100 bg-emerald-50 p-3 text-sm text-emerald-900 space-y-1.5">
                  {fitTrustLabel && (
                    <p className="text-xs flex items-center gap-1.5">
                      Product fit-data confidence: <span className="font-semibold">{fitTrustLabel}{fitTrustPct ? ` (${fitTrustPct}%)` : ''}</span>
                      {fitTrustTooltip && (
                        <span title={fitTrustTooltip} className="inline-flex items-center cursor-help text-emerald-700">
                          <CircleHelp className="w-3.5 h-3.5" />
                        </span>
                      )}
                    </p>
                  )}
                  {!!display.confidence_summary?.return_flexibility_label && (
                    <p className="text-xs flex items-center gap-1.5">
                      Returns: <span className="font-semibold">{display.confidence_summary.return_flexibility_label}</span>
                      {returnTooltip && (
                        <span title={returnTooltip} className="inline-flex items-center cursor-help text-emerald-700">
                          <CircleHelp className="w-3.5 h-3.5" />
                        </span>
                      )}
                    </p>
                  )}
                  {!!(display.confidence_summary?.badges?.length || confidenceApi?.badges?.length) && (
                    <div className="flex flex-wrap gap-2 pt-0.5">
                      {[...(display.confidence_summary?.badges || []), ...(confidenceApi?.badges || [])]
                        .filter((v: string, i: number, arr: string[]) => arr.indexOf(v) === i)
                        .map((badge: string, idx: number) => (
                          <span key={`${badge}-${idx}`} className="px-2 py-0.5 rounded-lg bg-white border border-emerald-200 text-[11px] font-semibold text-emerald-700">{badge}</span>
                        ))}
                    </div>
                  )}
                </div>
              </DrawerSection>
            )}

            {(display.availability_summary || display.price_change_summary?.changed || (display.price_history_series?.length || 0) > 1) && (
              <DrawerSection icon={<Tag className="w-4 h-4" />} title="Availability & Pricing">
                <div className="space-y-3">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {display.availability_summary && (
                      <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                        <p className="text-xs uppercase tracking-wider font-semibold text-slate-500">Availability</p>
                        <p className="text-sm font-semibold text-slate-800 mt-1">
                          {display.availability_summary.in_stock == null ? 'Stock status unavailable' : (display.availability_summary.in_stock ? 'In stock' : 'Out of stock')}
                        </p>
                        {display.availability_summary.last_checked_label && <p className="text-xs text-slate-600 mt-1">{display.availability_summary.last_checked_label}</p>}
                        {display.availability_summary.is_stale && (
                          <p className="text-xs text-amber-700 mt-1 inline-flex items-center gap-1">
                            <TriangleAlert className="w-3.5 h-3.5" /> Stock info may be stale (&gt;{display.availability_summary.stale_threshold_hours || 24}h)
                          </p>
                        )}
                      </div>
                    )}
                    {(display.price_change_summary?.changed || priceTrendLabel) && (
                      <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                        <p className="text-xs uppercase tracking-wider font-semibold text-slate-500">Price movement</p>
                        {priceTrendLabel && (
                          <p className={`text-sm font-semibold mt-1 ${display.price_change_summary?.direction === 'down' ? 'text-emerald-700' : 'text-amber-700'}`}>
                            {priceTrendLabel}
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                  {!!sparklinePoints.length && <Sparkline points={sparklinePoints as any} />}
                </div>
              </DrawerSection>
            )}

            {summaryRows.length > 0 && (
              <DrawerSection icon={<UserRound className="w-4 h-4" />} title="Product Snapshot">
                <div className="grid grid-cols-[minmax(0,140px)_1fr] gap-x-3 gap-y-2">
                  {summaryRows.map((row, idx) => (
                    <div key={`${row.label}-${idx}`} className="contents">
                      <p className="text-xs text-slate-500">{row.label}</p>
                      <p className="text-xs text-slate-800 font-medium capitalize">{row.value}</p>
                    </div>
                  ))}
                </div>
              </DrawerSection>
            )}

            {(productTags.fabric.length > 0 || productTags.style.length > 0 || productTags.occasion.length > 0 || productTags.colorTheory.length > 0) && (
              <DrawerSection icon={<Palette className="w-4 h-4" />} title="Style & Fabric">
                <div className="space-y-3">
                  {productTags.fabric.length > 0 && (
                    <div>
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1.5">Fabric</p>
                      <div className="flex flex-wrap gap-1.5">
                        {productTags.fabric.slice(0, 10).map((tag, idx) => <Chip key={`${tag}-${idx}`} label={tag} tone="emerald" />)}
                      </div>
                    </div>
                  )}
                  {productTags.style.length > 0 && (
                    <div>
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1.5">Style</p>
                      <div className="flex flex-wrap gap-1.5">
                        {productTags.style.slice(0, 10).map((tag, idx) => <Chip key={`${tag}-${idx}`} label={tag} tone="cyan" />)}
                      </div>
                    </div>
                  )}
                  {productTags.occasion.length > 0 && (
                    <div>
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1.5">Occasion</p>
                      <div className="flex flex-wrap gap-1.5">
                        {productTags.occasion.slice(0, 10).map((tag, idx) => <Chip key={`${tag}-${idx}`} label={tag} tone="amber" />)}
                      </div>
                    </div>
                  )}
                  {productTags.colorTheory.length > 0 && (
                    <div>
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1.5">Color cues</p>
                      <div className="flex flex-wrap gap-1.5">
                        {productTags.colorTheory.slice(0, 10).map((tag, idx) => <Chip key={`${tag}-${idx}`} label={tag} tone="indigo" />)}
                      </div>
                    </div>
                  )}
                </div>
              </DrawerSection>
            )}

            {!!display.pros_watchouts && (
              <DrawerSection icon={<Wand2 className="w-4 h-4" />} title="Pros / Watchouts">
                <div className="grid sm:grid-cols-2 gap-3">
                  <div className="rounded-xl border border-emerald-100 bg-emerald-50 p-3">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-emerald-700 mb-2">Pros</p>
                    {(display.pros_watchouts.pros || []).length ? (
                      <div className="space-y-1">
                        {(display.pros_watchouts.pros || []).slice(0, 4).map((x, idx) => <p key={`${x}-${idx}`} className="text-xs text-emerald-900">• {x}</p>)}
                      </div>
                    ) : <p className="text-xs text-emerald-800">No standout positives detected yet.</p>}
                  </div>
                  <div className="rounded-xl border border-amber-100 bg-amber-50 p-3">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-amber-700 mb-2">Watchouts</p>
                    {(display.pros_watchouts.watchouts || []).length ? (
                      <div className="space-y-1">
                        {(display.pros_watchouts.watchouts || []).slice(0, 4).map((x, idx) => <p key={`${x}-${idx}`} className="text-xs text-amber-900">• {x}</p>)}
                      </div>
                    ) : <p className="text-xs text-amber-800">No major watchouts surfaced from current data.</p>}
                  </div>
                </div>
              </DrawerSection>
            )}

            {display.fit_note && (
              <DrawerSection icon={<Wand2 className="w-4 h-4" />} title="Stylist Fit Note">
                <div className="rounded-xl border border-indigo-100 bg-indigo-50 p-3 text-sm text-indigo-900">
                  {display.fit_note}
                </div>
              </DrawerSection>
            )}

            {display.stylist_explanation && !groupedReasons.length && (
              <DrawerSection icon={<Sparkles className="w-4 h-4" />} title="Stylist Summary">
                <p className="text-sm text-gray-700 leading-relaxed">
                  <Sparkles className="w-4 h-4 inline mr-1 text-indigo-600" />
                  {display.stylist_explanation}
                </p>
              </DrawerSection>
            )}

            {groupedReasons.length > 0 && (
              <DrawerSection icon={<CircleHelp className="w-4 h-4" />} title="Why This Works">
                <div className="rounded-xl border border-gray-200 bg-gray-50 p-3">
                  <div className="space-y-3">
                    {!!(display.compatibility?.why_this_works || display.stylist_explanation || display.why_this_works_summary) && (
                      <div className="rounded-xl border border-indigo-100 bg-indigo-50 p-3">
                        <p className="text-[11px] font-semibold uppercase tracking-wide text-indigo-700 mb-1">Stylist read</p>
                        <p className="text-sm text-slate-700 leading-relaxed">
                          {display.compatibility?.why_this_works || display.stylist_explanation || display.why_this_works_summary}
                        </p>
                      </div>
                    )}
                    {groupedReasons.map((group, idx) => (
                      <div key={`${group.title}-${idx}`}>
                        <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1">{group.title}</p>
                        <div className="space-y-1">
                          {group.items.slice(0, 4).map((r, rIdx) => (
                            <p key={`${group.title}-${r.type}-${rIdx}`} className="text-xs text-gray-700 leading-snug">• {r.evidence}</p>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </DrawerSection>
            )}

            {display.review_summary && display.review_summary.review_count > 0 && (
              <DrawerSection
                icon={<UserRound className="w-4 h-4" />}
                title="Shopper Feedback"
                action={display.review_confidence_summary?.label ? (
                  <Chip
                    label={display.review_confidence_summary.label}
                    tone={display.review_confidence_summary.tone === 'high' ? 'emerald' : display.review_confidence_summary.tone === 'medium' ? 'amber' : 'rose'}
                    title={display.review_confidence_summary.detail || ''}
                  />
                ) : undefined}
              >
                <div className="rounded-xl border border-amber-100 bg-amber-50 p-3 text-sm text-amber-900 space-y-1.5">
                  <p className="font-semibold">
                    Shopper feedback summary
                    {display.review_summary.average_rating != null ? ` · ${display.review_summary.average_rating.toFixed(1)}/5` : ''}
                    {` · ${display.review_summary.review_count} review${display.review_summary.review_count === 1 ? '' : 's'}`}
                  </p>
                  {(display.review_summary.summary_lines || []).slice(0, 4).map((line, idx) => (
                    <p key={`${line}-${idx}`} className="text-xs leading-snug">• {line}</p>
                  ))}
                </div>
              </DrawerSection>
            )}

            {!!display.variant_size_matrix?.length && (
              <DrawerSection icon={<Ruler className="w-4 h-4" />} title="Size Matrix (Brand / Product Data)">
                <div className="rounded-xl border border-slate-200 overflow-hidden">
                  <div className="grid grid-cols-[72px_70px_1fr_86px] gap-px bg-slate-200 text-[11px] font-semibold text-slate-600">
                    <div className="bg-slate-50 p-2">Size</div>
                    <div className="bg-slate-50 p-2">Stock</div>
                    <div className="bg-slate-50 p-2">Measured points</div>
                    <div className="bg-slate-50 p-2">Source</div>
                  </div>
                  <div className="max-h-60 overflow-auto">
                    {display.variant_size_matrix.slice(0, 16).map((row, idx) => {
                      const keys = Object.keys(row.measurements || {}).slice(0, 4)
                      return (
                        <div key={`${row.size}-${idx}`} className="grid grid-cols-[72px_70px_1fr_86px] gap-px bg-slate-100 text-[11px]">
                          <div className="bg-white p-2 font-semibold text-slate-800">{row.size}</div>
                          <div className="bg-white p-2">{row.in_stock == null ? '—' : (row.in_stock ? 'In stock' : 'Out')}</div>
                          <div className="bg-white p-2">
                            {keys.length ? keys.map((k) => `${k}: ${(row.measurements as any)?.[k]}`).join(' · ') : '—'}
                          </div>
                          <div className="bg-white p-2">{row.measurement_source ? (String(row.measurement_source).includes('brand') ? 'Brand chart' : 'Estimated') : '—'}</div>
                        </div>
                      )
                    })}
                  </div>
                </div>
              </DrawerSection>
            )}

            {!!display.provenance_summary && (
              <DrawerSection icon={<Store className="w-4 h-4" />} title="Seller & Source">
                <div className="space-y-2 text-xs text-slate-700">
                  <p><span className="font-semibold text-slate-900">Seller:</span> {display.provenance_summary.seller_label || 'Unknown'}</p>
                  {display.provenance_summary.buy_url_domain && <p><span className="font-semibold text-slate-900">Destination:</span> {display.provenance_summary.buy_url_domain}</p>}
                  {!!display.provenance_summary.source_count && <p><span className="font-semibold text-slate-900">Catalog sources merged:</span> {display.provenance_summary.source_count}</p>}
                  {!!display.provenance_summary.source_domains?.length && <p><span className="font-semibold text-slate-900">Source domains:</span> {display.provenance_summary.source_domains.join(', ')}</p>}
                  {display.provenance_summary.has_affiliate_feed_match && (
                    <p><span className="font-semibold text-slate-900">Affiliate feed:</span> Available {display.provenance_summary.affiliate_networks?.length ? `(${display.provenance_summary.affiliate_networks.join(', ')})` : ''}</p>
                  )}
                </div>
              </DrawerSection>
            )}

            {((display.same_brand_alternatives?.length || 0) > 0 || (display.similar_color_alternatives?.length || 0) > 0) && (
              <DrawerSection icon={<Search className="w-4 h-4" />} title="More Options">
                <div className="space-y-4">
                  {(display.similar_color_alternatives?.length || 0) > 0 && (
                    <div>
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-2">Similar colors</p>
                      <div className="grid grid-cols-2 gap-2">
                        {(display.similar_color_alternatives || []).slice(0, 4).map((alt, idx) => (
                          <button type="button" onClick={() => openInlineProduct(alt)} key={`${alt.product_id}-${idx}`} className="rounded-xl border border-slate-200 p-2 bg-slate-50 text-left hover:border-cyan-300 transition">
                            <div className="aspect-square rounded-lg overflow-hidden bg-white">
                              {alt.primary_image_url ? <img src={alt.primary_image_url} alt={alt.name} className="w-full h-full object-cover" /> : null}
                            </div>
                            <p className="text-[11px] font-semibold text-slate-800 mt-1 line-clamp-2">{alt.name}</p>
                            <p className="text-[10px] text-slate-500 capitalize">{alt.brand}</p>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                  {(display.same_brand_alternatives?.length || 0) > 0 && (
                    <div>
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-2">Same brand alternatives</p>
                      <div className="grid grid-cols-2 gap-2">
                        {(display.same_brand_alternatives || []).slice(0, 4).map((alt, idx) => (
                          <button type="button" onClick={() => openInlineProduct(alt)} key={`${alt.product_id}-${idx}`} className="rounded-xl border border-slate-200 p-2 bg-slate-50 text-left hover:border-cyan-300 transition">
                            <div className="aspect-square rounded-lg overflow-hidden bg-white">
                              {alt.primary_image_url ? <img src={alt.primary_image_url} alt={alt.name} className="w-full h-full object-cover" /> : null}
                            </div>
                            <p className="text-[11px] font-semibold text-slate-800 mt-1 line-clamp-2">{alt.name}</p>
                            <p className="text-[10px] text-slate-500 capitalize">{alt.category || alt.brand}</p>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </DrawerSection>
            )}

            {display.description && (
              <DrawerSection icon={<Tag className="w-4 h-4" />} title="Product Details">
                <p className="text-sm text-gray-700 leading-relaxed">{display.description}</p>
              </DrawerSection>
            )}

            {!!display.sizes?.length && (
              <DrawerSection icon={<Shirt className="w-4 h-4" />} title="Available Sizes">
                <div className="flex flex-wrap gap-2">
                  {display.sizes.map((size, idx) => <span key={`${size}-${idx}`} className="px-3 py-1 border border-gray-200 rounded-lg text-sm text-gray-700 bg-gray-50">{size}</span>)}
                </div>
              </DrawerSection>
            )}

            {!!compareTray.length && (
              <DrawerSection icon={<GitCompare className="w-4 h-4" />} title="Compare Tray (up to 3)">
                <div className="space-y-2">
                  <div className="grid gap-2">
                    {compareTray.map((c) => (
                      <div key={c.product_id} className="rounded-xl border border-slate-200 bg-slate-50 p-2">
                        <div className="flex items-center gap-2">
                          <div className="w-12 h-12 rounded-lg overflow-hidden bg-white shrink-0">
                            {c.image_url ? <img src={c.image_url} alt={c.name} className="w-full h-full object-cover" /> : null}
                          </div>
                          <button type="button" onClick={() => openInlineProduct(c)} className="min-w-0 flex-1 text-left">
                            <p className="text-xs font-semibold text-slate-800 truncate">{c.name}</p>
                            <p className="text-[11px] text-slate-500 truncate">{c.brand}</p>
                            <div className="flex flex-wrap gap-1 mt-1">
                              {c.best_size && <Chip label={`Size ${c.best_size}`} tone="cyan" />}
                              {c.returns_label && <Chip label={c.returns_label} tone="amber" />}
                              {c.fit_confidence_label && <Chip label={`Fit ${c.fit_confidence_label}`} tone="emerald" />}
                            </div>
                          </button>
                          <button
                            type="button"
                            onClick={() => { void persistCompareTray(compareTray.filter((x) => x.product_id !== c.product_id)) }}
                            className="text-slate-400 hover:text-slate-700"
                            title="Remove from compare tray"
                          >
                            <X className="w-4 h-4" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                  {compareTray.length >= 2 && (
                    <div className="rounded-xl border border-slate-200 overflow-hidden">
                      <div className="grid" style={{ gridTemplateColumns: `120px repeat(${compareTray.length}, minmax(0,1fr))` }}>
                        <div className="bg-slate-50 p-2 text-[11px] font-semibold text-slate-600 border-b border-r border-slate-200">Compare</div>
                        {compareTray.map((c) => <div key={`hdr-${c.product_id}`} className="bg-slate-50 p-2 text-[11px] font-semibold text-slate-700 border-b border-r last:border-r-0 border-slate-200 line-clamp-2">{c.brand}</div>)}
                        {[
                          { label: 'Price', key: 'price' },
                          { label: 'Best size', key: 'best_size' },
                          { label: 'Returns', key: 'returns_label' },
                          { label: 'Fit confidence', key: 'fit_confidence_label' },
                          { label: 'Reviews', key: 'reviews' },
                        ].map((row) => (
                          <Fragment key={row.label}>
                            <div className="bg-white p-2 text-[11px] text-slate-600 border-b border-r border-slate-200">{row.label}</div>
                            {compareTray.map((c) => (
                              <div key={`${row.label}-${c.product_id}`} className="bg-white p-2 text-[11px] text-slate-800 border-b border-r last:border-r-0 border-slate-200">
                                {row.key === 'price' && (formatMoney(c.price, c.currency || 'USD') || '—')}
                                {row.key === 'best_size' && (c.best_size || '—')}
                                {row.key === 'returns_label' && (c.returns_label || '—')}
                                {row.key === 'fit_confidence_label' && (c.fit_confidence_label || '—')}
                                {row.key === 'reviews' && (c.review_count ? `${c.review_count}${c.average_rating != null ? ` · ${c.average_rating.toFixed(1)}/5` : ''}` : '—')}
                              </div>
                            ))}
                          </Fragment>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </DrawerSection>
            )}
          </div>
        </div>

        <div className="p-5 border-t border-gray-200 sticky bottom-0 bg-white">
          {(display.buy_url || display.source_url) ? (
            <button onClick={handleBuy} disabled={buyLoading} className="w-full bg-indigo-600 text-white font-bold py-3.5 rounded-xl hover:bg-indigo-700 transition-all flex items-center justify-center gap-2 disabled:opacity-50">
              {buyLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <>Open Product <ExternalLink className="w-4 h-4 opacity-70" /></>}
            </button>
          ) : (
            <p className="text-center text-gray-500 text-sm py-2">No direct product link available.</p>
          )}
        </div>
      </div>

      {showHowAiWorks && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 sm:p-6" onClick={() => setShowHowAiWorks(false)}>
          <div className="absolute inset-0 bg-slate-900/40 backdrop-blur-sm" />
          <div className="relative w-full max-w-lg rounded-3xl bg-white shadow-2xl p-6 md:p-8 max-h-[90vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between mb-5">
              <h3 className="text-xl font-bold flex items-center gap-2">
                <Sparkles className="w-5 h-5 text-indigo-500" />
                How AI Stylist Works
              </h3>
              <button onClick={() => setShowHowAiWorks(false)} className="w-8 h-8 flex items-center justify-center rounded-full bg-slate-100 hover:bg-slate-200 text-slate-600 transition">
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-6">
              <div>
                <h4 className="font-semibold text-slate-800 text-sm mb-2">Deterministic Sizing</h4>
                <p className="text-sm text-slate-600 leading-relaxed">
                  We calculate exact physical measurements mapping between your established wardrobe and the catalog item&apos;s published size charts to recommend the safest size.
                </p>
              </div>

              <div>
                <h4 className="font-semibold text-slate-800 text-sm mb-2">Fit & Style Confidence</h4>
                <p className="text-sm text-slate-600 leading-relaxed">
                  High confidence badges mean the item&apos;s attributes (cut, fabric, stretch, and occasion) strongly align with your profile preferences or the goal you set.
                </p>
              </div>

              <div>
                <h4 className="font-semibold text-slate-800 text-sm mb-2">Return Flexibility</h4>
                <p className="text-sm text-slate-600 leading-relaxed">
                  We automatically evaluate merchant policies. <span className="font-semibold text-emerald-700">Easy returns</span> lower your risk for new brands, while <span className="font-semibold text-rose-700">Final sale risk</span> means you should double check your sizing.
                </p>
              </div>

              <div className="rounded-xl border border-indigo-100 bg-indigo-50/50 p-4">
                <p className="text-sm text-indigo-800 italic">
                  &quot;The recommendations are purely deterministic. No generative hallucinations—just hard math on garment measurements, stylistic tags, and return windows.&quot;
                </p>
              </div>
            </div>

            <button onClick={() => setShowHowAiWorks(false)} className="w-full mt-6 rounded-xl bg-slate-900 text-white font-semibold py-3 hover:bg-slate-800 transition">
              Got it
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

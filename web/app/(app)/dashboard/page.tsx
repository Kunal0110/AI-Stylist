'use client'

import { type ReactNode, useEffect, useMemo, useState } from 'react'
import { useRouter } from 'next/navigation'
import { apiMultipartRequest, apiRequest, supabase } from '@/lib/supabase'
import ProductDetailDrawer, { ProductDrawerItem } from '@/components/ProductDetailDrawer'
import DynamicInsights from '@/components/DynamicInsights'
import TooltipBadge from '@/components/TooltipBadge'
import { FuturisticPageShellSkeleton } from '@/components/FuturisticLoading'
import {
  ArrowRight,
  Camera,
  Loader2,
  Ruler,
  Search,
  Shirt,
  Sparkles,
  Star,
  Upload,
  UserCircle2,
  Wand2,
} from 'lucide-react'
import { DEFAULT_CATEGORIES } from '@/lib/categories'

interface Reason { type: string; evidence: string }
interface HomeProduct {
  product_id: string
  name: string
  brand: string
  category?: string
  gender?: string
  price?: number
  currency?: string
  primary_image_url?: string
  source_url?: string
  buy_url?: string
  source_type?: string
  fit_note?: string
  stylist_explanation?: string
  style_tags?: string[]
  occasion_tags?: string[]
  match_score?: number
  size_recommendation?: {
    recommended_size?: string
    confidence?: number
    confidence_label?: string
    fit_preference?: string
    fit_text?: string
    confidence_reasons?: Array<{ label: string; detail: string }>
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
  reasons?: Reason[]
}
interface WardrobeLite {
  id: string
  image_url?: string
  mask_url?: string
  category?: string
  color?: string
  status?: string
  created_at?: string
}
interface HomePayload {
  wardrobe_stats: { total: number; analyzed: number; categories: string[] }
  fit_profile: {
    measurements?: Record<string, number | null>
    ideal_fit?: Record<string, string>
    fit_goals?: string[]
    occasion_focus?: string[]
    avatar_profile?: any
    completeness?: number
    is_ready_for_fit?: boolean
  }
  gap_cards: Array<{ title: string; description: string; target_category?: string | null; priority?: number }>
  categories: string[]
  recommendations: HomeProduct[]
  trending: HomeProduct[]
  recent_wardrobe: WardrobeLite[]
  recent_views: HomeProduct[]
}

export default function DashboardPage() {
  const router = useRouter()
  const [userName, setUserName] = useState('there')
  const [home, setHome] = useState<HomePayload | null>(null)
  const [loading, setLoading] = useState(true)
  const [categoryQuery, setCategoryQuery] = useState('')
  const [selectedCategory, setSelectedCategory] = useState('')
  const [uploadFile, setUploadFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadTypeHint, setUploadTypeHint] = useState('')
  const [uploadGoalPrompt, setUploadGoalPrompt] = useState('')
  const [selectedProduct, setSelectedProduct] = useState<ProductDrawerItem | null>(null)

  useEffect(() => {
    const load = async () => {
      setLoading(true)
      try {
        const [{ data: userData }, homeData] = await Promise.all([
          supabase.auth.getUser(),
          apiRequest('/api/experience/home?limit=12'),
        ])
        const meta = (userData.user?.user_metadata || {}) as Record<string, any>
        const firstName =
          (typeof meta.first_name === 'string' && meta.first_name.trim()) ||
          (typeof meta.given_name === 'string' && meta.given_name.trim()) ||
          (typeof meta.name === 'string' && meta.name.trim().split(/\s+/)[0]) ||
          userData.user?.email?.split('@')[0] ||
          'there'
        setUserName(firstName)
        setHome(homeData)
        const remembered = localStorage.getItem('aistylist_last_category') || ''
        if (remembered) setSelectedCategory(remembered)
      } catch (e) {
        console.error(e)
        setHome(null)
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [])

  const categories = useMemo(() => {
    const base = home?.categories?.length ? home.categories : DEFAULT_CATEGORIES
    return Array.from(new Set([...base, ...DEFAULT_CATEGORIES].map(c => c.toLowerCase())))
  }, [home?.categories])

  const visibleCategories = useMemo(() => {
    const q = categoryQuery.trim().toLowerCase()
    if (!q) return categories
    return categories.filter(c => c.includes(q))
  }, [categories, categoryQuery])

  const recommendationSet = (home?.recommendations?.length ? home.recommendations : home?.trending || []).slice(0, 12)
  const hasPersonalized = !!home?.recommendations?.length
  const fitCompleteness = Math.round(((home?.fit_profile?.completeness || 0) * 100))

  if (loading && !home) {
    return <FuturisticPageShellSkeleton />
  }

  const openCategory = (category: string) => {
    const normalized = category.trim().toLowerCase()
    if (!normalized) return
    localStorage.setItem('aistylist_last_category', normalized)
    setSelectedCategory(normalized)
    router.push(`/category/${encodeURIComponent(normalized)}`)
  }

  const openProduct = (product: HomeProduct) => {
    setSelectedProduct({
      product_id: product.product_id,
      name: product.name,
      brand: product.brand,
      category: product.category,
      gender: product.gender,
      price: product.price,
      currency: product.currency,
      primary_image_url: product.primary_image_url,
      image_url: product.primary_image_url,
      source_url: product.source_url,
      buy_url: product.buy_url,
      source_type: product.source_type,
      fit_note: product.fit_note,
      stylist_explanation: product.stylist_explanation,
      size_recommendation: product.size_recommendation,
      size_recommendation_by_brand_chart: (product as any).size_recommendation_by_brand_chart,
      sizing_confidence_source_label: (product as any).sizing_confidence_source_label,
      confidence_summary: product.confidence_summary,
      review_summary: product.review_summary,
      review_confidence_summary: (product as any).review_confidence_summary,
      availability_summary: product.availability_summary,
      price_change_summary: product.price_change_summary,
      reasons: product.reasons,
    } as ProductDrawerItem)
  }

  const onUpload = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!uploadFile) return
    setUploading(true)
    try {
      const form = new FormData()
      form.append('file', uploadFile)
      if (uploadTypeHint.trim()) form.append('upload_type_hint', uploadTypeHint.trim())
      if (uploadGoalPrompt.trim()) form.append('recommendation_goal_prompt', uploadGoalPrompt.trim())
      const uploaded = await apiMultipartRequest('/api/wardrobe/upload', form, { method: 'POST' })
      const q = new URLSearchParams()
      q.set('uploaded', uploaded.id)
      if (uploadGoalPrompt.trim()) q.set('goal', uploadGoalPrompt.trim())
      if (uploadTypeHint.trim()) q.set('uploadType', uploadTypeHint.trim())
      router.push(`/wardrobe?${q.toString()}`)
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="p-6 md:p-8 max-w-[1320px] mx-auto text-slate-900 min-h-screen">
      <div className="grid xl:grid-cols-[1.3fr_0.9fr] gap-5 mb-6">
        <section className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-6">
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">Closet Intelligence</p>
          <h1 className="text-3xl md:text-4xl font-bold mt-2 leading-tight capitalize">Hi, {userName}</h1>
          <p className="text-slate-600 mt-3 text-sm md:text-base max-w-2xl">
            {hasPersonalized
              ? 'Your home is prioritized around wardrobe reuse and what you viewed previously.'
              : 'Start by uploading one item from your wardrobe. We will recommend matching pieces so you only buy what you are missing.'}
          </p>

          <div className="grid sm:grid-cols-3 gap-3 mt-5">
            <StatCard label="Wardrobe Items" value={String(home?.wardrobe_stats?.total || 0)} icon={<Shirt className="w-4 h-4" />} />
            <StatCard label="Analyzed" value={String(home?.wardrobe_stats?.analyzed || 0)} icon={<Sparkles className="w-4 h-4" />} />
            <StatCard label="Fit Profile" value={`${fitCompleteness}%`} icon={<Ruler className="w-4 h-4" />} />
          </div>

          <div className="grid sm:grid-cols-3 gap-3 mt-4">
            <button onClick={() => router.push('/fit-profile')} className="rounded-2xl border border-slate-200 bg-white px-4 py-3 text-left hover:border-cyan-300 hover:bg-cyan-50/40 transition">
              <div className="flex items-center gap-2 text-sm font-semibold"><Ruler className="w-4 h-4 text-cyan-700" /> Fit Profile</div>
              <p className="text-xs text-slate-500 mt-1">Body dimensions + ideal fit preferences</p>
            </button>
            <button onClick={() => router.push('/outfits')} className="rounded-2xl border border-slate-200 bg-white px-4 py-3 text-left hover:border-cyan-300 hover:bg-cyan-50/40 transition">
              <div className="flex items-center gap-2 text-sm font-semibold"><Wand2 className="w-4 h-4 text-cyan-700" /> Outfit Builder</div>
              <p className="text-xs text-slate-500 mt-1">Match a wardrobe item with exact size suggestions</p>
            </button>
            <button onClick={() => router.push('/avatar-studio')} className="rounded-2xl border border-slate-200 bg-white px-4 py-3 text-left hover:border-cyan-300 hover:bg-cyan-50/40 transition">
              <div className="flex items-center gap-2 text-sm font-semibold"><UserCircle2 className="w-4 h-4 text-cyan-700" /> Avatar Studio</div>
              <p className="text-xs text-slate-500 mt-1">2D avatar profile for future try-on swiping</p>
            </button>
          </div>
        </section>

        <section className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-slate-500">Wardrobe Gaps</h2>
            <span className="text-xs text-slate-400">Reuse-first planning</span>
          </div>
          <div className="space-y-3">
            {(home?.gap_cards || []).map((card, idx) => (
              <button
                key={`${card.title}-${idx}`}
                type="button"
                onClick={() => card.target_category && openCategory(card.target_category)}
                className="w-full text-left rounded-2xl border border-slate-200 bg-white p-4 hover:border-cyan-300 transition"
              >
                <p className="font-semibold text-sm">{card.title}</p>
                <p className="text-xs text-slate-600 mt-1 leading-relaxed">{card.description}</p>
                {card.target_category && (
                  <p className="text-xs text-cyan-700 mt-2 inline-flex items-center gap-1 capitalize">
                    Explore {card.target_category} <ArrowRight className="w-3 h-3" />
                  </p>
                )}
              </button>
            ))}
          </div>
        </section>
      </div>

      <section className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5 mb-6">
        <div className="flex items-center justify-between gap-3 mb-4 flex-wrap">
          <div>
            <h2 className="text-xl font-semibold">{hasPersonalized ? 'Recommendations Based on Your Wardrobe' : 'Trending Catalog Picks'}</h2>
            <p className="text-sm text-slate-600 mt-1">
              {hasPersonalized ? 'Deterministic ranking + stylist reasoning, grounded in your latest analyzed wardrobe item.' : 'Showing trending catalog inventory until we have enough wardrobe embeddings and view history.'}
            </p>
          </div>
          <button onClick={() => router.push('/recommendations')} className="text-sm font-semibold text-cyan-700 hover:text-cyan-800">Open full list</button>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
          {loading ? Array.from({ length: 12 }).map((_, i) => <CardSkeleton key={i} />) : recommendationSet.map((item, idx) => (
              <button key={`${item.product_id || 'product'}-${item.source_type || 'catalog'}-${idx}`} onClick={() => openProduct(item)} className="rounded-2xl border border-slate-200 bg-white p-2 text-left hover:border-cyan-300 transition">
                <div className="aspect-[3/4] rounded-xl bg-slate-100 overflow-hidden relative">
                  {item.primary_image_url ? <img src={item.primary_image_url} alt={item.name} className="w-full h-full object-cover" /> : <div className="w-full h-full flex items-center justify-center"><Shirt className="w-7 h-7 text-slate-400" /></div>}
                </div>
                <p className="text-xs text-slate-500 mt-2 truncate uppercase tracking-wide">{item.brand}</p>
                <p className="text-sm font-semibold line-clamp-2 leading-tight">{item.name}</p>
                <div className="flex flex-wrap gap-1 mt-1">
                  {item.category && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-slate-200 bg-slate-50 capitalize">{item.category}</span>}
                  {item.gender && <span className="px-1.5 py-0.5 rounded-md text-[10px] border border-slate-200 bg-slate-50 capitalize">{item.gender}</span>}
                  {item.confidence_summary?.fit_confidence_label && (
                    <TooltipBadge tooltip={(item.confidence_summary as any).fit_confidence_reasons?.map((r: any) => `${r.label}: ${r.detail}`).join('\n') || ''}>
                      <span className={`px-1.5 py-0.5 rounded-md text-[10px] border font-semibold ${item.confidence_summary.fit_confidence_label === 'High'
                        ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                        : item.confidence_summary.fit_confidence_label === 'Medium'
                          ? 'border-amber-200 bg-amber-50 text-amber-700'
                          : 'border-rose-200 bg-rose-50 text-rose-700'
                        }`}>Fit: {item.confidence_summary.fit_confidence_label}</span>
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
                {item.review_summary?.summary_lines?.[0] && (
                  <p className="text-[11px] text-slate-600 mt-1 line-clamp-2">Shoppers say: {item.review_summary.summary_lines[0]}</p>
                )}
                {(item as any).size_recommendation_by_brand_chart?.recommended_size && (
                  <p className="text-[11px] text-emerald-700 mt-1 line-clamp-1">
                    Brand chart size: {(item as any).size_recommendation_by_brand_chart.recommended_size}
                  </p>
                )}
                <div className="flex flex-wrap gap-1 mt-1.5">
                  {(item.occasion_tags || item.style_tags || []).slice(0, 2).map((tag, tagIdx) => (
                    <span key={`${tag}-${tagIdx}`} className="px-2 py-0.5 rounded-full bg-cyan-50 text-cyan-700 border border-cyan-100 text-[10px] capitalize">{tag}</span>
                  ))}
                </div>
              </button>
            ))}
        </div>
        <DynamicInsights items={recommendationSet} className="mt-4" />
      </section>

      <section className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5 mb-6">
        <div className="flex items-center justify-between gap-3 mb-4 flex-wrap">
          <div>
            <h2 className="text-xl font-semibold">Browse Clothing Types</h2>
            <p className="text-sm text-slate-600 mt-1">Category search is local first. The category page can fetch additional brand inventory via live RAG and cache normalized results.</p>
          </div>
          <div className="relative w-full md:w-[380px]">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={categoryQuery}
              onChange={(e) => setCategoryQuery(e.target.value)}
              placeholder="Search categories (e.g., shirts, trousers, activewear)"
              className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-9 pr-3 text-sm focus:outline-none focus:ring-2 focus:ring-cyan-100"
            />
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {visibleCategories.map(category => (
            <button
              key={category}
              onClick={() => openCategory(category)}
              className={`px-3 py-1.5 rounded-full border text-sm capitalize transition ${selectedCategory === category ? 'border-cyan-300 bg-cyan-50 text-cyan-800' : 'border-slate-200 bg-white text-slate-700 hover:border-cyan-200 hover:bg-cyan-50/40'}`}
            >
              {category}
            </button>
          ))}
        </div>
      </section>

      <section className="grid xl:grid-cols-[1fr_1fr] gap-5 mb-6">
        <div className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5">
          <div className="flex items-center gap-2 mb-2">
            <Upload className="w-4 h-4 text-cyan-700" />
            <h2 className="text-lg font-semibold">Upload a Wardrobe Item</h2>
          </div>
          <p className="text-sm text-slate-600 mb-4">
            Upload any clothing item and we will suggest matching pieces for it.
          </p>
          <form onSubmit={onUpload} className="space-y-3">
            <label className="block rounded-2xl border border-dashed border-slate-300 bg-slate-50/70 p-5 cursor-pointer hover:border-cyan-300 hover:bg-cyan-50/40 transition">
              <input
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
              />
              <div className="flex items-center gap-3">
                <div className="h-10 w-10 rounded-xl bg-white border border-slate-200 flex items-center justify-center">
                  <Camera className="w-5 h-5 text-cyan-700" />
                </div>
                <div>
                  <p className="text-sm font-semibold">{uploadFile ? uploadFile.name : 'Choose garment image'}</p>
                  <p className="text-xs text-slate-500">Plain background helps landmarks and fit intelligence</p>
                </div>
              </div>
            </label>
            <div className="grid sm:grid-cols-2 gap-3">
              <label className="block text-sm">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">What are you uploading? (optional)</span>
                <input
                  value={uploadTypeHint}
                  onChange={(e) => setUploadTypeHint(e.target.value)}
                  placeholder="pants, shirt, jacket..."
                  className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2 bg-white"
                />
              </label>
              <label className="block text-sm">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">What do you want recommendations for?</span>
                <input
                  value={uploadGoalPrompt}
                  onChange={(e) => setUploadGoalPrompt(e.target.value)}
                  placeholder="Match this pant with office shirts under $80"
                  className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2 bg-white"
                />
              </label>
            </div>
            <button
              type="submit"
              disabled={!uploadFile || uploading}
              className="w-full rounded-xl bg-slate-900 text-white py-3 font-semibold hover:bg-slate-800 disabled:opacity-50 inline-flex items-center justify-center gap-2"
            >
              {uploading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Upload className="w-4 h-4" />} Upload & Analyze
            </button>
          </form>
        </div>

        <div className="rounded-3xl border border-white/80 bg-white/85 backdrop-blur-sm shadow-sm p-5">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-lg font-semibold">Recent Wardrobe Items</h2>
            <button onClick={() => router.push('/wardrobe')} className="text-sm font-semibold text-cyan-700">Open wardrobe</button>
          </div>
          {!home?.recent_wardrobe?.length ? (
            <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">No wardrobe items yet. Upload your first item above to unlock match recommendations and fit intelligence.</div>
          ) : (
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {home.recent_wardrobe.map((item, idx) => (
                <button key={`${item.id}-recent-${idx}`} onClick={() => router.push(`/wardrobe?focus=${item.id}`)} className="rounded-2xl border border-slate-200 bg-white p-2 text-left hover:border-cyan-300 transition">
                  <div className="aspect-[3/4] bg-slate-100 rounded-xl overflow-hidden">
                    {item.mask_url || item.image_url ? (
                      <img src={item.mask_url || item.image_url} alt={item.category || 'wardrobe item'} className="w-full h-full object-cover" />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center"><Shirt className="w-6 h-6 text-slate-400" /></div>
                    )}
                  </div>
                  <p className="text-xs text-slate-500 mt-2 capitalize">{item.status || 'pending'}</p>
                  <p className="text-sm font-medium capitalize truncate">{item.category || 'item'}</p>
                </button>
              ))}
            </div>
          )}
        </div>
      </section>

      <ProductDetailDrawer item={selectedProduct} onClose={() => setSelectedProduct(null)} />
    </div>
  )
}

function StatCard({ label, value, icon }: { label: string; value: string; icon: ReactNode }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4">
      <div className="flex items-center justify-between text-slate-500 text-xs uppercase tracking-wider">
        <span>{label}</span>
        {icon}
      </div>
      <p className="mt-2 text-2xl font-bold text-slate-900">{value}</p>
    </div>
  )
}

function CardSkeleton() {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-2 animate-pulse">
      <div className="aspect-[3/4] rounded-xl bg-slate-100" />
      <div className="h-3 bg-slate-100 rounded mt-2" />
      <div className="h-3 bg-slate-100 rounded mt-1 w-2/3" />
    </div>
  )
}
